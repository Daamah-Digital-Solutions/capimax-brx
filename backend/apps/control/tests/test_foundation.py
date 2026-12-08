"""Phase 1 — data foundation & security: refs (DF-01), roles & masking (DF-15/RL), audit
(DF-14), maker-checker (MC-01..03), jobs (DF-19), ledger links (DF-03)."""
from decimal import Decimal

from django.test import TestCase, override_settings

from apps.control import approvals, audit, jobs, ledger
from apps.control.models import (
    CAPABILITIES, ApprovalRequest, AuditLog, ControlJob, StaffRole,
)
from apps.control.permissions import BUILTIN_ROLES, grant_for, mask_value
from apps.control.refs import ref, resolve
from apps.wallets.models import BalanceTransaction, Deposit, Withdrawal
from apps.wallets.services import credit_user_balance, request_withdrawal

from .helpers import balance, holder, investor, prop, staff


class RefsTests(TestCase):
    def test_generated_and_business_refs_resolve(self):
        u = investor("r1@ex.com")
        credit_user_balance(u, 100, source="test")
        wd = request_withdrawal(u, Decimal("10"), method="bank")
        self.assertTrue(wd.reference.startswith("WD-"))
        self.assertEqual(ref(wd), wd.reference)  # business ref kept
        label, qs = resolve(wd.reference.lower())
        self.assertEqual((label, qs.get().pk), ("wallets.withdrawal", wd.pk))
        e = BalanceTransaction.objects.filter(source="withdrawal").get()
        r = ref(e)
        self.assertRegex(r, r"^ENT-[0-9A-F]{12}$")
        self.assertEqual(resolve(r)[1].get().pk, e.pk)
        self.assertEqual(resolve(r[:12])[1].get().pk, e.pk)  # short 8-hex form still resolves
        self.assertIsNone(resolve("XYZ-123"))
        self.assertIsNone(resolve("ENT-NOTHEX!"))
        self.assertIsNone(resolve(""))


class RolesTests(TestCase):
    def test_builtin_roles_exact_matrix(self):
        self.assertEqual(StaffRole.objects.filter(is_builtin=True).count(), 8)
        for code, _en, _ar, levels in BUILTIN_ROLES:
            r = StaffRole.objects.get(code=code)
            self.assertEqual([r.permissions[c] for c in CAPABILITIES], [str(x) for x in levels])

    def test_grant_rules(self):
        self.assertIsNone(grant_for(investor("inv@ex.com")))          # not staff
        self.assertIsNone(grant_for(staff("norole@ex.com")))          # staff without a role
        g = grant_for(staff("su@ex.com", superuser=True))
        self.assertEqual(g.role_code, "general_manager")
        self.assertTrue(all(g.level(c) == "full" for c in CAPABILITIES))
        cs = grant_for(staff("cs@ex.com", "customer_service"))
        self.assertEqual(cs.column_mode(None), "hidden")              # numbers: none
        self.assertEqual(cs.column_mode("bank"), "masked")
        dd = grant_for(staff("dd@ex.com", "external_dd"))
        self.assertEqual(dd.column_mode("personal"), "masked")
        self.assertEqual(dd.column_mode("id_documents"), "hidden")

    def test_masking(self):
        self.assertEqual(mask_value("ahmed@example.com", "personal"), "a•••@e•••")
        self.assertEqual(mask_value("Ahmed Ali", "personal"), "A••• A•••")
        self.assertEqual(mask_value("SA0380000000608010167519", "bank"), "•••• 7519")
        self.assertEqual(mask_value("", "personal"), "")


class AuditTests(TestCase):
    def test_create_update_delete_with_diff_and_redaction(self):
        u = investor("aud@ex.com")
        created = AuditLog.objects.filter(target_type="core.user", target_id=str(u.pk), action="create").get()
        self.assertEqual(created.changes["password"]["after"], "[redacted]")
        self.assertEqual(created.source, "system")
        u.is_email_verified = True
        u.save()
        upd = AuditLog.objects.filter(target_id=str(u.pk), action="update").get()
        self.assertEqual(upd.changes, {"is_email_verified": {"before": False, "after": True}})
        u.save()  # no change → no row
        self.assertEqual(AuditLog.objects.filter(target_id=str(u.pk), action="update").count(), 1)
        u.set_password("another-pass-123")
        u.save()
        pw = AuditLog.objects.filter(target_id=str(u.pk), action="update").latest("id")
        self.assertEqual(pw.changes["password"], {"before": "[redacted]", "after": "[redacted]"})
        pk = str(u.pk)
        u.delete()
        self.assertTrue(AuditLog.objects.filter(target_id=pk, action="delete").exists())

    def test_rolled_back_change_leaves_no_audit(self):
        from django.db import transaction

        before = AuditLog.objects.count()
        try:
            with transaction.atomic():
                investor("rb@ex.com")
                raise RuntimeError
        except RuntimeError:
            pass
        self.assertEqual(AuditLog.objects.count(), before)

    def test_login_event_and_suspended(self):
        from django.contrib.auth.models import update_last_login

        u = investor("login@ex.com")
        update_last_login(None, u)
        self.assertTrue(AuditLog.objects.filter(target_id=str(u.pk), action="login").exists())
        n = AuditLog.objects.count()
        with audit.suspended():
            investor("quiet@ex.com")
        self.assertEqual(AuditLog.objects.count(), n)

    def test_excluded_models_not_audited(self):
        jobs_before = AuditLog.objects.filter(target_type="control.controljob").count()
        ControlJob.objects.create(kind="export")
        self.assertEqual(AuditLog.objects.filter(target_type="control.controljob").count(), jobs_before)


