"""Phase 1 (cont.) — platform ledger (DF-04), FX (DF-07), commissions (DF-08), certificates
(DF-11), support (DF-12), prices (DF-10), test flag (DF-18), snapshots (DF-16),
reconciliation (DF-17), archive (DF-13), gateway events (DF-06), backfill command."""
import datetime as dt
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.files.base import ContentFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.control import archive, gateway, linking, platform_ledger, reconciliation, snapshots
from apps.control.models import (
    ArchivedDocument, PaymentEvent, PlatformLedgerEntry as PLE, ReconException, SnapshotRow,
)
from apps.wallets.models import BalanceTransaction, Deposit, OwnershipToken, UserBalance, Withdrawal
from apps.wallets.services import credit_user_balance, request_withdrawal

from .helpers import balance, holder, investor, prop, staff


class PlatformLedgerTests(TestCase):
    def test_withdrawal_and_deposit_books(self):
        u = investor("pl@ex.com")
        credit_user_balance(u, 100, source="test")
        with self.captureOnCommitCallbacks(execute=True):
            wd = request_withdrawal(u, Decimal("40"), method="bank")
        self.assertFalse(PLE.objects.filter(source_id=str(wd.pk)).exists())  # pending: nothing out yet
        with self.captureOnCommitCallbacks(execute=True):
            Withdrawal.objects.filter(pk=wd.pk).update(status="completed", fee_amount=Decimal("2"),
                                                       speed="instant", processed_at=timezone.now())
            wd.refresh_from_db()
            wd.save()
        rows = {(e.book, e.category): e.amount_usd for e in PLE.objects.filter(source_id=str(wd.pk))}
        # 38 actually left (40 debited − 2 instant fee kept as revenue).
        # the 2 kept leaves client money as it enters revenue: the client's 40 are gone from client money
        self.assertEqual(rows, {("client_money", "withdrawal"): Decimal("-38.00"),
                                ("revenue", "withdrawal_fee"): Decimal("2.00"),
                                ("client_money", "fee_to_revenue"): Decimal("-2.00")})
        # The instant payout failed after the transfer: the fee comes back to the wallet and
        # fee_amount is reset (as auto_payouts does) → no revenue, cash out still 38.
        credit_user_balance(u, 2, source="instant_fee_refund", reference=str(wd.pk))
        Withdrawal.objects.filter(pk=wd.pk).update(fee_amount=0, speed="standard")
        wd.refresh_from_db()
        platform_ledger.project(wd)
        platform_ledger.project(wd)
        rows = {(e.book, e.category): e.amount_usd for e in PLE.objects.filter(source_id=str(wd.pk))}
        self.assertEqual(rows, {("client_money", "withdrawal"): Decimal("-38.00")})

        dep = Deposit.objects.create(user=u, amount=Decimal("25"), payment_method="bank", status="pending")
        platform_ledger.project(dep)
        self.assertFalse(PLE.objects.filter(source_id=str(dep.pk)).exists())
        dep.status, dep.credited, dep.credited_at = "completed", True, timezone.now()
        dep.save()
        platform_ledger.project(dep)
        e = PLE.objects.get(source_id=str(dep.pk))
        self.assertEqual((e.book, e.category, e.amount_usd), ("client_money", "deposit", Decimal("25.00")))

    def test_distribution_is_payable_and_test_flag_propagates(self):
        p = prop("plp")
        holder("h@ex.com", p, 10)
        from apps.distributions.services import declare_distribution

        with self.captureOnCommitCallbacks(execute=True):
            d = declare_distribution(p.slug, Decimal("300"))
        e = PLE.objects.get(source_id=str(d.pk))
        self.assertEqual((e.book, e.category, e.amount_usd), ("payable", "distribution", Decimal("300.00")))
        self.assertFalse(e.is_test)
        p.is_test = True
        p.save()
        platform_ledger.project(d)
        self.assertTrue(PLE.objects.get(source_id=str(d.pk)).is_test)

    def test_ledger_total_only_within_one_book(self):
        """Adding revenue, client money and payables together means nothing: the list total is
        shown only when every matching entry is in the same book."""
        from apps.control.datasets import base as ds_base
        from apps.control.permissions import grant_for

        u = investor("tot@ex.com")
        credit_user_balance(u, 100, source="test")
        with self.captureOnCommitCallbacks(execute=True):
            wd = request_withdrawal(u, Decimal("40"), method="bank")
        with self.captureOnCommitCallbacks(execute=True):
            Withdrawal.objects.filter(pk=wd.pk).update(status="completed", fee_amount=Decimal("2"),
                                                       speed="instant", processed_at=timezone.now())
            wd.refresh_from_db()
            wd.save()
        ds, grant = ds_base.get("platform_ledger"), grant_for(staff("tot-admin@ex.com", superuser=True))
        both = ds_base.query(ds, {}, grant)
        self.assertEqual(both["total"], 3)
        self.assertNotIn("amount", both["totals"])
        rev = ds_base.query(ds, {"filters": {"book": ["revenue"]}}, grant)
        self.assertEqual(Decimal(rev["totals"]["amount"]), Decimal("2.00"))
        cash = ds_base.query(ds, {"filters": {"book": ["client_money"]}}, grant)
        self.assertEqual(Decimal(cash["totals"]["amount"]), Decimal("-40.00"))   # 38 paid out + 2 kept as a fee


