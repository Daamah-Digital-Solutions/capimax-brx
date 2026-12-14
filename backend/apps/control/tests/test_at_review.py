"""Acceptance-test review (AT): what running the proposal's acceptance tests end to end turned up."""
from decimal import Decimal

from django.test import TestCase

from apps.control.datasets import base as ds_base
from apps.control.datasets import load_all

from apps.control.permissions import grant_for

from .helpers import investor, prop, staff


class PropertyNamesInArabicTests(TestCase):
    """AT-3/AT-5: in the Arabic panel a wallet entry and a blockchain read named the property in English, and a
    blockchain transaction showed the property's internal key ("1") instead of its name."""

    def test_every_property_column_reads_the_arabic_name(self):
        load_all()
        bare = [(k, c.key) for k, d in ds_base.REGISTRY.items() for c in d.columns
                if c.key == "property" and c.type == "text" and c.localize is None and not c.field_ar]
        self.assertEqual(bare, [])

    def test_a_blockchain_transaction_names_its_property(self):
        from apps.wallets.models import WalletTransaction
        from apps.wallets.services import get_or_create_custodial_wallet

        p = prop("1", name_ar="برج الأفق")
        u = investor("at_chain@ex.com")
        w, _ = get_or_create_custodial_wallet(u)
        WalletTransaction.objects.create(wallet=w, tx_hash="0x" + "a" * 64, tx_type="mint", amount=Decimal("1"),
                                         token_symbol="BRX1", property_slug=p.slug)
        gm = grant_for(staff("at_gm@ex.com", "general_manager"))
        seen = {}
        for lang in ("en", "ar"):
            tok = ds_base.LANG.set(lang)
            try:
                res = ds_base.query(ds_base.get("chain_txs"), {"columns": ["property"], "include_test": True}, gm)
            finally:
                ds_base.LANG.reset(tok)
            seen[lang] = [r["property"] for r in res["rows"]]
        self.assertEqual(seen, {"en": ["Prop 1"], "ar": ["برج الأفق"]})

    def test_a_blockchain_transaction_of_an_unknown_property_shows_its_key(self):
        from apps.wallets.models import WalletTransaction
        from apps.wallets.services import get_or_create_custodial_wallet

        u = investor("at_chain2@ex.com")
        w, _ = get_or_create_custodial_wallet(u)
        WalletTransaction.objects.create(wallet=w, tx_hash="0x" + "b" * 64, tx_type="mint", amount=Decimal("1"),
                                         token_symbol="BRX9", property_slug="gone-9")
        gm = grant_for(staff("at_gm2@ex.com", "general_manager"))
        res = ds_base.query(ds_base.get("chain_txs"), {"columns": ["property"], "include_test": True}, gm)
        self.assertEqual([r["property"] for r in res["rows"]], ["gone-9"])
