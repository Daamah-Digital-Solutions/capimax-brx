"""M10 — client wallets: the screen review against the proposal.

* a statement for any wallet over any period: opening and closing balance, money in and out, available and
  reserved now, every entry with the operation that created it, its status, property and counterparty;
* every operation named in words, in both languages;
* the financial balance kept apart from the units on the blockchain, compared both ways per wallet.
"""
from __future__ import annotations

from decimal import Decimal
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.control import reconciliation, reports
from apps.control.datasets import base as ds_base
from apps.control.models import ChainBalanceRead, ReconException
from apps.control.permissions import grant_for
from apps.properties.models import TokenMetadata
from apps.wallets.models import BalanceTransaction, UserBalance, UserWallet, WalletTransaction
from apps.wallets.services import credit_user_balance, debit_user_balance, request_withdrawal

from .helpers import holder, investor, prop, staff

D = Decimal


def _q(key, params, grant):
    return ds_base.query(ds_base.get(key), params, grant)


def _last():
    return BalanceTransaction.objects.order_by("-created_at", "-pk").first()


def _credit(u, amount, **kw):
    credit_user_balance(u, amount, **kw)
    return _last()


def _debit(u, amount, **kw):
    debit_user_balance(u, amount, **kw)
    return _last()


def _contract(p, ch="a"):
    TokenMetadata.objects.update_or_create(property=p, defaults={
        "deployed_contract_address": "0x" + ch * 40, "deployment_tx": "0x" + "b" * 64,
        "deployment_chain_id": 97, "deployment_network": "bsc-testnet"})