class FxTests(TestCase):
    def test_crypto_and_card_rates(self):
        from apps.control.fx import payment_fx

        class P:  # minimal stand-in
            status, updated_at, created_at, succeeded_at = "succeeded", timezone.now(), timezone.now(), None
            received_amount, amount, currency = Decimal("100.00"), Decimal("100.00"), "usd"
            pay_currency, pay_amount = "usdttrc20", Decimal("100.5")

        usd, rate, when = payment_fx(P)
        self.assertEqual(usd, Decimal("100.00"))
        self.assertEqual(rate, Decimal("0.9950248756"))
        # Under-payment: less USD arrived, the coin's rate is still the quote (USD price ÷ coins asked).
        P.received_amount = Decimal("90.00")
        usd, rate2, _w = payment_fx(P)
        self.assertEqual((usd, rate2), (Decimal("90.00"), rate))
        P.pay_currency, P.pay_amount = "", None
        self.assertEqual(payment_fx(P)[1], Decimal("1"))
        P.status = "pending"
        self.assertIsNone(payment_fx(P))


class PaymentFxLedgerIntegrationTests(TestCase):
    def test_succeeded_card_payment_gets_fx_and_client_money_entry(self):
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        p = prop("fxp")
        u = investor("fx@ex.com")
        inv = Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal("200"),
                                        token_amount=2, token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
                                        payment_method="card", payment_status="pending")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_fx",
                                     amount=Decimal("204"), status="pending")
        with self.captureOnCommitCallbacks(execute=True):
            pay.status = "succeeded"
            pay.save()
        pay.refresh_from_db()
        self.assertEqual((pay.amount_usd, pay.fx_rate), (Decimal("204.00"), Decimal("1")))
        e = PLE.objects.get(source_type="payments.payment", source_id=str(pay.pk))
        self.assertEqual((e.book, e.category, e.amount_usd, e.currency), ("client_money", "purchase", Decimal("204.00"), "USD"))

    def test_fee_inside_a_charge_is_revenue_only_never_client_money(self):
        """D3: the gateway charge = value + platform fee − discount. The fee (net of discount) is booked as
        revenue; client money is the remainder — the two books together equal what the buyer paid."""
        import datetime as _dt

        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        p = prop("feep")
        u = investor("fee@ex.com")
        inv = Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal("1000"),
                                        token_amount=10, token_symbol="BRXF", price_per_token=Decimal("100"),
                                        ownership_percentage=Decimal("0.1"), payment_method="card",
                                        payment_status="pending", fee_amount=Decimal("15"),
                                        discount_amount=Decimal("5"))
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_fee",
                                     amount=inv.settlement_amount, status="pending")
        self.assertEqual(pay.amount, Decimal("1010"))
        with self.captureOnCommitCallbacks(execute=True):
            pay.status = "succeeded"
            pay.save()
        cash = PLE.objects.get(source_type="payments.payment", source_id=str(pay.pk))
        self.assertEqual((cash.book, cash.amount_usd), ("client_money", Decimal("1000.00")))
        self.assertEqual(platform_ledger._fee_in_payment(pay), Decimal("10"))   # what revenue books for it

        plan = InstallmentPlan.objects.create(investor=u, property=p, property_name=p.name, total_amount=Decimal("300"),
                                              down_payment_amount=Decimal("0"), down_payment_percent=Decimal("0"),
                                              number_of_installments=3, installment_amount=Decimal("100"),
                                              duration_months=3)
        rows = [InstallmentPayment.objects.create(plan=plan, sequence=i, due_date=_dt.date(2027, i, 1),
                                                  amount=Decimal("100"), fee_amount=Decimal("2")) for i in (1, 2, 3)]
        one = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_i1",
                                     amount=rows[0].charge_amount, installment_payment=rows[0], status="pending")
        payoff = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_po",
                                        amount=rows[1].charge_amount + rows[2].charge_amount,
                                        installment_payment=rows[1], is_installment_payoff=True, status="pending")
        self.assertEqual(platform_ledger._fee_in_payment(one), Decimal("2"))
        self.assertEqual(platform_ledger._fee_in_payment(payoff), Decimal("4"))
        self.assertEqual(platform_ledger._payment(one), [])                     # not succeeded → nothing yet
        one.status = "succeeded"
        self.assertEqual(platform_ledger._payment(one)[0]["amount"], Decimal("100"))
        payoff.status = "succeeded"
        self.assertEqual(platform_ledger._payment(payoff)[0]["amount"], Decimal("200"))


