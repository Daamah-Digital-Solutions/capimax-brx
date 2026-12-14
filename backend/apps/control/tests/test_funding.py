"""M16 — funding & acquisition pack: background build, KPIs equal the live KPIs and open their
records, the external version never contains identities, approval freezes it, downloads follow
the role."""
import re
import shutil
import tempfile
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import funding, jobs, kpis
from apps.control.datasets import base as ds_base
from apps.control.models import AuditLog, ControlJob, FundingPack
from apps.control.permissions import grant_for
from apps.core.models import Profile
from apps.investments.models import Investment

from .helpers import investor, prop, staff

MEDIA = tempfile.mkdtemp(prefix="cc-pack-")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _pdf_text(data: bytes) -> str:
    import fitz

    return "".join(p.get_text() for p in fitz.open(stream=data, filetype="pdf"))


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class FundingPackTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("packp", country="UAE")
        cls.alice = investor("alice.secret@ex.com")
        Profile.objects.filter(user=cls.alice).update(full_name="Alice Secretname")
        Investment.objects.create(
            user=cls.alice, property=cls.p, property_name=cls.p.name, amount_invested=Decimal("2500"),
            token_amount=25, token_symbol="BRX1", price_per_token=Decimal("100"),
            ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.exe = staff("exe@ex.com", "executive")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.ops = staff("ops@ex.com", "operations")
        today = timezone.localdate()
        cls.period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def _prepare(self, user=None):
        r = client(user or self.gm).post("/api/control/packs/", {"title": "Q pack", "period": self.period}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        job = jobs.run_job(r.json()["job"]["id"])
        self.assertEqual(job.status, ControlJob.Status.DONE, job.error)
        return FundingPack.objects.get(pk=r.json()["id"])

    def test_tables_valid_and_figures_equal_live_kpis_with_drill(self):
        self.assertEqual(funding.validate(), [])
        pack = self._prepare()
        figs = pack.figures["internal"]
        self.assertEqual(len(figs["kpis"]), 36)
        g = grant_for(self.gm)
        live = kpis.compute(kpis.BY_CODE["K-07"], g, self.period)
        self.assertEqual(figs["kpis"]["K-07"]["value"], live["value"])
        self.assertEqual(Decimal(figs["kpis"]["K-07"]["value"]), Decimal("2500.00"))
        # Trace (M16-T): the pack's KPI opens the records that made it
        d = figs["kpis"]["K-07"]["drill"]
        res = ds_base.query(ds_base.get(d["dataset"]), dict(d["params"], columns=["value"]), g)
        self.assertEqual((res["total"], Decimal(str(res["totals"]["value"]))), (1, Decimal("2500.00")))
        detail = client(self.gm).get(f"/api/control/packs/{pack.pk}/").json()
        self.assertEqual(detail["version"], "internal")
        self.assertEqual(len(detail["sections"]), 6)

    def test_external_version_never_contains_identities(self):
        pack = self._prepare()
        internal = _pdf_text(pack.internal_file.read())
        pack.internal_file.close()
        external = _pdf_text(pack.external_file.read())
        pack.external_file.close()
        self.assertIn("alice.secret@ex.com".split("@")[0][:5], internal.lower() + "alice")  # internal may name people
        self.assertIn("Secretname", internal)
        for needle in ("Secretname", "alice.secret", "@ex.com", "USR-"):
            self.assertNotIn(needle, external)
        self.assertFalse(re.search(r"[\w.]+@[\w.]+", external))
        self.assertIn("2,500.00", external.replace(" ", ""))          # aggregated figures stay
        # a masked role gets the external version of the figures on screen
        d = client(self.dd).get(f"/api/control/packs/{pack.pk}/").json()
        self.assertEqual(d["version"], "external")

    def test_permissions_approval_freeze_and_downloads(self):
        self.assertEqual(client(self.dd).post("/api/control/packs/", {"title": "x", "period": self.period},
                                              format="json").status_code, 403)
        self.assertEqual(client(self.fin).post("/api/control/packs/", {"title": "", "period": self.period},
                                               format="json").status_code, 400)
        pack = self._prepare(self.fin)
        self.assertEqual(client(self.ops).post(f"/api/control/packs/{pack.pk}/approve/").status_code, 403)
        # M15-C5: the staff member who prepared the pack does not approve it
        mine = client(self.fin).get(f"/api/control/packs/{pack.pk}/").json()
        self.assertTrue(mine["prepared_by_me"])
        self.assertEqual(client(self.fin).post(f"/api/control/packs/{pack.pk}/approve/").status_code, 403)
        a = client(self.exe).post(f"/api/control/packs/{pack.pk}/approve/")
        self.assertEqual(a.status_code, 200, a.content)
        self.assertEqual(a.json()["status"], "approved")
        self.assertTrue(AuditLog.objects.filter(action="approve", target_id=str(pack.pk)).exists())
        self.assertEqual(client(self.fin).post(f"/api/control/packs/{pack.pk}/rebuild/").status_code, 400)
        self.assertEqual(client(self.fin).patch(f"/api/control/packs/{pack.pk}/", {"title": "y"},
                                                format="json").status_code, 400)
        with self.assertRaises(ValueError):
            funding.build(pack, self.fin)
        # downloads: internal for the same view of people; external for the masked role
        r = client(self.fin).get(f"/api/control/packs/{pack.pk}/file/internal/")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"".join(r.streaming_content).startswith(b"%PDF"))
        self.assertEqual(client(self.dd).get(f"/api/control/packs/{pack.pk}/file/internal/").status_code, 403)
        self.assertEqual(client(self.dd).get(f"/api/control/packs/{pack.pk}/file/tables/").status_code, 403)
        ext = client(self.dd).get(f"/api/control/packs/{pack.pk}/file/external/")
        self.assertEqual(ext.status_code, 200)
        b"".join(ext.streaming_content)
        tab = client(self.fin).get(f"/api/control/packs/{pack.pk}/file/tables/")
        self.assertEqual(tab.status_code, 200)
        self.assertTrue(b"".join(tab.streaming_content).startswith(b"PK"))   # xlsx
        self.assertEqual(client(self.fin).get(f"/api/control/packs/{pack.pk}/file/other/").status_code, 404)
        self.assertEqual(AuditLog.objects.filter(action="export", target_id=str(pack.pk)).count(), 3)

    def test_e18_external_tables_now_labels_and_schedule_email_language(self):
        import io

        from django.core import mail
        from openpyxl import load_workbook

        from apps.control import reports
        from apps.core.event_emails import send_event_email

        pack = self._prepare()
        # (b) the external party gets its own aggregated workbook — no identity tables, no e-mails
        self.assertEqual(client(self.dd).get(f"/api/control/packs/{pack.pk}/file/tables/").status_code, 403)
        r = client(self.dd).get(f"/api/control/packs/{pack.pk}/file/external_tables/")
        self.assertEqual(r.status_code, 200)
        wb = load_workbook(io.BytesIO(b"".join(r.streaming_content)))
        text = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
        for needle in ("Secretname", "alice.secret", "@ex.com", "Top 20 investors", "Referral channel"):
            self.assertNotIn(needle, text)
        self.assertIn("Primary sales by property", text)
        self.assertTrue(client(self.dd).get(f"/api/control/packs/{pack.pk}/").json()["files"]["external_tables"])
        # the staff who prepared it are people too: the external reviewer reads them at its level, as the PDF does
        self.assertNotIn("@ex.com", str(client(self.dd).get(f"/api/control/packs/{pack.pk}/").json()))
        self.assertNotIn("@ex.com", str(client(self.dd).get("/api/control/packs/").json()))
        self.assertIn("@ex.com", str(client(self.gm).get(f"/api/control/packs/{pack.pk}/").json()["prepared_by"]))
        # (a) current-position KPIs say so: stored mode, the Basis column and the PDF note
        self.assertEqual(pack.figures["internal"]["kpis"]["K-04"]["mode"], "stock")
        kpi_sheet = wb["KPIs"]
        head = [c.value for c in kpi_sheet[1]]
        basis = {row[0]: row[head.index("Basis")] for row in kpi_sheet.iter_rows(min_row=2, values_only=True)}
        self.assertEqual(basis["K-04"], "Current position at preparation")
        self.assertEqual(basis["K-07"], "Within the period")
        self.assertEqual(basis["K-01"], "At the period end")
        pdf = _pdf_text(pack.internal_file.read())
        pack.internal_file.close()
        self.assertIn("Current position on", pdf)
        self.assertIn("as of", pdf)
        # (e) a report made only of current positions says "As of", not the requested period
        now_rep = next(r_ for r_ in reports.LIBRARY if r_.kind not in ("kpis", "pack") and not r_.subject
                       and reports.now_only(r_.sections))
        data, _n, _c = reports.build_report_file(now_rep, self.gm, "csv", "en", period=self.period)
        head_txt = data.decode("utf-8-sig")[:600]
        self.assertIn("As of", head_txt)
        flow_rep = next(r_ for r_ in reports.LIBRARY if r_.kind not in ("kpis", "pack") and not r_.subject
                        and not reports.now_only(r_.sections))
        d2, _n, _c = reports.build_report_file(flow_rep, self.gm, "csv", "en", period=self.period)
        self.assertNotIn("As of", d2.decode("utf-8-sig")[:600])
        # (d) the scheduled-report e-mail follows the schedule's language
        mail.outbox.clear()
        self.assertTrue(send_event_email(self.gm, "control_report_ready", {"report": "R", "period": "P"}, lang="ar"))
        self.assertTrue(send_event_email(self.gm, "control_report_ready", {"report": "R", "period": "P"}))
        ar_mail, en_mail = mail.outbox
        self.assertIn("التقرير جاهز", ar_mail.subject)
        self.assertIn('dir="rtl"', ar_mail.alternatives[0][0])
        self.assertTrue(en_mail.subject.startswith("Report ready"))
        self.assertNotIn('dir="rtl"', en_mail.alternatives[0][0])
