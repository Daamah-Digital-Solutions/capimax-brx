"""
M04 screen review: an amount in another currency is never shown as dollars (each row carries its
currency, the total only within one currency); the property register shows the approved value's
currency and the units held by test accounts so offered = sold + test + remaining on screen.
"""
from decimal import Decimal

from django.test import TestCase

from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for

from .helpers import prop, staff


class CurrencyDisplayTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("gmccy@ex.com", "general_manager"))
        self.usd = prop("ccy-usd", total_value=Decimal("1000"))
        self.eur = prop("ccy-eur", total_value=Decimal("2000"), approved_value_currency="EUR")

    def _q(self, **params):
        return ds_base.query(ds_base.get("properties"), {"page_size": 50, "include_test": True, **params}, self.gm)

    def test_each_row_carries_its_currency_and_totals_stay_within_one(self):
        res = self._q()
        rows = {r["_id"]: r for r in res["rows"]}
        self.assertEqual(rows[str(self.eur.pk)]["_ccy"], {"value": "EUR"})
        self.assertEqual(rows[str(self.usd.pk)]["_ccy"], {"value": "USD"})
        self.assertNotIn("value", res["totals"])          # dollars and euros are not added up
        only_eur = ds_base.query(
            ds_base.get("properties"), {"page_size": 50, "include_test": True, "ids": [str(self.eur.pk)]}, self.gm)
        self.assertEqual(Decimal(str(only_eur["totals"]["value"])), Decimal("2000"))
        self.assertEqual(only_eur["totals"]["_ccy"], {"value": "EUR"})

    def test_register_shows_currency_and_test_units_by_default(self):
        meta = {c["key"]: c for c in ds_base.get("properties").meta(self.gm)["columns"]}
        self.assertTrue(meta["currency"]["default"])
        self.assertTrue(meta["test_units"]["default"])

    def test_profile_field_carries_the_currency(self):
        from apps.control.api.profiles import resolve_target

        ds, obj, _x = resolve_target("property", str(self.eur.pk))
        row = ds_base.render_row(ds, obj, ds_base.visible_columns(ds, self.gm))
        self.assertEqual(row["_ccy"]["value"], "EUR")


class PdfPercentTests(TestCase):
    """A real but tiny ownership share is never printed as 0.00% in a PDF (R-12 holders, M04-S3)."""

    def test_tiny_share_reads_less_than(self):
        from apps.reports import brand

        self.assertEqual(brand.show(0.0025, "pct"), "<0.01%")
        self.assertEqual(brand.show("0.006250", "pct"), "0.01%")
        self.assertEqual(brand.show(0, "pct"), "0.00%")
        self.assertEqual(brand.show(12.5, "pct"), "12.50%")


def _buy(user, p, units, method="card", status="completed"):
    from apps.investments.models import Investment

    return Investment.objects.create(
        user=user, property=p, property_name=p.name, amount_invested=Decimal(units) * 100, token_amount=units,
        token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0"),
        payment_method=method, payment_status=status)


