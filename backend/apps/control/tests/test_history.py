"""M14 — data quality (each check opens exactly its records; no data ≠ zero), dictionary (seeded
from the registries, edits kept), figures as of a past date (AT-8) and approved reports with
later corrections."""
import datetime as dt
import shutil
import tempfile
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import history, quality, snapshots
from apps.control.datasets import base as ds_base
from apps.control.models import ApprovedReport, AuditLog, DataDictionaryEntry, Snapshot
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.wallets.services import credit_user_balance

from .helpers import investor, prop, staff

MEDIA = tempfile.mkdtemp(prefix="cc-hist-")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _buy(p, u, amount, method="card"):
    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method=method, payment_status="completed")


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class HistoryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("histp", country="UAE")
        cls.q = prop("histq", country="")
        cls.alice = investor("alice@ex.com")
        cls.bob = investor("bob@ex.com")
        _buy(cls.p, cls.alice, "1000")            # card purchase, no payment record → unlinked
        _buy(cls.p, cls.bob, "300", "balance")    # paid from balance → not a gateway purchase
        credit_user_balance(cls.alice, 500, source="test")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.ops = staff("ops@ex.com", "operations")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    # ------------------------------------------------------------------ quality
    def test_every_check_drills_to_exactly_its_records(self):
        g = grant_for(self.gm)
        res = quality.run(g)
        self.assertEqual(len(res), len(quality.CHECKS))
        by = {c["code"]: c for c in res}
        for c in res:
            with self.subTest(check=c["code"]):
                if not c["available"]:
                    self.assertIsNone(c["failing"])               # no data is not a zero
                    continue
                got = ds_base.query(ds_base.get(c["drill"]["dataset"]), dict(c["drill"]["params"], page_size=1), g)
                self.assertEqual(got["total"], c["failing"])
        self.assertEqual(by["purchase_no_payment"]["failing"], 1)  # alice's card purchase
        self.assertEqual(by["property_no_country"]["failing"], 1)  # histq
        self.assertFalse(by["deposit_no_account"]["available"])    # no deposits at all → unavailable
        # a check code on the wrong dataset never leaks the whole list
        wrong = ds_base.query(ds_base.get("investors"), {"dq": "property_no_country", "page_size": 1}, g)
        self.assertEqual(wrong["total"], 0)
        api = client(self.fin).get("/api/control/quality/").json()
        self.assertEqual(api["summary"]["checks"], len(quality.CHECKS))
        self.assertEqual(client(self.cs).get("/api/control/quality/").status_code, 403)

    # ------------------------------------------------------------------ dictionary
    def test_dictionary_seeded_from_registry_and_edits_kept(self):
        r = client(self.cs).get("/api/control/dictionary/").json()           # every role may read
        self.assertEqual(r["kpis"], 40)
        self.assertGreater(r["fields"], 500)
        e = DataDictionaryEntry.objects.get(key="kpi.k-07")
        self.assertIn("Primary", e.name_en)
        self.assertTrue(e.method_ar)
        self.assertEqual(client(self.cs).patch(f"/api/control/dictionary/{e.pk}/", {"owner_team": "finance"},
                                               format="json").status_code, 403)
        c = client(self.ops)
        out = c.patch(f"/api/control/dictionary/{e.pk}/", {"owner_team": "finance", "definition_en": "Agreed text."},
                      format="json").json()
        self.assertEqual((out["owner_team"], out["owner_team_ar"], out["definition_edited"]), ("finance", "المالية", True))
        self.assertEqual(client(self.ops).post(f"/api/control/dictionary/{e.pk}/approve/").status_code, 403)
        ap = client(self.fin).post(f"/api/control/dictionary/{e.pk}/approve/").json()
        self.assertTrue(ap["approved"])
        history.seed_dictionary()                                              # re-seed keeps edits
        e.refresh_from_db()
        self.assertEqual((e.definition_en, e.owner_team, e.approved), ("Agreed text.", "finance", True))
        # editing an approved definition withdraws the approval
        out = c.patch(f"/api/control/dictionary/{e.pk}/", {"definition_en": "Changed again."}, format="json").json()
        self.assertFalse(out["approved"])
        # the dictionary downloads like any list
        q = ds_base.query(ds_base.get("dictionary"), {"filters": {"kind": ["kpi"]}, "page_size": 1}, grant_for(self.fin))
        self.assertEqual(q["total"], 40)

    # ------------------------------------------------------------------ as of a date
    def test_as_of_a_past_date_shows_the_figures_then_not_now(self):
        g = grant_for(self.fin)
        yesterday = timezone.localdate() - dt.timedelta(days=1)
        miss = client(self.fin).post("/api/control/history/as-of/", {"date": yesterday.isoformat()}, format="json").json()
        self.assertFalse(miss["available"])
        self.assertIn("not zero", miss["reason_en"])
        # the snapshot taken just after midnight closes yesterday
        midnight = timezone.make_aware(dt.datetime.combine(timezone.localdate(), dt.time(0, 5)))
        snap = snapshots.take(as_of=midnight)
        self.assertEqual(history.closing_snapshot(yesterday), snap)
        credit_user_balance(self.alice, 250, source="test")                  # later movement
        r = history.as_of(yesterday, g)
        bal = next(s for s in r["subjects"] if s["subject"] == "balance")
        self.assertEqual(Decimal(str(bal["amount"])), Decimal("500.00"))      # not 750
        rows = ds_base.query(ds_base.get("snapshot_rows"), dict(bal["drill"]["params"], columns=["party", "amount"]), g)
        self.assertEqual(rows["total"], bal["records"])
        self.assertIn("alice@ex.com", str(rows["rows"]))
        hold = next(s for s in r["subjects"] if s["subject"] == "holding")
        self.assertEqual(hold["records"], 0)                                  # true zero (snapshot exists)
        self.assertEqual(client(self.fin).post("/api/control/history/as-of/", {"date": "2999-01-01"},
                                               format="json").status_code, 400)
        # external DD: figures aggregated, identities hidden
        dd_rows = ds_base.query(ds_base.get("snapshot_rows"), dict(bal["drill"]["params"], columns=["party", "amount"]),
                                grant_for(self.dd))
        self.assertNotIn("alice@ex.com", str(dd_rows["rows"]))
        self.assertEqual(client(self.ops).post("/api/control/history/snapshots/take/").status_code, 201)
        self.assertEqual(client(self.dd).post("/api/control/history/snapshots/take/").status_code, 403)

    # ------------------------------------------------------------------ approved reports
    def test_approve_compare_correct_and_download(self):
        period = {"from": "2000-01-01", "to": timezone.localdate().isoformat()}
        self.assertEqual(client(self.ops).post("/api/control/history/approved/", {"report": "R-11", "period": period},
                                               format="json").status_code, 403)     # operations cannot approve
        r = client(self.fin).post("/api/control/history/approved/", {"report": "R-11", "period": period,
                                                                     "note": "Board pack"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a = r.json()
        figs = {f["key"]: f for f in a["figures"]}
        self.assertEqual(Decimal(figs["s1.v"]["value"]), Decimal("1300.00"))
        self.assertTrue(AuditLog.objects.filter(action="approve", target_id=a["id"]).exists())
        # unchanged → nothing moved
        d = client(self.fin).get(f"/api/control/history/approved/{a['id']}/?compare=1").json()
        self.assertEqual(d["compare"]["changed"], 0)
        # a later sale moves the figure; the approved copy keeps the old number
        _buy(self.p, self.bob, "200", "balance")
        d = client(self.fin).get(f"/api/control/history/approved/{a['id']}/?compare=1").json()
        row = next(x for x in d["compare"]["rows"] if x["key"] == "s1.v")
        self.assertEqual((Decimal(row["approved"]), Decimal(row["now"]), row["changed"]),
                         (Decimal("1300.00"), Decimal("1500.00"), True))
        self.assertEqual(ApprovedReport.objects.get(pk=a["id"]).figures["s1.v"]["value"], figs["s1.v"]["value"])
        c = client(self.fin).post(f"/api/control/history/approved/{a['id']}/corrections/",
                                  {"figure": "s1.v", "value_now": "1500.00", "explanation": "Late booking of a sale"},
                                  format="json")
        self.assertEqual(c.status_code, 201, c.content)
        self.assertTrue(c.json()["audit_ref"].startswith("AUD-"))
        self.assertEqual(c.json()["report"]["correction_list"][0]["value_as_approved"], figs["s1.v"]["value"])
        self.assertEqual(client(self.fin).post(f"/api/control/history/approved/{a['id']}/corrections/",
                                               {"figure": "s1.v", "value_now": "1", "explanation": "x"},
                                               format="json").status_code, 400)
        # the frozen PDF: approver downloads; external DD (masked) may not
        f = client(self.fin).get(f"/api/control/history/approved/{a['id']}/file/")
        self.assertEqual(f.status_code, 200)
        self.assertTrue(b"".join(f.streaming_content).startswith(b"%PDF"))
        self.assertEqual(client(self.dd).get(f"/api/control/history/approved/{a['id']}/file/").status_code, 403)
        self.assertEqual(client(self.gm).get(f"/api/control/history/approved/{a['id']}/file/").status_code, 200)
        # KPI report and statement need a subject
        k = client(self.fin).post("/api/control/history/approved/", {"report": "R-48"}, format="json")
        self.assertEqual(k.status_code, 201, k.content)
        self.assertEqual(client(self.fin).post("/api/control/history/approved/", {"report": "R-07"},
                                               format="json").status_code, 400)
        self.assertEqual(client(self.fin).post("/api/control/history/approved/", {"report": "R-50"},
                                               format="json").status_code, 400)
        self.assertTrue(Snapshot is not None)
