"""KPI — the 36 indicators of proposal §06 (+4 added in review) and the example definition (K-DEF)."""
from django.test import TestCase

from apps.control import history, kpis

from .helpers import staff
from apps.control.permissions import grant_for


class KpiCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.g = grant_for(staff("gmkpi@ex.com", superuser=True))

    def test_every_kpi_has_its_definition_source_method_and_update_in_both_languages_and_opens_its_records(self):
        self.assertEqual([k.code for k in sorted(kpis.KPIS, key=lambda k: k.code)][:36],
                         [f"K-{i:02d}" for i in range(1, 37)])
        for k in kpis.KPIS:
            d = kpis.shown(k)
            for f in ("definition_en", "definition_ar", "source_en", "source_ar", "method_en", "method_ar",
                      "refresh_en", "refresh_ar"):
                self.assertTrue(d.get(f), (k.code, f))
            out = kpis.compute(k, self.g, kpis.resolve_period(None), "previous")
            self.assertTrue(out["drill"], k.code)

    def test_active_investor_is_the_proposal_example_word_for_word(self):
        """K-DEF: verified investor holding ≥1 unit at period end or who bought/sold in it; source holdings
        & transactions; updated in real time; each investor counted once."""
        d = kpis.shown(kpis.BY_CODE["K-05"])
        self.assertIn("Verified investors holding at least one unit at the end of the period", d["definition_en"])
        self.assertIn("Each investor is counted once", d["definition_en"])
        self.assertIn("يُحسب كل مستثمر مرة واحدة", d["definition_ar"])
        self.assertTrue(d["source_en"].startswith("Holdings and transactions"))
        self.assertTrue(d["source_ar"].startswith("الحيازات والمعاملات"))
        self.assertTrue(d["refresh_en"].startswith("Live"))
        # the dictionary entry the panel shows carries the same source
        entry = next(e for e in history.registry_entries() if e["key"] == "kpi.k-05")
        self.assertTrue(entry["source"].startswith("Holdings and transactions"))

    def test_the_calculation_names_how_the_period_applies(self):
        """The method says which filter receives the period and which part of it — never a bare "… between"."""
        m = lambda c, lang="en": kpis.definition(kpis.BY_CODE[c])[f"method_{lang}"]
        self.assertIn("where Active in the period", m("K-05"))
        self.assertIn("بشرط نشط في الفترة", m("K-05", "ar"))
        self.assertIn("Verified up to the end of the period", m("K-02"))
        self.assertIn("Units sold between the start and end of the period", m("K-07"))
        self.assertIn("بين بداية الفترة ونهايتها", m("K-07", "ar"))
        for k in kpis.KPIS:
            d = kpis.definition(k)
            self.assertNotRegex(d["method_en"], r" between[.;]", k.code)
            self.assertNotIn(";", d["method_ar"], k.code)