class ApiAuditActorTests(TestCase):
    def test_request_actor_and_role_recorded(self):
        from rest_framework.test import APIClient

        gm = staff("gm@ex.com", "general_manager")
        c = APIClient()
        c.force_authenticate(gm)
        # Any authenticated write through the API: the staff member edits their own profile.
        res = c.patch("/api/auth/me/profile/", {"phone": "+201000000000"}, format="json")
        self.assertEqual(res.status_code, 200)
        row = AuditLog.objects.filter(target_type="core.profile", action="update").latest("id")
        self.assertEqual(row.changes["phone"]["after"], "+201000000000")
        self.assertEqual(row.actor_id, gm.pk)
        self.assertEqual(row.actor_role, "general_manager")
        self.assertEqual(row.source, "api")


@override_settings(CONTROL_JOBS_THREAD=False)
class MakerCheckerTests(TestCase):
    def setUp(self):
        self.maker = staff("maker@ex.com", "finance")
        self.checker = staff("checker@ex.com", "executive")
        self.ops = staff("ops@ex.com", "operations")      # edit but no approve
        self.cs = staff("cs@ex.com", "customer_service")  # edit but no approve
        self.inv = investor("client@ex.com")
        credit_user_balance(self.inv, 100, source="test")

    def _adj(self, direction="credit", amount="25.00"):
        return approvals.request_approval(
            ApprovalRequest.Kind.BALANCE_ADJUSTMENT, maker=self.maker, reason="Goodwill correction",
            payload={"user_id": str(self.inv.pk), "direction": direction, "amount": amount,
                     "memo": "Correction"})

    def test_adjustment_not_executed_before_approval_and_before_after_recorded(self):
        req = self._adj()
        self.assertEqual(req.status, "pending")
        self.assertEqual(balance(self.inv), Decimal("100"))
        self.assertEqual(req.before, {"balance": "100.00"})
        self.assertEqual(req.after, {"balance": "125.00"})
        self.assertTrue(AuditLog.objects.filter(action="request", target_id=str(req.pk)).exists())

    def test_same_person_cannot_approve(self):
        # finance may both file and approve — still never their own request
        req = approvals.request_approval(
            ApprovalRequest.Kind.BALANCE_ADJUSTMENT, maker=self.maker, reason="Self test",
            payload={"user_id": str(self.inv.pk), "direction": "credit", "amount": "5", "memo": "x"})
        with self.assertRaises(approvals.ApprovalError) as cm:
            approvals.approve(req.pk, checker=self.maker)
        self.assertEqual(cm.exception.code, "same_person")
        self.assertEqual(balance(self.inv), Decimal("100"))

    def test_role_without_approve_cannot_approve(self):
        req = self._adj()
        with self.assertRaises(approvals.ApprovalError):
            approvals.approve(req.pk, checker=self.ops)
        self.assertEqual(ApprovalRequest.objects.get(pk=req.pk).status, "pending")

    def test_approval_executes_with_linked_entry(self):
        req = self._adj()
        req = approvals.approve(req.pk, checker=self.checker, note="ok")
        self.assertEqual(req.status, "approved")
        self.assertEqual(balance(self.inv), Decimal("125"))
        e = BalanceTransaction.objects.get(source="balance_adjustment")
        self.assertEqual((e.source_type, e.source_id), ("control.approvalrequest", str(req.pk)))
        self.assertEqual(e.balance_after, Decimal("125"))
        self.assertTrue(AuditLog.objects.filter(action="approve", target_id=str(req.pk)).exists())
        upd = AuditLog.objects.filter(target_type="wallets.userbalance", action="update").latest("id")
        self.assertEqual(upd.actor_id, self.checker.pk)
        with self.assertRaises(approvals.ApprovalError):
            approvals.approve(req.pk, checker=staff("third@ex.com", "finance"))  # already decided

    def test_debit_beyond_balance_refused_and_failure_recorded(self):
        with self.assertRaises(approvals.ApprovalError):
            self._adj("debit", "500")
        req = self._adj("debit", "80")
        from apps.wallets.services import debit_user_balance

        debit_user_balance(self.inv, 50, source="test")  # balance drops to 50 meanwhile
        req = approvals.approve(req.pk, checker=self.checker)
        self.assertEqual(req.status, "failed")
        self.assertEqual(req.result["code"], "insufficient_balance")
        self.assertEqual(balance(self.inv), Decimal("50"))

    def test_reject_and_cancel(self):
        req = self._adj()
        with self.assertRaises(approvals.ApprovalError):
            approvals.reject(req.pk, checker=self.checker, note="")
        req = approvals.reject(req.pk, checker=self.checker, note="Not justified")
        self.assertEqual(req.status, "rejected")
        self.assertEqual(balance(self.inv), Decimal("100"))
        req2 = self._adj()
        with self.assertRaises(approvals.ApprovalError):
            approvals.cancel(req2.pk, maker=self.checker)
        self.assertEqual(approvals.cancel(req2.pk, maker=self.maker).status, "cancelled")

    def test_role_without_edit_or_approve_cannot_file(self):
        with self.assertRaises(approvals.ApprovalError):
            approvals.request_approval(
                ApprovalRequest.Kind.BALANCE_ADJUSTMENT, maker=staff("aud@ex.com", "auditor"),
                reason="Should fail", payload={"user_id": str(self.inv.pk), "direction": "credit",
                                               "amount": "1", "memo": "x"})

    def test_manual_settlement_withdrawal_paid_and_failed(self):
        wd = request_withdrawal(self.inv, Decimal("40"), method="bank")
        self.assertEqual(balance(self.inv), Decimal("60"))
        req = approvals.request_approval(
            ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker, reason="Bank confirmed",
            payload={"action": "withdrawal_paid", "target_id": str(wd.pk), "payout_reference": "TT-991"})
        wd.refresh_from_db()
        self.assertEqual(wd.status, "pending")
        approvals.approve(req.pk, checker=self.checker)
        wd.refresh_from_db()
        self.assertEqual((wd.status, wd.payout_reference), ("completed", "TT-991"))

        wd2 = request_withdrawal(self.inv, Decimal("10"), method="bank")
        req2 = approvals.request_approval(
            ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker, reason="Bank bounced",
            payload={"action": "withdrawal_failed", "target_id": str(wd2.pk), "failure_reason": "IBAN"})
        self.assertEqual(req2.after["balance"], "60.00")
        approvals.approve(req2.pk, checker=self.checker)
        self.assertEqual(balance(self.inv), Decimal("60"))

    def test_manual_settlement_bank_deposit(self):
        dep = Deposit.objects.create(user=self.inv, amount=Decimal("30"), payment_method="bank",
                                     status=Deposit.Status.PENDING)
        req = approvals.request_approval(
            ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker, reason="Proof verified",
            payload={"action": "deposit_approve", "target_id": str(dep.pk)})
        self.assertEqual(balance(self.inv), Decimal("100"))
        approvals.approve(req.pk, checker=self.checker)
        self.assertEqual(balance(self.inv), Decimal("130"))
        e = BalanceTransaction.objects.get(source="deposit")
        self.assertEqual((e.source_type, e.source_id), ("wallets.deposit", str(dep.pk)))
        with self.assertRaises(approvals.ApprovalError):  # cannot settle twice
            approvals.request_approval(
                ApprovalRequest.Kind.MANUAL_SETTLEMENT, maker=self.maker, reason="again",
                payload={"action": "deposit_approve", "target_id": str(dep.pk)})

    def test_distribution_previewed_then_credited_only_on_approval(self):
        p = prop("distp")
        a = holder("ha@ex.com", p, 75)
        b = holder("hb@ex.com", p, 25)
        req = approvals.request_approval(
            ApprovalRequest.Kind.DISTRIBUTION, maker=self.maker, reason="Q1 rent",
            payload={"property_slug": p.slug, "pool_amount_usd": "1000", "period_label": "Q1 2027",
                     "dist_type": "quarterly", "pay_date": "2027-03-31"})
        from apps.distributions.models import Distribution

        self.assertEqual(Distribution.objects.count(), 0)          # preview rolled back
        self.assertEqual((balance(a), balance(b)), (Decimal("0"), Decimal("0")))
        split = {r["email"]: r["amount"] for r in req.after["split"]}
        self.assertEqual(split, {"ha@ex.com": "750.00", "hb@ex.com": "250.00"})
        req = approvals.approve(req.pk, checker=self.checker)
        self.assertEqual(req.status, "approved")
        self.assertEqual((balance(a), balance(b)), (Decimal("750"), Decimal("250")))
        d = Distribution.objects.get()
        self.assertEqual(d.declared_by_id, self.maker.pk)
        e = BalanceTransaction.objects.filter(source="distribution").first()
        self.assertEqual(e.source_type, "distributions.distributionpayout")