class ProposalGapTests(TestCase):
    """Proposal-text review of M02–M04: a property's buyers / holders open exactly the investors they
    count (M04-T, P-01); the buyers statement shows what each buyer owns now (M04-C4); location
    (M04-C1); properties invested in, by name (M02-C3); failed archiving in R-44 and the missing tabs
    for every kind of party (M03-C6); "retrieval failed" (M03-C5); "Documents & verification" (M03-C1)."""

    def setUp(self):
        from .helpers import holder, investor

        self.gm = grant_for(staff("gmgap@ex.com", "general_manager"))
        self.p = prop("gap-p", location="Marina Walk 12", location_ar="ممشى المارينا 12")
        self.other = prop("gap-o")
        self.a = holder("gapa@ex.com", self.p, 3)            # bought 2 + 1, holds 3
        _buy(self.a, self.p, 2)
        _buy(self.a, self.p, 1)
        _buy(self.a, self.other, 1)
        self.b = investor("gapb@ex.com")                      # bought, sold everything since
        _buy(self.b, self.p, 4)
        self.c = holder("gapc@ex.com", self.p, 2)             # bought on the market only — not a buyer
        _buy(self.c, self.p, 2, method="secondary_market")
        _buy(investor("gapd@ex.com"), self.p, 5, status="pending")   # not completed
        t = holder("gapt@ex.com", self.p, 1)                  # a test account
        t.is_test = True
        t.save(update_fields=["is_test"])
        _buy(t, self.p, 1)

    def _row(self, ds, pk, **params):
        rows = ds_base.query(ds_base.get(ds), {"page_size": 200, **params}, self.gm)["rows"]
        return next(r for r in rows if r["_id"] == str(pk))

    def _ids(self, ds, params):
        return {r["_id"] for r in ds_base.query(ds_base.get(ds), {"page_size": 200, **params}, self.gm)["rows"]}

    def test_buyers_and_holders_open_the_investors_they_count(self):
        from .helpers import holder as holder_of

        row = self._row("properties", self.p.pk)
        self.assertEqual(row["buyers"], 2)
        self.assertEqual(row["holders"], 2)
        buyers = row["_drills"]["buyers"]
        self.assertEqual(buyers["dataset"], "investors")
        self.assertEqual(self._ids("investors", buyers["params"]), {str(self.a.pk), str(self.b.pk)})
        holders = row["_drills"]["holders"]
        self.assertEqual(holders["dataset"], "holdings")   # the holdings themselves — an LP's inventory too
        # a position marked sold, and an active one emptied to 0 units, are not holders (list or count)
        from apps.wallets.models import OwnershipToken

        sold = holder_of("gapsold@ex.com", self.p, 1)
        OwnershipToken.objects.filter(wallet__user=sold).update(status="sold")
        empty = holder_of("gapzero@ex.com", self.p, 1)
        OwnershipToken.objects.filter(wallet__user=empty).update(token_amount=0)
        self.assertEqual(self._row("properties", self.p.pk)["holders"], 2)
        held = ds_base.query(ds_base.get("holdings"), {"page_size": 50, **holders["params"]}, self.gm)["rows"]
        self.assertEqual(sorted(r["holder"] for r in held), ["gapa@ex.com", "gapc@ex.com"])
        self.assertEqual(sorted(r["units"] for r in held), [2, 3])
        # a liquidity provider holding units bought on the LP market is a holder too — counted and listed
        from .helpers import holder

        lp = holder("gaplp@ex.com", self.p, 4)
        lp.profile.role = "lp"
        lp.profile.save(update_fields=["role"])
        self.assertEqual(self._row("properties", self.p.pk)["holders"], 3)
        held = ds_base.query(ds_base.get("holdings"), {"page_size": 50, **holders["params"]}, self.gm)["rows"]
        self.assertEqual(len(held), 3)
        self.assertEqual(next(r for r in held if r["holder"] == "gaplp@ex.com")["holder_role"], "lp")
        # the record profile carries the same links on its figures
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(staff("gmgap2@ex.com", "general_manager"))
        fields = {f["key"]: f for f in c.get(f"/api/control/profile/property/{self.p.pk}/").json()["fields"]}
        self.assertEqual(fields["buyers"]["drill"], buyers)
        self.assertEqual(fields["location"]["value"], "Marina Walk 12")
        # a property nobody bought: no link on a zero
        self.assertNotIn("buyers", self._row("properties", prop("gap-z").pk).get("_drills", {}))

    def test_the_drilled_list_names_what_it_is_narrowed_to(self):
        self.p.name_ar = "مارينا"
        self.p.save(update_fields=["name_ar"])
        row = self._row("properties", self.p.pk)
        res = ds_base.query(ds_base.get("investors"), {"page_size": 5, **row["_drills"]["buyers"]["params"]}, self.gm)
        self.assertEqual(res["pins"], [{"key": "bought_property_id", "en": "Bought units in", "ar": "اشتروا وحدات في",
                                        "value_en": "Prop gap-p", "value_ar": "مارينا"}])
        res = ds_base.query(ds_base.get("holdings"), {"page_size": 5, **row["_drills"]["holders"]["params"]}, self.gm)
        self.assertEqual((res["pins"][0]["en"], res["pins"][0]["value_en"]), ("Units held now in", "Prop gap-p"))
        # a bad or unknown value never breaks the list — the words just carry no name
        res = ds_base.query(ds_base.get("investors"), {"page_size": 5, "pin": {"bought_property_id": "not-a-uuid"}}, self.gm)
        self.assertEqual(res["pins"][0]["value_en"], "")
        self.assertEqual(res["total"], 0)  # a malformed id matches nothing — never a server error
        self.assertEqual(ds_base.query(ds_base.get("installments"), {"pin": {"plan_id": "x"}}, self.gm)["total"], 0)
        # a list with no pin, or a pin the dataset does not describe, carries none
        self.assertEqual(ds_base.query(ds_base.get("investors"), {"page_size": 5}, self.gm)["pins"], [])
        dist = ds_base.query(ds_base.get("distributions"), {"page_size": 5, "pin": {"property_id": self.p.slug}}, self.gm)
        self.assertEqual(dist["pins"][0]["value_en"], "Prop gap-p")

    def test_buyers_statement_shows_what_each_buyer_owns_now(self):
        from apps.control import reports

        rows = ds_base.query(ds_base.get("purchases"), {"page_size": 50, "columns": ["ref", "investor", "owned"],
                                                        "pin": {"property_id": str(self.p.pk)}}, self.gm)
        owned = {r["investor"]: r["owned"] for r in rows["rows"]}
        self.assertEqual(owned["gapa@ex.com"], 3)
        self.assertEqual(owned["gapb@ex.com"], 0)
        self.assertNotIn("owned", rows["totals"])     # per buyer, never added up across their purchases
        r12 = reports.BY_CODE["R-12"]
        self.assertIn("owned", r12.sections[0].columns)
        self.assertIn("owned", reports.PDF_COLUMNS[("R-12", "purchases")])
        self.assertIn("unit_price", reports.PDF_COLUMNS[("R-12", "purchases")])
        self.assertIn("holder_role", reports.PDF_COLUMNS[("R-12", "holdings")])  # an LP holder reads as one

    def test_location_and_properties_invested_in_both_languages(self):
        from apps.control.datasets.base import LANG

        row = self._row("properties", self.p.pk)
        self.assertEqual(row["location"], "Marina Walk 12")
        self.other.name_ar = "العقار الآخر"
        self.other.save(update_fields=["name_ar"])
        inv = self._row("investors", self.b.pk, columns=["ref", "invested_properties", "invested_property_names"])
        self.assertEqual(inv["invested_properties"], 1)       # sold everything — still invested in it
        a = self._row("investors", self.a.pk, columns=["ref", "invested_properties", "invested_property_names"])
        self.assertEqual(a["invested_properties"], 2)
        self.assertEqual(a["invested_property_names"], "Prop gap-o · Prop gap-p")
        tok = LANG.set("ar")
        try:
            a = self._row("investors", self.a.pk, columns=["ref", "invested_property_names", "location"])
            row = self._row("properties", self.p.pk)
        finally:
            LANG.reset(tok)
        self.assertIn("العقار الآخر", a["invested_property_names"])
        self.assertEqual(row["location"], "ممشى المارينا 12")

    def test_missing_expired_and_failed_documents(self):
        from apps.control import reports
        from apps.control.api.profiles import SECTION_TITLES

        r44 = reports.BY_CODE["R-44"]
        failed = [s for s in r44.sections if s.dataset == "documents" and
                  (s.params.get("filters") or {}).get("archive") == ["failed"]]
        self.assertEqual(len(failed), 1)
        col = ds_base.get("documents").col("archive")
        self.assertEqual(col.choices["failed"], ("Retrieval failed", "تعذّر الاسترجاع"))
        self.assertEqual(SECTION_TITLES["documents"], ("Documents & verification", "المستندات والتحقق"))
        for ds in ("investors", "developers", "owners", "brokers", "lps", "partners"):
            self.assertIn("no_documents", [f.key for f in ds_base.get(ds).filters], ds)