class WalletStatementTests(TestCase):
    def setUp(self):
        self.u = investor("m10s@ex.com")
        self.gm_user = staff("m10gm@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)

    def _at(self, entry, day):
        BalanceTransaction.objects.filter(pk=entry.pk).update(
            created_at=timezone.make_aware(timezone.datetime(2026, 11, day, 12)))

    def test_opening_closing_available_and_reserved_for_a_period(self):
        _credit(investor("m10other@ex.com"), D("900"), source="test")   # another wallet: not in this statement
        e1 = _credit(self.u, D("500"), source="test")
        self._at(e1, 1)
        e2 = _debit(self.u, D("100"), source="reinvestment")
        self._at(e2, 10)
        with self.captureOnCommitCallbacks(execute=True):            # the held amount is set on commit
            wd = request_withdrawal(self.u, D("50"), method="bank")   # takes the money now, holds it
        BalanceTransaction.objects.filter(source="withdrawal").update(
            created_at=timezone.make_aware(timezone.datetime(2026, 11, 20, 12)))
        w = UserBalance.objects.get(user=self.u)
        out = reports.run(reports.BY_CODE["R-54"], self.gm, {"from": "2026-11-05", "to": "2026-11-30"},
                          subject_id=str(w.pk))
        b = out["balances"]
        self.assertEqual((b["opening"], b["money_in"], b["money_out"], b["closing"]),
                         ("500.00", "0.00", "150.00", "350.00"))
        self.assertEqual((b["available_now"], b["reserved_now"], b["currency"]), ("350.00", "50.00", "USD"))
        self.assertTrue(b["ledger_matches_balance"])
        self.assertEqual(out["sections"][0]["total"], 2)            # the two entries inside the period
        self.assertIn("· USD", reports.subject_label(reports.BY_CODE["R-54"], w, self.gm))
        del wd

    def test_the_statement_downloads_in_both_languages_with_its_balances(self):
        credit_user_balance(self.u, D("40"), source="test")
        w = UserBalance.objects.get(user=self.u)
        for fmt in ("pdf", "xlsx"):
            for lang in ("ar", "en"):
                data, name, _n = reports.build_report_file(reports.BY_CODE["R-54"], self.gm_user, fmt, lang,
                                                           period={"preset": "since_launch"}, subject_id=str(w.pk))
                self.assertTrue(data and name.endswith(fmt), (fmt, lang))


class EntryContextTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("m10e@ex.com", "general_manager"))
        self.p = prop("m10-p")
        self.seller = investor("m10seller@ex.com")
        self.buyer = investor("m10buyer@ex.com")

    def _row(self, entry, cols=("source", "record_status", "property", "counterparty")):
        rows = _q("wallet_entries", {"columns": list(cols)}, self.gm)["rows"]
        return next(r for r in rows if r["_id"] == str(entry.pk))

    def test_a_secondary_deal_names_the_other_side_for_each_wallet(self):
        from apps.control.ledger import attach
        from apps.secondary_market.models import SecondaryMarketListing

        deal = SecondaryMarketListing.objects.create(
            seller=self.seller, buyer=self.buyer, property_id=self.p.slug, property_name=self.p.name,
            token_symbol="BRX9", token_amount=2, unit_price=D("100"), total_value=D("200"), status="completed",
            completed_at=timezone.now())
        credit_user_balance(self.buyer, D("300"), source="test")
        paid = _debit(self.buyer, D("200"), source="secondary_market_purchase")
        got = _credit(self.seller, D("200"), source="secondary_market_sale")
        attach(paid, deal)
        attach(got, deal)
        self.assertEqual(self._row(paid), {**self._row(paid), "record_status": "completed",
                                           "property": self.p.name, "counterparty": "m10seller@ex.com"})
        self.assertEqual(self._row(got)["counterparty"], "m10buyer@ex.com")

    def test_a_withdrawal_entry_shows_the_withdrawal_still_pending(self):
        credit_user_balance(self.seller, D("100"), source="test")
        request_withdrawal(self.seller, D("30"), method="bank")
        entry = BalanceTransaction.objects.get(source="withdrawal")
        row = self._row(entry)
        self.assertEqual((row["record_status"], row["property"], row["counterparty"]), ("pending", None, None))

    def test_a_unit_gift_reads_its_property_from_the_property_code(self):
        from apps.control.ledger import attach
        from apps.transfers.models import UnitTransfer

        t = UnitTransfer.objects.create(kind="gift", sender=self.seller, recipient=self.buyer,
                                        property_slug=self.p.slug, property_name="", units=1, status="delivered",
                                        deliver_on=timezone.now().date())
        credit_user_balance(self.seller, D("10"), source="test")
        e = _debit(self.seller, D("5"), source="gift_sent")
        attach(e, t)
        row = self._row(e)
        self.assertEqual((row["property"], row["counterparty"]), (self.p.name, "m10buyer@ex.com"))

    def test_every_operation_reads_in_words_in_both_languages(self):
        from apps.control.datasets.transactions import ENTRY_SOURCES, entry_source_choices

        for s in ("crypto_underpaid_refund", "instant_fee_refund", "installment_autodebit", "estate_received",
                  "family_accrual_release", "purchase_refund"):
            en, ar = ENTRY_SOURCES[s]
            self.assertNotIn("_", en, s)
            self.assertTrue(any("؀" <= ch <= "ۿ" for ch in ar), s)
        credit_user_balance(self.seller, D("1"), source="some_new_source")
        self.assertIn("some_new_source", entry_source_choices())

    def test_the_description_is_personal_data(self):
        credit_user_balance(self.seller, D("5"), source="test", memo="Gift from Ahmed Ali")
        dd = grant_for(staff("m10dd@ex.com", "external_dd"))          # personal data: masked
        row = _q("wallet_entries", {"columns": ["memo"]}, dd)["rows"][0]
        self.assertNotEqual(row["memo"], "Gift from Ahmed Ali")
        self.assertNotIn("memo", ds_base.search_fields_for(ds_base.get("wallet_entries"), dd))


class WalletRegisterTests(TestCase):
    def test_the_blockchain_address_opens_its_wallet_and_the_count_opens_its_list(self):
        from apps.wallets.services import get_or_create_custodial_wallet  # noqa: F401  (helpers use it)

        gm = grant_for(staff("m10w@ex.com", "general_manager"))
        p = prop("m10-w")
        u = holder("m10h@ex.com", p, 3)
        credit_user_balance(u, D("10"), source="test")
        w = UserWallet.objects.get(user=u)
        WalletTransaction.objects.create(wallet=w, tx_hash="0x" + "1" * 64, tx_type="mint", status="confirmed")
        WalletTransaction.objects.create(wallet=w, tx_hash="offchain:abc", tx_type="transfer", status="confirmed")
        row = _q("wallets", {"columns": ["address", "currency"], "filters": {"currency": ["USD"]}}, gm)["rows"][0]
        self.assertEqual((row["currency"], row["_links"]["address"]["id"]), ("USD", str(w.pk)))
        cw = _q("chain_wallets", {"columns": ["txs"]}, gm)["rows"][0]
        listed = _q("chain_txs", {"pin": {"wallet_id": str(w.pk)}}, gm)["total"]
        self.assertEqual((cw["txs"], listed), (1, 1))