class CommissionFifoTests(TestCase):
    """DF-08 / M06-C4 (C4): a commission is cashed out only by a completed withdrawal that actually spent
    its money (oldest money first); "paid" needs approval; approved payouts are never undone."""

    def setUp(self):
        from apps.broker.models import BrokerProfile

        self.bu = investor("broker@ex.com")
        self.broker = BrokerProfile.objects.create(user=self.bu, contact_name="B", email="broker@ex.com")
        self.t0 = timezone.now() - dt.timedelta(days=10)
        self.n = 0

    def _at(self):
        self.n += 1
        return self.t0 + dt.timedelta(minutes=self.n)

    def _commission(self, amount, status="accrued"):
        from apps.broker.models import BrokerCommission

        credit_user_balance(self.bu, Decimal(amount), source="broker_commission")
        e = BalanceTransaction.objects.filter(balance__user=self.bu).order_by("-created_at", "-id").first()
        when = self._at()
        BalanceTransaction.objects.filter(pk=e.pk).update(created_at=when)
        c = BrokerCommission.objects.create(broker=self.broker, commission=Decimal(amount), gross=Decimal("1000"),
                                            balance_transaction=e, status=status,
                                            approved_at=timezone.now() if status != "accrued" else None)
        BrokerCommission.objects.filter(pk=c.pk).update(created_at=when)
        return c

    def _credit(self, amount, source):
        credit_user_balance(self.bu, Decimal(amount), source=source)
        e = BalanceTransaction.objects.filter(balance__user=self.bu).order_by("-created_at", "-id").first()
        BalanceTransaction.objects.filter(pk=e.pk).update(created_at=self._at())

    def _withdraw(self, amount, status="completed"):
        wd = request_withdrawal(self.bu, Decimal(amount), method="bank")
        e = BalanceTransaction.objects.filter(balance__user=self.bu, source="withdrawal").order_by("-created_at", "-id").first()
        BalanceTransaction.objects.filter(pk=e.pk).update(created_at=self._at())
        Withdrawal.objects.filter(pk=wd.pk).update(status=status, processed_at=timezone.now())
        return Withdrawal.objects.get(pk=wd.pk)

    def _state(self, c):
        c.refresh_from_db()
        return c.status, c.paid_amount

    def test_cash_out_oldest_first_and_paid_only_after_approval(self):
        c1 = self._commission("30", "approved")
        c2 = self._commission("50")                      # never approved
        wd = self._withdraw("60")
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c1), ("paid", Decimal("30.00")))
        c1.refresh_from_db()
        self.assertEqual(c1.paid_via_withdrawal_id, wd.pk)
        self.assertEqual(self._state(c2), ("accrued", Decimal("30.00")))   # covered 30, still accrued (not approved)
        # The withdrawal fails (refunded) → nothing is cashed out any more.
        Withdrawal.objects.filter(pk=wd.pk).update(status="failed")
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c1), ("approved", Decimal("0.00")))
        self.assertEqual(self._state(c2), ("accrued", Decimal("0.00")))

    def test_an_approved_payout_is_never_undone_or_counted_twice(self):
        from apps.broker.models import BrokerCommission

        a = self._commission("900")
        b = self._commission("50")
        w = self._withdraw("50")
        # finance records (maker-checker) that W paid B
        BrokerCommission.objects.filter(pk=b.pk).update(status="paid", paid_amount=Decimal("50"), payout_reference="WD-1",
                                                        paid_via_withdrawal=w, paid_at=timezone.now(),
                                                        approved_at=timezone.now())
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(b), ("paid", Decimal("50.00")))       # untouched
        self.assertEqual(self._state(a), ("accrued", Decimal("0.00")))     # W's 50 already paid B — not A as well

    def test_withdrawing_other_money_pays_no_commission(self):
        self._credit("500", "secondary_market_sale")      # older money: sale proceeds
        c = self._commission("40", "approved")
        self._withdraw("500")                              # spends the sale proceeds only
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c), ("approved", Decimal("0.00")))
        self._withdraw("40")                               # now the commission money leaves
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c), ("paid", Decimal("40.00")))

    def test_a_pending_withdrawal_pays_nothing_yet(self):
        c = self._commission("25", "approved")
        wd = self._withdraw("25", status="pending")
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c), ("approved", Decimal("0.00")))
        Withdrawal.objects.filter(pk=wd.pk).update(status="completed")
        linking.settle_commissions_fifo(self.broker.pk)
        self.assertEqual(self._state(c), ("paid", Decimal("25.00")))


