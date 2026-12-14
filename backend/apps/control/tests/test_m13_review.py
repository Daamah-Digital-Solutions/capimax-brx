"""M13 review (Reports centre): every file states what it holds (C5), a scheduled report is never
silent (C3), the month-end close is its own timetable, a report narrowed to one person stays with the
roles that may filter by a person, and the downloads centre shows each file's owner and a plain reason."""
import datetime as dt
import shutil
import tempfile
from decimal import Decimal

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import dashboard_file, jobs, reports, schedules
from apps.control.api.core import job_json
from apps.control.models import AuditLog, ControlJob, ReportSchedule, ReportTemplate
from apps.investments.models import Investment

from .helpers import investor, prop, staff

MEDIA = tempfile.mkdtemp(prefix="cc-m13-")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _content(resp):
    return b"".join(resp.streaming_content)


def _buy(p, u, amount):
    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False,
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class M13Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("m13p")
        cls.alice = investor("alice@ex.com")
        _buy(cls.p, cls.alice, "1000")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.today = timezone.localdate()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def _schedule(self, template, **kw):
        kw.setdefault("frequency", "monthly")
        kw.setdefault("file_format", "csv")
        kw.setdefault("created_by", self.fin)
        kw.setdefault("next_run_at", timezone.now() - dt.timedelta(minutes=1))
        return ReportSchedule.objects.create(template=template, **kw)


class FileHeaderTests(M13Base):
    def test_builder_template_file_states_its_filters_search_and_test_data(self):
        cfg = {"dataset": "installments", "filters": {"status": ["paid"], "overdue": True}, "q": "alice",
               "include_test": True}
        data, _, _ = reports.build_report_file(None, self.fin, "csv", "en", template_config=cfg, title="Arrears")
        text = data.decode("utf-8-sig")
        self.assertIn("Status: Paid", text)
        self.assertIn("Search: alice", text)
        self.assertIn("Includes test data", text)
        self.assertNotIn("Filters,None", text)
        ar = reports.build_report_file(None, self.fin, "csv", "ar", template_config=cfg)[0].decode("utf-8-sig")
        self.assertIn("تشمل بيانات الاختبار", ar)

    def test_report_section_filters_are_written_as_labels(self):
        r = reports.BY_CODE["R-60"]
        self.assertIn("Status = Paid", reports.options_text(r.sections, {"section_filters": {"0": {"status": ["paid"]}}}, "en"))

    def test_kpi_report_files_carry_every_header_line(self):
        for fmt in ("csv", "xlsx"):
            data, _, _ = reports.build_report_file(reports.BY_CODE["R-48"], self.fin, fmt, "en")
            if fmt == "xlsx":
                import io

                import openpyxl

                ws = openpyxl.load_workbook(io.BytesIO(data)).active
                text = " ".join(str(c) for row in ws.iter_rows(max_row=12, values_only=True) for c in row if c)
            else:
                text = data.decode("utf-8-sig")
            for label in ("Platform", "Report", "Period", "Filters", "Data", "Currencies", "Extracted by"):
                self.assertIn(label, text, (fmt, label))
            if fmt == "csv":   # the extraction date itself, in UTC — not only the "Extracted by" line
                self.assertRegex(text, r"(?m)^Extracted,\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC")
            self.assertIn("USD", text)

    def test_dashboard_files_state_filters_data_and_currencies(self):
        data, _, _ = dashboard_file.build_file("summary", self.fin, "csv", "en")
        text = data.decode("utf-8-sig")
        for line in ("Filters,None", "Live data only", "Amounts in USD"):
            self.assertIn(line, text)
        self.assertRegex(text, r"(?m)^Extracted,\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC")

    def test_library_validates_clean(self):
        self.assertEqual(reports.validate_library(), [])


