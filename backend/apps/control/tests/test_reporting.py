"""Reports API (M14): library, statements, templates, scheduled reports — role masking end to end,
files built for each recipient's own access, schedules fire once and move forward."""
import datetime as dt
import shutil
import tempfile
from decimal import Decimal
from unittest import mock

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import jobs, reports, schedules
from apps.control.models import AuditLog, ControlJob, ReportSchedule, ReportTemplate
from apps.investments.models import Investment

from .helpers import investor, prop, staff

MEDIA = tempfile.mkdtemp(prefix="cc-rep-")


def _buy(p, u, amount, when=None):
    inv = Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")
    if when:
        Investment.objects.filter(pk=inv.pk).update(created_at=when)
    return inv


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _content(resp):
    return b"".join(resp.streaming_content)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class ReportingApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("repp")
        cls.alice = investor("alice@ex.com")
        cls.bob = investor("bob@ex.com")
        _buy(cls.p, cls.alice, "1000")
        _buy(cls.p, cls.bob, "300")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.today = timezone.localdate()
        cls.period = {"from": cls.today.replace(day=1).isoformat(), "to": cls.today.isoformat()}

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    # ------------------------------------------------------------------ library
    def test_library_lists_50_and_customer_service_has_no_reports(self):
        r = client(self.fin).get("/api/control/reports/")
        self.assertEqual(r.status_code, 200)
        # the 50 of the proposal, and the statements its downloads ask for: developer / owner (M05-D),
        # the liquidity market (M08-D), any wallet (M10-D) and the after-sales downloads (M12-D)
        self.assertEqual([x["code"] for x in r.json()["reports"]], [f"R-{i:02d}" for i in range(1, 66)])
        self.assertEqual(len(r.json()["categories"]), 11)
        self.assertEqual(client(self.cs).get("/api/control/reports/").status_code, 403)
        self.assertEqual(client(self.cs).post("/api/control/reports/R-11/run/", {}, format="json").status_code, 403)

    def test_run_report_totals_and_masking(self):
        r = client(self.fin).post("/api/control/reports/R-11/run/", {"period": self.period}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        sec = r.json()["sections"][0]
        self.assertTrue(sec["grouped"])
        self.assertEqual(Decimal(str(sec["totals"]["v"])), Decimal("1300.00"))
        # Register: finance sees e-mails raw, external DD never.
        reg = client(self.fin).post("/api/control/reports/R-01/run/", {}, format="json").json()
        self.assertIn("alice@ex.com", str(reg["sections"][0]["rows"]))
        reg = client(self.dd).post("/api/control/reports/R-01/run/", {}, format="json").json()
        self.assertNotIn("alice@ex.com", str(reg["sections"][0]["rows"]))
        self.assertEqual(client(self.fin).post("/api/control/reports/R-99/run/", {}, format="json").status_code, 404)
        self.assertEqual(client(self.fin).post("/api/control/reports/R-11/run/", {"period": "bad"},
                                               format="json").status_code, 400)
        self.assertEqual(client(self.fin).post("/api/control/reports/R-50/run/", {}, format="json").status_code, 400)
        kp = client(self.fin).post("/api/control/reports/R-48/run/", {"period": self.period}, format="json")
        self.assertEqual(kp.status_code, 200)
        self.assertTrue(kp.json()["kpis"])

    def test_statement_needs_subject_audits_and_exports(self):
        url = "/api/control/reports/R-07/run/"
        self.assertEqual(client(self.fin).post(url, {}, format="json").status_code, 400)
        hits = client(self.fin).get("/api/control/reports/subjects/investor/?q=alice").json()["results"]
        self.assertEqual(len(hits), 1)
        sid = hits[0]["id"]
        r = client(self.fin).post(url, {"subject_id": sid}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        purchases = r.json()["sections"][0]
        self.assertEqual(purchases["total"], 1)                       # only alice's purchase
        self.assertTrue(AuditLog.objects.filter(action="view_sensitive", target_id=sid,
                                                meta__report="R-07").exists())
        # export → file with only the subject's records
        e = client(self.fin).post("/api/control/reports/R-07/export/", {"subject_id": sid, "format": "csv"},
                                  format="json")
        self.assertEqual(e.status_code, 201, e.content)
        jobs.run_job(e.json()["id"])
        job = ControlJob.objects.get(pk=e.json()["id"])
        self.assertEqual(job.status, ControlJob.Status.DONE, job.error)
        text = _content(client(self.fin).get(f"/api/control/jobs/{job.pk}/download/")).decode("utf-8-sig")
        self.assertIn("1000", text.replace(",", ""))
        self.assertNotIn("bob@ex.com", text)
        self.assertEqual(client(self.fin).post("/api/control/reports/R-07/export/", {"format": "csv"},
                                               format="json").status_code, 400)
        self.assertEqual(client(self.fin).get("/api/control/reports/subjects/nobody/").status_code, 404)

    def test_export_every_format_and_masked_export(self):
        for fmt in ("xlsx", "csv", "pdf"):
            e = client(self.fin).post("/api/control/reports/R-11/export/", {"format": fmt, "period": self.period,
                                                                           "lang": "ar"}, format="json")
            self.assertEqual(e.status_code, 201)
            job = jobs.run_job(e.json()["id"])
            self.assertEqual(job.status, ControlJob.Status.DONE, job.error)
            self.assertTrue(job.file_name.endswith(f".{fmt}"))
        e = client(self.dd).post("/api/control/reports/R-01/export/", {"format": "csv"}, format="json")
        job = jobs.run_job(e.json()["id"])
        text = _content(client(self.dd).get(f"/api/control/jobs/{job.pk}/download/")).decode("utf-8-sig")
        self.assertNotIn("alice@ex.com", text)
        self.assertEqual(client(self.fin).post("/api/control/reports/R-11/export/", {"format": "doc"},
                                               format="json").status_code, 400)

    # ------------------------------------------------------------------ templates
    def test_template_crud_validation_and_run(self):
        c = client(self.fin)
        bad = c.post("/api/control/reports/templates/", {"name": "x", "config": {"dataset": "nope"}}, format="json")
        self.assertEqual(bad.status_code, 400)
        bad = c.post("/api/control/reports/templates/", {"name": "x", "config": {
            "dataset": "purchases", "columns": ["ref", "hack"]}}, format="json")
        self.assertEqual(bad.status_code, 400)
        bad = c.post("/api/control/reports/templates/", {"name": "x", "config": {
            "dataset": "purchases", "group_by": ["property"], "measures": [{"fn": "sum", "column": "investor"}]}},
            format="json")
        self.assertEqual(bad.status_code, 400)
        r = c.post("/api/control/reports/templates/", {"name": "Sales by property", "is_shared": False, "config": {
            "dataset": "purchases", "group_by": ["property"],
            "measures": [{"fn": "sum", "column": "value", "as": "v", "en": "Value"}]}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        tid = r.json()["id"]
        run = c.post(f"/api/control/reports/templates/{tid}/run/", {"period": self.period}, format="json")
        self.assertEqual(run.status_code, 200, run.content)
        self.assertEqual(Decimal(str(run.json()["sections"][0]["totals"]["v"])), Decimal("1300.00"))
        # private: another role cannot see or change it; GM can
        self.assertEqual(client(self.dd).get(f"/api/control/reports/templates/{tid}/").status_code, 404)
        self.assertEqual(client(self.gm).get(f"/api/control/reports/templates/{tid}/").status_code, 200)
        c.patch(f"/api/control/reports/templates/{tid}/", {"is_shared": True}, format="json")
        self.assertEqual(client(self.dd).get(f"/api/control/reports/templates/{tid}/").status_code, 200)
        self.assertEqual(client(self.dd).patch(f"/api/control/reports/templates/{tid}/", {"name": "z"},
                                               format="json").status_code, 403)
        self.assertEqual(client(self.dd).delete(f"/api/control/reports/templates/{tid}/").status_code, 403)
        # export of the template
        e = c.post(f"/api/control/reports/templates/{tid}/export/", {"format": "xlsx", "period": self.period},
                   format="json")
        job = jobs.run_job(e.json()["id"])
        self.assertEqual((job.status, job.result["template"]), (ControlJob.Status.DONE, tid), job.error)
        # library-based template with a subject
        sid = client(self.fin).get("/api/control/reports/subjects/investor/?q=bob").json()["results"][0]["id"]
        lib = c.post("/api/control/reports/templates/", {"name": "Bob statement", "library_code": "r-07",
                                                         "config": {"subject_id": sid}}, format="json")
        self.assertEqual(lib.status_code, 201, lib.content)
        out = c.post(f"/api/control/reports/templates/{lib.json()['id']}/run/", {}, format="json").json()
        self.assertEqual(out["subject"]["id"], sid)
        self.assertEqual(c.post("/api/control/reports/templates/", {"name": "x", "library_code": "R-07"},
                                format="json").status_code, 400)
        self.assertEqual(c.delete(f"/api/control/reports/templates/{tid}/").status_code, 204)

    # ------------------------------------------------------------------ schedules
    def _template(self, owner=None):
        return ReportTemplate.objects.create(name="Monthly sales", library_code="R-11", config={},
                                             owner=owner or self.fin)

    def test_schedule_validation(self):
        t = self._template()
        c = client(self.fin)
        url = "/api/control/reports/schedules/"
        self.assertEqual(c.post(url, {"template": str(t.pk), "frequency": "hourly"}, format="json").status_code, 400)
        r = c.post(url, {"template": str(t.pk), "frequency": "monthly", "recipients": ["outsider@ex.com"]},
                   format="json")
        self.assertEqual(r.status_code, 400)                       # never e-mail outsiders
        r = c.post(url, {"template": str(t.pk), "frequency": "monthly", "recipients": ["alice@ex.com"]},
                   format="json")
        self.assertEqual(r.status_code, 400)                       # an investor is not staff
        r = c.post(url, {"template": str(t.pk), "frequency": "monthly", "notify_users": [str(self.cs.pk)]},
                   format="json")
        self.assertEqual(r.status_code, 400)                       # customer service cannot receive files
        self.assertEqual(client(self.cs).post(url, {"template": str(t.pk), "frequency": "daily"},
                                              format="json").status_code, 403)
        r = c.post(url, {"template": str(t.pk), "frequency": "monthly", "file_format": "pdf",
                         "recipients": ["DD@ex.com"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        s = r.json()
        self.assertEqual(s["recipients"], ["dd@ex.com"])
        nxt = timezone.localtime(ReportSchedule.objects.get(pk=s["id"]).next_run_at)
        self.assertEqual((nxt.day, nxt.hour, nxt.minute), (1, 7, 0))
        self.assertGreater(nxt, timezone.now())
        self.assertEqual(client(self.dd).get(f"{url}{s['id']}/").status_code, 404)    # not theirs

    def test_due_schedule_fires_once_per_recipient_with_their_own_masking(self):
        t = self._template()
        s = ReportSchedule.objects.create(template=t, frequency="monthly", file_format="csv",
                                          recipients=["dd@ex.com"], created_by=self.fin,
                                          next_run_at=timezone.now() - dt.timedelta(minutes=1))
        mail.outbox.clear()
        # The run reports on last month: put the purchases there.
        last_month = (self.today.replace(day=1) - dt.timedelta(days=1)).replace(day=10)
        when = timezone.make_aware(dt.datetime.combine(last_month, dt.time(12)))
        Investment.objects.update(created_at=when)
        now = timezone.now()
        self.assertGreaterEqual(schedules.fire_due(now), 1)
        self.assertEqual(schedules.fire_due(now), 0)                # moved forward → never twice
        s.refresh_from_db()
        self.assertGreater(s.next_run_at, now)
        queued = ControlJob.objects.filter(kind="scheduled_report")
        self.assertEqual(sorted(j.requested_by.email for j in queued), ["dd@ex.com", "fin@ex.com"])
        for j in queued:
            done = jobs.run_job(j.pk)
            self.assertEqual(done.status, ControlJob.Status.DONE, done.error)
            self.assertEqual(done.result["period"], reports.schedule_period("monthly", now))
            self.assertTrue(done.result["emailed"])
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["dd@ex.com", "fin@ex.com"])
        self.assertIn("Monthly sales", mail.outbox[0].subject)
        fin_job = queued.get(requested_by=self.fin)
        text = _content(client(self.fin).get(f"/api/control/jobs/{fin_job.pk}/download/")).decode("utf-8-sig")
        self.assertIn("1300", text.replace(",", ""))
        # each recipient downloads only their own copy
        self.assertEqual(client(self.dd).get(f"/api/control/jobs/{fin_job.pk}/download/").status_code, 404)
        s.refresh_from_db()
        self.assertIsNotNone(s.last_run_at)
        self.assertEqual(s.last_job_id, fin_job.pk)
        self.assertTrue(AuditLog.objects.filter(action="export", meta__scheduled=True).count() >= 2)

    def test_schedule_keeps_its_file_language(self):
        t = self._template()
        c = client(self.fin)
        url = "/api/control/reports/schedules/"
        self.assertEqual(c.post(url, {"template": str(t.pk), "frequency": "monthly", "language": "fr"},
                                format="json").status_code, 400)
        made_in_arabic = c.post(f"{url}?lang=ar", {"template": str(t.pk), "frequency": "monthly"}, format="json")
        self.assertEqual(made_in_arabic.json()["language"], "ar")              # defaults to the screen's language
        r = c.post(url, {"template": str(t.pk), "frequency": "monthly", "file_format": "csv", "language": "ar"},
                   format="json")
        self.assertEqual(r.status_code, 201, r.content)
        s = ReportSchedule.objects.get(pk=r.json()["id"])
        self.assertEqual(s.language, "ar")
        ReportSchedule.objects.exclude(pk=s.pk).delete()
        s.next_run_at = timezone.now() - dt.timedelta(minutes=1)
        s.save()
        now = timezone.now()
        schedules.fire_due(now)
        job = ControlJob.objects.get(kind="scheduled_report")
        self.assertEqual(jobs.run_job(job.pk).status, ControlJob.Status.DONE)
        text = _content(c.get(f"/api/control/jobs/{job.pk}/download/")).decode("utf-8-sig")
        p = reports.schedule_period("monthly", now)
        self.assertIn("الفترة", text)                                              # the file is in Arabic
        self.assertIn("من ", text)
        self.assertIn(" إلى ", text)                                               # "from … to …", not an arrow
        self.assertNotIn(f"{p['from']} →", text)

    def test_period_and_bucket_names_follow_the_file_language(self):
        from apps.control.exports import period_text
        self.assertEqual(period_text("2026-11-01", "2026-11-30", False), "2026-11-01 → 2026-11-30")
        self.assertEqual(period_text("2026-11-01", "2026-11-30", True), "من 1 إلى 30 نوفمبر 2026")
        self.assertEqual(period_text("2026-10-01", "2026-12-31", True), "من 1 أكتوبر إلى 31 ديسمبر 2026")
        self.assertEqual(period_text("2025-12-01", "2026-01-31", True), "من 1 ديسمبر 2025 إلى 31 يناير 2026")
        self.assertEqual(period_text(None, "2026-11-30", True), "حتى 30 نوفمبر 2026")
        self.assertEqual(period_text(None, None, True), "كل الفترات")
        self.assertEqual(reports.bucket_label("period:month", "2026-11-01T00:00:00", "ar"), "نوفمبر 2026")
        self.assertEqual(reports.bucket_label("period:month", "2026-11-01", "en"), "November 2026")
        self.assertEqual(reports.bucket_label("period:quarter", "2026-10-01", "en"), "Q4 2026")
        self.assertEqual(reports.bucket_label("period:quarter", "2026-10-01", "ar"), "الربع 4 من 2026")
        self.assertEqual(reports.bucket_label("period:year", "2026-01-01", "ar"), "2026")
        self.assertEqual(reports.bucket_label("period:day", "2026-11-05", "ar"), "2026-11-05")

    def test_arabic_pdf_never_translates_a_person_who_shares_a_property_name(self):
        from apps.core.models import Profile
        from apps.properties.models import Property
        Property.objects.filter(pk=self.p.pk).update(name="Alice Grand", name_ar="برج أليس")
        prof, _ = Profile.objects.get_or_create(user=self.alice)
        prof.full_name = "Alice Grand"
        prof.save()
        r = client(self.gm).post("/api/control/datasets/investors/export/?lang=ar",
                                 {"format": "pdf", "columns": ["ref", "name"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(jobs.run_job(r.json()["id"]).status, ControlJob.Status.DONE)
        import fitz
        data = _content(client(self.gm).get(f"/api/control/jobs/{r.json()['id']}/download/"))
        text = "".join(p.get_text() for p in fitz.open(stream=data, filetype="pdf"))
        self.assertIn("Alice Grand", text)                       # the investor's own name, not the property's

    def test_country_names_and_pack_figures(self):
        from apps.control.country_names import country_label
        from apps.control.funding import _fmt
        self.assertEqual(country_label("ksa", "en"), "Saudi Arabia")
        self.assertEqual(country_label("ksa", "ar"), "المملكة العربية السعودية")
        self.assertEqual(country_label("UAE", "ar"), "الإمارات العربية المتحدة")
        self.assertEqual(country_label("uk", "en"), "United Kingdom")
        self.assertEqual(country_label("fr", "en"), "France")
        self.assertEqual(country_label("atlantis", "ar"), "atlantis")             # unknown values unchanged
        self.assertEqual(_fmt("657734692.00", "money", False), "657,734,692.00 USD")
        self.assertEqual(_fmt("0.0001", "percent", True), "<0.01%")
        self.assertEqual(_fmt("0", "percent", True), "0.00%")
        self.assertEqual(_fmt("12", "count", True), "12")
        self.assertEqual(_fmt(None, "money", True), "—")

    def test_grouped_property_names_follow_the_reader(self):
        """A breakdown by property (R-11) names each property in Arabic for an Arabic reader — on
        screen (labels next to the stored key a drill-down filters on) and in the Arabic file."""
        from apps.properties.models import Property
        p = Property.objects.get(pk=self.p.pk)
        p.name_ar = "برج الاختبار"
        p.save()                                     # a rename is picked up at once (no stale name cache)
        name = p.name
        r = client(self.fin).post("/api/control/reports/R-11/run/", {"period": self.period}, format="json")
        sec = r.json()["sections"][0]
        self.assertEqual(sec["groups"][0]["property"], name)                     # the key stays as stored
        self.assertEqual(sec["labels"]["property"][name], [name, "برج الاختبار"])
        g = client(self.fin).post("/api/control/datasets/purchases/group/",
                                  {"group_by": ["property"], "measures": [{"fn": "count"}]}, format="json")
        self.assertEqual(g.json()["labels"]["property"][name], [name, "برج الاختبار"])
        from apps.control.datasets import base as ds_base
        from apps.control.exports import grant_for, export_grant
        _t, _a, cols, rows, _tot, _p = reports.section_rows(reports.BY_CODE["R-11"].sections[0],
                                                             export_grant(grant_for(self.fin)), self.period, None, lang="ar")
        from apps.control.exports import _label
        col = next(c for c, _m in cols if c.key == "property")
        self.assertEqual(_label(rows[0]["property"], col, "ar"), "برج الاختبار")
        self.assertEqual(ds_base.LANG.get(), "en")                               # a file never leaves its language behind

    def test_file_words_match_the_screen(self):
        """Files use the screen's words: an account's active flag, brand names, filter values."""
        from apps.control.datasets import base as ds_base
        from apps.control.exports import _filter_text, _label, describe, pdf_raw
        inv = ds_base.get("investors")
        st = inv.col("account_status")
        self.assertEqual(_label(True, st, "en"), "Active")
        self.assertEqual(_label(False, st, "ar"), "غير نشط")
        from apps.control.datasets.base import Col
        s = Col("x", "X", "س", type="status")
        self.assertEqual(_label("nowpayments", s, "en"), "NOWPayments")
        self.assertEqual(_label("lp_market", s, "en"), "Liquidity market")
        self.assertEqual(_label("plan_split", s, "en"), "Plan split")
        f = next(f for f in inv.filters if f.key == "verified_on")
        self.assertEqual(_filter_text(f, {"from": "2026-10-01", "to": "2026-12-31"}, True), "من 1 أكتوبر إلى 31 ديسمبر 2026")
        rows = dict(describe(inv, {"filters": {"verified_on": {"from": "2026-10-01", "to": "2026-12-31"}}}, "ar"))
        self.assertNotIn("{", rows["الفلاتر"])
        self.assertTrue(pdf_raw(inv.col("broker")))                             # a broker's contact name is never translated
        from apps.control.funding import _fmt
        self.assertEqual(_fmt("-0.001", "percent", False), "-<0.01%")

    def test_a_breakdown_never_shows_a_dimension_the_role_cannot_group_by(self):
        """Grouped by a column the role sees masked: the file has no empty column for it."""
        from apps.control.exports import export_grant, grant_for
        sec = reports.Section("purchases", group_by=("property", "investor"),
                              measures=(("n", "count", None, reports.COUNT, "Purchases", "عمليات الشراء"),))
        _t, _a, cols, rows, _tot, _p = reports.section_rows(sec, export_grant(grant_for(self.dd)), self.period, None, lang="en")
        keys = [c.key for c, _m in cols]
        self.assertNotIn("investor", keys)
        self.assertIn("property", keys)

    def test_every_pdf_column_header_fits_its_column(self):
        """Every dataset's default PDF columns, in both languages: each header fits its column whole
        (on up to three lines) — never cut with "…" and never running into the next column."""
        from apps.control import exports
        from apps.control.datasets import all_datasets
        from apps.reports import brand
        from apps.reports.doc_lang import doc_language
        bad = []
        for lang in ("en", "ar"):
            with doc_language(lang):
                for ds in all_datasets().values():
                    use = [c for c in ds.columns if c.default][:exports.PDF_MAX_COLS]
                    heads = [brand.tr(exports._header(c, lang)).upper() for c in use]
                    w = [exports._PDF_WEIGHT.get(c.type, 1.2) for c in use]
                    ws = brand.balance_widths(heads, [brand.CONTENT_W * x / sum(w) for x in w], 5)
                    self.assertAlmostEqual(sum(ws), brand.CONTENT_W, places=3)
                    for h, cw in zip(heads, ws):
                        if brand.width(h, "Helvetica-Bold", 5.4) <= cw - 10:
                            continue
                        lines, size = brand.head_lines(h, cw - 10)
                        if any(ln.endswith("…") or brand.width(ln, "Helvetica-Bold", size) > cw - 10 for ln in lines):
                            bad.append((lang, ds.key, h, lines))
        self.assertEqual(bad, [])

    def test_schedule_of_a_person_who_lost_access_stops(self):
        t = self._template(self.fin)
        s = ReportSchedule.objects.create(template=t, frequency="daily", file_format="csv", created_by=self.fin,
                                          next_run_at=timezone.now() - dt.timedelta(minutes=1))
        from apps.control.models import StaffRoleAssignment
        StaffRoleAssignment.objects.filter(user=self.fin).delete()
        schedules.fire_due()
        s.refresh_from_db()
        self.assertFalse(s.is_active)
        self.assertFalse(ControlJob.objects.filter(kind="scheduled_report").exists())

    def test_run_now_queues_jobs_without_moving_the_timetable(self):
        t = self._template()
        r = client(self.fin).post("/api/control/reports/schedules/", {"template": str(t.pk), "frequency": "weekly",
                                                                      "notify_users": [str(self.gm.pk)]}, format="json")
        sid = r.json()["id"]
        before = ReportSchedule.objects.get(pk=sid).next_run_at
        with mock.patch("apps.control.jobs._kick"):
            rn = client(self.fin).post(f"/api/control/reports/schedules/{sid}/run-now/", {}, format="json")
        self.assertEqual(rn.status_code, 201, rn.content)
        self.assertEqual(len(rn.json()["jobs"]), 2)
        self.assertEqual(ReportSchedule.objects.get(pk=sid).next_run_at, before)
        p = client(self.fin).patch(f"/api/control/reports/schedules/{sid}/", {"is_active": False}, format="json")
        self.assertFalse(p.json()["is_active"])
        self.assertEqual(client(self.fin).delete(f"/api/control/reports/schedules/{sid}/").status_code, 204)