class LinkingTests(TestCase):
    def test_ticket_first_response_and_close(self):
        from apps.support.models import SupportTicket, SupportTicketMessage

        u = investor("t@ex.com")
        t = SupportTicket.objects.create(user=u, subject="Help", details="x",
                                         category=SupportTicket.Category.values[0],
                                         priority=SupportTicket.Priority.values[0])
        self.assertIsNone(t.first_response_at)
        SupportTicketMessage.objects.create(ticket=t, author=u, is_staff=False, body="more")
        t.refresh_from_db()
        self.assertIsNone(t.first_response_at)
        m = SupportTicketMessage.objects.create(ticket=t, author=staff("s@ex.com"), is_staff=True, body="hi")
        t.refresh_from_db()
        self.assertEqual(t.first_response_at, m.created_at)
        t.status = "resolved"
        t.save()
        self.assertIsNotNone(t.closed_at)
        t.status = "open"
        t.save()
        self.assertIsNone(t.closed_at)

    def test_price_effective_and_phase(self):
        from apps.properties.models import PropertyPhase, PropertyPrice

        p = prop("pricep")
        today = timezone.now().date()
        ph = PropertyPhase.objects.create(property=p, number=2, name="Phase 2", token_price=Decimal("110"),
                                          start_date=today - dt.timedelta(days=5),
                                          end_date=today + dt.timedelta(days=5), status="active")
        pr = PropertyPrice.objects.create(property=p, previous_price=Decimal("100"), price=Decimal("110"))
        self.assertIsNotNone(pr.effective_from)
        self.assertEqual(pr.phase_id, ph.pk)

    def test_test_flag_only_for_seed_domain(self):
        self.assertTrue(investor("x@demo.capimaxbrx.com").is_test)
        self.assertFalse(investor("x@capimaxbrx.com").is_test)
        self.assertFalse(prop("demo-9").is_test)  # live properties use demo-N slugs: never auto-flagged

    def test_reserved_tracks_open_withdrawals(self):
        u = investor("rsv@ex.com")
        credit_user_balance(u, 100, source="test")
        with self.captureOnCommitCallbacks(execute=True):
            wd = request_withdrawal(u, Decimal("30"), method="bank")
        self.assertEqual(UserBalance.objects.get(user=u).reserved, Decimal("30"))
        from apps.wallets.payouts import complete_withdrawal

        with self.captureOnCommitCallbacks(execute=True):
            complete_withdrawal(wd.pk)
        self.assertEqual(UserBalance.objects.get(user=u).reserved, Decimal("0"))


