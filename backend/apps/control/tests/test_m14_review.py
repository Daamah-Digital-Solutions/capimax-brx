"""M14 review (Data quality & history): every source, field and KPI in the dictionary has its own
meaning in both languages, a calculation where it is worked out, and an owning team; the dictionary
follows the code by itself; definitions are approved one by one or as a filtered list, and every
change or approval is audited."""
import re
import shutil
import tempfile

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.control import dictionary_text, history, kpis
from apps.control.datasets import all_datasets
from apps.control.models import AuditLog, DataDictionaryEntry

from .helpers import staff

MEDIA = tempfile.mkdtemp(prefix="cc-m14-")
AR = re.compile("[؀-ۿ]")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class DictionaryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm14@ex.com", superuser=True)
        cls.fin = staff("fin14@ex.com", "finance")
        cls.ops = staff("ops14@ex.com", "operations")
        cls.cs = staff("cs14@ex.com", "customer_service")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        cache.delete(history.DICT_FP_KEY)

    def test_every_source_and_field_has_its_own_meaning_in_both_languages(self):
        """C1: no generic sentence left — each source says what a row is, each field what its value
        means; a computed value says how it is worked out (or the system's own method applies)."""
        missing, stale = [], []
        for ds in all_datasets().values():
            if not (ds.description_en or dictionary_text.dataset_text(ds.key)):
                missing.append(f"dataset.{ds.key}")
            for c in ds.columns:
                if not (c.description_en or dictionary_text.field_text(ds.key, c.key)):
                    missing.append(f"{ds.key}.{c.key}")
        self.assertEqual(missing, [])
        keys = {f"{ds.key}.{c.key}" for ds in all_datasets().values() for c in ds.columns}
        stale = sorted(set(dictionary_text.FIELDS) - keys) + sorted(set(dictionary_text.DATASETS) - set(all_datasets()))
        self.assertEqual(stale, [])        # nothing describes a column that no longer exists
        for k, v in list(dictionary_text.DATASETS.items()) + list(dictionary_text.FIELDS.items()):
            with self.subTest(entry=k):
                self.assertIn(len(v), (2, 4))
                for i, text in enumerate(v):
                    self.assertTrue(text and len(text.strip()) >= 15)
                    self.assertEqual(bool(AR.search(text)), i % 2 == 1)   # EN has no Arabic, AR is Arabic
        entries = history.registry_entries()
        generic = [e["key"] for e in entries if e["definition_en"].endswith(": one row per record.")
                   or re.search(r" of each record in .+ \(.+; .+\)\.$", e["definition_en"])]
        self.assertEqual(generic, [])

    def test_every_entry_has_an_owning_team_named_in_the_readers_language(self):
        history.seed_dictionary()
        self.assertFalse(DataDictionaryEntry.objects.filter(owner_team="").exists())
        k = DataDictionaryEntry.objects.get(key="kpi.k-13")             # collection → finance
        self.assertEqual(k.owner_team, "finance")
        self.assertEqual(DataDictionaryEntry.objects.get(key="kpi.k-34").owner_team, "compliance")
        self.assertEqual(DataDictionaryEntry.objects.get(key="dataset.documents").owner_team, "compliance")
        self.assertEqual(DataDictionaryEntry.objects.get(key="dataset.commissions").owner_team, "finance")
        r = client(self.cs).get(f"/api/control/dictionary/{k.pk}/").json()
        self.assertEqual((r["owner_team_en"], r["owner_team_ar"]), ("Finance", "المالية"))
        s = client(self.cs).get("/api/control/dictionary/").json()
        self.assertEqual(s["without_owner"], 0)
        self.assertIn("finance", {t["code"] for t in s["teams"]})
        self.assertNotIn("external_dd", {t["code"] for t in s["teams"]})
        # a team set by staff survives a refresh; an unknown team is refused
        c = client(self.ops)
        self.assertEqual(c.patch(f"/api/control/dictionary/{k.pk}/", {"owner_team": "Treasury"}, format="json").status_code, 400)
        self.assertEqual(c.patch(f"/api/control/dictionary/{k.pk}/", {"owner_team": "executive"}, format="json").status_code, 200)
        history.seed_dictionary()
        k.refresh_from_db()
        self.assertEqual(k.owner_team, "executive")
        # the list shows the team by name, in each language
        from apps.control.datasets import base as ds_base
        from apps.control.permissions import grant_for

        row = ds_base.query(ds_base.get("dictionary"), {"filters": {"owner_team": ["executive"]}, "q": "kpi.k-13",
                                                       "columns": ["key", "owner_team"]}, grant_for(self.fin))
        self.assertEqual(row["total"], 1)

    def test_the_dictionary_follows_the_code_without_a_button(self):
        """A deploy that adds a field shows it the next time anyone reads the dictionary."""
        history.seed_dictionary()
        DataDictionaryEntry.objects.filter(key="kpi.k-07").delete()        # as if K-07 were new
        cache.set(history.DICT_FP_KEY, "an older build")
        s = client(self.cs).get("/api/control/dictionary/").json()
        self.assertTrue(DataDictionaryEntry.objects.filter(key="kpi.k-07").exists())
        self.assertEqual(s["kpis"], len(kpis.KPIS))
        # the list itself refreshes too
        DataDictionaryEntry.objects.filter(key="kpi.k-08").delete()
        cache.set(history.DICT_FP_KEY, "an older build")
        from apps.control.datasets import base as ds_base
        from apps.control.permissions import grant_for

        got = ds_base.query(ds_base.get("dictionary"), {"q": "kpi.k-08"}, grant_for(self.fin))
        self.assertEqual(got["total"], 1)

    def test_a_system_change_to_an_approved_entry_withdraws_its_approval_and_is_audited(self):
        history.seed_dictionary()
        e = DataDictionaryEntry.objects.get(key="kpi.k-07")
        self.assertEqual(client(self.fin).post(f"/api/control/dictionary/{e.pk}/approve/").status_code, 200)
        self.assertTrue(AuditLog.objects.filter(target_type="control.dictionary", target_id="kpi.k-07",
                                                action=AuditLog.Action.APPROVE).exists())
        history.seed_dictionary()                       # nothing changed → stays approved
        e.refresh_from_db()
        self.assertTrue(e.approved)
        entries = history.registry_entries()
        for row in entries:
            if row["key"] == "kpi.k-07":
                row["method"] = "A new calculation."
        res = history.seed_dictionary(entries)
        e.refresh_from_db()
        self.assertEqual((e.approved, e.method, res["approvals_withdrawn"]), (False, "A new calculation.", 1))
        log = AuditLog.objects.filter(target_type="control.dictionary", target_id="kpi.k-07",
                                      action=AuditLog.Action.UPDATE).latest("at")
        self.assertTrue(log.meta.get("approval_withdrawn"))
        self.assertEqual(log.changes["method"]["after"], "A new calculation.")

    def test_staff_edits_and_team_changes_are_audited_and_withdraw_the_approval(self):
        history.seed_dictionary()
        e = DataDictionaryEntry.objects.get(key="kpi.k-07")
        client(self.fin).post(f"/api/control/dictionary/{e.pk}/approve/")
        out = client(self.ops).patch(f"/api/control/dictionary/{e.pk}/", {"owner_team": "finance"}, format="json").json()
        self.assertFalse(out["approved"])               # an approval covers the team too
        log = AuditLog.objects.filter(target_type="control.dictionary", target_id="kpi.k-07",
                                      action=AuditLog.Action.UPDATE).latest("at")
        self.assertEqual(log.changes["owner_team"], {"before": "executive", "after": "finance"})
        self.assertEqual(log.changes["approved"], {"before": True, "after": False})
        self.assertEqual(log.actor, self.ops)
        # saving the same values changes nothing and logs nothing
        n = AuditLog.objects.filter(target_type="control.dictionary").count()
        client(self.ops).patch(f"/api/control/dictionary/{e.pk}/", {"owner_team": "finance"}, format="json")
        self.assertEqual(AuditLog.objects.filter(target_type="control.dictionary").count(), n)

    def test_approve_a_filtered_list_or_picked_rows_in_one_step(self):
        history.seed_dictionary()
        self.assertEqual(client(self.ops).post("/api/control/dictionary/approve/", {"filters": {"kind": ["kpi"]}},
                                               format="json").status_code, 403)     # no approval rights
        r = client(self.fin).post("/api/control/dictionary/approve/", {"filters": {"kind": ["kpi"]}}, format="json")
        self.assertEqual(r.json()["approved"], len(kpis.KPIS))
        self.assertEqual(DataDictionaryEntry.objects.filter(kind="kpi", approved=True, approved_by=self.fin).count(),
                         len(kpis.KPIS))
        self.assertEqual(DataDictionaryEntry.objects.filter(kind="field", approved=True).count(), 0)
        log = AuditLog.objects.filter(target_type="control.dictionary", target_id="bulk").latest("at")
        self.assertEqual(log.meta["count"], len(kpis.KPIS))
        self.assertIn("kpi.k-07", log.meta["keys"])
        # again: nothing left to approve in that list
        self.assertEqual(client(self.fin).post("/api/control/dictionary/approve/", {"filters": {"kind": ["kpi"]}},
                                               format="json").status_code, 400)
        # picked rows only
        ids = list(DataDictionaryEntry.objects.filter(kind="dataset").order_by("key").values_list("pk", flat=True)[:2])
        r = client(self.fin).post("/api/control/dictionary/approve/", {"ids": [str(i) for i in ids]}, format="json")
        self.assertEqual(r.json()["approved"], 2)
        self.assertEqual(DataDictionaryEntry.objects.filter(kind="dataset", approved=True).count(), 2)


