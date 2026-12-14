"""Dataset engine (Phase 2): every dataset answers list / totals / grouping with filters,
and the staff role's permission grant is applied to every column (P-05: screen = export)."""
from decimal import Decimal

from django.test import TestCase

from apps.control.datasets import all_datasets
from apps.control.datasets.base import group, query
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.wallets.services import credit_user_balance, request_withdrawal

from .helpers import investor, prop, staff


def _purchase(p, u, amount, fee="0"):
    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount), token_amount=int(Decimal(amount) / 100),
        token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
        payment_method="card", payment_status="completed", fee_amount=Decimal(fee))


class DatasetEngineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("dsp")
        cls.a = investor("alice@ex.com")
        cls.b = investor("bob@ex.com")
        cls.t = investor("seed@demo.capimaxbrx.com")       # flagged test automatically (DF-18)
        _purchase(cls.p, cls.a, "1000", "20")
        _purchase(cls.p, cls.a, "500", "10")
        _purchase(cls.p, cls.b, "300", "6")
        _purchase(cls.p, cls.t, "9900", "0")
        credit_user_balance(cls.a, 250, source="test")
        request_withdrawal(cls.a, Decimal("50"), method="bank")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.exe = staff("exe@ex.com", "executive")

    def test_every_dataset_lists_sorts_groups_and_totals(self):
        for key, ds in all_datasets().items():
            with self.subTest(dataset=key):
                cols = [c.key for c in ds.columns]
                res = query(ds, {"columns": cols, "page_size": 5, "include_test": True}, grant_for(self.gm))
                self.assertEqual(len(res["rows"]), min(5, res["total"]))
                for c in ds.columns:
                    if c.sortable:
                        query(ds, {"columns": [c.key], "sort": f"-{c.key}", "page_size": 2}, grant_for(self.gm))
                meta = ds.meta(grant_for(self.gm))
                for g in [c["key"] for c in meta["columns"] if c["groupable"]][:2]:
                    group(ds, {"group_by": [g]}, grant_for(self.gm))
                if ds.date_field:
                    group(ds, {"group_by": ["period:month"]}, grant_for(self.gm))

    def test_live_data_excludes_test_accounts_unless_asked(self):
        ds = all_datasets()["purchases"]
        live = query(ds, {"columns": ["value"]}, grant_for(self.gm))
        allrows = query(ds, {"columns": ["value"], "include_test": True}, grant_for(self.gm))
        self.assertEqual((live["total"], Decimal(live["totals"]["value"])), (3, Decimal("1800.00")))
        self.assertEqual((allrows["total"], Decimal(allrows["totals"]["value"])), (4, Decimal("11700.00")))

    def test_totals_and_grouping_agree(self):
        ds = all_datasets()["purchases"]
        res = query(ds, {"columns": ["investor", "value"]}, grant_for(self.gm))
        g = group(ds, {"group_by": ["investor"], "measures": [{"fn": "sum", "column": "value", "as": "v"},
                                                              {"fn": "count", "as": "n"}]}, grant_for(self.gm))
        by = {r["investor"]: (Decimal(r["v"]), r["n"]) for r in g["groups"]}
        self.assertEqual(by, {"alice@ex.com": (Decimal("1500.00"), 2), "bob@ex.com": (Decimal("300.00"), 1)})
        self.assertEqual(Decimal(g["totals"]["v"]), Decimal(res["totals"]["value"]))

    def test_annotated_columns_aggregate_correctly(self):
        ds = all_datasets()["investors"]
        res = query(ds, {"columns": ["email", "invested", "purchases"], "sort": "-invested"}, grant_for(self.gm))
        rows = {r["email"]: r for r in res["rows"]}
        self.assertEqual((rows["alice@ex.com"]["invested"], rows["alice@ex.com"]["purchases"]), ("1500.00", 2))
        self.assertEqual(Decimal(res["totals"]["invested"]), Decimal("1800.00"))
        self.assertEqual(res["rows"][0]["email"], "alice@ex.com")   # sorted by an annotation

    def test_masked_role_sees_no_identity_or_per_row_figures_but_totals_add_up(self):
        ds = all_datasets()["purchases"]
        res = query(ds, {"columns": ["investor", "value"]}, grant_for(self.dd))   # personal & numbers masked
        for r in res["rows"]:
            self.assertNotIn("@ex.com", r["investor"] or "")
            self.assertIsNone(r["value"])
            self.assertEqual(r["_links"], {})                    # no drill-through to the person
        self.assertEqual(Decimal(res["totals"]["value"]), Decimal("1800.00"))
        g = group(ds, {"group_by": ["investor"]}, grant_for(self.dd))
        self.assertEqual(g["by"], [])                             # never grouped by a masked identity

    def test_hidden_capability_removes_the_column_everywhere(self):
        ds = all_datasets()["purchases"]
        meta = ds.meta(grant_for(self.cs))                       # customer service: numbers = none
        self.assertNotIn("value", [c["key"] for c in meta["columns"]])
        res = query(ds, {"columns": ["investor", "value"]}, grant_for(self.cs))
        self.assertEqual(res["columns"], ["investor"])
        self.assertNotIn("value", res["totals"])
        g = group(ds, {"measures": [{"fn": "sum", "column": "value", "as": "v"}]}, grant_for(self.cs))
        self.assertNotIn("v", g["totals"])
        bank = all_datasets()["bank_accounts"].meta(grant_for(self.exe))   # executive: bank masked
        self.assertTrue(all(c["masked"] for c in bank["columns"] if c["category"] == "bank"))

    def test_filters_search_period_and_safe_pins(self):
        ds = all_datasets()["purchases"]
        g = grant_for(self.gm)
        self.assertEqual(query(ds, {"q": "bob@"}, g)["total"], 1)
        self.assertEqual(query(ds, {"period": {"from": "2000-01-01", "to": "2000-12-31"}}, g)["total"], 0)
        self.assertEqual(query(ds, {"pin": {"user_id": str(self.a.pk)}}, g)["total"], 2)
        # A pin that is not an id/slug path is ignored (no arbitrary lookups from the client).
        self.assertEqual(query(ds, {"pin": {"user__password__startswith": "x"}}, g)["total"], 3)

    def test_audit_changes_masked_for_roles_without_personal_access(self):
        ds = all_datasets()["audit"]
        res = query(ds, {"columns": ["changes"], "include_test": True, "page_size": 3}, grant_for(self.dd))
        # M15-C1: an external due-diligence party does not open the audit trail at all
        self.assertEqual(res["total"], 0)