@override_settings(CONTROL_JOBS_THREAD=False)
class JobsTests(TestCase):
    def test_run_success_failure_and_stuck(self):
        from django.utils import timezone

        jobs._load_handlers()                       # real handlers first, then the test's stand-in
        real = jobs.HANDLERS.get("snapshot")
        self.addCleanup(jobs.HANDLERS.__setitem__, "snapshot", real)   # never leak into other tests
        calls = []

        @jobs.handler("snapshot")
        def _ok(job):
            calls.append(job.pk)
            job.row_count = 3

        ok = jobs.enqueue("snapshot", title="t")
        bad = jobs.enqueue("no_such_kind")  # no handler registered → failed, not raised
        self.assertEqual(jobs.run_pending(), 2)
        ok.refresh_from_db()
        bad.refresh_from_db()
        self.assertEqual((ok.status, ok.row_count, ok.progress), ("done", 3, 100))
        self.assertEqual(bad.status, "failed")
        self.assertIn("No handler", bad.error)
        self.assertEqual(jobs.run_pending(), 0)  # nothing runs twice
        stuck = ControlJob.objects.create(kind="snapshot", status="running", attempts=1,
                                          started_at=timezone.now() - jobs.STUCK_AFTER * 2)
        self.assertEqual(jobs.requeue_stuck(), 1)
        stuck.refresh_from_db()
        self.assertEqual(stuck.status, "queued")
        # A long job that is still alive (fresh heartbeat) is never re-queued.
        alive = ControlJob.objects.create(kind="snapshot", status="running", attempts=1,
                                          started_at=timezone.now() - jobs.STUCK_AFTER * 5,
                                          heartbeat_at=timezone.now())
        self.assertEqual(jobs.requeue_stuck(), 0)
        # A run that was superseded (re-claimed as a later attempt) cannot overwrite the newer run.
        ControlJob.objects.filter(pk=stuck.pk).delete()
        first = jobs._claim(alive.pk) or ControlJob.objects.get(pk=alive.pk)
        ControlJob.objects.filter(pk=alive.pk).update(attempts=7)
        first.attempts = 1
        jobs._execute(first)
        alive.refresh_from_db()
        self.assertEqual((alive.status, alive.attempts), ("running", 7))
        jobs.HANDLERS.pop("snapshot", None)