def _buy(p, u, amount="1000", method="card", status="completed"):
    from decimal import Decimal

    from apps.investments.models import Investment

    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method=method, payment_status=status)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class QualityTests(TestCase):
    """C2/C3/D: every check is measured over the records it applies to (nothing to check is not a
    pass), names the reports and KPIs a correction changes, is recorded every day and when staff
    re-run it — so a correction shows as a count going down — and downloads as a file."""

    @classmethod
    def setUpTestData(cls):
        from .helpers import investor, prop

        cls.gm = staff("gmq14@ex.com", superuser=True)
        cls.ops = staff("opsq14@ex.com", "operations")
        cls.aud = staff("audq14@ex.com", "auditor")
        cls.dd = staff("ddq14@ex.com", "external_dd")
        cls.cs = staff("csq14@ex.com", "customer_service")
        cls.p = prop("q14p", country="UAE")
        cls.nocountry = prop("q14n", country="")
        cls.alice = investor("q14a@ex.com")
        cls.bob = investor("q14b@ex.com")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def _checks(self, user=None, **kw):
        from apps.control import quality
        from apps.control.permissions import grant_for

        return {c["code"]: c for c in quality.run(grant_for(user or self.gm), **kw)}

    def test_a_check_is_measured_over_the_records_it_applies_to(self):
        from apps.control import quality
        from apps.control.datasets import base as ds_base
        from apps.control.permissions import grant_for
        from apps.kyc.models import UserKYC
        from apps.payments.models import Payment

        c = self._checks()
        self.assertFalse(c["fx_missing"]["available"])          # no payment at all → not measurable
        self.assertIsNone(c["fx_missing"]["failing"])
        inv = _buy(self.p, self.alice)
        Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_q14usd",
                               amount=1000, currency="usd", status="succeeded")
        c = self._checks()
        self.assertFalse(c["fx_missing"]["available"])          # a USD payment needs no rate: nothing to check
        self.assertEqual(c["fx_missing"]["records"], 0)
        Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_q14eur",
                               amount=1000, currency="eur", status="succeeded")
        c = self._checks()
        self.assertEqual((c["fx_missing"]["failing"], c["fx_missing"]["records"]), (1, 1))
        self.assertEqual(float(c["fx_missing"]["pct"]), 100.0)
        # nationality is checked on verified investors only — not on everyone
        UserKYC.objects.update_or_create(user=self.alice, defaults={"status": "approved", "nationality": ""})
        UserKYC.objects.update_or_create(user=self.bob, defaults={"status": "pending", "nationality": ""})
        c = self._checks()
        self.assertEqual((c["investor_no_nationality"]["failing"], c["investor_no_nationality"]["records"]), (1, 1))
        # a completed purchase without its certificate, over completed purchases (a pending one is not checked)
        _buy(self.p, self.bob, "500", status="pending")
        c = self._checks()
        self.assertEqual(c["investment_no_certificate"]["dataset"], "purchases")
        self.assertEqual((c["investment_no_certificate"]["failing"], c["investment_no_certificate"]["records"]), (1, 1))
        # every count opens exactly its records, for every check and every role that may see them
        for user in (self.gm, self.dd, self.aud):
            g = grant_for(user)
            for chk in quality.run(g):
                with self.subTest(check=chk["code"], user=user.email):
                    if not chk["available"]:
                        self.assertIsNone(chk["failing"])
                        self.assertEqual(chk["records"], 0)
                        continue
                    got = ds_base.query(ds_base.get(chk["drill"]["dataset"]), dict(chk["drill"]["params"], page_size=1), g)
                    self.assertEqual(got["total"], chk["failing"])
                    self.assertLessEqual(chk["failing"], chk["records"])

    def test_every_check_names_what_a_correction_changes_and_how_to_fix_it(self):
        from apps.control import kpis, quality, reports
        from apps.control.datasets import base as ds_base

        for chk in quality.CHECKS:
            with self.subTest(check=chk.code):
                ds = ds_base.get(chk.dataset)
                for f in chk.fields:
                    self.assertIsNotNone(ds.col(f), f"{chk.code}: {f} is not a column of {ds.key}")
                self.assertTrue(chk.fix_en and chk.fix_ar)
                self.assertFalse(AR.search(chk.fix_en))
                self.assertTrue(AR.search(chk.fix_ar))
                for a in quality.impact(chk):
                    self.assertTrue(a["en"] and a["ar"], a)
                    known = {"report": reports.BY_CODE, "kpi": kpis.BY_CODE, "screen": quality.SCREENS}[a["kind"]]
                    self.assertIn(a["code"], known)
        imp = {c.code: [a["code"] for a in quality.impact(c)] for c in quality.CHECKS}
        self.assertIn("R-02", imp["investor_no_country"])        # a report that shows the residence country
        self.assertIn("M01-S7", imp["investor_no_country"])      # the geographic distribution screen
        self.assertIn("K-29", imp["payment_unlinked"])
        self.assertIn("K-34", imp["document_no_expiry"])         # the expired-documents KPI filters by expiry
        api = client(self.ops).get("/api/control/quality/").json()
        row = next(c for c in api["checks"] if c["code"] == "investor_no_country")
        self.assertIn({"code": "M01-S7", "kind": "screen", "en": "Geographic distribution", "ar": "التوزيع الجغرافي"},
                      row["affects"])

    def test_runs_are_recorded_so_a_correction_shows_as_a_count_going_down(self):
        from apps.control import quality
        from apps.control.models import QualityResult, QualityRun

        r, checks = quality.record(kind="daily")
        self.assertEqual(r.results.count(), len(quality.CHECKS))
        self.assertEqual(r.summary["checks"], len(quality.CHECKS))
        before = self._checks()["property_no_country"]
        self.assertEqual(before["previous"]["failing"], before["failing"])
        self.nocountry.country = "Egypt"
        self.nocountry.save(update_fields=["country"])
        now = self._checks()["property_no_country"]
        self.assertEqual(now["failing"], before["failing"] - 1)        # corrected …
        self.assertEqual(now["previous"]["failing"], before["failing"])  # … against the recorded run
        # recording a run needs the right to edit; the result is compared with the run before it
        self.assertEqual(client(self.aud).post("/api/control/quality/record/", {}, format="json").status_code, 403)
        self.assertEqual(client(self.cs).post("/api/control/quality/record/", {}, format="json").status_code, 403)
        res = client(self.ops).post("/api/control/quality/record/", {}, format="json")
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertEqual(body["recorded"]["kind"], "manual")
        self.assertEqual(body["previous_run"]["id"], str(r.pk))
        row = next(c for c in body["checks"] if c["code"] == "property_no_country")
        self.assertEqual((row["failing"], row["previous"]["failing"]), (before["failing"] - 1, before["failing"]))
        manual = QualityRun.objects.get(kind="manual")
        self.assertEqual(manual.run_by, self.ops)
        self.assertEqual(QualityResult.objects.get(run=manual, code="property_no_country").failing, before["failing"] - 1)
        latest = client(self.ops).get("/api/control/quality/").json()
        self.assertEqual(latest["previous_run"]["id"], str(manual.pk))
        # the history list: one row per check per run, filtered by check
        hist = client(self.ops).post("/api/control/datasets/quality_results/query/",
                                     {"filters": {"check": ["property_no_country"]}}, format="json").json()
        self.assertEqual(hist["total"], 2)
        self.assertEqual(sorted(x["failing"] for x in hist["rows"]), [before["failing"] - 1, before["failing"]])

    def test_the_daily_run_is_a_job_after_the_snapshot(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import jobs, quality, schedules
        from apps.control.models import ControlJob, QualityRun

        jobs._load_handlers()
        entry = next(e for e in schedules.RECURRING if e[0] == "daily_quality")
        today = timezone.now().replace(hour=0, minute=5, second=0, microsecond=0)
        self.assertFalse(quality._due(today))                         # not before 00:10
        later = today + dt.timedelta(minutes=10)
        self.assertTrue(quality._due(later))
        quality.record(kind="manual", user=self.ops)
        self.assertTrue(quality._due(later))                          # a staff run is not the daily one
        entry[2](later)
        self.assertFalse(quality._due(later))                         # queued once
        self.assertEqual(ControlJob.objects.filter(kind="quality").count(), 1)
        jobs.run_pending()
        job = ControlJob.objects.get(kind="quality")
        self.assertEqual(job.status, "done")
        daily = QualityRun.objects.get(kind="daily")
        self.assertEqual(job.result["run_id"], str(daily.pk))
        self.assertIsNone(daily.run_by)
        self.assertFalse(daily.include_test)
        self.assertFalse(quality._due(later + dt.timedelta(hours=5)))  # once a day

    def test_the_quality_report_downloads_with_its_result_and_impact(self):
        from apps.control.models import AuditLog

        c = client(self.ops)
        live = c.get("/api/control/quality/export/", {"file_format": "csv"}).content.decode("utf-8-sig")
        self.assertIn("Live data only (test data excluded)", live)
        self.assertIn("current position", live)
        self.assertIn("Not measurable — no records to check", live)   # nothing to check is said, not left blank
        self.assertIn("Reports & KPIs a fix changes", live)
        self.assertIn("M01-S7 Geographic distribution", live)
        test = c.get("/api/control/quality/export/", {"file_format": "csv", "include_test": "1"}).content.decode("utf-8-sig")
        self.assertIn("Includes test data", test)
        self.assertNotIn("Live data only", test)
        ar = c.get("/api/control/quality/export/", {"file_format": "csv", "lang": "ar"}).content.decode("utf-8-sig")
        self.assertIn("غير قابل للقياس — لا سجلات للفحص", ar)
        self.assertIn("التوزيع الجغرافي", ar)
        self.assertEqual(c.get("/api/control/quality/export/", {"file_format": "pdf", "lang": "ar"}).status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action="export", target_type="control.quality", actor=self.ops).count(), 4)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class ApprovedCopyTests(TestCase):
    """C5 / T: an approved copy keeps each figure's basis (the period's figure, or the position at
    approval) and the KPI definition it had; comparing it with today shows a later correction of the
    period's records as a change until it is recorded — never a position read on another day, a
    changed definition or the activity of a period that had not ended; the archive pages, searches and
    shows staff e-mails as the reader's role sees personal data; the kept PDF is the file approved."""

    @classmethod
    def setUpTestData(cls):
        import datetime as dt

        from django.utils import timezone

        from .helpers import investor, prop

        cls.gm = staff("gma14@ex.com", superuser=True)
        cls.fin = staff("fina14@ex.com", "finance")
        cls.dd = staff("dda14@ex.com", "external_dd")
        cls.p = prop("a14p", country="UAE")
        cls.alice = investor("a14a@ex.com")
        first = timezone.localdate().replace(day=1)
        cls.last_end = first - dt.timedelta(days=1)
        cls.last = {"from": cls.last_end.replace(day=1).isoformat(), "to": cls.last_end.isoformat()}
        cls.mid_last = timezone.make_aware(dt.datetime.combine(cls.last_end.replace(day=10), dt.time(12)))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def _sale(self, amount, when=None):
        from apps.investments.models import Investment

        inv = _buy(self.p, self.alice, amount)
        Investment.objects.filter(pk=inv.pk).update(created_at=when or self.mid_last)
        return inv

    def _approve(self, user=None, **body):
        r = client(user or self.fin).post("/api/control/history/approved/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def _cmp(self, a, user=None):
        return client(user or self.fin).get(f"/api/control/history/approved/{a['id']}/?compare=1").json()

    def test_each_figure_keeps_its_basis_and_definition_and_a_position_is_never_a_correction(self):
        self._sale("1000")
        a = self._approve(report="R-48", period=self.last)
        figs = {f["key"]: f for f in a["figures"]}
        for code, f in figs.items():
            k = kpis.BY_CODE[code]
            self.assertEqual(f["basis"], "position" if kpis.is_position(k) else "period", code)
            self.assertEqual((f["definition_en"], f["definition_ar"]), (k.def_en, k.def_ar))
        self.assertEqual(figs["K-35"]["basis"], "position")      # purchases without a certificate, now
        self.assertEqual(figs["K-01"]["basis"], "period")
        self.assertFalse(a["open_at_approval"])                  # last month had ended
        # a purchase today moves a position (K-35) — not a change of the approved copy
        _buy(self.p, self.alice, "500")
        d = self._cmp(a)["compare"]
        row = next(r for r in d["rows"] if r["key"] == "K-35")
        self.assertNotEqual(str(row["approved"]), str(row["now"]))
        self.assertEqual((row["status"], row["changed"]), ("position", False))
        self.assertEqual(d["changed"], 0)
        self.assertTrue(d["period_figures_match"])
        self.assertEqual(d["positions"], sum(1 for f in figs.values() if f["basis"] == "position"))
        # and it cannot be recorded as a correction (in the reader's language)
        url = f"/api/control/history/approved/{a['id']}/corrections/"
        r = client(self.fin).post(url + "?lang=ar", {"figure": "K-35", "value_now": str(row["now"]),
                                                     "explanation": "Later purchase without certificate"},
                                  format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("الموقف وقت الاعتماد", str(r.json()))

    def test_a_figure_unavailable_today_is_not_a_change(self):
        from apps.control.models import ApprovedReport

        self._sale("1000")
        a = self._approve(report="R-48", period=self.last)
        obj = ApprovedReport.objects.get(pk=a["id"])
        # no closing snapshot holds last month's end: K-05 is kept blank with its reason (C3)
        self.assertIsNone(obj.figures["K-05"]["value"])
        self.assertIn("No closing snapshot", obj.figures["K-05"]["unavailable_en"])
        # approved when it could be computed, unavailable today: neither a change nor a match
        obj.figures = dict(obj.figures, **{"K-05": dict(obj.figures["K-05"], value=3)})
        obj.save(update_fields=["figures"])
        d = self._cmp(a)["compare"]
        row = next(r for r in d["rows"] if r["key"] == "K-05")
        self.assertEqual((row["status"], row["changed"]), ("unavailable", False))
        self.assertIn("No closing snapshot", row["unavailable_en"])
        self.assertIn("لا توجد لقطة إقفال", row["unavailable_ar"])
        self.assertEqual((d["changed"], d["unavailable"]), (0, 1))
        self.assertIsNone(d["period_figures_match"])
        # another period figure that differs still says the period differs
        obj.figures = dict(obj.figures, **{"K-01": dict(obj.figures["K-01"], value="999")})
        obj.save(update_fields=["figures"])
        d = self._cmp(a)["compare"]
        self.assertIs(d["period_figures_match"], False)
        self.assertEqual(d["changed"], 1)
        # a figure blank today with no reason (a total emptied, a chart bar gone) is a change, not "unavailable"
        obj.figures = dict(obj.figures, **{"s9.gone": {"en": "Gone", "ar": "Gone", "value": "1500", "unit": "usd",
                                                       "basis": "period"}})
        obj.save(update_fields=["figures"])
        row = next(r for r in self._cmp(a)["compare"]["rows"] if r["key"] == "s9.gone")
        self.assertEqual((row["status"], row["changed"]), ("changed", True))

    def test_a_changed_definition_is_told_apart_from_a_correction(self):
        from apps.control.models import ApprovedReport

        self._sale("1000")
        a = self._approve(report="R-48", period=self.last)
        obj = ApprovedReport.objects.get(pk=a["id"])
        f = dict(obj.figures["K-01"])
        f.update(value="12345", definition_en="An older way of counting it.")
        obj.figures = dict(obj.figures, **{"K-01": f})
        obj.save(update_fields=["figures"])
        d = self._cmp(a)["compare"]
        row = next(r for r in d["rows"] if r["key"] == "K-01")
        self.assertEqual((row["status"], row["definition_changed"], row["changed"]), ("definition", True, False))
        self.assertEqual(row["definition_now_en"], kpis.BY_CODE["K-01"].def_en)
        self.assertEqual((d["changed"], d["redefined"]), (0, 1))
        # a copy approved before definitions were kept: not known, so a difference stays a change
        obj.figures = dict(obj.figures, **{"K-01": {k: v for k, v in f.items() if not k.startswith("definition")}})
        obj.save(update_fields=["figures"])
        row = next(r for r in self._cmp(a)["compare"]["rows"] if r["key"] == "K-01")
        self.assertEqual((row["status"], row["definition_changed"]), ("changed", None))

    def test_a_late_record_in_the_period_is_a_change_until_its_correction_is_recorded(self):
        self._sale("1000")
        a = self._approve(report="R-11", period=self.last)
        figs = {f["key"]: f for f in a["figures"]}
        self.assertEqual(figs["s1.v"]["basis"], "period")
        self.assertEqual(self._cmp(a)["compare"]["changed"], 0)
        self._sale("300")                                       # booked late, dated in the period
        d = self._cmp(a)["compare"]
        # value, units and the number of purchases moved; the buyers did not (the same investor)
        self.assertEqual({r["key"] for r in d["rows"] if r["status"] == "changed"}, {"s1.v", "s1.u", "s1.n"})
        self.assertEqual((d["changed"], d["period_figures_match"]), (3, False))
        url = f"/api/control/history/approved/{a['id']}/corrections/"
        bad = client(self.fin).post(url, {"figure": "s1.v", "value_now": "about 1300",
                                          "explanation": "Late booking of a sale"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertIn("as a number", str(bad.json()))
        ok = client(self.fin).post(url, {"figure": "s1.v", "value_now": "1,300.00",
                                         "explanation": "Late booking of a sale"}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()["report"]["correction_list"][0]["value_now"], "1300.00")
        d = self._cmp(a)["compare"]
        row = next(r for r in d["rows"] if r["key"] == "s1.v")
        self.assertEqual((row["status"], row["changed"], d["changed"], d["corrected"]), ("corrected", False, 2, 1))
        # a further late record changes it again: the recorded correction no longer explains today
        self._sale("50")
        row = next(r for r in self._cmp(a)["compare"]["rows"] if r["key"] == "s1.v")
        self.assertEqual(row["status"], "changed")

    def test_a_copy_of_a_period_that_had_not_ended_is_interim(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control.models import ApprovedReport

        today = timezone.localdate()
        open_period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        a = self._approve(report="R-11", period=open_period)
        self.assertTrue(a["open_at_approval"])
        self.assertTrue(self._cmp(a)["compare"]["open_at_approval"])
        closed = self._approve(report="R-11", period=self.last)
        self.assertFalse(closed["open_at_approval"])
        # a report whose figures are all positions is never interim (the period does not apply)
        pos = self._approve(report="R-43", period=open_period)
        self.assertTrue(any(f["basis"] == "position" for f in pos["figures"]))
        r43 = ApprovedReport.objects.get(pk=pos["id"])
        self.assertEqual(r43.config["open_at_approval"],
                         any(f["basis"] == "period" for f in r43.figures.values()))
        # older copies (no flag kept) are judged from their period and approval time
        obj = ApprovedReport.objects.get(pk=closed["id"])
        obj.config = {k: v for k, v in obj.config.items() if k != "open_at_approval"}
        obj.as_of = self.mid_last
        obj.save(update_fields=["config", "as_of"])
        self.assertTrue(self._cmp(closed)["open_at_approval"])
        obj.as_of = self.mid_last + dt.timedelta(days=40)
        obj.save(update_fields=["as_of"])
        self.assertFalse(self._cmp(closed)["open_at_approval"])

    def test_the_archive_pages_searches_and_shows_staff_as_the_reader_sees_personal_data(self):
        from django.utils import timezone

        from apps.control.models import ApprovedReport

        ApprovedReport.objects.bulk_create([
            ApprovedReport(title=f"Board pack {i:03d}", library_code="R-11", as_of=timezone.now(),
                           period_label="Nov 2026", figures={}, approved_by=self.fin) for i in range(103)])
        ApprovedReport.objects.create(title="Quarter close", library_code="R-48", as_of=timezone.now(),
                                      figures={}, approved_by=self.gm, note="for the auditors")
        r = client(self.fin).get("/api/control/history/approved/").json()
        self.assertEqual((len(r["results"]), r["total"], r["limit"]), (100, 104, 100))
        r2 = client(self.fin).get("/api/control/history/approved/?offset=100").json()
        self.assertEqual(len(r2["results"]), 4)
        self.assertEqual(len({x["id"] for x in r["results"]} | {x["id"] for x in r2["results"]}), 104)
        self.assertEqual(client(self.fin).get("/api/control/history/approved/?q=auditors").json()["total"], 1)
        self.assertEqual(client(self.fin).get("/api/control/history/approved/?q=R-48").json()["total"], 1)
        # finance sees the approver's e-mail and finds by it; external DD sees it masked and cannot
        self.assertEqual(client(self.fin).get("/api/control/history/approved/?q=gma14").json()["total"], 1)
        dd = client(self.dd).get("/api/control/history/approved/?q=Quarter").json()["results"][0]
        self.assertNotIn("gma14@ex.com", str(dd))
        self.assertIn("•••", dd["approved_by"])
        self.assertEqual(client(self.dd).get("/api/control/history/approved/?q=gma14").json()["total"], 0)

    def test_corrections_name_who_recorded_them_as_the_reader_sees_personal_data(self):
        self._sale("1000")
        a = self._approve(report="R-11", period=self.last)
        self._sale("300")
        client(self.fin).post(f"/api/control/history/approved/{a['id']}/corrections/",
                              {"figure": "s1.v", "value_now": "1300", "explanation": "Late booking of a sale"},
                              format="json")
        d = client(self.dd).get(f"/api/control/history/approved/{a['id']}/").json()
        self.assertNotIn("fina14@ex.com", str(d))
        self.assertIn("•••", d["correction_list"][0]["recorded_by"])
        self.assertIn("•••", d["approved_by"])
        self.assertEqual(client(self.fin).get(f"/api/control/history/approved/{a['id']}/").json()
                         ["correction_list"][0]["recorded_by"], "fina14@ex.com")

    def test_the_kept_pdf_is_shown_to_be_the_file_approved(self):
        from apps.control.models import ApprovedReport

        self._sale("1000")
        a = self._approve(report="R-11", period=self.last)
        d = client(self.fin).get(f"/api/control/history/approved/{a['id']}/").json()
        self.assertRegex(d["file_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(d["file_intact"])
        obj = ApprovedReport.objects.get(pk=a["id"])
        with open(obj.file.path, "ab") as fh:
            fh.write(b"%% edited later")
        self.assertFalse(client(self.fin).get(f"/api/control/history/approved/{a['id']}/").json()["file_intact"])

    def test_a_dashboard_copy_keeps_the_basis_of_its_figures_and_charts(self):
        from apps.control import dashboard_file
        from apps.control.permissions import grant_for

        self._sale("1000")
        figs = dashboard_file.figures("sales", grant_for(self.gm), kpis.resolve_period(self.last), None)
        for key, f in figs.items():
            if key.startswith("kpi.") and not key.endswith(".extra"):
                k = kpis.BY_CODE[key.split(".")[1]]
                self.assertEqual(f["basis"], "position" if kpis.is_position(k) else "period", key)
                self.assertEqual(f["definition_en"], k.def_en)
        bases = {key.split(".")[0]: f["basis"] for key, f in figs.items() if not key.startswith("kpi.")}
        self.assertEqual(bases.get("sales_by_property"), "period")
        self.assertEqual(bases.get("offering_progress"), "position")   # how far each offering is, now
        a = self._approve(user=self.gm, dashboard="sales", period=self.last)
        self.assertTrue(all("basis" in f for f in a["figures"]))
        self.assertEqual(self._cmp(a, self.gm)["compare"]["changed"], 0)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class AsOfTests(TestCase):
    """S3 / C3 / C4: figures as of a past day come from the run that closed it — a snapshot is named by
    the day it closes, a run taken late says so, a manual reading never stands in for the close nor
    stops the daily run, a month end the run missed is rebuilt, totals never add up different days or
    kinds of record, and K-05 is unavailable — not the traders alone — when the units held at the
    period's end were never recorded."""

    @classmethod
    def setUpTestData(cls):
        from .helpers import holder, investor, prop

        cls.gm = staff("gmh14@ex.com", superuser=True)
        cls.p = prop("h14p", country="UAE")
        cls.hold = holder("h14h@ex.com", cls.p, 5)
        cls.other = investor("h14o@ex.com")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @staticmethod
    def _at(y, m, d, h=0, mi=0):
        import datetime as dt

        from django.utils import timezone

        return timezone.make_aware(dt.datetime(y, m, d, h, mi))

    def test_a_snapshot_is_named_by_the_day_it_closes_and_a_late_run_says_so(self):
        import datetime as dt

        from apps.control import snapshots
        from apps.control.datasets import base as dsb
        from apps.control.models import Snapshot
        from apps.control.permissions import grant_for

        g = grant_for(self.gm)
        run = snapshots.take(kind=Snapshot.Kind.DAILY, as_of=self._at(2026, 3, 11, 0, 5))
        late = snapshots.take(kind=Snapshot.Kind.DAILY, as_of=self._at(2026, 3, 13, 4, 30))
        manual = snapshots.take(kind=Snapshot.Kind.MANUAL, as_of=self._at(2026, 3, 14, 15, 0))
        self.assertEqual(history.close_day(run), dt.date(2026, 3, 10))
        self.assertEqual(history.close_day(late), dt.date(2026, 3, 12))
        self.assertEqual(history.close_day(manual), dt.date(2026, 3, 14))
        self.assertEqual(history.first_day(), dt.date(2026, 3, 10))       # not the 11th it was taken on
        on_time = history.as_of(dt.date(2026, 3, 10), g)
        self.assertTrue(on_time["is_close"])
        self.assertNotIn("note_en", on_time)
        r = history.as_of(dt.date(2026, 3, 12), g)
        self.assertEqual((r["available"], r["is_close"]), (True, False))
        self.assertIn("taken late, at 04:30 on 2026-03-13", r["note_en"])
        self.assertIn("متأخرة", r["note_ar"])
        m = history.as_of(dt.date(2026, 3, 14), g)
        self.assertEqual((m["is_close"], m["snapshot"]["kind"]), (False, "manual"))
        self.assertIn("taken manually at 15:00", m["note_en"])
        gone = history.as_of(dt.date(2026, 3, 9), g)
        self.assertFalse(gone["available"])
        self.assertIn("History starts on 2026-03-10", gone["reason_en"])
        # the drill-down names the snapshot by the close it holds
        ds = dsb.get("snapshot_rows")
        pins = dsb.pin_text(ds, {"snapshot_id": str(run.pk)})
        self.assertEqual((pins[0]["value_en"], pins[0]["value_ar"]), ("close of 2026-03-10", "إقفال 2026-03-10"))
        self.assertIn("manual, 15:00", dsb.pin_text(ds, {"snapshot_id": str(manual.pk)})[0]["value_en"])
        lst = client(self.gm).get("/api/control/history/snapshots/").json()
        self.assertEqual(lst["first_day"], "2026-03-10")
        self.assertEqual({x["id"]: x["close_day"] for x in lst["latest"]}[str(run.pk)], "2026-03-10")

    def test_a_manual_reading_never_stops_the_daily_run_and_a_missed_month_end_is_rebuilt(self):
        from apps.control import snapshots
        from apps.control.models import Snapshot

        snapshots.take(kind=Snapshot.Kind.MANUAL, as_of=self._at(2026, 4, 2, 0, 1))
        self.assertTrue(snapshots._due(self._at(2026, 4, 2, 0, 10)))       # the manual one does not count
        snapshots.take(kind=Snapshot.Kind.DAILY, as_of=self._at(2026, 4, 2, 0, 12))
        self.assertFalse(snapshots._due(self._at(2026, 4, 2, 0, 20)))
        # the run on 1 April never happened: its close is rebuilt from the dated records
        from apps.wallets.models import BalanceTransaction
        from apps.wallets.services import credit_user_balance

        credit_user_balance(self.other, __import__("decimal").Decimal("40"), source="test")
        BalanceTransaction.objects.update(created_at=self._at(2026, 2, 20, 12))
        self.assertEqual(snapshots.backfill_month_ends(now=self._at(2026, 4, 2, 9))["rebuilt"], 2)   # 1 Mar, 1 Apr
        apr = Snapshot.objects.get(as_of=self._at(2026, 4, 1))
        self.assertTrue(apr.reconstructed)
        self.assertEqual(history.close_day(apr).isoformat(), "2026-03-31")
        self.assertEqual(snapshots.backfill_month_ends(now=self._at(2026, 4, 2, 9))["rebuilt"], 0)   # once
        # the daily run itself rebuilds what is missing
        Snapshot.objects.filter(reconstructed=True).delete()
        from apps.control import jobs

        j = jobs.enqueue("snapshot", title="Daily snapshot", start_now=False)
        jobs.run_pending()
        j.refresh_from_db()
        self.assertEqual(j.status, "done", j.error)
        self.assertGreaterEqual(j.result["rebuilt"], 2)

    def test_totals_add_up_one_snapshot_and_one_kind_of_record_only(self):
        from apps.control import snapshots
        from apps.control.datasets import base as dsb
        from apps.control.models import Snapshot
        from apps.control.permissions import grant_for

        from decimal import Decimal

        from apps.wallets.services import credit_user_balance

        g = grant_for(self.gm)
        credit_user_balance(self.other, Decimal("40"), source="test")      # a wallet balance next to the holding
        a = snapshots.take(kind=Snapshot.Kind.DAILY, as_of=self._at(2026, 5, 2, 0, 5))
        b = snapshots.take(kind=Snapshot.Kind.DAILY, as_of=self._at(2026, 5, 3, 0, 5))
        ds = dsb.get("snapshot_rows")
        both = dsb.query(ds, {"columns": ["amount", "units"], "include_test": True}, g)
        self.assertNotIn("amount", both.get("totals") or {})                 # two days are not added up
        one = dsb.query(ds, {"pin": {"snapshot_id": str(a.pk)}, "columns": ["amount", "units"], "include_test": True,
                             "filters": {"subject": ["holding"]}}, g)
        self.assertEqual(int(float(one["totals"]["units"])), 5)
        mixed = dsb.query(ds, {"pin": {"snapshot_id": str(a.pk)}, "columns": ["amount"], "include_test": True}, g)
        self.assertNotIn("amount", mixed.get("totals") or {})                # a balance plus a holding's value
        f = dsb.query(ds, {"filters": {"snapshot": str(b.pk), "subject": ["holding"]}, "columns": ["units"],
                           "include_test": True}, g)
        self.assertEqual(f["total"], 1)

    def test_k05_is_unavailable_when_the_units_held_at_the_period_end_were_never_recorded(self):
        from apps.control import snapshots
        from apps.control.models import Snapshot
        from apps.control.permissions import grant_for

        g = grant_for(self.gm)
        k = kpis.BY_CODE["K-05"]
        self.assertIn("closing snapshot", k.def_en)
        self.assertIn("لقطة إقفال", k.def_ar)
        june = {"from": "2026-06-01", "to": "2026-06-30"}
        r = kpis.compute(k, g, june)
        self.assertIsNone(r["value"])
        self.assertIn("No closing snapshot", r["unavailable_en"])
        self.assertIn("غير متاح", r["unavailable_ar"])
        # a manual reading during the last day, or a rebuilt month end (no holdings), is not enough
        snapshots.take(kind=Snapshot.Kind.MANUAL, as_of=self._at(2026, 6, 30, 18))
        snapshots.reconstruct(self._at(2026, 7, 1))
        self.assertIsNone(kpis.compute(k, g, june)["value"])
        # the run that closed 30 June holds them: the verified holder counts
        from apps.kyc.models import UserKYC

        UserKYC.objects.update_or_create(user=self.hold, defaults={"status": "approved",
                                                                   "approved_at": self._at(2026, 5, 1)})
        snapshots.take(kind=Snapshot.Kind.MONTH_END, as_of=self._at(2026, 7, 1, 0, 6))
        r = kpis.compute(k, g, june)
        self.assertEqual(r["value"], "1")
        self.assertNotIn("unavailable_en", r)
        # a period running to today reads today's holdings
        from django.utils import timezone

        today = timezone.localdate()
        self.assertIsNotNone(kpis.compute(k, g, {"from": today.replace(day=1).isoformat(),
                                                 "to": today.isoformat()})["value"])


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class SignInTests(TestCase):
    """The last sign-in date and the access log read every platform sign-in."""

    def test_a_platform_sign_in_records_the_last_sign_in_and_the_access_log(self):
        from django.contrib.auth import get_user_model

        u = get_user_model().objects.create_user(email="sign14@ex.com", password="pw-12345-strong")
        self.assertIsNone(u.last_login)
        r = APIClient().post("/api/auth/login/", {"email": "sign14@ex.com", "password": "pw-12345-strong"},
                             format="json")
        self.assertEqual(r.status_code, 200, r.content)
        u.refresh_from_db()
        self.assertIsNotNone(u.last_login)
        log = AuditLog.objects.filter(action=AuditLog.Action.LOGIN, target_id=str(u.pk)).first()
        self.assertIsNotNone(log)
        self.assertEqual(log.actor_id, u.pk)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class ReviewFixTests(TestCase):
    """What the M14 field-by-field review of the dictionary found in the figures themselves: every coded value
    named in both languages, each figure computed the way its definition says, and the approved staff wording
    of a definition printed wherever the figure is."""

    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm14f@ex.com", superuser=True)
        cls.fin = staff("fin14f@ex.com", "finance")
        cls.cs = staff("cs14f@ex.com", "customer_service")
        cls.dd = staff("dd14f@ex.com", "external_dd")

    def setUp(self):
        cache.delete(history.DICT_FP_KEY)

    def _rows(self, key, user=None, **params):
        from apps.control.datasets import base as ds_base
        from apps.control.permissions import grant_for

        return ds_base.query(ds_base.get(key), {"include_test": True, **params}, grant_for(user or self.gm))

    def test_every_coded_value_reads_in_both_languages(self):
        """No code is shown raw: every status column names its values, and every name has its Arabic."""
        same_in_both = {"Stripe", "NOWPayments", "USD"}
        raw, untranslated = [], []
        for ds in all_datasets().values():
            for c in ds.columns:
                ch = c.choices() if callable(c.choices) else c.choices
                if c.type == "status" and not ch and c.localize is None:
                    raw.append(f"{ds.key}.{c.key}")
                for k, v in (ch or {}).items():
                    if isinstance(v, (list, tuple)) and len(v) == 2 and not AR.search(str(v[1])) \
                            and v[1] not in same_in_both:
                        untranslated.append(f"{ds.key}.{c.key}:{k}")
        self.assertEqual(raw, [])
        self.assertEqual(untranslated, [])

    def test_purchase_channels_name_the_real_payment_methods(self):
        ds = all_datasets()["purchases"]
        ch = ds.col("channel").choices
        self.assertNotIn("bank", ch)                          # a bank transfer only tops up a wallet
        self.assertEqual(ch["sukuk"], ("Nova Sukuk", "صكوك نوفا"))
        self.assertEqual(ch["pronova"], ("Pronova Token", "توكن برونوفا"))
        self.assertEqual(next(f for f in ds.filters if f.key == "channel").choices, ch)
        self.assertEqual(all_datasets()["pending_certificates"].col("channel").choices, ch)

    def test_an_installment_charge_names_who_held_the_plan_when_it_was_charged(self):
        import datetime as dt
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.payments.models import Payment
        from apps.wallets.models import Deposit

        from .helpers import investor, prop

        p = prop("m14payer")
        first, second = investor("first14@ex.com"), investor("second14@ex.com")
        plan = InstallmentPlan.objects.create(
            investor=second, property=p, property_name=p.name, total_amount=D("300"), down_payment_amount=D("100"),
            down_payment_percent=D("33"), number_of_installments=2, installment_amount=D("100"), duration_months=2,
            status="active", acquired_at=timezone.now() - dt.timedelta(days=5))      # handed over 5 days ago
        rows_ = [InstallmentPayment.objects.create(plan=plan, sequence=i, amount=D("100"), fee_amount=D("0"),
                                                   due_date=dt.date.today(), status="paid") for i in (1, 2)]
        before = Payment.objects.create(installment_payment=rows_[0], amount=D("100"), status="succeeded")
        Payment.objects.filter(pk=before.pk).update(created_at=timezone.now() - dt.timedelta(days=20))
        after = Payment.objects.create(installment_payment=rows_[1], amount=D("100"), status="succeeded")
        top = Payment.objects.create(deposit=Deposit.objects.create(user=first, amount=D("50")), amount=D("50"),
                                     status="succeeded")
        rows = {r["_id"]: r for r in self._rows("payments")["rows"]}
        self.assertIsNone(rows[str(before.pk)]["payer"])     # charged before the handover: never the new holder
        self.assertEqual(rows[str(after.pk)]["payer"], "second14@ex.com")
        self.assertEqual(rows[str(top.pk)]["payer"], "first14@ex.com")

    def test_a_whole_plan_sold_later_never_names_its_buyer_as_payer(self):
        import datetime as dt
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.control.datasets.base import get as dataset
        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.payments.models import Payment
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor, prop

        p = prop("m14whole")
        seller, buyer = investor("seller14w@ex.com"), investor("buyer14w@ex.com")
        # a whole-plan sale moves the plan to its buyer without dating the hand-over (acquired_at stays empty)
        plan = InstallmentPlan.objects.create(
            investor=buyer, property=p, property_name=p.name, total_amount=D("300"), down_payment_amount=D("100"),
            down_payment_percent=D("33"), number_of_installments=2, installment_amount=D("100"), duration_months=2,
            status="active")
        sold = timezone.now() - dt.timedelta(days=5)
        SecondaryMarketListing.objects.create(seller=seller, buyer=buyer, property_id=p.slug, property_name=p.name,
                                              token_symbol="WHL", token_amount=3, total_value=D("100"), plan=plan,
                                              plan_part=False, status="completed", completed_at=sold)
        rows_ = [InstallmentPayment.objects.create(plan=plan, sequence=i, amount=D("100"), fee_amount=D("0"),
                                                   due_date=dt.date.today(), status="paid",
                                                   paid_at=sold + dt.timedelta(days=(-10 if i == 1 else 2)))
                 for i in (1, 2)]
        before = Payment.objects.create(installment_payment=rows_[0], amount=D("100"), status="succeeded")
        Payment.objects.filter(pk=before.pk).update(created_at=sold - dt.timedelta(days=10))
        after = Payment.objects.create(installment_payment=rows_[1], amount=D("100"), status="succeeded")
        pays = {r["_id"]: r for r in self._rows("payments")["rows"]}
        self.assertIsNone(pays[str(before.pk)]["payer"])        # the seller paid it; the records do not say so
        self.assertEqual(pays[str(after.pk)]["payer"], "buyer14w@ex.com")
        inst = {r["_id"]: r for r in self._rows("installments")["rows"]}
        self.assertIn(str(rows_[0].pk), inst)
        col = next(c for c in dataset("installments").columns if c.key == "paid_by")
        self.assertIsNone(inst[str(rows_[0].pk)][col.key])
        self.assertEqual(inst[str(rows_[1].pk)][col.key], "buyer14w@ex.com")

    def test_a_family_account_s_transfers_are_read_from_its_records(self):
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.family.models import FamilyAccount, FamilyAccrual
        from apps.transfers.models import UnitTransfer
        from apps.wallets.models import Withdrawal

        from .helpers import investor

        u = investor("fam14@ex.com")
        fam = FamilyAccount.objects.create(investor=u, member_name="Kid", member_email="kid14@ex.com",
                                           relationship="child", total_transferred=D("999"))
        for reference, amount, status in (("TRF-M14A", "100", "delivered"), ("TRF-M14B", "50", "cancelled")):
            UnitTransfer.objects.create(kind="family", asset="cash", sender=u, recipient_email="kid14@ex.com",
                                        amount=D(amount), deliver_on=timezone.now().date(), status=status,
                                        reference=reference, family_account=fam)
        FamilyAccrual.objects.create(family_account=fam, investor=u, entry_type="accrual", amount_usd=D("80"))
        for amount, status in (("30", "completed"), ("20", "failed")):
            FamilyAccrual.objects.create(family_account=fam, investor=u, entry_type="withdrawal", amount_usd=D(amount),
                                         withdrawal=Withdrawal.objects.create(user=u, amount=D(amount), status=status))
        row = next(r for r in self._rows("family_accounts")["rows"] if r["_id"] == str(fam.pk))
        self.assertEqual(D(row["transferred"]), D("130"))    # delivered 100 + withdrawn 30; not the stored 999

    def test_a_provider_s_money_in_less_money_out_is_its_balance(self):
        from decimal import Decimal as D

        from apps.control.reconciliation import lp_ledger_balance
        from apps.lp.models import LiquidityProvider, LPTransaction

        from .helpers import investor

        u = investor("lp14@ex.com")
        lp = LiquidityProvider.objects.create(user=u, contact_name="LP14", email="lp14@ex.com", status="approved")
        for kind, amount, status, debited in (("deposit", "100", "completed", False), ("deposit", "40", "pending", False),
                                              ("withdrawal", "25", "failed", True), ("withdrawal", "10", "pending", True),
                                              ("purchase", "30", "completed", False)):
            LPTransaction.objects.create(lp=lp, tx_type=kind, amount=D(amount), status=status, balance_debited=debited)
        tot = self._rows("lp_transactions", columns=["type", "amount", "money_in", "money_out", "net", "status"])["totals"]
        self.assertEqual((D(tot["money_in"]), D(tot["money_out"]), D(tot["net"])), (D("100"), D("40"), D("60")))
        self.assertEqual(lp_ledger_balance()[lp.pk], D("60"))     # the reconciliation's own figure

    def test_labels_of_audit_actions_jobs_and_actors(self):
        from apps.control import job_handlers  # noqa: F401  (registers every job's handler)
        from apps.control import jobs
        from apps.control.datasets.control import RECORD_TYPES, actor_name
        from apps.control.models import ControlJob

        self.assertEqual(all_datasets()["audit"].col("action").choices["execute"],
                         ("Execution failed", "تعذّر التنفيذ"))     # logged only when an approved request failed
        self.assertEqual(set(ControlJob.Kind.values) - set(jobs.HANDLERS), set())   # no kind without a handler
        self.assertEqual(actor_name("system", "ar"), "النظام")
        self.assertEqual(actor_name("anonymous", "en"), "Not signed in")
        self.assertEqual(actor_name("x@ex.com", "ar"), "x@ex.com")
        self.assertIs(all_datasets()["audit"].col("actor").localize, actor_name)      # the list reads it so
        for code in ("broker.brokercommission", "distributions.distribution", "installments.installmentpayment",
                     "investments.investment", "lp.lpmarketlisting", "lp.lptransaction", "payments.payment",
                     "secondary_market.secondarymarketlisting", "wallets.balancetransaction", "wallets.withdrawal",
                     "control.dictionary", "control.reportschedule"):
            self.assertTrue(AR.search(RECORD_TYPES[code][1]), code)
        self.assertIs(all_datasets()["platform_ledger"].col("source_type").choices, RECORD_TYPES)
        self.assertEqual(all_datasets()["estate_claims"].col("certificate").en, "Beneficiary certificate no.")
        ch = all_datasets()["investors"].col("account_status").choices
        self.assertEqual((ch["true"], ch["True"], ch["false"][1]), (("Active", "نشط"), ("Active", "نشط"), "غير نشط"))

    def test_a_reopened_exception_no_longer_names_who_resolved_it(self):
        import datetime as dt
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.control import reconciliation
        from apps.control.models import ReconException
        from apps.wallets.models import Withdrawal

        from .helpers import investor

        wd = Withdrawal.objects.create(user=investor("wd14@ex.com"), amount=D("10"), status="pending")
        Withdrawal.objects.filter(pk=wd.pk).update(created_at=timezone.now() - dt.timedelta(days=5))
        reconciliation.run("operations")
        exc = ReconException.objects.get(kind="unmatched_withdrawal")
        exc.status, exc.resolved_by, exc.resolved_at = ReconException.Status.RESOLVED, self.fin, timezone.now()
        exc.save()
        reconciliation.run("operations")                      # still unpaid: it came back
        exc.refresh_from_db()
        self.assertEqual((exc.status, exc.resolved_at, exc.resolved_by), (ReconException.Status.OPEN, None, None))

    def test_a_snapshot_counts_the_records_its_totals_are_made_of(self):
        from decimal import Decimal as D

        from apps.control import snapshots
        from apps.control.models import Snapshot
        from apps.wallets.services import credit_user_balance

        from .helpers import investor

        live, test = investor("live14@ex.com"), investor("test14@ex.com")
        test.is_test = True
        test.save(update_fields=["is_test"])
        credit_user_balance(live, D("10"), source="test")
        credit_user_balance(test, D("5"), source="test")
        snap = snapshots.take(kind=Snapshot.Kind.MANUAL)
        row = next(r for r in self._rows("snapshots")["rows"] if r["_id"] == str(snap.pk))
        self.assertLess(snap.totals["live_rows"], snap.totals["rows"])
        self.assertEqual(row["rows"], snap.totals["live_rows"])

    def test_a_correction_shows_to_roles_that_see_figures_only(self):
        from django.utils import timezone

        from apps.control.models import ApprovedReport, ReportCorrection

        a = ApprovedReport.objects.create(title="Sales", library_code="R-11", as_of=timezone.now(), approved_by=self.gm)
        ReportCorrection.objects.create(report=a, figure="s1.v", value_as_approved="100", value_now="120",
                                        explanation="a late purchase was recorded", recorded_by=self.fin)
        for user, shown in ((self.fin, True), (self.dd, True), (self.cs, False)):
            row = self._rows("report_corrections", user)["rows"][0]
            if shown:
                self.assertEqual((row["approved"], row["now"]), ("100", "120"), user.email)
            else:
                self.assertNotIn("approved", row)
                self.assertNotIn("now", row)

    def test_a_project_counts_its_live_properties(self):
        from apps.control.models import Project

        from .helpers import prop

        pr = Project.objects.create(name="P14")
        prop("m14live", project=pr)
        prop("m14test", project=pr, is_test=True)
        row = next(r for r in self._rows("projects")["rows"] if r["_id"] == str(pr.pk))
        self.assertEqual(row["properties"], 1)

    def test_screens_and_files_print_the_approved_staff_definition(self):
        """DF-20: one approved meaning — once staff rewrite a KPI's definition and it is approved, the KPI
        list, its detail and the files print that wording; before approval the system's wording stays."""
        history.seed_dictionary()
        e = DataDictionaryEntry.objects.get(key="kpi.k-05")
        mine = "Investors who held units at the period's end or traded in it, each counted once — our wording."
        self.assertEqual(client(self.fin).patch(f"/api/control/dictionary/{e.pk}/", {"definition_en": mine},
                                                format="json").status_code, 200)

        def k05():
            return next(k for k in client(self.fin).get("/api/control/kpis/").json()["kpis"] if k["code"] == "K-05")

        self.assertNotEqual(k05()["definition_en"], mine)        # awaiting approval: the system's wording stays
        self.assertEqual(client(self.gm).post(f"/api/control/dictionary/{e.pk}/approve/").status_code, 200)
        self.assertEqual(k05()["definition_en"], mine)
        detail = client(self.fin).post("/api/control/kpis/K-05/", {}, format="json").json()
        self.assertEqual(detail["definition"]["definition_en"], mine)
        self.assertEqual(kpis.shown(kpis.BY_CODE["K-05"])["definition_en"], mine)
        self.assertNotEqual(kpis.definition(kpis.BY_CODE["K-05"])["definition_en"], mine)   # what the seed reads
        from apps.control.permissions import grant_for

        figs = history.figures(next(r for r in __import__("apps.control.reports", fromlist=["x"]).LIBRARY
                                    if "K-05" in (r.kpi_codes or ())), grant_for(self.fin), None)
        self.assertEqual(figs["K-05"]["definition_en"], mine)    # an approved copy keeps the wording it was shown with

    def test_as_of_shows_what_balances_held_for_withdrawals(self):
        import datetime as dt
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.control import snapshots
        from apps.control.models import Snapshot
        from apps.control.permissions import grant_for
        from apps.wallets.models import UserBalance
        from apps.wallets.services import credit_user_balance

        from .helpers import investor

        u = investor("res14@ex.com")
        credit_user_balance(u, D("100"), source="test")
        UserBalance.objects.filter(user=u).update(reserved=D("30"))
        snap = snapshots.take(kind=Snapshot.Kind.DAILY,
                              as_of=timezone.make_aware(dt.datetime(2026, 5, 2, 0, 5)))
        bal = next(s for s in history.as_of(dt.date(2026, 5, 1), grant_for(self.fin))["subjects"]
                   if s["subject"] == "balance")
        self.assertEqual((D(bal["reserved"]), bal["reserved_kept"]), (D("30"), True))
        snap.reconstructed = True
        snap.totals = {**snap.totals, "reserved": None}
        snap.save(update_fields=["reconstructed", "totals"])
        bal = next(s for s in history.as_of(dt.date(2026, 5, 1), grant_for(self.fin))["subjects"]
                   if s["subject"] == "balance")
        self.assertEqual((bal["reserved"], bal["reserved_kept"]), (None, False))   # unavailable, not zero

    def test_an_unmatched_bank_line_in_another_currency_is_converted_to_dollars(self):
        import datetime as dt
        from decimal import Decimal as D

        from apps.control import reconciliation
        from apps.control.models import BankStatementLine, FxRate, PlatformBankAccount, ReconException

        acct = PlatformBankAccount.objects.create(code="eur-qa14", label="EUR account", currency="EUR")
        FxRate.objects.create(currency="EUR", rate_date=dt.date(2026, 11, 1), rate_to_usd=D("1.10"), source="test")
        BankStatementLine.objects.create(account=acct, booked_on=dt.date(2026, 11, 3), amount=D("-100.00"),
                                         currency="EUR", reference="X1")
        BankStatementLine.objects.create(account=acct, booked_on=dt.date(2026, 10, 1), amount=D("50.00"),
                                         currency="EUR", reference="X2")      # no rate kept on or before it
        reconciliation.run("bank")
        got = {e.details["reference"]: e.amount_usd for e in ReconException.objects.filter(kind="bank_unmatched")}
        self.assertEqual(got["X1"], D("110.00"))
        self.assertIsNone(got["X2"])                     # never a euro figure in a dollar column

    def test_a_file_pinned_to_a_snapshot_names_its_close_not_its_id(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import exports, snapshots
        from apps.control.datasets.base import get as dataset
        from apps.control.models import Snapshot

        snap = snapshots.take(kind=Snapshot.Kind.MONTH_END, as_of=timezone.make_aware(dt.datetime(2026, 7, 1, 0, 5)))
        ds = dataset("snapshot_rows")
        en = dict(exports.describe(ds, {"pin": {"snapshot_id": str(snap.pk)}}, "en"))
        ar = dict(exports.describe(ds, {"pin": {"snapshot_id": str(snap.pk)}}, "ar"))
        self.assertIn("Snapshot of: close of 2026-06-30", en["Filters"])
        self.assertIn("لقطة: إقفال 2026-06-30", ar["الفلاتر"])
        self.assertNotIn(str(snap.pk), en["Filters"])
        # a pin the dataset cannot name still says what it is limited to
        other = dict(exports.describe(ds, {"pin": {"snapshot_id": "00000000-0000-0000-0000-000000000000"}}, "en"))
        self.assertIn("Limited to record: 00000000-0000-0000-0000-000000000000", other["Filters"])

    def test_an_approved_dashboard_copy_keeps_why_a_figure_is_blank(self):
        from apps.control import dashboard_file
        from apps.control.permissions import grant_for

        figs = dashboard_file.figures("journey", grant_for(self.gm),
                                      {"preset": "custom", "from": "2026-06-01", "to": "2026-06-15"})
        k05 = figs["kpi.K-05"]
        self.assertIsNone(k05["value"])
        self.assertIn("No closing snapshot", k05["unavailable_en"])
        self.assertIn("لا توجد لقطة إقفال", k05["unavailable_ar"])
        self.assertNotIn("unavailable_en", figs["kpi.K-01"])      # a figure that has a value carries no reason

    def test_a_run_taken_after_noon_on_the_first_is_not_a_month_end(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import history, snapshots
        from apps.control.datasets.history import _snap_name
        from apps.control.models import Snapshot

        late = snapshots.take(as_of=timezone.make_aware(dt.datetime(2026, 12, 1, 13, 0)))   # the worker was down
        self.assertEqual(late.kind, Snapshot.Kind.DAILY)
        self.assertFalse(history.holds_close(late))
        self.assertEqual(_snap_name(late), ("2026-12-01 (reading at 13:00, not a close)",
                                            "2026-12-01 (قراءة الساعة 13:00، ليست إقفالاً)"))
        self.assertFalse(history.is_close(late, dt.date(2026, 12, 1)))
        on_time = snapshots.take(as_of=timezone.make_aware(dt.datetime(2026, 11, 1, 0, 5)))
        self.assertEqual(on_time.kind, Snapshot.Kind.MONTH_END)
        self.assertTrue(history.holds_close(on_time))
        # a month end kept from before this rule, taken after noon, is not offered as a month end either
        Snapshot.objects.filter(pk=late.pk).update(kind=Snapshot.Kind.MONTH_END)
        self.assertEqual([m["date"] for m in history.month_ends()], ["2026-10-31"])

    def test_a_dictionary_entry_shows_its_approver_as_the_reader_may_see_people(self):
        from django.utils import timezone

        e = DataDictionaryEntry.objects.create(kind="field", key="qa14.approver", name_en="QA", name_ar="QA",
                                               approved=True, approved_by=self.gm, approved_at=timezone.now())
        got = {u: client(u).get(f"/api/control/dictionary/{e.pk}/").json()["approved_by"]
               for u in (self.fin, self.dd)}
        self.assertEqual(got[self.fin], "gm14f@ex.com")
        self.assertNotIn("gm14f@ex.com", str(got[self.dd]))      # masked for external due diligence
        self.assertTrue(got[self.dd])

    def test_the_quality_history_keeps_runs_with_test_data_apart(self):
        from apps.control import quality

        quality.record(kind="manual", user=self.gm, include_test=False)
        quality.record(kind="manual", user=self.gm, include_test=True)
        live = self._rows("quality_results", include_test=False)["total"]
        both = self._rows("quality_results", include_test=True)["total"]
        self.assertTrue(live)
        self.assertEqual(both, 2 * live)

    def test_a_pinned_developer_is_named_by_its_company_or_reference_never_its_contact(self):
        from apps.control import exports
        from apps.control.datasets.base import get as dataset, pin_text
        from apps.control.refs import ref
        from apps.developer.models import DeveloperProfile

        from .helpers import investor

        dev = DeveloperProfile.objects.create(user=investor("dev14pin@ex.com"), contact_name="Hana Private",
                                              email="dev14pin@ex.com", company_name="")
        ds = dataset("platform_ledger")
        [t] = pin_text(ds, {"credited_to_developer": str(dev.pk)})
        self.assertEqual(t["value_en"], ref(dev))
        head = dict(exports.describe(ds, {"pin": {"credited_to_developer": str(dev.pk)}}, "en"))
        self.assertNotIn("Hana Private", head["Filters"])
        DeveloperProfile.objects.filter(pk=dev.pk).update(company_name="Hana Developments LLC")
        [t] = pin_text(ds, {"credited_to_developer": str(dev.pk)})
        self.assertEqual(t["value_en"], "Hana Developments LLC")

    def test_a_snapshot_row_is_its_own_row_and_opens_its_account(self):
        import datetime as dt
        from decimal import Decimal as D

        from django.utils import timezone

        from apps.control import snapshots
        from apps.wallets.services import credit_user_balance

        from .helpers import holder, prop

        u = holder("rows14@ex.com", prop("m14rows"), 3)
        credit_user_balance(u, D("40"), source="test")
        snap = snapshots.take(as_of=timezone.make_aware(dt.datetime(2026, 7, 2, 0, 5)))
        rows = [r for r in self._rows("snapshot_rows", pin={"snapshot_id": str(snap.pk)})["rows"]
                if r["_open"] == str(u.pk)]
        self.assertGreaterEqual(len(rows), 2)                     # a balance and a holding of one person
        self.assertEqual(len({r["_id"] for r in rows}), len(rows))
        one = self._rows("snapshot_rows", pin={"snapshot_id": str(snap.pk)}, ids=[rows[0]["_id"]])
        self.assertEqual(one["total"], 1)                         # selecting one row never takes its siblings
