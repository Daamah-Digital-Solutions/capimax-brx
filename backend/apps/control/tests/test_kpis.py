"""KPI registry (36) and the executive dashboard (M01): every KPI computes, equals the total of the
records it opens, respects the period and the role, and every chart bucket drills to exactly
the records it adds up (P-01 / P-02 / P-05)."""
import datetime as dt
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import dashboard, kpis
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.kyc.models import UserKYC

from .helpers import investor, prop, staff


def _buy(p, u, amount, when=None, method="card"):
    inv = Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method=method, payment_status="completed")
    if when:
        Investment.objects.filter(pk=inv.pk).update(created_at=when)
    return inv


class KpiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("kpip", country="UAE")
        cls.q = prop("kpiq", country="Egypt")
        cls.a, cls.b, cls.c = investor("a@ex.com"), investor("b@ex.com"), investor("c@ex.com")
        now = timezone.now()
        cls.this_month = now.replace(day=1, hour=12)
        cls.last_year = now - dt.timedelta(days=400)
        _buy(cls.p, cls.a, "1000", cls.this_month)
        _buy(cls.q, cls.a, "500", cls.this_month)
        _buy(cls.p, cls.b, "300", cls.this_month)
        _buy(cls.p, cls.c, "700", cls.last_year)
        _buy(cls.p, cls.c, "50", cls.this_month, method="secondary_market")   # not a primary sale
        # c's secondary-market buy as the platform records it: a completed deal with c as buyer
        from apps.secondary_market.models import SecondaryMarketListing

        SecondaryMarketListing.objects.create(
            seller=cls.a, buyer=cls.c, property_id=cls.p.slug, property_name=cls.p.name, token_symbol="BRX1",
            token_amount=1, unit_price=Decimal("50"), total_value=Decimal("50"), status="completed",
            completed_at=cls.this_month)
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.g = grant_for(cls.gm)
        today = timezone.localdate()
        cls.period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}

    def test_all_kpis_compute_and_match_their_drill_down(self):
        self.assertEqual(len(kpis.KPIS), 46)
        # K-37 / K-38 (M07) sit with the secondary-market figures, so the list is not in code order
        self.assertEqual(sorted(k.code for k in kpis.KPIS), [f"K-{i:02d}" for i in range(1, 47)])
        for k in kpis.KPIS:
            with self.subTest(kpi=k.code):
                r = kpis.compute(k, self.g, self.period, "previous")
                self.assertFalse(r["restricted"])
                # An average of nothing, or a rate with nothing to divide by (M14-C3), is "no data", not 0.
                if k.num.fn != "avg" and not (k.den is not None and r.get("denominator") in ("0", "0.00")):
                    self.assertIsNotNone(r["value"])
                d = kpis.definition(k)
                self.assertTrue(d["definition_ar"] and d["method_ar"] and d["source_en"])
                # The drill-down list adds up to the KPI (rates: the numerator).
                if k.den is None and k.num.fn in ("count", "sum"):
                    ds = ds_base.get(r["drill"]["dataset"])
                    g = ds_base.group(ds, dict(r["drill"]["params"], measures=[
                        {"fn": k.num.fn, "column": k.num.column, "as": "v"} if k.num.column else {"fn": "count", "as": "v"}
                    ]), self.g)
                    self.assertEqual(Decimal(str(g["totals"]["v"] or 0)), Decimal(r["value"]))

    def test_primary_sales_period_and_compare(self):
        r = kpis.compute(kpis.BY_CODE["K-07"], self.g, self.period, "previous")
        self.assertEqual(Decimal(r["value"]), Decimal("1800.00"))          # 1000 + 500 + 300 (resale excluded)
        res = ds_base.query(ds_base.get("purchases"), dict(r["drill"]["params"], columns=["value"]), self.g)
        self.assertEqual(res["total"], 3)
        year = {"from": (timezone.localdate() - dt.timedelta(days=500)).isoformat(),
                "to": timezone.localdate().isoformat()}
        self.assertEqual(Decimal(kpis.compute(kpis.BY_CODE["K-07"], self.g, year)["value"]), Decimal("2500.00"))
        # Active investors: verified ones only (K-DEF), each person once (a bought twice).
        from apps.kyc.models import UserKYC

        self.assertEqual(kpis.compute(kpis.BY_CODE["K-05"], self.g, self.period)["value"], "0")
        for u in (self.a, self.b, self.c):
            UserKYC.objects.update_or_create(user=u, defaults={"status": "approved", "approved_at": self.last_year})
        self.assertEqual(kpis.compute(kpis.BY_CODE["K-05"], self.g, self.period)["value"], "3")
        # verified only after the period: not active in it (a bought in it, but was not verified yet)
        later = timezone.now() + dt.timedelta(days=2)
        UserKYC.objects.filter(user=self.a).update(approved_at=later)
        self.assertEqual(kpis.compute(kpis.BY_CODE["K-05"], self.g, self.period)["value"], "2")
        # approving again what is approved (a webhook replayed) keeps the date: a past figure never moves
        from apps.kyc.services import approve_kyc

        approve_kyc(UserKYC.objects.get(user=self.b), source="webhook")
        self.assertEqual(UserKYC.objects.get(user=self.b).approved_at, self.last_year)
        self.assertEqual(kpis.compute(kpis.BY_CODE["K-05"], self.g, self.period)["value"], "2")
        UserKYC.objects.filter(user=self.a).update(approved_at=self.last_year)
        # Repeat rate: a and c bought more than once, of 3 buyers.
        self.assertEqual(kpis.compute(kpis.BY_CODE["K-06"], self.g, self.period)["value"], "66.67")

    def test_masked_role_sees_totals_only_and_cs_has_no_dashboard(self):
        r = kpis.compute(kpis.BY_CODE["K-07"], grant_for(self.dd), self.period)
        self.assertEqual(Decimal(r["value"]), Decimal("1800.00"))           # aggregated figure is allowed
        c = APIClient()
        c.force_authenticate(self.cs)
        self.assertEqual(c.post("/api/control/dashboard/summary/", {}, format="json").status_code, 403)
        self.assertEqual(c.get("/api/control/kpis/").status_code, 403)
        c.force_authenticate(self.dd)
        res = c.post("/api/control/dashboard/concentration/", {"period": self.period}, format="json").json()
        top = next(ch for ch in res["charts"] if ch["key"] == "top_investors")
        self.assertTrue(top["restricted"])                                   # never grouped by identity
        self.assertEqual(top["rows"], [])

    def test_every_screen_and_every_bucket_drills_to_its_records(self):
        for screen in dashboard.SCREENS:
            with self.subTest(screen=screen):
                out = dashboard.build(screen, self.g, self.period, "previous")
                self.assertTrue(out["kpis"])
                for ch in out["charts"]:
                    for row in ch["rows"]:
                        for s in ch["series"]:
                            # a chart of two lists (collection) gives each series its own drill
                            d = (row.get("series_drill") or {}).get(s["key"]) or row.get("drill")
                            if not d or "dataset" not in d:
                                continue
                            ds = ds_base.get(d["dataset"])
                            if s["fn"] == "count":
                                got = ds_base.query(ds, dict(d["params"], page_size=1), self.g)["total"]
                                self.assertEqual(got, row["values"][s["key"]], (screen, ch["key"], row["key"]))
                            elif s["fn"] == "sum":
                                g = ds_base.group(ds, dict(d["params"], measures=[
                                    {"fn": "sum", "column": s["column"], "as": "v"}]), self.g)
                                self.assertEqual(Decimal(str(g["totals"]["v"] or 0)),
                                                 Decimal(str(row["values"][s["key"]] or 0)),
                                                 (screen, ch["key"], row["key"], s["key"]))
        sales = dashboard.build("sales", self.g, self.period)
        by_prop = next(ch for ch in sales["charts"] if ch["key"] == "sales_by_property")
        vals = {r["key"]: Decimal(str(r["values"]["v"])) for r in by_prop["rows"]}
        self.assertEqual(vals, {"Prop kpip": Decimal("1300.00"), "Prop kpiq": Decimal("500.00")})
        trend = next(ch for ch in sales["charts"] if ch["key"] == "sales_trend")
        self.assertGreaterEqual(len(trend["rows"]), 12)                      # every month, empty ones = 0
        # A bucket's drill lists exactly its purchases.
        row = next(r for r in by_prop["rows"] if r["key"] == "Prop kpip")
        res = ds_base.query(ds_base.get("purchases"), dict(row["drill"]["params"], columns=["value"]), self.g)
        self.assertEqual((res["total"], Decimal(str(res["totals"]["value"]))), (2, Decimal("1300.00")))

    def test_geography_and_funnel(self):
        geo = dashboard.build("geography", self.g, self.period)
        ch = next(c for c in geo["charts"] if c["key"] == "sales_by_property_country")
        self.assertEqual({r["key"]: Decimal(str(r["values"]["v"])) for r in ch["rows"]},
                         {"UAE": Decimal("1300.00"), "Egypt": Decimal("500.00")})
        for u in (self.a, self.c):
            UserKYC.objects.create(user=u, status="approved", approved_at=timezone.now())
        j = dashboard.build("journey", self.g, {"from": "2000-01-01", "to": timezone.localdate().isoformat()})
        values = [s["value"] for s in j["funnel"]]
        # registered 3 → verified a, c → funded a, c → bought a, c → repeat a, c (b never verified)
        self.assertEqual(values, [3, 2, 2, 2, 2])
        self.assertEqual(j["funnel"][1]["conversion_pct"], "66.7")
        self.assertTrue(all(values[i] >= values[i + 1] for i in range(len(values) - 1)))