class ChainComparisonTests(TestCase):
    def setUp(self):
        self.p = prop("m10-c")
        _contract(self.p)
        self.u = holder("m10c@ex.com", self.p, 5)
        self.other = investor("m10o@ex.com")
        from apps.wallets.services import get_or_create_custodial_wallet

        self.other_wallet, _ = get_or_create_custodial_wallet(self.other)

    def _run(self, balances):
        def read(contract, address):
            return balances.get(address, 0)

        with mock.patch("apps.chain.service.read_balance", side_effect=read):
            return reconciliation.run("onchain")

    def test_both_directions_are_read_and_kept_per_wallet(self):
        mine = UserWallet.objects.get(user=self.u).wallet_address
        self._run({mine: 5, self.other_wallet.wallet_address: 2})
        rec = ChainBalanceRead.objects.get(wallet__user=self.u)
        self.assertEqual((rec.units_record, rec.units_onchain, rec.matches), (5, 5, True))
        stray = ChainBalanceRead.objects.get(wallet=self.other_wallet)
        self.assertEqual((stray.units_record, stray.units_onchain, stray.matches), (0, 2, False))
        exc = ReconException.objects.get(kind="ownership_diff", subject_id=str(self.other_wallet.pk))
        self.assertEqual(exc.party_id, self.other.pk)
        # the units leave the stray wallet: its row goes and its difference is no longer found
        self._run({mine: 5})
        self.assertFalse(ChainBalanceRead.objects.filter(wallet=self.other_wallet).exists())
        exc.refresh_from_db()
        self.assertFalse(exc.still_present)

    def test_an_unreadable_wallet_keeps_its_difference_open(self):
        self._run({self.other_wallet.wallet_address: 2})
        with mock.patch("apps.chain.service.read_balance", side_effect=ConnectionError("rpc down")):
            reconciliation.run("onchain")
        exc = ReconException.objects.get(kind="ownership_diff", subject_id=str(self.other_wallet.pk))
        self.assertTrue(exc.still_present)

    def test_the_comparison_list_and_the_statement_show_the_chain_side(self):
        mine = UserWallet.objects.get(user=self.u).wallet_address
        self._run({mine: 4})
        gm = grant_for(staff("m10cg@ex.com", "general_manager"))
        row = _q("chain_reads", {"columns": ["record", "onchain", "difference", "matches"]}, gm)["rows"][0]
        self.assertEqual((row["record"], row["onchain"], row["difference"], row["matches"]), (5, 4, -1, False))
        credit_user_balance(self.u, D("1"), source="test")
        w = UserBalance.objects.get(user=self.u)
        out = reports.run(reports.BY_CODE["R-54"], gm, {"preset": "since_launch"}, subject_id=str(w.pk))
        chain = [s for s in out["sections"] if s["dataset"] == "chain_reads"][0]
        self.assertEqual(chain["total"], 1)


class LedgerCheckTests(TestCase):
    def test_a_reversed_entry_is_not_added_to_the_balance(self):
        u = investor("m10l@ex.com")
        credit_user_balance(u, D("100"), source="test")
        b = UserBalance.objects.get(user=u)
        BalanceTransaction.objects.create(balance=b, entry_type="credit", amount=D("40"), balance_after=D("140"),
                                          source="test", status="reversed")
        reconciliation.run("ledger")
        self.assertFalse(ReconException.objects.filter(kind="ledger_diff").exists())


def _plan(p, u, **kw):
    from apps.installments.models import InstallmentPlan

    return InstallmentPlan.objects.create(
        investor=u, property=p, property_name=p.name, total_amount=D("500"), down_payment_amount=D("300"),
        down_payment_percent=D("60"), number_of_installments=2, installment_amount=D("100"), duration_months=2, **kw)


