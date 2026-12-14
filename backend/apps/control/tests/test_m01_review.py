"""M01 review — the executive dashboard against the proposal (p. 6): what the screens hold and what their
files print."""
import datetime as dt
from decimal import Decimal

import fitz
from django.test import TestCase
from django.utils import timezone

from apps.control import dashboard, dashboard_file, reports
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.properties.models import Property

from .helpers import investor, prop, staff


def _text(data: bytes) -> str:
    return " ".join("".join(p.get_text() for p in fitz.open(stream=data, filetype="pdf")).split())


class ExecutiveDashboardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm01@ex.com", superuser=True)
        cls.p = prop("m01p", country="UAE")
        Property.objects.filter(pk=cls.p.pk).update(name_ar="برج الاختبار")
        cls.buyer = investor("buyer01@ex.com")
        Investment.objects.create(
            user=cls.buyer, property=cls.p, property_name=cls.p.name, amount_invested=Decimal("2500"),
            token_amount=25, token_symbol="M01", price_per_token=Decimal("100"),
            ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")

    def setUp(self):
        self.grant = grant_for(self.gm)

    def test_the_summary_holds_contracted_and_offering_value_and_outstanding_installments(self):
        codes = dashboard.SCREENS["summary"][3]
        for c in ("K-11", "K-12", "K-14", "K-15", "K-07", "K-13", "K-19", "K-25"):
            self.assertIn(c, codes)
        d = dashboard.build("summary", self.grant, None, "previous")
        self.assertEqual({k["code"] for k in d["kpis"]}, set(codes))
        self.assertTrue(d["counts"])

    def test_geography_shows_sales_by_property_country_and_by_investor_residence(self):
        d = dashboard.build("geography", self.grant, None, "previous")
        keys = [c["key"] for c in d["charts"]]
        self.assertIn("sales_by_property_country", keys)
        self.assertIn("sales_by_residence", keys)

    def test_a_chart_by_property_name_reads_in_arabic(self):
        ds_base._PROPERTY_NAMES["at"] = 0            # the Arabic names are read again (cached for a minute)
        res = ds_base.group(ds_base.get("properties"), {"group_by": ["name"]}, self.grant)
        labels = res.get("labels", {}).get("name", {})
        self.assertEqual(labels.get(self.p.name), [self.p.name, "برج الاختبار"])

    def test_the_screen_pdf_prints_whole_indicator_names_and_says_unavailable(self):
        # a past month with no closing snapshot: K-05 cannot be computed
        today = timezone.localdate()
        last = today.replace(day=1) - dt.timedelta(days=1)
        period = {"from": last.replace(day=1).isoformat(), "to": last.isoformat()}
        data, _name, _n = dashboard_file.build_file("summary", self.gm, "pdf", "en", period)
        text = _text(data)
        self.assertIn("Active investors in period", text)
        self.assertNotIn("Active investors in…", text)
        self.assertIn("Unavailable", text)
        self.assertIn("No closing snapshot", text)
        self.assertIn("Value of contracted properties", text)

    def test_the_monthly_executive_report_formats_figures_like_every_file(self):
        today = timezone.localdate()
        period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        data, _name, _n = reports._kpi_pdf_or_xlsx(reports.BY_CODE["R-48"], grant_for(self.gm), period, "pdf",
                                                   "en", self.gm)
        text = _text(data if isinstance(data, bytes) else data[0])
        self.assertIn("2,500.00 USD", text)
        self.assertNotIn("2500.00 USD", text)


class CompareInTheFileTests(TestCase):
    """M01-C3: any period compared with any other — on the screen and in the file it exports."""

    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm01c@ex.com", superuser=True)
        cls.p = prop("m01c")
        cls.buyer = investor("buyer01c@ex.com")
        Investment.objects.create(
            user=cls.buyer, property=cls.p, property_name=cls.p.name, amount_invested=Decimal("700"),
            token_amount=7, token_symbol="M1C", price_per_token=Decimal("100"),
            ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")

    def test_the_screen_compares_with_any_chosen_period(self):
        today = timezone.localdate()
        period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        other = {"from": "2025-01-01", "to": "2025-12-31"}
        d = dashboard.build("summary", grant_for(self.gm), period, other)
        k07 = next(k for k in d["kpis"] if k["code"] == "K-07")
        self.assertEqual(k07["compare"]["period"], other)

    def test_the_file_compares_with_what_the_screen_compared_with(self):
        today = timezone.localdate()
        period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "en", period,
                                                 compare={"from": "2025-01-01", "to": "2025-12-31"})
        text = data.decode("utf-8-sig")
        self.assertIn("Compared with", text)
        self.assertIn("Compared period", text)
        self.assertIn("2025", text.split("Compared with", 1)[1].split("\n", 1)[0])
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "en", period, compare=None)
        text = data.decode("utf-8-sig")
        self.assertIn("No comparison", text)
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "en", period)
        self.assertIn("Previous period", data.decode("utf-8-sig"))

    def test_the_export_request_carries_the_comparison(self):
        from rest_framework.test import APIClient

        from apps.control.models import ControlJob

        c = APIClient()
        c.force_authenticate(self.gm)
        url = "/api/control/dashboard/summary/export/"
        r = c.post(url, {"file_format": "csv", "compare": {"from": "2025-01-01", "to": "2025-01-31"}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        job = ControlJob.objects.get(pk=r.json()["id"])
        self.assertEqual(job.params["compare"], {"from": "2025-01-01", "to": "2025-01-31"})
        r = c.post(url, {"file_format": "csv", "compare": "none"}, format="json")
        self.assertIsNone(ControlJob.objects.get(pk=r.json()["id"]).params["compare"])
        r = c.post(url, {"file_format": "csv"}, format="json")
        self.assertEqual(ControlJob.objects.get(pk=r.json()["id"]).params["compare"], "previous")
        self.assertEqual(c.post(url, {"file_format": "csv", "compare": "x"}, format="json").status_code, 400)


class ReviewFixesTests(TestCase):
    """The independent review of M01: the approved summary, unavailable figures in every file, the
    comparison in an approved screen and bad comparisons refused."""

    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm01r@ex.com", superuser=True)

    def _last_month(self):
        today = timezone.localdate()
        last = today.replace(day=1) - dt.timedelta(days=1)
        return {"from": last.replace(day=1).isoformat(), "to": last.isoformat()}

    def test_the_approved_summary_holds_every_figure_of_the_summary_screen_it_approves(self):
        r48 = set(reports.BY_CODE["R-48"].kpi_codes)
        for c in ("K-11", "K-12", "K-14", "K-15", "K-07", "K-13", "K-19", "K-25", "K-01", "K-04", "K-05"):
            self.assertIn(c, r48)

    def test_the_monthly_report_in_excel_and_csv_says_unavailable_with_its_reason(self):
        import io as _io

        from openpyxl import load_workbook

        period = self._last_month()          # no closing snapshot: K-05 cannot be computed
        data, _n, _r = reports._kpi_pdf_or_xlsx(reports.BY_CODE["R-48"], grant_for(self.gm), period, "csv", "en",
                                                self.gm)
        row = next(r for r in data.decode("utf-8-sig").splitlines() if r.startswith("K-05,"))
        self.assertIn("Unavailable — No closing snapshot", row)
        self.assertIn("count", row)                      # the unit in words, never the code
        data, _n, _r = reports._kpi_pdf_or_xlsx(reports.BY_CODE["R-48"], grant_for(self.gm), period, "xlsx", "ar",
                                                self.gm)
        ws = load_workbook(_io.BytesIO(data)).active
        k05 = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "K-05")
        self.assertTrue(str(k05[2]).startswith("غير متاح — "))
        k07 = next(r for r in ws.iter_rows(values_only=True) if r and r[0] == "K-07")
        self.assertEqual(k07[3], "دولار")

    def test_an_unavailable_compared_figure_says_so(self):
        today = timezone.localdate()
        period = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "en", period)
        row = next(r for r in data.decode("utf-8-sig").splitlines() if r.startswith("K-05,"))
        self.assertIn("Unavailable", row)               # last month's end has no closing snapshot

    def test_no_comparison_heads_its_column_so(self):
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "ar", None, compare=None)
        text = data.decode("utf-8-sig")
        self.assertIn("بلا مقارنة", text.split("الرمز", 1)[1].split("\n", 1)[0])
        data, _n, _r = dashboard_file.build_file("summary", self.gm, "csv", "ar", None,
                                                 compare={"from": "2025-01-01", "to": "2025-01-31"})
        text = data.decode("utf-8-sig")
        self.assertIn("فترة المقارنة", text)
        self.assertIn("مقارنة بـ", text)

    def test_a_bad_comparison_is_refused_on_export_and_approval(self):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(self.gm)
        r = c.post("/api/control/dashboard/sales/export/", {"file_format": "csv", "compare": {"from": "2025-13-01"}},
                   format="json")
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/control/history/approved/", {"dashboard": "sales", "compare": {"from": "2025-13-01"}},
                   format="json")
        self.assertEqual(r.status_code, 400)

    def test_an_approved_screen_compares_with_what_the_screen_compared_with(self):
        import fitz as _fitz

        from apps.control import history

        other = {"from": "2025-01-01", "to": "2025-01-31"}
        a = history.approve(user=self.gm, grant=grant_for(self.gm), dashboard="sales", period=None, lang="en",
                            compare=other)
        self.assertEqual(a.config["compare"], other)
        text = " ".join("".join(p.get_text() for p in _fitz.open(a.file.path)).split())
        self.assertIn("COMPARED WITH 2025-01-01 → 2025-01-31", text)      # summary labels are uppercased
        self.assertNotIn("PREVIOUS PERIOD", text)