class ScheduleTimetableTests(M13Base):
    def test_month_end_close_runs_at_midnight_and_monthly_at_seven(self):
        after = timezone.make_aware(dt.datetime(2026, 11, 15, 10, 0))
        me, mo = reports.next_run("month_end", after), reports.next_run("monthly", after)
        self.assertEqual((me.month, me.day, me.hour), (12, 1, 0))
        self.assertEqual((mo.month, mo.day, mo.hour), (12, 1, 7))
        # it reports on the month that just closed
        self.assertEqual(reports.schedule_period("month_end", me), {"from": "2026-11-01", "to": "2026-11-30"})

    def test_current_position_report_says_position_not_period(self):
        t = ReportTemplate.objects.create(name="Month-end arrears", library_code="R-18", config={}, owner=self.fin)
        s = self._schedule(t, frequency="month_end")
        js = client(self.fin).get(f"/api/control/reports/schedules/{s.pk}/").json()
        self.assertTrue(js["as_of"])
        mail.outbox.clear()
        schedules.fire_due(timezone.now())
        job = ControlJob.objects.get(kind="scheduled_report", requested_by=self.fin)
        done = jobs.run_job(job.pk)
        self.assertEqual(done.status, ControlJob.Status.DONE, done.error)
        self.assertTrue(done.result["as_of"])
        self.assertTrue(done.result["emailed"])
        self.assertIn("position as of", mail.outbox[0].body)
        self.assertNotIn("for 20", mail.outbox[0].body)

    def test_period_report_email_names_its_period(self):
        t = ReportTemplate.objects.create(name="Monthly sales", library_code="R-11", config={}, owner=self.fin)
        s = self._schedule(t)
        self.assertFalse(client(self.fin).get(f"/api/control/reports/schedules/{s.pk}/").json()["as_of"])
        mail.outbox.clear()
        schedules.fire_due(timezone.now())
        done = jobs.run_job(ControlJob.objects.get(kind="scheduled_report").pk)
        self.assertIsNone(done.result["as_of"])
        self.assertIn("Monthly sales for ", mail.outbox[0].body)


class ScheduleNoticeTests(M13Base):
    def _template(self):
        return ReportTemplate.objects.create(name="Monthly sales", library_code="R-11", config={}, owner=self.fin)

    def test_a_failed_scheduled_report_tells_its_recipient_and_shows_a_plain_reason(self):
        s = self._schedule(self._template())
        schedules.fire_due(timezone.now())
        job = ControlJob.objects.get(kind="scheduled_report")
        mail.outbox.clear()
        from unittest import mock

        with mock.patch("apps.control.reports.build_report_file", side_effect=RuntimeError("disk full")):
            done = jobs.run_job(job.pk)
        self.assertEqual(done.status, ControlJob.Status.FAILED)
        self.assertEqual([m.to[0] for m in mail.outbox], ["fin@ex.com"])
        self.assertIn("could not be prepared", mail.outbox[0].subject.lower() + mail.outbox[0].body.lower())
        self.assertIn("Traceback", ControlJob.objects.get(pk=job.pk).error)       # kept for the team
        shown = job_json(ControlJob.objects.get(pk=job.pk))["error"]
        self.assertEqual(shown, "disk full")                                       # one plain line on screen
        s.refresh_from_db()
        self.assertTrue(s.is_active)

    def test_a_worker_that_stopped_three_times_also_tells_the_recipient(self):
        self._schedule(self._template())
        schedules.fire_due(timezone.now())
        job = ControlJob.objects.get(kind="scheduled_report")
        old = timezone.now() - dt.timedelta(hours=1)
        ControlJob.objects.filter(pk=job.pk).update(status=ControlJob.Status.RUNNING, attempts=jobs.MAX_ATTEMPTS,
                                                    started_at=old, heartbeat_at=old)
        mail.outbox.clear()
        self.assertEqual(jobs.requeue_stuck(), 1)
        self.assertEqual(ControlJob.objects.get(pk=job.pk).status, ControlJob.Status.FAILED)
        self.assertEqual([m.to[0] for m in mail.outbox], ["fin@ex.com"])

    def test_a_superseded_run_sends_no_email(self):
        self._schedule(self._template())
        schedules.fire_due(timezone.now())
        job = ControlJob.objects.get(kind="scheduled_report")
        mail.outbox.clear()
        claimed = jobs._claim(job.pk)
        # meanwhile the job was presumed dead and handed to another run
        ControlJob.objects.filter(pk=job.pk).update(attempts=claimed.attempts + 1)
        jobs._execute(claimed)
        self.assertEqual(mail.outbox, [])

    def test_a_schedule_stopped_for_lost_access_is_announced_and_audited(self):
        s = self._schedule(self._template())
        from apps.control.models import StaffRoleAssignment

        StaffRoleAssignment.objects.filter(user=self.fin).update(is_active=False)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            schedules.fire_due(timezone.now())
        s.refresh_from_db()
        self.assertFalse(s.is_active)
        self.assertEqual(ControlJob.objects.filter(kind="scheduled_report").count(), 0)
        self.assertEqual(sorted(m.to[0] for m in mail.outbox), ["fin@ex.com", "gm@ex.com"])
        self.assertIn("paused", mail.outbox[0].subject.lower())
        self.assertTrue(AuditLog.objects.filter(target_type="control.reportschedule", target_id=str(s.pk)).exists())