class LedgerLinkTests(TestCase):
    def test_live_links_and_backfill(self):
        u = investor("led@ex.com")
        credit_user_balance(u, 50, source="test")
        wd = request_withdrawal(u, Decimal("20"), method="bank")
        e = BalanceTransaction.objects.get(source="withdrawal")
        self.assertEqual((e.source_type, e.source_id, e.reference), ("wallets.withdrawal", str(wd.pk), str(wd.pk)))
        self.assertEqual(e.balance_after, Decimal("30"))
        # Simulate a legacy row (pre-DF-03): no link, no reference, no balance_after.
        BalanceTransaction.objects.filter(pk=e.pk).update(source_type="", source_id="", reference="",
                                                          balance_after=None)
        stats = ledger.backfill_links()
        self.assertEqual(stats["linked"], 1)
        e.refresh_from_db()
        self.assertEqual(e.source_id, str(wd.pk))
        out = ledger.backfill_balance_after()
        e.refresh_from_db()
        self.assertEqual(e.balance_after, Decimal("30"))
        self.assertEqual(out["unexplained"], [])

    def test_resolve_source(self):
        self.assertEqual(ledger.resolve_source("deposit", "demo-seed-deposit"), ("", ""))
        self.assertEqual(ledger.resolve_source("unknown", "x"), ("", ""))
        u = investor("rs@ex.com")
        credit_user_balance(u, 5, source="test")
        wd = request_withdrawal(u, Decimal("5"), method="bank")
        self.assertEqual(ledger.resolve_source("withdrawal_refund", str(wd.pk)), ("wallets.withdrawal", str(wd.pk)))
        self.assertEqual(ledger.resolve_source("withdrawal_refund", wd.reference), ("wallets.withdrawal", str(wd.pk)))
        _ = Withdrawal
