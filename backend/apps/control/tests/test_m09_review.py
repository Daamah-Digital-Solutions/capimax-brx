"""M09 — banks, payments & financial reconciliation: the screen review against the proposal.

* the client-money book reads what clients hold: a fee paid out of a wallet or a balance leaves
  client money as it enters revenue; a purchase refunded to the wallet stays whole; crypto paid
  short and returned to the wallet is client money; a gateway refund after success is cash out;
* a crypto payment keeps the coin it was paid in (from the gateway's notification).
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.control import fx, platform_ledger
from apps.control.models import PaymentEvent
from apps.control.models import PlatformLedgerEntry as PLE
from apps.investments.models import Investment
from apps.payments.models import Payment
from apps.wallets.services import credit_user_balance

from .helpers import investor, prop

D = Decimal


def _inv(p, u, method="balance", fee="10.00", status="completed", **kw):
    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=D("1000"), token_amount=10, token_symbol="BRX9",
        price_per_token=D("100"), ownership_percentage=D("0.1"), payment_method=method, payment_status=status,
        fee_amount=D(fee), **kw)


def _rows(obj):
    return {(e.book, e.category): e.amount_usd
            for e in PLE.objects.filter(source_type=obj._meta.label_lower, source_id=str(obj.pk))}


class ClientMoneyBookTests(TestCase):
    def setUp(self):
        self.p = prop("m09-led")
        self.u = investor("m09led@ex.com")

    def test_a_fee_paid_from_the_wallet_leaves_client_money(self):
        inv = _inv(self.p, self.u)
        platform_ledger.project(inv)
        self.assertEqual(_rows(inv), {("revenue", "purchase_fee"): D("10.00"),
                                      ("client_money", "fee_to_revenue"): D("-10.00")})

    def test_a_fee_inside_a_card_charge_never_entered_client_money(self):
        inv = _inv(self.p, self.u, method="card")
        platform_ledger.project(inv)
        self.assertEqual(_rows(inv), {("revenue", "purchase_fee"): D("10.00")})   # never from client money
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_m09a",
                                     amount=D("1010"), status="pending")
        with self.captureOnCommitCallbacks(execute=True):
            pay.status = "succeeded"
            pay.save()
        # the card charge carried the fee: the purchase's fee entry has no client-money side any more
        self.assertEqual(_rows(inv), {("revenue", "purchase_fee"): D("10.00")})
        self.assertEqual(_rows(pay), {("client_money", "purchase"): D("1000.00")})

    def test_an_installment_charge_does_not_make_the_purchase_fee_a_card_fee(self):
        from apps.installments.models import InstallmentPayment, InstallmentPlan

        inv = _inv(self.p, self.u)
        plan = InstallmentPlan.objects.create(investor=self.u, property=self.p, property_name=self.p.name,
                                              total_amount=D("300"), down_payment_amount=D("0"),
                                              down_payment_percent=D("0"), number_of_installments=3,
                                              installment_amount=D("100"), duration_months=3)
        rows = [InstallmentPayment.objects.create(plan=plan, sequence=i, due_date=dt.date(2027, i, 1),
                                                  amount=D("100"), fee_amount=D("2"), status="paid",
                                                  paid_at=timezone.now()) for i in (1, 2, 3)]
        pay = Payment.objects.create(investment=inv, installment_payment=rows[1], is_installment_payoff=True,
                                     provider="stripe", stripe_payment_intent_id="pi_m09po", amount=D("204"),
                                     status="succeeded")
        platform_ledger.project(pay)
        for r in rows:
            platform_ledger.project(r)
        self.assertIn(("client_money", "fee_to_revenue"), _rows(inv))      # bought from the wallet
        self.assertEqual(_rows(rows[0])[("client_money", "fee_to_revenue")], D("-2.00"))   # paid from the wallet
        self.assertNotIn(("client_money", "fee_to_revenue"), _rows(rows[1]))   # in the payoff charge
        self.assertNotIn(("client_money", "fee_to_revenue"), _rows(rows[2]))

    def test_a_purchase_refunded_to_the_wallet_is_client_money_in_full(self):
        inv = _inv(self.p, self.u, method="card", refunded_at=timezone.now())
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_m09r",
                                     amount=D("1010"), status="succeeded")
        platform_ledger.project(pay)
        platform_ledger.project(inv)
        self.assertEqual(_rows(pay), {("client_money", "purchase"): D("1010.00")})
        self.assertEqual(_rows(inv), {})

    def test_crypto_paid_short_and_returned_to_the_wallet_is_client_money(self):
        inv = _inv(self.p, self.u, method="crypto", status="failed")
        pay = Payment.objects.create(investment=inv, provider="nowpayments", nowpayments_payment_id="np1",
                                     amount=D("1010"), received_amount=D("600"), status="failed")
        with self.captureOnCommitCallbacks(execute=True):
            credit_user_balance(self.u, D("600"), source="crypto_underpaid_refund", reference=str(pay.pk))
        with self.captureOnCommitCallbacks(execute=True):   # coins arriving later, returned later
            credit_user_balance(self.u, D("50"), source="crypto_underpaid_refund", reference=f"{pay.pk}:late")
        rows = PLE.objects.filter(book="client_money", category="purchase").order_by("amount_usd")
        # booked in USD (what the wallet received), one entry per amount returned, each on its own date
        self.assertEqual([(e.source_type, e.amount_usd, e.currency, e.property_id) for e in rows],
                         [("wallets.balancetransaction", D("50.00"), "USD", self.p.pk),
                          ("wallets.balancetransaction", D("600.00"), "USD", self.p.pk)])
        self.assertFalse(PLE.objects.filter(source_id=str(pay.pk)).exists())

    def test_a_gateway_refund_after_success_is_cash_out(self):
        inv = _inv(self.p, self.u, method="card")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_m09g",
                                     amount=D("1010"), status="succeeded")
        with self.captureOnCommitCallbacks(execute=True):
            PaymentEvent.objects.create(provider="stripe", event_id="evt_d", event_type="charge.dispute.created",
                                        amount=D("1010"), signature_valid=True, payment=pay, is_reversal=True)
        self.assertNotIn(("client_money", "gateway_refund"), _rows(pay))     # contested, not returned
        with self.captureOnCommitCallbacks(execute=True):
            for i, a in enumerate(("300", "500")):   # Stripe reports the cumulative amount refunded
                PaymentEvent.objects.create(provider="stripe", event_id=f"evt_r{i}", event_type="charge.refunded",
                                            amount=D(a), signature_valid=True, payment=pay, is_reversal=True)
        refunds = PLE.objects.filter(category="gateway_refund").order_by("occurred_at")
        # one entry per refund, on its own date: a later refund never moves an earlier period
        self.assertEqual([e.amount_usd for e in refunds], [D("-300.00"), D("-200.00")])
        self.assertEqual({e.source_type for e in refunds}, {"control.paymentevent"})
        with self.captureOnCommitCallbacks(execute=True):   # repeated, and an older figure arriving late
            PaymentEvent.objects.create(provider="stripe", event_id="evt_r9", event_type="charge.refunded",
                                        amount=D("300"), signature_valid=True, payment=pay, is_reversal=True)
            PaymentEvent.objects.create(provider="stripe", event_id="evt_r1", event_type="charge.refunded",
                                        amount=D("500"), signature_valid=True, payment=pay, is_reversal=True,
                                        is_duplicate=True)
        self.assertEqual(sum(e.amount_usd for e in PLE.objects.filter(category="gateway_refund")), D("-500.00"))

    def test_a_card_top_up_refunded_by_the_gateway_is_cash_out(self):
        from apps.wallets.models import Deposit

        dep = Deposit.objects.create(user=self.u, amount=D("100"), payment_method="card", status="completed",
                                     credited=True, credited_at=timezone.now())
        pay = Payment.objects.create(deposit=dep, provider="stripe", stripe_payment_intent_id="pi_dep",
                                     amount=D("100"), status="succeeded")
        with self.captureOnCommitCallbacks(execute=True):
            PaymentEvent.objects.create(provider="stripe", event_id="evt_dep", event_type="charge.refunded",
                                        amount=D("100"), signature_valid=True, payment=pay, is_reversal=True)
        e = PLE.objects.get(category="gateway_refund")
        self.assertEqual((e.amount_usd, e.party_id), (D("-100.00"), self.u.pk))

    def test_a_partial_crypto_refund_is_left_to_finance(self):
        inv = _inv(self.p, self.u, method="crypto")
        pay = Payment.objects.create(investment=inv, provider="nowpayments", nowpayments_payment_id="np-pr",
                                     amount=D("1010"), status="succeeded", fx_rate=D("60000"))
        with self.captureOnCommitCallbacks(execute=True):
            PaymentEvent.objects.create(provider="nowpayments", event_id="np-pr:partially_refunded",
                                        status="partially_refunded", amount=D("0.01"), signature_valid=True,
                                        payment=pay, is_reversal=True)
        self.assertFalse(PLE.objects.filter(category="gateway_refund").exists())
        with self.captureOnCommitCallbacks(execute=True):
            PaymentEvent.objects.create(provider="nowpayments", event_id="np-pr:refunded", status="refunded",
                                        amount=D("0.01"), signature_valid=True, payment=pay, is_reversal=True)
        self.assertEqual(PLE.objects.get(category="gateway_refund").amount_usd, D("-1010.00"))

    def test_a_sukuk_purchase_fee_never_sat_in_client_money(self):
        inv = _inv(self.p, self.u, method="sukuk")
        platform_ledger.project(inv)
        self.assertEqual(_rows(inv), {("revenue", "purchase_fee"): D("10.00")})

    def test_a_lower_fee_re_reads_the_purchase_charge(self):
        inv = _inv(self.p, self.u, method="card")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_lf",
                                     amount=D("1010"), status="succeeded")
        platform_ledger.project(pay)
        self.assertEqual(_rows(pay)[("client_money", "purchase")], D("1000.00"))
        inv.fee_amount = D("4")      # e.g. part of the plan sold on: its fee moved to the new purchase
        inv.save(update_fields=["fee_amount"])
        platform_ledger.project(inv)
        self.assertEqual(_rows(pay)[("client_money", "purchase")], D("1006.00"))

    def test_a_secondary_sale_fee_leaves_client_money(self):
        from apps.secondary_market.models import SecondaryMarketListing

        lst = SecondaryMarketListing.objects.create(
            seller=self.u, property_id=self.p.slug, property_name=self.p.name, token_symbol="BRX9", token_amount=2,
            unit_price=D("100"), total_value=D("200"), status="completed", completed_at=timezone.now(),
            platform_fee_amount=D("3"), seller_fee_amount=D("2"))
        platform_ledger.project(lst)
        self.assertEqual(_rows(lst), {("revenue", "secondary_fee"): D("5.00"),
                                      ("client_money", "fee_to_revenue"): D("-5.00")})


class CryptoCoinTests(TestCase):
    def test_the_coin_comes_from_the_gateway_notification(self):
        p, u = prop("m09-fx"), investor("m09fx@ex.com")
        inv = _inv(p, u, method="crypto")
        pay = Payment.objects.create(investment=inv, provider="nowpayments", nowpayments_payment_id="np9",
                                     amount=D("1010"), received_amount=D("1010"), status="pending")
        PaymentEvent.objects.create(provider="nowpayments", event_id="np9:finished", external_ref="np9",
                                    status="finished", signature_valid=True, payment=pay,
                                    payload={"pay_currency": "usdttrc20", "pay_amount": "1012.5",
                                             "actually_paid": "1012.5", "price_amount": "1010"})
        with self.captureOnCommitCallbacks(execute=True):
            pay.status = "succeeded"
            pay.save()
        pay.refresh_from_db()
        self.assertEqual((pay.pay_currency, pay.pay_amount), ("usdttrc20", D("1012.5")))
        self.assertEqual(pay.fx_rate, (D("1010") / D("1012.5")).quantize(D("0.0000000001")))
        e = PLE.objects.get(source_id=str(pay.pk), category="purchase")
        self.assertEqual(e.currency, "USDTTRC20")
        self.assertIsNotNone(e.amount_original)
        self.assertIsNone(fx.coin_from_events(Payment.objects.create(provider="nowpayments", amount=D("1"))))


# --------------------------------------------------------------------------- #
# Reconciliation results
# --------------------------------------------------------------------------- #
from types import SimpleNamespace  # noqa: E402

from rest_framework.test import APIClient  # noqa: E402

from apps.control import approvals, kpis, reconciliation, reports  # noqa: E402
from apps.control.datasets import base as ds_base  # noqa: E402
from apps.control.models import BankStatementLine, PlatformBankAccount, ReconException  # noqa: E402
from apps.control.permissions import grant_for  # noqa: E402
from apps.wallets.models import Withdrawal  # noqa: E402
from apps.wallets.services import request_withdrawal  # noqa: E402

from .helpers import staff  # noqa: E402


def _q(key, params, grant):
    return ds_base.query(ds_base.get(key), params, grant)


class GatewayCheckTests(TestCase):
    def setUp(self):
        self.p = prop("m09-gw")
        self.u = investor("m09gw@ex.com")
        self.gm = grant_for(staff("m09gm@ex.com", "general_manager"))

    def _pay(self, inv, amount, received=None, provider="nowpayments", **kw):
        return Payment.objects.create(investment=inv, provider=provider, amount=D(amount), status="succeeded",
                                      received_amount=None if received is None else D(received), **kw)

    def test_a_shortfall_within_the_tolerance_is_no_difference(self):
        inside = self._pay(_inv(self.p, self.u, method="crypto"), "1000", "996")    # tolerance 0.5% = $5
        beyond = self._pay(_inv(self.p, self.u, method="crypto"), "1000", "990")
        reconciliation.run("gateway")
        kinds = set(ReconException.objects.filter(kind="amount_mismatch").values_list("subject_id", flat=True))
        self.assertEqual(kinds, {str(beyond.pk)})
        self.assertNotIn(str(inside.pk), kinds)

    def test_each_extra_charge_is_its_own_difference_and_the_payment_shows_it(self):
        inv = _inv(self.p, self.u, method="card")
        pays = [self._pay(inv, "1010", provider="stripe", stripe_payment_intent_id=f"pi_dc{i}") for i in range(3)]
        reconciliation.run("gateway")
        dc = ReconException.objects.filter(kind="double_charge")
        self.assertEqual(set(dc.values_list("subject_id", flat=True)), {str(pays[1].pk), str(pays[2].pk)})
        rows = {r["_id"]: r["recon"] for r in _q("payments", {"columns": ["ref", "recon"]}, self.gm)["rows"]}
        self.assertEqual((rows[str(pays[0].pk)], rows[str(pays[1].pk)], rows[str(pays[2].pk)]),
                         ("clear", "difference", "difference"))

    def test_a_reversal_belongs_to_its_payer_and_marks_the_payment(self):
        inv = _inv(self.p, self.u, method="card")
        pay = self._pay(inv, "1010", provider="stripe", stripe_payment_intent_id="pi_rv")
        PaymentEvent.objects.create(provider="stripe", event_id="evt_rv", event_type="charge.refunded",
                                    amount=D("1010"), signature_valid=True, payment=pay, is_reversal=True)
        reconciliation.run("gateway")
        exc = ReconException.objects.get(kind="reversed_payment")
        self.assertEqual(exc.party_id, self.u.pk)
        row = [r for r in _q("payments", {"columns": ["recon"]}, self.gm)["rows"] if r["_id"] == str(pay.pk)][0]
        self.assertEqual(row["recon"], "difference")
        got = _q("exceptions", {"columns": ["kind"], "pin": {"of_payment": str(pay.pk)}}, self.gm)
        self.assertEqual(got["total"], 1)
        # a test account's reversal is test data, not a live difference
        self.u.is_test = True
        self.u.save(update_fields=["is_test"])
        reconciliation.run("gateway")
        self.assertTrue(ReconException.objects.get(kind="reversed_payment").is_test)


class WithdrawalReconTests(TestCase):
    def setUp(self):
        self.u = investor("m09wd@ex.com")
        self.gm = grant_for(staff("m09wgm@ex.com", "general_manager"))
        self.acc = PlatformBankAccount.objects.create(code="pay", label="Payouts", currency="USD",
                                                      is_default_payout=True)
        credit_user_balance(self.u, D("500"), source="test")

    def _wd(self, method="bank", done=True):
        wd = request_withdrawal(self.u, D("50"), method=method)
        if done:
            Withdrawal.objects.filter(pk=wd.pk).update(status="completed", processed_at=timezone.now())
        return wd

    def test_a_bank_payout_reads_not_reconciled_until_a_statement_line_matches_it(self):
        matched, waiting, pending = self._wd(), self._wd(), self._wd(done=False)
        BankStatementLine.objects.create(account=self.acc, booked_on=timezone.localdate(), amount=D("-50"),
                                         reference="X", matched_type="wallets.withdrawal", matched_id=str(matched.pk))
        rows = {r["_id"]: r["recon"] for r in _q("withdrawals", {"columns": ["recon"]}, self.gm)["rows"]}
        self.assertEqual((rows[str(matched.pk)], rows[str(waiting.pk)], rows[str(pending.pk)]),
                         ("matched", "unchecked", "unchecked"))

    def test_the_bank_check_survives_a_payout_without_an_execution_time(self):
        wd = self._wd()
        Withdrawal.objects.filter(pk=wd.pk).update(processed_at=None, platform_account=self.acc)
        BankStatementLine.objects.create(account=self.acc, booked_on=timezone.localdate(), amount=D("10"), reference="Y")
        reconciliation.run("bank")
        self.assertTrue(ReconException.objects.filter(kind="bank_missing", subject_id=str(wd.pk)).exists())

    def test_marking_paid_records_the_account_actually_used(self):
        other = PlatformBankAccount.objects.create(code="ops", label="Operations", currency="USD")
        wd = self._wd(done=False)
        maker = staff("m09mk@ex.com", "general_manager")
        _t, before, after, clean = approvals._prep_manual_settlement(
            {"action": "withdrawal_paid", "target_id": str(wd.pk), "payout_reference": "TRX-9",
             "platform_account": str(other.pk)})
        self.assertEqual(after["platform_account"], "Operations")
        approvals._exec_manual_settlement(SimpleNamespace(payload=clean, checker=maker, reason="paid"))
        wd.refresh_from_db()
        self.assertEqual((wd.status, wd.platform_account_id, wd.payout_reference), ("completed", other.pk, "TRX-9"))
        crypto = self._wd(method="crypto", done=False)
        with self.assertRaises(approvals.ApprovalError):
            approvals._prep_manual_settlement({"action": "withdrawal_paid", "target_id": str(crypto.pk),
                                               "platform_account": str(other.pk)})

    def test_pending_withdrawals_count_the_providers_too(self):
        from apps.lp.models import LiquidityProvider, LPTransaction

        self._wd(done=False)
        lp = LiquidityProvider.objects.create(user=investor("m09lp@ex.com"), company_name="LP9",
                                              current_balance=D("0"))
        LPTransaction.objects.create(lp=lp, tx_type="withdrawal", amount=D("70"), status="pending")
        v = kpis.compute(kpis.BY_CODE["K-28"], self.gm, None)
        self.assertEqual(D(v["value"]), D("120.00"))
        self.assertEqual([D(p["value"]) for p in v["parts"]], [D("50.00"), D("70.00")])


class DiscrepancyFiguresTests(TestCase):
    def test_the_page_total_the_figure_and_the_report_agree(self):
        u = investor("m09d@ex.com")
        gm_user = staff("m09dgm@ex.com", "general_manager")
        for kind, present in (("ledger_diff", True), ("bank_missing", True), ("bank_missing", False),
                              ("pending_certificate", True)):
            ReconException.objects.create(kind=kind, key=f"{kind}:{present}:{u.pk}", party=u, still_present=present,
                                          amount_usd=D("10"))
        c = APIClient()
        c.force_authenticate(gm_user)
        res = c.get("/api/control/finance/reconciliation/").json()
        fin = sum(r["open"] for r in res["open_by_kind"] if r["financial"])
        other = [r["kind"] for r in res["open_by_kind"] if not r["financial"]]
        k29 = kpis.compute(kpis.BY_CODE["K-29"], grant_for(gm_user), None)
        r33 = reports.run(reports.BY_CODE["R-33"], grant_for(gm_user), None)["sections"][0]["total"]
        self.assertEqual((fin, int(k29["value"]), r33), (2, 2, 2))
        self.assertEqual(other, ["pending_certificate"])


class DepositColumnsTests(TestCase):
    def test_a_card_top_up_shows_the_gateway_reference_and_currency(self):
        from apps.wallets.models import Deposit

        u = investor("m09dep@ex.com")
        dep = Deposit.objects.create(user=u, amount=D("100"), payment_method="crypto", status="completed",
                                     credited=True, credited_at=timezone.now())
        Payment.objects.create(deposit=dep, provider="nowpayments", nowpayments_payment_id="np-dep",
                               amount=D("100"), status="succeeded", pay_currency="btc")
        gm = grant_for(staff("m09dgm2@ex.com", "general_manager"))
        row = _q("deposits", {"columns": ["currency", "reference", "method", "recon"]}, gm)["rows"][0]
        self.assertEqual((row["currency"], row["reference"], row["recon"]), ("BTC", "np-dep", "clear"))


class ReviewRoundOneTests(TestCase):
    def setUp(self):
        self.p = prop("m09-r1")
        self.u = investor("m09r1@ex.com")
        self.gm = grant_for(staff("m09r1gm@ex.com", "general_manager"))

    def test_installment_charges_are_not_extra_charges_for_the_purchase(self):
        from apps.installments.models import InstallmentPayment, InstallmentPlan

        inv = _inv(self.p, self.u, method="card")
        plan = InstallmentPlan.objects.create(
            investor=self.u, property=self.p, property_name=self.p.name, total_amount=D("500"),
            down_payment_amount=D("300"), down_payment_percent=D("60"), number_of_installments=2,
            installment_amount=D("100"), duration_months=2)
        rows = [InstallmentPayment.objects.create(plan=plan, sequence=i, due_date=timezone.localdate(),
                                                  amount=D("100"), status="paid") for i in (1, 2)]
        Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_dp",
                               amount=D("300"), status="succeeded")
        for i, r in enumerate(rows):
            Payment.objects.create(investment=inv, installment_payment=r, provider="stripe",
                                   stripe_payment_intent_id=f"pi_ip{i}", amount=D("100"), status="succeeded")
        reconciliation.run("gateway")
        self.assertFalse(ReconException.objects.filter(kind="double_charge").exists())

    def test_a_failed_withdrawal_has_nothing_to_reconcile(self):
        from apps.wallets.models import Withdrawal

        credit_user_balance(self.u, D("100"), source="test")
        wd = request_withdrawal(self.u, D("50"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(status="failed")
        row = _q("withdrawals", {"columns": ["recon"]}, self.gm)["rows"][0]
        self.assertEqual(row["recon"], "void")

    def test_a_difference_no_longer_found_is_not_shown_as_one(self):
        inv = _inv(self.p, self.u, method="card")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_gone",
                                     amount=D("1010"), status="succeeded")
        ReconException.objects.create(kind="amount_mismatch", key=f"x:{pay.pk}", subject_type="payments.payment",
                                      subject_id=str(pay.pk), still_present=False)
        row = [r for r in _q("payments", {"columns": ["recon"]}, self.gm)["rows"] if r["_id"] == str(pay.pk)][0]
        self.assertEqual(row["recon"], "clear")

    def test_an_account_closed_before_approval_stops_the_settlement(self):
        from apps.wallets.models import Withdrawal

        acc = PlatformBankAccount.objects.create(code="old", label="Old", currency="USD")
        credit_user_balance(self.u, D("100"), source="test")
        wd = request_withdrawal(self.u, D("50"), method="bank")
        _t, _b, _a, clean = approvals._prep_manual_settlement(
            {"action": "withdrawal_paid", "target_id": str(wd.pk), "platform_account": str(acc.pk)})
        PlatformBankAccount.objects.filter(pk=acc.pk).update(is_active=False)
        with self.assertRaises(approvals.ApprovalError):
            approvals._exec_manual_settlement(SimpleNamespace(payload=clean, checker=staff("m09r1c@ex.com",
                                                                                           "general_manager"),
                                                              reason="paid"))
        self.assertEqual(Withdrawal.objects.get(pk=wd.pk).status, "pending")


def _plan(p, u, **kw):
    from apps.installments.models import InstallmentPlan

    return InstallmentPlan.objects.create(
        investor=u, property=p, property_name=p.name, total_amount=D("500"), down_payment_amount=D("300"),
        down_payment_percent=D("60"), number_of_installments=2, installment_amount=D("100"), duration_months=2, **kw)


class ReviewRoundTwoTests(TestCase):
    def setUp(self):
        self.p = prop("m09-r2")
        self.a = investor("m09r2a@ex.com")
        self.b = investor("m09r2b@ex.com")

    def test_an_installment_charge_and_its_refund_belong_to_the_plan_s_holder(self):
        from apps.installments.models import InstallmentPayment

        plan = _plan(self.p, self.a)
        inv = _inv(self.p, self.a, method="card", installment_plan=plan, is_installment=True)
        plan.investor = self.b             # taken over whole by B
        plan.save(update_fields=["investor"])
        row = InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=timezone.localdate(),
                                                amount=D("100"), status="paid", paid_at=timezone.now())
        pay = Payment.objects.create(investment=inv, installment_payment=row, provider="stripe",
                                     stripe_payment_intent_id="pi_tk", amount=D("100"), status="succeeded")
        with self.captureOnCommitCallbacks(execute=True):
            PaymentEvent.objects.create(provider="stripe", event_id="evt_tk", event_type="charge.refunded",
                                        amount=D("100"), signature_valid=True, payment=pay, is_reversal=True)
        self.assertEqual(PLE.objects.get(source_id=str(pay.pk), category="purchase").party_id, self.b.pk)
        self.assertEqual(PLE.objects.get(category="gateway_refund").party_id, self.b.pk)
        gm = grant_for(staff("m09r2gm@ex.com", "general_manager"))
        row = [r for r in _q("payments", {"columns": ["payer"]}, gm)["rows"] if r["_id"] == str(pay.pk)][0]
        self.assertEqual(row["payer"], "m09r2b@ex.com")

    def test_an_installment_charge_keeps_its_fee_out_even_if_the_purchase_was_refunded(self):
        from apps.installments.models import InstallmentPayment

        plan = _plan(self.p, self.a)
        inv = _inv(self.p, self.a, method="card", installment_plan=plan, is_installment=True,
                   refunded_at=timezone.now())
        row = InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=timezone.localdate(),
                                                amount=D("100"), fee_amount=D("2"), status="paid",
                                                paid_at=timezone.now())
        pay = Payment.objects.create(investment=inv, installment_payment=row, provider="stripe",
                                     stripe_payment_intent_id="pi_rf", amount=D("102"), status="succeeded")
        platform_ledger.project(pay)
        self.assertEqual(_rows(pay)[("client_money", "purchase")], D("100.00"))

    def test_a_part_of_a_plan_follows_how_its_original_purchase_was_paid(self):
        from apps.investments.models import PLAN_SPLIT_METHOD

        for method, mirrored in (("sukuk", False), ("card", True)):
            origin_plan = _plan(self.p, self.a)
            _inv(self.p, self.a, method=method, installment_plan=origin_plan, is_installment=True)
            part_plan = _plan(self.p, self.b, split_from=origin_plan)
            part = _inv(self.p, self.b, method=PLAN_SPLIT_METHOD, fee="4.00", installment_plan=part_plan,
                        is_installment=True)
            platform_ledger.project(part)
            self.assertEqual(("client_money", "fee_to_revenue") in _rows(part), mirrored, method)

    def test_a_card_purchase_with_no_confirmed_charge_takes_nothing_from_client_money(self):
        inv = _inv(self.p, self.a, method="card")
        platform_ledger.project(inv)
        self.assertEqual(_rows(inv), {("revenue", "purchase_fee"): D("10.00")})

    def test_a_crypto_refund_notified_twice_is_booked_once(self):
        inv = _inv(self.p, self.a, method="crypto")
        pay = Payment.objects.create(investment=inv, provider="nowpayments", nowpayments_payment_id="np-2x",
                                     amount=D("1010"), status="succeeded")
        with self.captureOnCommitCallbacks(execute=True):
            for i in (1, 2):
                PaymentEvent.objects.create(provider="nowpayments", event_id=f"np-2x:refunded:{i}",
                                            status="refunded", signature_valid=True, payment=pay,
                                            is_reversal=True)
        self.assertEqual([e.amount_usd for e in PLE.objects.filter(category="gateway_refund")], [D("-1010.00")])

    def test_a_failed_payment_moved_nothing_unless_crypto_was_returned(self):
        failed = Payment.objects.create(investment=_inv(self.p, self.a, method="card", status="failed"),
                                        provider="stripe", stripe_payment_intent_id="pi_f", amount=D("10"),
                                        status="failed")
        short = Payment.objects.create(investment=_inv(self.p, self.a, method="crypto", status="failed"),
                                       provider="nowpayments", nowpayments_payment_id="np-f", amount=D("10"),
                                       status="failed")
        credit_user_balance(self.a, D("6"), source="crypto_underpaid_refund", reference=str(short.pk))
        gm = grant_for(staff("m09r2gm2@ex.com", "general_manager"))
        got = {r["_id"]: r["recon"] for r in _q("payments", {"columns": ["recon"]}, gm)["rows"]}
        self.assertEqual((got[str(failed.pk)], got[str(short.pk)]), ("void", "clear"))