class ReviewRoundOneTests(TestCase):
    def setUp(self):
        self.gm_user = staff("m10r1@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)
        self.p = prop("m10-r1")
        self.a = investor("m10r1a@ex.com")
        self.b = investor("m10r1b@ex.com")

    def _row(self, entry):
        rows = _q("wallet_entries", {"columns": ["record_status", "counterparty"], "page_size": 200}, self.gm)["rows"]
        return next(r for r in rows if r["_id"] == str(entry.pk))

    def test_the_offer_sold_whole_later_does_not_take_an_earlier_part_s_entries(self):
        import importlib

        from django.apps import apps as A

        from apps.secondary_market.models import SecondaryMarketListing as L

        mig = importlib.import_module("apps.control.migrations.0015_wallet_entries_plan_part_backfill")
        now = timezone.now()
        offer = L.objects.create(seller=self.a, property_id=self.p.slug, property_name=self.p.name,
                                 token_symbol="BRX9", token_amount=2, unit_price=D("10"), total_value=D("20"))
        part = L.objects.create(seller=self.a, buyer=self.b, property_id=self.p.slug, property_name=self.p.name,
                                token_symbol="BRX9", token_amount=1, unit_price=D("10"), total_value=D("10"),
                                plan_part=True, status="completed", notes=f"Part of listing {offer.pk}",
                                completed_at=now + timezone.timedelta(seconds=1))
        # the rest of the offer sold whole a day later, to someone else
        L.objects.filter(pk=offer.pk).update(status="completed", buyer=investor("m10r1c@ex.com"),
                                             completed_at=now + timezone.timedelta(days=1))
        _credit(self.b, D("50"), source="test")
        paid = _debit(self.b, D("10"), source="secondary_market_purchase")
        BalanceTransaction.objects.filter(pk=paid.pk).update(
            source_type="secondary_market.secondarymarketlisting", source_id=str(offer.pk), created_at=now)
        mig.relink(A, None)
        paid.refresh_from_db()
        self.assertEqual(paid.source_id, str(part.pk))
        self.assertEqual(self._row(paid)["counterparty"], "m10r1a@ex.com")

    def test_an_installment_paid_before_a_whole_plan_handover_never_names_the_new_holder(self):
        from apps.control.ledger import attach
        from apps.installments.models import InstallmentPayment

        plan = _plan(self.p, self.a)
        paid_at = timezone.now() - timezone.timedelta(days=5)
        ip = InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=paid_at.date(), amount=D("100"),
                                               status="paid", paid_at=paid_at)
        broker = investor("m10r1broker@ex.com")
        commission = _credit(broker, D("1.50"), source="broker_commission")
        attach(commission, ip)
        self.assertEqual(self._row(commission)["counterparty"], "m10r1a@ex.com")    # A held it when paid
        plan.investor, plan.acquired_at = self.b, timezone.now()                     # handed over whole to B
        plan.save(update_fields=["investor", "acquired_at"])
        self.assertIsNone(self._row(commission)["counterparty"])                     # unknown, never B
        # paid from A's wallet: that wallet is the payer, whoever holds the plan now
        _credit(self.a, D("200"), source="test")
        own = _debit(self.a, D("100"), source="installment")
        attach(own, ip)
        self.assertEqual(self._row(commission)["counterparty"], "m10r1a@ex.com")
        self.assertIsNone(self._row(own)["counterparty"])                            # not their own counterparty

    def test_a_distribution_credit_shows_its_distribution_s_status(self):
        from apps.control.ledger import attach
        from apps.distributions.models import Distribution, DistributionPayout

        d = Distribution.objects.create(property_id=self.p.slug, property_name=self.p.name, pool_amount_usd=D("10"),
                                        pay_date=timezone.now().date(), status="paid")
        po = DistributionPayout.objects.create(distribution=d, user=self.a, share_amount_usd=D("10"))
        e = _credit(self.a, D("10"), source="distribution")
        attach(e, po)
        self.assertEqual(self._row(e)["record_status"], "paid")

    def test_reserved_at_the_period_s_opening_and_closing(self):
        from apps.wallets.models import Withdrawal

        _credit(self.a, D("500"), source="test")
        with self.captureOnCommitCallbacks(execute=True):
            w1 = request_withdrawal(self.a, D("40"), method="bank")
            w2 = request_withdrawal(self.a, D("60"), method="bank")
            w3 = request_withdrawal(self.a, D("5"), method="bank")
        at = lambda d: timezone.make_aware(timezone.datetime(2026, 11, d, 12))  # noqa: E731
        Withdrawal.objects.filter(pk=w1.pk).update(created_at=at(3), status="completed", processed_at=at(20))
        Withdrawal.objects.filter(pk=w2.pk).update(created_at=at(10))                # still pending
        # requested at the period's first moment: inside the period, so held at its close, not at its opening
        Withdrawal.objects.filter(pk=w3.pk).update(created_at=timezone.make_aware(timezone.datetime(2026, 11, 5)))
        w = UserBalance.objects.get(user=self.a)
        b = reports.run(reports.BY_CODE["R-54"], self.gm, {"from": "2026-11-05", "to": "2026-11-15"},
                        subject_id=str(w.pk))["balances"]
        self.assertEqual((b["reserved_opening"], b["reserved_closing"]), ("40.00", "105.00"))

    def test_a_masked_wallet_owner_keeps_the_currency_readable(self):
        dd = grant_for(staff("m10r1dd@ex.com", "external_dd"))
        _credit(self.a, D("1"), source="test")
        label = reports.subject_label(reports.BY_CODE["R-54"], UserBalance.objects.get(user=self.a), dd)
        self.assertTrue(label.endswith(" · USD"), label)
        self.assertNotIn("m10r1a@ex.com", label)


