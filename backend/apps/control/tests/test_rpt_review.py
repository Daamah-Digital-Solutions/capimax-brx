"""RPT — the 50-report library (proposal §07): each filterable by period / property / country / status / party."""
from decimal import Decimal

from django.test import TestCase

from apps.control import reports
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for

from .helpers import investor, prop, staff


class InvestorReportsByPropertyTests(TestCase):
    """The investor reports (R-01…R-06, R-08) are scoped by property and property country too: the investors
    of a property are those who bought units in it or hold units of it."""

    @classmethod
    def setUpTestData(cls):
        from apps.investments.models import Investment
        from apps.wallets.models import OwnershipToken, UserWallet

        cls.a, cls.b = prop("rpta", country="AE"), prop("rptb", country="EG")
        cls.buyer, cls.holder, cls.other = investor("rb@ex.com"), investor("rh@ex.com"), investor("ro@ex.com")
        Investment.objects.create(user=cls.buyer, property=cls.a, property_name=cls.a.name,
                                  amount_invested=Decimal("100"), token_amount=1, price_per_token=Decimal("100"),
                                  ownership_percentage=Decimal("1"), payment_method="card", payment_status="completed")
        Investment.objects.create(user=cls.other, property=cls.b, property_name=cls.b.name,
                                  amount_invested=Decimal("100"), token_amount=1, price_per_token=Decimal("100"),
                                  ownership_percentage=Decimal("1"), payment_method="card", payment_status="pending")
        w = UserWallet.objects.create(user=cls.holder, wallet_address="0x" + "2" * 40)
        OwnershipToken.objects.create(wallet=w, property_id=cls.a.slug, property_name=cls.a.name,
                                      token_symbol="RPT", token_amount=2, status="active")
        cls.g = grant_for(staff("gmrpt@ex.com", superuser=True))

    def _emails(self, scope):
        rows = ds_base.query(ds_base.get("investors"), {"scope": scope, "include_test": True, "page_size": 100},
                             self.g)["rows"]
        return {r["email"] for r in rows}

    def test_investors_of_a_property_and_of_a_property_country(self):
        self.assertTrue(ds_base.scope_supported(ds_base.get("investors"))["property"])
        self.assertEqual(self._emails({"property": str(self.a.pk)}), {"rb@ex.com", "rh@ex.com"})
        self.assertEqual(self._emails({"country": "AE"}), {"rb@ex.com", "rh@ex.com"})
        self.assertEqual(self._emails({"property": str(self.b.pk)}), set())      # a pending purchase is not one

    def test_the_register_report_takes_the_property_scope(self):
        out = reports.run(reports.BY_CODE["R-01"], self.g, None, options={"scope": {"property": str(self.a.pk)}})
        self.assertEqual(out["sections"][0]["total"], 2)
        self.assertEqual(out["sections"][0].get("scope_not_applied", []), [])