class PartyScopeTests(M13Base):
    def test_a_template_narrowed_to_one_person_stays_with_roles_that_see_people(self):
        t = ReportTemplate.objects.create(name="Alice", library_code="R-11", is_shared=True, owner=self.gm,
                                          config={"scope": {"party": str(self.alice.pk)}})
        self.assertEqual(client(self.dd).post(f"/api/control/reports/templates/{t.pk}/run/", {}, format="json").status_code, 403)
        self.assertEqual(client(self.dd).post(f"/api/control/reports/templates/{t.pk}/export/", {"format": "csv"},
                                              format="json").status_code, 403)
        self.assertEqual(client(self.fin).post(f"/api/control/reports/templates/{t.pk}/run/", {}, format="json").status_code, 200)
        s = self._schedule(t, created_by=self.gm, recipients=["dd@ex.com", "fin@ex.com"])
        self.assertEqual(sorted(u.email for u in reports.recipients_of(s)), ["fin@ex.com", "gm@ex.com"])


class DownloadsTests(M13Base):
    def test_superuser_sees_own_files_unless_all_staff_is_asked(self):
        mine = jobs.enqueue("export", user=self.gm, title="mine", params={})
        theirs = jobs.enqueue("export", user=self.fin, title="theirs", params={})
        own = {j["id"] for j in client(self.gm).get("/api/control/jobs/").json()}
        self.assertEqual(own, {str(mine.pk)})
        every = {j["id"] for j in client(self.gm).get("/api/control/jobs/?all=1").json()}
        self.assertTrue({str(mine.pk), str(theirs.pk)} <= every)
        self.assertEqual({j["id"] for j in client(self.fin).get("/api/control/jobs/?all=1").json()}, {str(theirs.pk)})

    def test_selection_over_the_limit_is_refused_not_silently_cut(self):
        from apps.control.datasets import base as ds_base

        ids = [str(i) for i in range(ds_base.MAX_IDS + 1)]
        r = client(self.fin).post("/api/control/datasets/purchases/export/", {"format": "csv", "ids": ids}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        self.assertEqual(ControlJob.objects.filter(kind="export").count(), 0)
        ok = client(self.fin).post("/api/control/datasets/purchases/export/", {"format": "csv", "ids": ids[:3]}, format="json")
        self.assertEqual(ok.status_code, 201, ok.content)


class ReviewRoundOneTests(M13Base):
    """Independent review, round 1."""

    def test_kpi_report_schedule_reports_on_its_period(self):
        t = ReportTemplate.objects.create(name="Executive", library_code="R-48", config={}, owner=self.fin)
        self.assertFalse(reports.template_now_only(t))
        s = self._schedule(t)
        self.assertFalse(client(self.fin).get(f"/api/control/reports/schedules/{s.pk}/").json()["as_of"])
        schedules.fire_due(timezone.now())
        mail.outbox.clear()
        done = jobs.run_job(ControlJob.objects.get(kind="scheduled_report").pk)
        self.assertEqual(done.status, ControlJob.Status.DONE, done.error)
        self.assertIsNone(done.result["as_of"])
        self.assertIn("Executive for ", mail.outbox[0].body)

    def test_builder_template_without_dates_reads_the_position_everywhere(self):
        from apps.control.datasets import base as ds_base

        undated = next(d for d in ("platform_accounts", "insurance", "construction_milestones") if not ds_base.get(d).date_field)
        t = ReportTemplate.objects.create(name="Undated", config={"dataset": undated}, owner=self.fin)
        self.assertTrue(reports.template_now_only(t))
        s = self._schedule(t)
        self.assertTrue(client(self.fin).get(f"/api/control/reports/schedules/{s.pk}/").json()["as_of"])
        schedules.fire_due(timezone.now())
        mail.outbox.clear()
        done = jobs.run_job(ControlJob.objects.get(kind="scheduled_report").pk)
        self.assertTrue(done.result["as_of"])
        self.assertIn("position as of", mail.outbox[0].body)
        self.assertIn("current position", done.file.open("rb").read().decode("utf-8-sig"))
        dated = ReportTemplate.objects.create(name="Dated", config={"dataset": "installments"}, owner=self.fin)
        self.assertFalse(reports.template_now_only(dated))

    def test_someone_elses_search_is_masked_for_a_role_that_does_not_see_people(self):
        from apps.control.permissions import grant_for

        cfg = {"dataset": "installments", "q": "alice@ex.com"}
        dd_file = reports.build_report_file(None, self.dd, "csv", "en", template_config=cfg)[0].decode("utf-8-sig")
        self.assertNotIn("alice@ex.com", dd_file)
        self.assertIn("Search: •••", dd_file)
        self.assertIn("Search: alice@ex.com", reports.build_report_file(None, self.fin, "csv", "en", template_config=cfg)[0].decode("utf-8-sig"))
        t = ReportTemplate.objects.create(name="Alice search", config=cfg, owner=self.gm, is_shared=True)
        rows = client(self.dd).get("/api/control/reports/templates/").json()
        row = next(x for x in (rows if isinstance(rows, list) else rows.get("templates", [])) if x["id"] == str(t.pk))
        self.assertNotIn("q", row["config"])          # left out — never a fake value that would be searched or saved
        self.assertTrue(row["q_masked"])
        own = next(x for x in client(self.gm).get("/api/control/reports/templates/").json() if x["id"] == str(t.pk))
        self.assertEqual((own["config"]["q"], own["q_masked"]), ("alice@ex.com", False))
        self.assertIsNotNone(grant_for(self.dd))

    def test_failed_job_reason_is_translated_without_its_class_name(self):
        from apps.control.datasets.base import LANG

        job = jobs.enqueue("export", user=self.fin, title="x", params={})
        ControlJob.objects.filter(pk=job.pk).update(
            status=ControlJob.Status.FAILED, error="ExportError: Your role cannot download data.\nTraceback ...")
        token = LANG.set("ar")
        try:
            self.assertEqual(job_json(ControlJob.objects.get(pk=job.pk))["error"], "صلاحيات دورك لا تسمح بتنزيل البيانات.")
        finally:
            LANG.reset(token)
        self.assertEqual(job_json(ControlJob.objects.get(pk=job.pk))["error"], "Your role cannot download data.")

    def test_person_narrowed_template_cannot_be_scheduled_for_or_to_a_role_that_does_not_see_people(self):
        t = ReportTemplate.objects.create(name="Alice", library_code="R-11", is_shared=True, owner=self.gm,
                                          config={"scope": {"party": str(self.alice.pk)}})
        url = "/api/control/reports/schedules/"
        r = client(self.dd).post(url, {"template": str(t.pk), "frequency": "monthly"}, format="json")
        self.assertEqual(r.status_code, 403, r.content)
        r = client(self.gm).post(url, {"template": str(t.pk), "frequency": "monthly", "recipients": ["dd@ex.com"]}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        r = client(self.gm).post(url, {"template": str(t.pk), "frequency": "monthly", "recipients": ["fin@ex.com"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        # the person's id is not shown to a role that does not see people
        rows = client(self.dd).get("/api/control/reports/templates/").json()
        row = next(x for x in (rows if isinstance(rows, list) else rows.get("templates", [])) if x["id"] == str(t.pk))
        self.assertEqual(row["config"]["scope"]["party"], "•••")

    def test_failure_and_pause_notices_lead_where_the_reader_can_go(self):
        from apps.core.event_emails import EVENT_EMAIL_COPY, EVENT_EMAIL_COPY_AR

        for copy in (EVENT_EMAIL_COPY, EVENT_EMAIL_COPY_AR):
            self.assertEqual(copy["control_report_failed"]["cta_path"], "/control/downloads")
        t = ReportTemplate.objects.create(name="Orphan", library_code="R-11", config={}, owner=self.fin)
        s = self._schedule(t, created_by=None)
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            schedules.fire_due(timezone.now())
        s.refresh_from_db()
        self.assertFalse(s.is_active)
        self.assertIn("a former staff member", mail.outbox[0].body)
        self.assertNotIn("set up by —", mail.outbox[0].body)

    def test_approving_a_saved_template_freezes_its_own_scope(self):
        other = prop("m13other")
        t = ReportTemplate.objects.create(name="Sales — one property", library_code="R-11", owner=self.gm,
                                          config={"scope": {"property": str(self.p.pk)}})
        r = client(self.gm).post("/api/control/history/approved/", {"template": str(t.pk)}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        from apps.control.models import ApprovedReport

        a = ApprovedReport.objects.latest("approved_at")
        self.assertEqual(a.config["options"]["scope"], {"property": str(self.p.pk)})
        self.assertIsNotNone(other)

    def test_approver_cannot_approve_someone_elses_private_template(self):
        t = ReportTemplate.objects.create(name="Private", library_code="R-11", owner=self.gm, is_shared=False, config={})
        r = client(self.fin).post("/api/control/history/approved/", {"template": str(t.pk)}, format="json")
        self.assertEqual(r.status_code, 404, r.content)

    def test_drill_down_file_names_its_chart_segment_check_and_selection(self):
        from apps.control.datasets import base as ds_base
        from apps.control.exports import describe

        ds = ds_base.get("purchases")
        col = next(c for c in ds.columns if c.key == "status")
        meta = dict(describe(ds, {"where": {"status": "completed"}, "ids": ["a", "b"],
                                  "filters": {"status": ["completed"]}}, "en"))
        self.assertIn(f"{col.en} = ", meta["Filters"])
        self.assertIn("Selected rows: 2 (only those that also match the filters)", meta["Filters"])
        from apps.control import quality

        chk = next(c for c in quality.CHECKS if c.dataset == "purchases")
        self.assertIn(chk.en, dict(describe(ds, {"dq": chk.code}, "en"))["Filters"])
        self.assertEqual(dict(describe(ds, {"ids": ["a"]}, "en"))["Filters"], "Selected rows: 1")


class ReviewRoundTwoTests(M13Base):
    """Independent review, round 2."""

    def _search_template(self):
        return ReportTemplate.objects.create(name="Alice search", owner=self.gm, is_shared=True,
                                             config={"dataset": "purchases", "q": "alice@ex.com"})

    def test_a_saved_search_is_applied_but_never_sent_back_to_a_role_that_does_not_see_people(self):
        t = self._search_template()
        dd = client(self.dd).post(f"/api/control/reports/templates/{t.pk}/run/", {}, format="json").json()["sections"][0]
        self.assertNotIn("q", dd["params"])
        self.assertTrue(dd["q_masked"])
        fin = client(self.fin).post(f"/api/control/reports/templates/{t.pk}/run/", {}, format="json").json()["sections"][0]
        self.assertEqual(fin["params"]["q"], "alice@ex.com")
        self.assertNotIn("q_masked", fin)
        r = client(self.dd).post(f"/api/control/reports/templates/{t.pk}/export/", {"format": "csv"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertNotIn("template_config", r.json()["params"])
        self.assertNotIn("alice@ex.com", str(client(self.dd).get("/api/control/jobs/").json()))
        self.assertIn("template_config", ControlJob.objects.get(pk=r.json()["id"]).params)   # still built with it

    def test_approver_options_narrow_a_template_never_replace_it(self):
        from apps.control.history import narrowed_options

        base = {"scope": {"property": "P"}, "section_filters": {"0": {"status": ["paid"]}}}
        out = narrowed_options(base, {"scope": {"country": "AE"}, "section_filters": {"1": {"x": [1]}, "0": {"y": [2]}}})
        self.assertEqual(out["scope"], {"property": "P", "country": "AE"})
        self.assertEqual(out["section_filters"], {"0": {"status": ["paid"], "y": [2]}, "1": {"x": [1]}})
        self.assertEqual(narrowed_options(base, {"scope": {}, "section_filters": {}}), base)
        self.assertEqual(narrowed_options(base, {"only": [1]})["only"], [1])

    def test_a_chart_bar_reads_as_on_screen(self):
        from apps.control.datasets import base as ds_base
        from apps.control.exports import describe

        ds = ds_base.get("purchases")
        f = dict(describe(ds, {"where": {"period:month": "2026-11-01T00:00:00Z"}}, "en"))["Filters"]
        self.assertEqual(f, "Chart bar (month): 2026-11-01")
        self.assertIn("شريحة الرسم (الشهر)", dict(describe(ds, {"where": {"period:month": "2026-11-01"}}, "ar"))["الفلاتر"])
        self.assertIn("no date", dict(describe(ds, {"where": {"period:month": None}}, "en"))["Filters"])
        self.assertTrue(dict(describe(ds, {"where": {"status": None}}, "en"))["Filters"].endswith("= (none)"))
        from apps.control.permissions import grant_for

        personal = next(c for c in ds.columns if c.cap == "personal")
        g = grant_for(self.dd)
        self.assertNotEqual(g.column_mode("personal"), "raw")
        hidden = dict(describe(ds, {"where": {personal.key: "x"}}, "en", g))["Filters"]
        self.assertEqual(hidden, "Chart bar: a hidden column")

    def test_failure_reason_drops_any_class_name_and_is_never_empty(self):
        job = jobs.enqueue("export", user=self.fin, title="x", params={})
        for raw, shown in (("DoesNotExist: ReportSchedule matching query does not exist.\nTraceback",
                            "ReportSchedule matching query does not exist."),
                           ("AssertionError: \nTraceback", "The file could not be prepared."),
                           ("OSError: disk full", "disk full"),
                           ("\nStopped: the worker stopped responding three times.",
                            "Stopped: the worker stopped responding three times.")):
            ControlJob.objects.filter(pk=job.pk).update(status=ControlJob.Status.FAILED, error=raw)
            self.assertEqual(job_json(ControlJob.objects.get(pk=job.pk))["error"], shown, raw)

    def test_moving_a_schedule_to_a_person_narrowed_template_checks_who_is_on_it(self):
        plain = ReportTemplate.objects.create(name="Plain", library_code="R-11", config={}, owner=self.gm)
        narrowed = ReportTemplate.objects.create(name="Alice", library_code="R-11", is_shared=True, owner=self.gm,
                                                 config={"scope": {"party": str(self.alice.pk)}})
        s = self._schedule(plain, created_by=self.gm, recipients=["dd@ex.com"])
        r = client(self.gm).patch(f"/api/control/reports/schedules/{s.pk}/", {"template": str(narrowed.pk)}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        s.recipients = ["fin@ex.com"]
        s.save(update_fields=["recipients"])
        s.notify_users.set([self.dd])
        r = client(self.gm).patch(f"/api/control/reports/schedules/{s.pk}/", {"template": str(narrowed.pk)}, format="json")
        self.assertEqual(r.status_code, 400, r.content)
        s.notify_users.clear()
        r = client(self.gm).patch(f"/api/control/reports/schedules/{s.pk}/", {"template": str(narrowed.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_email_position_time_is_the_files_own(self):
        from unittest import mock

        t = ReportTemplate.objects.create(name="Arrears", library_code="R-18", config={}, owner=self.fin)
        self._schedule(t)
        schedules.fire_due(timezone.now())
        times = iter([timezone.make_aware(dt.datetime(2026, 12, 1, 0, 0, 59)),
                      timezone.make_aware(dt.datetime(2026, 12, 1, 0, 1, 30))] * 20)
        with mock.patch("apps.control.reports.timezone.localtime", side_effect=lambda *a: next(times)):
            done = jobs.run_job(ControlJob.objects.get(kind="scheduled_report").pk)
        self.assertEqual(done.status, ControlJob.Status.DONE, done.error)
        text = done.file.open("rb").read().decode("utf-8-sig")
        self.assertIn(done.result["as_of"], text)
        self.assertIn(f"Extracted,{done.result['as_of']}", text)
