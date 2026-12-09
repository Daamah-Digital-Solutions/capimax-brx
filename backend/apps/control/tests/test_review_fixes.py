"""Regression tests for the independent review of the Phase 1 foundation: every finding that
was fixed has a test here that fails on the old behaviour."""
import datetime as dt
from decimal import Decimal
from unittest import mock

from django.db import transaction
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from apps.control import approvals, audit, fx, linking, platform_ledger, snapshots
from apps.control.models import (
    ApprovalRequest, AuditLog, PlatformBankAccount, PlatformLedgerEntry as PLE, Snapshot,
)
from apps.wallets.models import BalanceTransaction, Withdrawal
from apps.wallets.services import credit_user_balance, request_withdrawal

from .helpers import balance, holder, investor, prop, staff


class AuditRobustnessTests(TestCase):
    def _req(self, **meta):
        from apps.core.models import User

        r = RequestFactory().post("/api/x/", **meta)
        r.user = User.objects.filter(email="aud@ex.com").first() or investor("aud@ex.com")
        return r

    def test_malformed_forwarded_for_never_breaks_the_save_and_uses_proxy_entry(self):
        r = self._req(HTTP_X_FORWARDED_FOR="unknown, 203.0.113.9", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(audit._client_ip(r), "203.0.113.9")  # last hop = what nginx saw
        r2 = self._req(HTTP_X_FORWARDED_FOR="1.2.3.4:5678", REMOTE_ADDR="127.0.0.1")
        self.assertEqual(audit._client_ip(r2), "127.0.0.1")   # invalid → falls back
        token = audit._request_var.set(r2)
        try:
            u = investor("save@ex.com")
            credit_user_balance(u, 10, source="test")          # a money write inside the request
        finally:
            audit._request_var.reset(token)
        self.assertEqual(balance(u), Decimal("10"))

    def test_audit_failure_is_isolated_from_the_business_transaction(self):
        u = investor("iso@ex.com")
        with mock.patch.object(AuditLog.objects, "create", side_effect=Exception("db hiccup")):
            with transaction.atomic():
                credit_user_balance(u, 7, source="test")
        self.assertEqual(balance(u), Decimal("7"))

    def test_business_fields_logged_secrets_redacted_bank_masked(self):
        p = prop("audp")
        p.token_price = Decimal("123.00")
        p.save()
        row = AuditLog.objects.filter(target_id=str(p.pk), action="update").latest("at")
        self.assertEqual(row.changes["token_price"]["after"], "123.00")   # NOT redacted any more
        u = investor("pw@ex.com")
        u.set_password("another-strong-pw-1")
        u.save()
        row = AuditLog.objects.filter(target_id=str(u.pk), action="update").latest("at")
        self.assertEqual(row.changes["password"], {"before": "[redacted]", "after": "[redacted]"})
        from apps.lp.models import LiquidityProvider

        lp = LiquidityProvider.objects.create(user=investor("lpb@ex.com"), contact_name="L", email="lpb@ex.com",
                                              bank_iban="EG380019000500000000263180002")
        row = AuditLog.objects.get(target_id=str(lp.pk), action="create")
        self.assertEqual(row.changes["bank_iban"]["after"], "•••• 0002")

    def test_bulk_update_recorded_with_log_update(self):
        u = investor("bulk@ex.com")
        credit_user_balance(u, 50, source="test")
        wd = request_withdrawal(u, Decimal("20"), method="bank")
        audit.log_update(Withdrawal, wd.pk, {"fee_amount": (Decimal("1.5"), Decimal("0"))}, note="instant refund")
        row = AuditLog.objects.filter(target_id=str(wd.pk), meta__via="bulk update").get()
        self.assertEqual(row.changes["fee_amount"], {"before": "1.5", "after": "0"})
        self.assertIsNone(audit.log_update(Withdrawal, wd.pk, {"fee_amount": (1, 1)}))  # no change → no row

    def test_deferred_instance_delete_and_save(self):
        u = investor("def@ex.com")
        from apps.support.models import SupportTicket

        t = SupportTicket.objects.create(user=u, subject="Hi", details="x")
        only = SupportTicket.objects.only("id", "subject").get(pk=t.pk)
        only.subject = "Hello"
        only.save(update_fields=["subject"])
        row = AuditLog.objects.filter(target_id=str(t.pk), action="update").latest("at")
        self.assertEqual(set(row.changes), {"subject"})
        SupportTicket.objects.only("id").get(pk=t.pk).delete()    # used to raise DoesNotExist
        self.assertTrue(AuditLog.objects.filter(target_id=str(t.pk), action="delete").exists())


class RobustHooksTests(TestCase):
    def test_failing_control_hook_does_not_drop_platform_hooks(self):
        ran = []
        u = investor("hook@ex.com")
        credit_user_balance(u, 30, source="test")
        with mock.patch.object(platform_ledger, "project_by_ref", side_effect=RuntimeError("boom")):
            with self.captureOnCommitCallbacks(execute=True):
                with transaction.atomic():
                    request_withdrawal(u, Decimal("10"), method="bank")      # control hooks queued
                    transaction.on_commit(lambda: ran.append("payout"))       # the platform's own hook
        self.assertEqual(ran, ["payout"])


class LedgerCorrectnessTests(TestCase):
    def _inv(self, p, u, method, fee, discount="0", minted=None):
        from apps.investments.models import Investment

        return Investment.objects.create(
            user=u, property=p, property_name=p.name, amount_invested=Decimal("1000"), token_amount=10,
            token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
            payment_method=method, payment_status="completed", fee_amount=Decimal(fee),
            discount_amount=Decimal(discount), minted_at=minted)

    def test_plan_split_keeps_the_fee_booked_once_at_the_original_date(self):
        from apps.investments.models import PLAN_SPLIT_METHOD

        p = prop("splitp")
        sold = timezone.now() - dt.timedelta(days=40)
        orig = self._inv(p, investor("o@ex.com"), "card", "20.00", minted=sold)
        # The split moves 6.00 of the fee onto the buyer's new investment (same minted_at).
        new = self._inv(p, investor("n@ex.com"), PLAN_SPLIT_METHOD, "6.00", minted=sold)
        orig.fee_amount = Decimal("14.00")
        orig.save()
        for i in (orig, new):
            platform_ledger.project(i)
        fees = PLE.objects.filter(category="purchase_fee")
        self.assertEqual(sum(e.amount_usd for e in fees), Decimal("20.00"))
        self.assertEqual({e.occurred_at for e in fees}, {sold})

    def test_entry_dates_do_not_move_on_later_saves(self):
        p = prop("datep")
        inv = self._inv(p, investor("d@ex.com"), "card", "5.00")
        platform_ledger.project(inv)
        first = PLE.objects.get(source_id=str(inv.pk), category="purchase_fee").occurred_at
        inv.notes = "edited later" if hasattr(inv, "notes") else ""
        inv.save()
        platform_ledger.project(inv)
        self.assertEqual({e.occurred_at for e in PLE.objects.filter(source_id=str(inv.pk))}, {first})

    def test_withdrawal_cash_out_is_net_of_the_instant_fee(self):
        u = investor("net@ex.com")
        credit_user_balance(u, 200, source="test")
        wd = request_withdrawal(u, Decimal("100"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(status="completed", fee_amount=Decimal("1.50"),
                                                   processed_at=timezone.now())
        wd.refresh_from_db()
        platform_ledger.project(wd)
        books = {(e.book, e.category): e.amount_usd for e in PLE.objects.filter(source_id=str(wd.pk))}
        self.assertEqual(books[("client_money", "withdrawal")], Decimal("-98.50"))
        self.assertEqual(books[("revenue", "withdrawal_fee")], Decimal("1.50"))

    def test_payment_succeeded_at_set_once_and_rate_is_the_quote(self):
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        p = prop("sucp")
        inv = Investment.objects.create(user=investor("s@ex.com"), property=p, property_name=p.name,
                                        amount_invested=Decimal("100"), token_amount=1, token_symbol="BRX1",
                                        price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
                                        payment_method="crypto", payment_status="pending")
        pay = Payment.objects.create(investment=inv, provider="nowpayments", nowpayments_payment_id="np1",
                                     amount=Decimal("100"), pay_currency="usdttrc20", pay_amount=Decimal("100.5"),
                                     received_amount=Decimal("90.00"), status="pending")
        with self.captureOnCommitCallbacks(execute=True):
            pay.status = "succeeded"
            pay.save()
        pay.refresh_from_db()
        stamped = pay.succeeded_at
        self.assertIsNotNone(stamped)
        self.assertEqual((pay.amount_usd, pay.fx_rate), (Decimal("90.00"), Decimal("0.9950248756")))
        self.assertEqual(fx.coin_amount_paid(pay), Decimal("90.45000000"))
        with self.captureOnCommitCallbacks(execute=True):
            pay.failure_reason = "note"
            pay.save()
        pay.refresh_from_db()
        self.assertEqual(pay.succeeded_at, stamped)
        e = PLE.objects.get(source_type="payments.payment", source_id=str(pay.pk))
        self.assertEqual((e.occurred_at, e.amount_original), (stamped, Decimal("90.45000000")))


class ApprovalSafetyTests(TestCase):
    def setUp(self):
        self.maker = staff("m@ex.com", "finance")
        self.checker = staff("c@ex.com", "executive")

    def test_stripe_withdrawal_in_flight_cannot_be_settled_by_hand(self):
        u = investor("sw@ex.com")
        credit_user_balance(u, 100, source="test")
        wd = request_withdrawal(u, Decimal("50"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(provider="stripe", status="processing")
        for action in ("withdrawal_failed", "withdrawal_paid"):
            with self.assertRaises(approvals.ApprovalError) as ctx:
                approvals.request_approval(ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker,
                                           reason="Stripe looks stuck", payload={"action": action, "target_id": str(wd.pk)})
            self.assertEqual(ctx.exception.code, "automatic_in_flight")
        # Filed while pending, but the automatic payout started before the approval → refused.
        Withdrawal.objects.filter(pk=wd.pk).update(status="pending")
        req = approvals.request_approval(ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker,
                                         reason="Payout failed", payload={"action": "withdrawal_failed",
                                                                          "target_id": str(wd.pk)})
        Withdrawal.objects.filter(pk=wd.pk).update(status="processing")
        req = approvals.approve(req.pk, checker=self.checker)
        self.assertEqual((req.status, req.result["code"]), ("failed", "automatic_in_flight"))
        self.assertEqual(balance(u), Decimal("50"))   # nothing refunded

    def test_distribution_refused_when_holders_changed_since_the_request(self):
        p = prop("stale")
        a = holder("sa@ex.com", p, 50)
        req = approvals.request_approval(ApprovalRequest.Kind.DISTRIBUTION, maker=self.maker, reason="Q2 rent",
                                         payload={"property_slug": p.slug, "pool_amount_usd": "100"})
        holder("sb@ex.com", p, 50)                     # a new holder appears before approval
        req = approvals.approve(req.pk, checker=self.checker)
        self.assertEqual((req.status, req.result["code"]), ("failed", "stale_split"))
        from apps.distributions.models import Distribution

        self.assertEqual(Distribution.objects.count(), 0)
        self.assertEqual(balance(a), Decimal("0"))

    def test_distribution_rejects_foreign_rent_period_and_bad_date(self):
        from apps.control.models import RentPeriod

        p, other = prop("rp1"), prop("rp2")
        holder("rh@ex.com", p, 10)
        rp = RentPeriod.objects.create(property=other, period_start=dt.date(2027, 1, 1), period_end=dt.date(2027, 3, 31))
        with self.assertRaises(approvals.ApprovalError):
            approvals.request_approval(ApprovalRequest.Kind.DISTRIBUTION, maker=self.maker, reason="Q1 rent",
                                       payload={"property_slug": p.slug, "pool_amount_usd": "10",
                                                "rent_period_id": str(rp.pk)})
        with self.assertRaises(approvals.ApprovalError):
            approvals.request_approval(ApprovalRequest.Kind.DISTRIBUTION, maker=self.maker, reason="Q1 rent",
                                       payload={"property_slug": p.slug, "pool_amount_usd": "10", "pay_date": "31/03"})

    def test_commission_paid_only_through_the_brokers_completed_withdrawal(self):
        from apps.broker.models import BrokerCommission, BrokerProfile

        bu = investor("bk@ex.com")
        broker = BrokerProfile.objects.create(user=bu, contact_name="B", email="bk@ex.com")
        c = BrokerCommission.objects.create(broker=broker, commission=Decimal("30"), gross=Decimal("1000"))
        with self.assertRaises(approvals.ApprovalError) as ctx:
            approvals.request_approval(ApprovalRequest.Kind.COMMISSION_PAYOUT, maker=self.maker, reason="Paid by bank",
                                       payload={"action": "mark_paid", "commission_ids": [str(c.pk)],
                                                "payout_reference": "BANK-123"})
        self.assertEqual(ctx.exception.code, "withdrawal_required")
        credit_user_balance(bu, 30, source="broker_commission")
        wd = request_withdrawal(bu, Decimal("30"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(status="completed", processed_at=timezone.now())
        req = approvals.request_approval(ApprovalRequest.Kind.COMMISSION_PAYOUT, maker=self.maker, reason="Cashed out",
                                         payload={"action": "mark_paid", "commission_ids": [str(c.pk)],
                                                  "payout_reference": wd.reference})
        approvals.approve(req.pk, checker=self.checker)
        c.refresh_from_db()
        self.assertEqual((c.status, c.paid_via_withdrawal_id), ("paid", wd.pk))
        self.assertEqual(balance(bu), Decimal("0"))   # no second payment anywhere

    def test_maker_or_checker_cannot_move_money_to_themselves(self):
        credit_user_balance(self.checker, 5, source="test")
        with self.assertRaises(approvals.ApprovalError) as ctx:
            approvals.request_approval(ApprovalRequest.Kind.BALANCE_ADJUSTMENT, maker=self.maker, reason="Correction of a posting",
                                       payload={"user_id": str(self.maker.pk), "direction": "credit",
                                                "amount": "10", "memo": "x"})
        self.assertEqual(ctx.exception.code, "conflict")
        req = approvals.request_approval(ApprovalRequest.Kind.BALANCE_ADJUSTMENT, maker=self.maker, reason="Correction of a posting",
                                         payload={"user_id": str(self.checker.pk), "direction": "credit",
                                                  "amount": "10", "memo": "x"})
        with self.assertRaises(approvals.ApprovalError) as ctx:
            approvals.approve(req.pk, checker=self.checker)
        self.assertEqual(ctx.exception.code, "conflict")
        self.assertEqual(balance(self.checker), Decimal("5"))


class MiscFixesTests(TestCase):
    def test_month_end_snapshot_is_the_one_taken_on_the_first(self):
        tz = timezone.get_current_timezone()
        first = timezone.make_aware(dt.datetime(2027, 2, 1, 0, 5), tz)
        last = timezone.make_aware(dt.datetime(2027, 1, 31, 0, 5), tz)
        self.assertEqual(snapshots.take(as_of=first).kind, Snapshot.Kind.MONTH_END)
        self.assertEqual(snapshots.take(as_of=last).kind, Snapshot.Kind.DAILY)

    def test_stripe_withdrawal_has_no_platform_bank_account(self):
        PlatformBankAccount.objects.create(code="payout", label="Payout", is_default_payout=True)
        u = investor("sp@ex.com")
        credit_user_balance(u, 100, source="test")
        wd = request_withdrawal(u, Decimal("20"), method="bank")
        self.assertIsNotNone(wd.platform_account_id)
        wd.provider = "stripe"
        wd.save(update_fields=["provider"])
        wd.refresh_from_db()
        self.assertIsNone(wd.platform_account_id)

    @override_settings(MEDIA_ROOT=None)
    def test_generic_private_media_never_serves_control_files(self):
        import os
        import tempfile

        from django.http import Http404

        from apps.core.private_media import private_media

        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "control_archive"), exist_ok=True)
        with open(os.path.join(root, "control_archive", "a.pdf"), "wb") as fh:
            fh.write(b"%PDF")
        r = RequestFactory().get("/")
        r.user = staff("st@ex.com", superuser=True)
        with override_settings(MEDIA_ROOT=root), self.assertRaises(Http404):
            private_media(r, "control_archive/a.pdf")

    def test_reconciliation_job_heals_missing_ledger_entries(self):
        from apps.control import jobs
        from apps.control.models import ControlJob

        u = investor("heal@ex.com")
        credit_user_balance(u, 100, source="test")
        wd = request_withdrawal(u, Decimal("40"), method="bank")
        Withdrawal.objects.filter(pk=wd.pk).update(status="completed", processed_at=timezone.now())
        self.assertFalse(PLE.objects.filter(source_id=str(wd.pk)).exists())   # live hook "missed" it
        with override_settings(CONTROL_JOBS_THREAD=False):
            job = jobs.enqueue("reconciliation", params={"kinds": ["ledger"]})
            jobs.run_pending()
        job = ControlJob.objects.get(pk=job.pk)
        self.assertEqual(job.status, "done", job.error)
        self.assertTrue(PLE.objects.filter(source_id=str(wd.pk), category="withdrawal").exists())

    _ = (BalanceTransaction, linking)
