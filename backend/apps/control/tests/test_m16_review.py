"""M16 review — the funding & acquisition pack against the proposal (p. 15): what each version says, in both
languages, and what an approved pack keeps."""
import datetime as dt
import io
import shutil
import tempfile
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.control import funding, reports
from apps.control.models import ArchivedDocument, FundingPack
from apps.investments.models import Investment

from .helpers import investor, prop, staff


def _api(user):
    from rest_framework.test import APIClient

    c = APIClient()
    c.force_authenticate(user)
    return c

MEDIA = tempfile.mkdtemp(prefix="cc-m16-")


def _pdf_text(field) -> str:
    import fitz

    return "".join(p.get_text() for p in fitz.open(field.path))


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class PackContentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm16@ex.com", superuser=True)
        cls.exe = staff("exe16@ex.com", "executive")
        cls.dd = staff("dd16@ex.com", "external_dd")
        p = prop("pack16", country="UAE")
        cls.nameless = investor("a-very-long-investor-address-16@example.com")   # never gave a name
        Investment.objects.create(
            user=cls.nameless, property=p, property_name=p.name, amount_invested=Decimal("300"), token_amount=3,
            token_symbol="BRX16", price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
            payment_method="card", payment_status="completed")
        ArchivedDocument.objects.create(party_type="investor", party_user=cls.nameless, document_type="broker_license",
                                        archive_status="archived", origin="sumsub", origin_id="m16-doc",
                                        archived_at=timezone.now())
        # a past quarter: no closing snapshot holds its end, so K-05 cannot be computed
        cls.pack = FundingPack.objects.create(title="Q3 test pack", period_start=dt.date(2026, 7, 1),
                                              period_end=dt.date(2026, 9, 30), prepared_by=cls.gm)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def _build(self, lang="en"):
        funding.build(self.pack, self.gm, lang)
        self.pack.refresh_from_db()
        return self.pack

    def test_a_figure_that_cannot_be_computed_says_so_with_its_reason_in_every_file(self):
        pack = self._build()
        k05 = pack.figures["internal"]["kpis"]["K-05"]
        self.assertIsNone(k05["value"])
        self.assertTrue(k05["unavailable_en"])
        text = _pdf_text(pack.internal_file)
        self.assertIn("Unavailable †", text)
        self.assertIn("† K-05: " + k05["unavailable_en"][:30], text)
        self.assertIn("a true zero is shown as 0", text)
        from openpyxl import load_workbook

        ws = load_workbook(pack.tables_file.path)["KPIs"]
        rows = {r[0]: r for r in ws.iter_rows(min_row=2, values_only=True)}
        self.assertTrue(str(rows["K-05"][2]).startswith("Unavailable — "))
        # figures are numbers Excel adds up, units are words
        self.assertIsInstance(rows["K-01"][2], int)
        self.assertEqual(rows["K-01"][3], "Count")
        self.assertEqual(rows["K-07"][3], "USD")

    def test_definitions_print_whole_and_the_pack_keeps_the_ones_it_was_built_with(self):
        pack = self._build()
        text = " ".join(_pdf_text(pack.internal_file).split())
        k05 = pack.figures["internal"]["definitions"]["K-05"]["definition_en"]
        self.assertIn(" ".join(k05.split())[-60:], text)          # the end of a long definition, not "…"
        self.assertNotIn("For a peri…", text)
        # the pack's own definition is what its files print, whatever the dictionary says later
        figs = pack.figures["internal"]
        figs["definitions"]["K-01"]["definition_en"] = "FROZEN K-01 MEANING"
        data = funding._pdf(pack, figs, funding.export_grant(funding.grant_for(self.gm)), self.gm, "en", external=False)
        import fitz

        self.assertIn("FROZEN K-01 MEANING", "".join(p.get_text() for p in fitz.open(stream=data, filetype="pdf")))

    def test_the_internal_version_names_people_and_documents_the_external_one_does_not(self):
        pack = self._build()
        internal, external = _pdf_text(pack.internal_file), _pdf_text(pack.external_file)
        # an investor without a name is still identified (by e-mail), and not cut
        self.assertIn("a-very-long-investor-address-16@", internal)   # on two lines at the "@", never cut
        self.assertIn("example.com", internal)
        self.assertNotIn("a-very-long-investor-address-16…", internal)
        self.assertNotIn("a-very-long-investor-address-16", external)
        # the archived documents by type and status, named in words
        self.assertIn("Broker licence", internal)
        self.assertNotIn("Broker licence", external)
        idx = pack.document_index["archived_documents"][0]
        self.assertEqual((idx["type_en"], idx["type_ar"]), ("Broker licence", "رخصة الوسيط"))
        self.assertEqual(idx["status_en"], "Archived")
        # a quality check with nothing to read is not measurable — never "no data"
        self.assertNotIn("no data yet", internal)
        self.assertIn("Investor journey — investors registered in the period", internal)

    def test_the_register_dates_a_pack_by_its_last_build(self):
        from rest_framework.test import APIClient

        FundingPack.objects.filter(pk=self.pack.pk).update(prepared_at=timezone.now() - dt.timedelta(days=30))
        self.pack.refresh_from_db()
        pack = self._build()
        c = APIClient()
        c.force_authenticate(self.gm)
        row = next(x for x in c.get("/api/control/packs/").json() if x["id"] == str(pack.pk))
        self.assertEqual(row["prepared_at"][:19], pack.figures["built_at"][:19])
        self.assertNotEqual(row["prepared_at"][:10], row["created_at"][:10])

    def test_approval_prints_the_same_pack_again_marked_approved(self):
        from openpyxl import load_workbook

        pack = self._build()
        old_names = [pack.internal_file.name, pack.tables_file.name]
        stored = pack.figures["pdf"]["internal"]
        # after the build the data changes: the approved pack must not pick it up
        Investment.objects.create(
            user=investor("late16@ex.com"), property=prop("late16"), property_name="late", amount_invested=Decimal("9999"),
            token_amount=99, token_symbol="L16", price_per_token=Decimal("101"), ownership_percentage=Decimal("0.1"),
            payment_method="card", payment_status="completed")
        self.assertIn("Draft — not approved yet", _pdf_text(pack.internal_file))
        r = _api(self.exe).post(f"/api/control/packs/{pack.pk}/approve/")
        self.assertEqual(r.status_code, 200, r.content)
        pack.refresh_from_db()
        internal = _pdf_text(pack.internal_file)
        external = _pdf_text(pack.external_file)
        self.assertIn("Approved", internal)
        self.assertNotIn("Draft", internal)
        self.assertIn("exe16@ex.com", internal)                 # the internal version names the approver
        self.assertNotIn("exe16@ex.com", external)              # the external one names no staff
        self.assertIn("APPROVED ON", external)              # summary labels print in capitals
        self.assertIn(pack.figures["pdf"]["ref_internal"], internal)   # the same document reference
        self.assertNotIn("late16@ex.com", internal)             # printed from the stored tables
        self.assertNotIn("9,999.00", internal)
        self.assertEqual(pack.figures["pdf"]["internal"], stored)
        for name in old_names:                                  # the draft files are replaced
            self.assertFalse(pack.internal_file.storage.exists(name))
        for field, approver in (("tables_file", True), ("external_tables_file", False)):
            ws = load_workbook(getattr(pack, field).path).worksheets[0]
            rows = {r[0]: r[1] for r in ws.iter_rows(values_only=True) if r and r[0]}
            self.assertEqual(rows["Status"], "Approved")
            self.assertEqual("exe16@ex.com" in rows["Approved on"], approver)

    def test_a_pack_built_before_the_stamp_is_rebuilt_before_approval(self):
        pack = self._build()
        figs = dict(pack.figures)
        figs.pop("pdf")
        FundingPack.objects.filter(pk=pack.pk).update(figures=figs)
        r = _api(self.exe).post(f"/api/control/packs/{pack.pk}/approve/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("Rebuild", str(r.json()))
        self.assertEqual(FundingPack.objects.get(pk=pack.pk).status, "draft")

    def test_the_external_version_gives_the_documents_total_only(self):
        self._build()
        ext = _api(self.dd).get(f"/api/control/packs/{self.pack.pk}/").json()
        self.assertEqual(ext["version"], "external")
        self.assertEqual(ext["document_index"]["archived_documents"], [])
        self.assertEqual(ext["document_index"]["archived_total"], 1)
        internal = _api(self.gm).get(f"/api/control/packs/{self.pack.pk}/").json()
        self.assertEqual(internal["document_index"]["archived_documents"][0]["type_en"], "Broker licence")

    def test_arabic_dates_inside_sentences_are_spelled_out(self):
        pack = self._build("ar")
        self.assertRegex(funding.built_on(pack, True), r"^\d{1,2} \S+ \d{4}، \d{2}:\d{2} UTC$")
        self.assertEqual(funding.ar_dates("حتى 2026-09-30 فقط"), "حتى 30 سبتمبر 2026 فقط")
        import unicodedata

        # the PDF holds Arabic as shaped letters: back to plain letters before searching
        text = unicodedata.normalize("NFKC", _pdf_text(pack.internal_file))
        self.assertIn("رخصة الوسيط", text)
        self.assertIn("سبتمبر", text)
        self.assertNotIn("2026-09-30", text)       # a date in an Arabic sentence is never an ISO date
        self.assertNotIn("30-09-2026", text)

    def test_changes_and_sheet_names_read_cleanly(self):
        self.assertEqual(funding._chg("12.5"), "+12.5%")
        self.assertEqual(funding._chg("-100.0"), "-100.0%")
        self.assertEqual(funding._chg("0.0"), "0.0%")
        self.assertEqual(funding._chg(None), "—")
        self.assertEqual(funding._chg("-0.0"), "0.0%")
        self.assertEqual(reports._sheet_name("Sales (USD) by property and by month of sale"), "Sales (USD) by property and")
        self.assertEqual(reports._sheet_name("Arrears ageing (as of 2026-12-14 14:14 UTC)"), "Arrears ageing")
        self.assertEqual(reports._sheet_name("Property portfolio by country & offering"), "Property portfolio by")
        self.assertEqual(reports._sheet_name("Short: name"), "Short - name")


class PdfEngineTests(TestCase):
    def test_a_long_summary_value_wraps_and_a_wrapped_column_can_print_whole(self):
        import fitz

        from apps.reports import brand

        doc = brand.Doc(title="T", ref="R-1", subtitle="S")
        long = "External version — aggregated, identities redacted"
        doc.summary([("Period", "x"), ("Version", long), ("Prepared", "y")], cols=3)
        text = "word " * 60 + "THE-LAST-WORD"
        doc.table([brand.Col(key="d", header="Definition", wrap=True, max_lines=None)], [{"d": text}])
        doc.table([brand.Col(key="d", header="Definition", wrap=True)], [{"d": text + "-2"}])
        doc.summary([("Extracted by", "reporting.team.longaddress@capimax-brx-holdings.com"), ("B", "x"), ("C", "y")], cols=3)
        data = doc.finish()
        page = fitz.open(stream=data, filetype="pdf")[0]
        # a single word wider than its box is kept inside it (ends in "…"), never over the next box
        words = [w for w in page.get_text("words") if "capimax-brx" in w[4] or "reporting.team" in w[4]]
        self.assertTrue(words)
        self.assertLess(max(w[2] for w in words) - min(w[0] for w in words), (page.rect.width - 80) / 3)
        out = " ".join("".join(p.get_text() for p in fitz.open(stream=data, filetype="pdf")).split())
        self.assertIn("identities redacted", out)
        self.assertNotIn("identiti…", out)
        self.assertIn("THE-LAST-WORD", out)             # max_lines=None: the whole text
        self.assertNotIn("THE-LAST-WORD-2", out)        # default: two lines, then an ellipsis