class ChainCheckLimitsTests(TestCase):
    def setUp(self):
        from apps.wallets.services import get_or_create_custodial_wallet

        self.p = prop("m10-lim")
        _contract(self.p)
        self.wallets = [get_or_create_custodial_wallet(investor(f"m10lim{i}@ex.com"))[0] for i in range(3)]

    def _run(self, read):
        with mock.patch("apps.chain.service.read_balance", side_effect=read):
            return reconciliation.run("onchain")

    def test_wallets_over_the_budget_keep_their_differences_and_are_read_in_turn(self):
        from django.test import override_settings

        stray = {w.wallet_address: 1 for w in self.wallets}
        with override_settings(CONTROL_ONCHAIN_REVERSE_MAX=10):
            self._run(lambda c, a: stray.get(a, 0))
        self.assertEqual(ReconException.objects.filter(kind="ownership_diff", still_present=True).count(), 3)
        read = []
        with override_settings(CONTROL_ONCHAIN_REVERSE_MAX=1):
            for _ in range(3):
                self._run(lambda c, a: read.append(a) or stray.get(a, 0))
        # one wallet a run, each in turn; the two not read in a run keep their open differences
        self.assertEqual(sorted(read), sorted(stray))
        self.assertEqual(ReconException.objects.filter(kind="ownership_diff", still_present=True).count(), 3)

    def test_a_dead_rpc_stops_the_reverse_scan_and_keeps_the_differences_open(self):
        from django.test import override_settings

        from apps.control import reconciliation as R

        stray = {w.wallet_address: 1 for w in self.wallets}
        self._run(lambda c, a: stray.get(a, 0))
        calls = []

        def down(c, a):
            calls.append(a)
            raise ConnectionError("rpc down")

        with mock.patch.object(R, "RPC_STOP_AFTER", 2), override_settings(CONTROL_ONCHAIN_REVERSE_MAX=50):
            run = self._run(down)
        self.assertEqual(len(calls), 2)
        self.assertEqual(run.summary.get("unrecorded_stopped"), 1)
        self.assertEqual(ReconException.objects.filter(kind="ownership_diff", still_present=True).count(), 3)

    def test_readings_of_a_contract_no_longer_deployed_are_removed(self):
        stray = {self.wallets[0].wallet_address: 2}
        self._run(lambda c, a: stray.get(a, 0))
        self.assertEqual(ChainBalanceRead.objects.count(), 1)
        TokenMetadata.objects.filter(property=self.p).update(deployed_contract_address="")
        self._run(lambda c, a: 0)
        self.assertEqual(ChainBalanceRead.objects.count(), 0)