@override_settings(CONTROL_JOBS_THREAD=False)
class SnapshotReconTests(TestCase):
    def test_snapshot_rows_and_totals(self):
        p = prop("snapp")
        h = holder("sh@ex.com", p, 12)
        credit_user_balance(h, 55, source="test")
        snap = snapshots.take(kind="manual")
        self.assertEqual(Decimal(snap.totals["balances"]), Decimal("55"))
        self.assertEqual(snap.totals["holdings_units"], 12)
        self.assertEqual(SnapshotRow.objects.filter(snapshot=snap, subject="holding").get().quantity, 12)
        self.assertEqual(snapshots.nearest(timezone.now()).pk, snap.pk)
        self.assertIsNone(snapshots.nearest(timezone.now() - dt.timedelta(days=1)))

    def test_snapshot_headline_totals_are_live_accounts_only(self):
        live = investor("live-snap@ex.com")
        tester = investor("test-snap@ex.com")
        type(tester).objects.filter(pk=tester.pk).update(is_test=True)
        credit_user_balance(live, 40, source="test")
        credit_user_balance(tester, 1000, source="test")
        snap = snapshots.take(kind="manual")
        self.assertEqual(Decimal(snap.totals["balances"]), Decimal("40"))
        self.assertEqual(Decimal(snap.totals["including_test"]["balances"]), Decimal("1040"))
        self.assertEqual(snap.totals["rows"], 2)
        self.assertEqual(snap.totals["live_rows"], 1)

    def test_ledger_diff_and_overdue_withdrawal_lifecycle(self):
        u = investor("rc@ex.com")
        credit_user_balance(u, 50, source="test")
        UserBalance.objects.filter(user=u).update(current_balance=Decimal("70"))  # money without an entry
        r = reconciliation.run("ledger")
        ex = ReconException.objects.get(kind="ledger_diff")
        self.assertEqual((ex.amount_usd, ex.still_present, r.exceptions_found), (Decimal("20.00"), True, 1))
        ex.assignee = staff("fin@ex.com", "finance")
        ex.status = "in_progress"
        ex.save()
        reconciliation.run("ledger")  # same finding → same row, owner kept
        self.assertEqual(ReconException.objects.filter(kind="ledger_diff").count(), 1)
        ex.refresh_from_db()
        self.assertEqual(ex.status, "in_progress")
        UserBalance.objects.filter(user=u).update(current_balance=Decimal("50"))
        reconciliation.run("ledger")
        ex.refresh_from_db()
        self.assertFalse(ex.still_present)

        wd = request_withdrawal(u, Decimal("10"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(created_at=timezone.now() - dt.timedelta(days=4))
        reconciliation.run("operations")
        self.assertTrue(ReconException.objects.filter(kind="unmatched_withdrawal", subject_id=str(wd.pk)).exists())

    def test_onchain_diff_uses_chain_balance(self):
        from apps.properties.models import TokenMetadata

        p = prop("chainp")
        TokenMetadata.objects.update_or_create(property=p, defaults={"deployed_contract_address": "0x" + "1" * 40})
        holder("oc@ex.com", p, 10)
        with mock.patch("apps.chain.service.read_balance", return_value=10):
            reconciliation.run("onchain")
        self.assertFalse(ReconException.objects.filter(kind="ownership_diff", still_present=True).exists())
        with mock.patch("apps.chain.service.read_balance", return_value=7):
            reconciliation.run("onchain")
        ex = ReconException.objects.get(kind="ownership_diff")
        self.assertEqual(ex.actual, "7 on-chain")


class GatewayEventTests(TestCase):
    def test_stripe_event_duplicate_and_reversal(self):
        ev = {"id": "evt_1", "type": "payment_intent.succeeded",
              "data": {"object": {"id": "pi_1", "amount_received": 1050, "currency": "usd", "status": "succeeded"}}}
        a = gateway.record_stripe(ev)
        b = gateway.record_stripe(ev)
        self.assertEqual((a.amount, a.is_duplicate, b.is_duplicate), (Decimal("10.5"), False, True))
        r = gateway.record_stripe({"id": "evt_2", "type": "charge.refunded",
                                   "data": {"object": {"id": "ch_1", "payment_intent": "pi_1", "amount_refunded": 1050}}})
        self.assertTrue(r.is_reversal)
        self.assertEqual(r.external_ref, "pi_1")
        # A dispute closing / refund update is a follow-up, not a second reversal; a cancelled
        # intent that never succeeded took no money.
        for t in ("charge.dispute.closed", "charge.refund.updated", "payment_intent.canceled"):
            e = gateway.record_stripe({"id": f"evt_{t}", "type": t, "data": {"object": {"id": "pi_9"}}})
            self.assertFalse(e.is_reversal, t)
        bad = gateway.record_unverified("stripe", b"garbage")
        self.assertFalse(bad.signature_valid)
        self.assertEqual((bad.payload["bytes"], bad.payload["head"]), (7, "garbage"))
        self.assertNotIn("raw", bad.payload)
        with mock.patch.object(gateway, "UNVERIFIED_HOURLY_CAP", 1):
            self.assertIsNone(gateway.record_unverified("stripe", b"flood"))
        gateway.mark(a, handled=True)
        a.refresh_from_db()
        self.assertTrue(a.handled)

    def test_now_ipn_duplicate(self):
        info = {"payment_id": "555", "payment_status": "finished", "order_id": ""}
        x = gateway.record_now({"actually_paid": "12.5", "pay_currency": "usdttrc20"}, info)
        y = gateway.record_now({"actually_paid": "12.5", "pay_currency": "usdttrc20"}, info)
        self.assertEqual((x.currency, x.is_duplicate, y.is_duplicate), ("USDTTRC20", False, True))
        self.assertEqual(PaymentEvent.objects.count(), 2)


class ArchiveTests(TestCase):
    def test_local_kyc_upload_archived_once_with_checksum(self):
        from apps.kyc.models import KYCDocument, UserKYC

        u = investor("arc@ex.com")
        kyc = UserKYC.objects.get_or_create(user=u)[0]
        d = KYCDocument(kyc=kyc, document_type="passport", status="approved")
        d.file.save("passport.pdf", ContentFile(b"%PDF-1.4 test"), save=True)
        out = archive.run_archive(sumsub=False)
        self.assertEqual(out["local"]["kyc.KYCDocument"], {"archived": 1})
        doc = ArchivedDocument.objects.get(origin="kyc.kycdocument.file", origin_id=str(d.pk))
        self.assertEqual((doc.archive_status, doc.review_status, doc.party_user_id),
                         ("archived", "approved", u.pk))
        self.assertTrue(doc.file.name.startswith("control_archive/"))
        self.assertEqual(len(doc.sha256), 64)
        self.assertEqual(archive.run_archive(sumsub=False)["local"]["kyc.KYCDocument"], {"skipped": 1})

    @override_settings(SUMSUB_APP_TOKEN="t", SUMSUB_SECRET_KEY="s", SUMSUB_BASE_URL="https://api.sumsub.com")
    def test_sumsub_documents_archived_or_provider_only(self):
        from apps.kyc.models import UserKYC
        from apps.kyc.sumsub import SumsubError

        u = investor("ss@ex.com")
        kyc = UserKYC.objects.get_or_create(user=u)[0]
        kyc.sumsub_applicant_id = "app1"
        kyc.save()

        def fake(path, binary=False):
            if path.endswith("/one"):
                return {"inspectionId": "ins1", "info": {"idDocs": [
                    {"idDocType": "PASSPORT", "country": "EGY", "issuedDate": "2020-01-02", "validUntil": "2030-01-01"}]}}
            if path.endswith("/metadata/resources"):
                return {"items": [
                    {"id": 11, "idDocDef": {"idDocType": "PASSPORT", "country": "EGY"},
                     "addedDate": "2026-03-04 10:11:12",  # Sumsub sends naive UTC timestamps
                     "reviewResult": {"reviewAnswer": "GREEN"}, "fileMetadata": {"fileName": "p.jpg", "fileType": "image/jpeg"}},
                    {"id": 12, "idDocDef": {"idDocType": "SELFIE", "country": "EGY"}, "reviewResult": {}},
                    {"id": 13, "idDocDef": {"idDocType": "ID_CARD", "country": "EGY"}, "reviewResult": {}}]}
            if path.endswith("/11"):
                return (b"jpegbytes", "image/jpeg")
            err = SumsubError("Sumsub returned HTTP %s." % (403 if path.endswith("/12") else 500))
            err.http_status = 403 if path.endswith("/12") else 500
            raise err

        with mock.patch("apps.control.archive._sumsub_get", side_effect=fake):
            out = archive.archive_sumsub_applicant(kyc)
        self.assertEqual((out["archived"], out["provider_only"], out["failed"]), (1, 1, 1))
        p = ArchivedDocument.objects.get(origin_id="11")
        self.assertEqual((p.document_type, p.country, str(p.issued_on), str(p.expires_on), p.review_status),
                         ("PASSPORT", "EGY", "2020-01-02", "2030-01-01", "approved"))
        self.assertEqual(p.submitted_at.isoformat(), "2026-03-04T10:11:12+00:00")
        self.assertEqual(ArchivedDocument.objects.get(origin_id="12").archive_status, "provider_only")
        self.assertEqual(ArchivedDocument.objects.get(origin_id="13").archive_status, "failed")


class BackfillCommandTests(TestCase):
    def test_dry_run_writes_nothing_then_apply_links(self):
        u = investor("bf@ex.com")
        credit_user_balance(u, 20, source="test")
        wd = request_withdrawal(u, Decimal("5"), method="bank")
        BalanceTransaction.objects.filter(source="withdrawal").update(source_type="", source_id="", reference="")
        out = StringIO()
        call_command("control_backfill", "--dry-run", stdout=out)
        self.assertIn("DRY RUN", out.getvalue())
        self.assertEqual(BalanceTransaction.objects.get(source="withdrawal").source_id, "")
        call_command("control_backfill", stdout=StringIO())
        self.assertEqual(BalanceTransaction.objects.get(source="withdrawal").source_id, str(wd.pk))
        call_command("control_backfill", stdout=StringIO())  # idempotent
        _ = (OwnershipToken, balance)