class PdfEngineLongValuesTests(TestCase):
    """R-46 (audit log, with each change before → after) never finished as a PDF: a value of thousands of
    characters was shortened one letter at a time, measuring the whole text each time."""

    def _old_clip(self, s, font, size, max_w):
        from apps.reports import brand

        if brand.width(s, font, size) <= max_w:
            return s
        while s and brand.width(s + "…", font, size) > max_w:
            s = s[:-1]
        return s + "…"

    def test_clip_is_the_same_as_letter_by_letter_and_fast_on_a_long_value(self):
        import time

        from apps.reports import brand

        samples = ["qa-admin@example.test", "Olaya Twin Towers — phase 2", "برجا العليا التوأم المرحلة الثانية",
                   "USR-3CDC68659AB4", "x" * 80, "W" * 40, "status: pending → approved; amount: 100 → 250"]
        for s in samples:
            for w in (20, 45, 90, 160):
                self.assertEqual(brand.clip(s, "Helvetica", 8.2, w), self._old_clip(s, "Helvetica", 8.2, w), (s, w))
        # Arabic shaping makes a longer start sometimes narrower: still the same as letter by letter
        arabic = ["شراء وحدات العقار الأول في دبي", "برجا العليا التوأم المرحلة الثانية", "مبادلة الوحدات الالكترونية",
                  "الله أكبر — سلام عليكم", "قسط مدفوع من المحفظة لخطة برج أفق الرياض"]
        for s in arabic:
            for size in (6.6, 8.2):
                for w in [x / 2 for x in range(10, 400)]:
                    self.assertEqual(brand.clip(s, "Helvetica", size, w), self._old_clip(s, "Helvetica", size, w),
                                     (s, size, w))
        self.assertEqual(brand.clip("شراء وحدات العقار الأول في دبي", "Helvetica", 6.6, 56.1),
                         self._old_clip("شراء وحدات العقار الأول في دبي", "Helvetica", 6.6, 56.1))
        long = "before → after: " + ", ".join(f"field_{i}: {i * 7} → {i * 9}" for i in range(600))
        t = time.time()
        out = brand.clip(long, "Helvetica", 8.2, 120)
        self.assertLess(time.time() - t, 0.5)
        self.assertEqual(out, self._old_clip(long[:200], "Helvetica", 8.2, 120))
        self.assertAlmostEqual(brand.fit_size(long, "Helvetica", 8.2, 120, 6.6), 6.6, places=6)

    def test_the_audit_log_report_prints_as_pdf(self):
        from apps.control.models import AuditLog

        for i in range(30):
            AuditLog.objects.create(action=AuditLog.Action.UPDATE, target_type="properties.property",
                                    target_id=str(i), changes={f"f{j}": {"before": "a" * 40, "after": "b" * 40}
                                                               for j in range(60)})
        gm = staff("gmpdf@ex.com", superuser=True)
        data, _, rows = reports.build_report_file(reports.BY_CODE["R-46"], gm, "pdf", "en")
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreaterEqual(rows, 30)

    def test_a_long_cell_prints_the_same_after_the_bound(self):
        """The bound on a cell's text changes nothing printed: wrapped lines, a cut line and a whole-text
        column (a definition) read as without it."""
        from unittest import mock

        from apps.reports import brand

        long = " ".join(f"word{i}" for i in range(3000))
        token = "0x" + "ab" * 1500 + " confirmed " + " ".join(f"w{i}" for i in range(400))   # a word longer than a line
        arabic = " ".join(["تحويل وحدات برج مارينا باي إلى المحفظة"] * 200)
        rows = [{"a": long, "b": long, "c": long}, {"a": token, "b": token, "c": "x"},
                {"a": arabic, "b": arabic, "c": "x"}, {"a": "   spaced   " * 400, "b": "x", "c": "x"}]
        cols = [brand.Col("a", "A", 1, wrap=True, max_lines=3), brand.Col("b", "B", 1),
                brand.Col("c", "C", 1, wrap=True, max_lines=None)]
        seen = []
        real = brand.draw

        def spy(c, x, y, text, *a, **k):
            seen.append(str(text))
            return real(c, x, y, text, *a, **k)

        def render():
            seen.clear()
            with mock.patch.object(brand, "draw", spy):
                brand.Doc(title="T", ref="REF-1").table(cols, rows)
            return list(seen)
        with_bound = render()
        with mock.patch.object(brand, "MIN_GLYPH", 1e-6):   # a bound so high it never cuts
            without = render()
        self.assertEqual(with_bound, without)
        self.assertTrue(any("word2999" in t for t in with_bound))      # the whole-text column printed whole

    def test_wrap_stops_early_but_cuts_as_before(self):
        from apps.reports import brand

        def old_wrap(text, font, size, max_w, max_lines=None):
            words, lines, cur = text.split(), [], ""
            for w in words:
                trial = f"{cur} {w}".strip()
                if brand.width(trial, font, size) <= max_w or not cur:
                    cur = trial
                else:
                    lines.append(cur)
                    cur = w
            if cur:
                lines.append(cur)
            if max_lines and len(lines) > max_lines:
                lines = lines[:max_lines]
                lines[-1] = brand.clip(lines[-1] + " …", font, size, max_w)
            return lines or [""]
        for text in ("one two three four five six seven eight nine ten eleven twelve",
                     "short", "a b", " ".join(f"w{i}" for i in range(400))):
            for max_lines in (None, 1, 2, 3, 5):
                for w in (30, 60, 140):
                    self.assertEqual(brand.wrap(text, "Helvetica", 8.2, w, max_lines),
                                     old_wrap(text, "Helvetica", 8.2, w, max_lines), (text[:20], max_lines, w))
