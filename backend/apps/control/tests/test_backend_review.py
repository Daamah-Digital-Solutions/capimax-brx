"""Backend review against the approved proposal (2026-12-07) — one test per finding id in
docs/control-center/BACKEND_REVIEW.md (B2, B8, B9 …). Findings already covered next to their
feature live there instead (bank → test_finance, ledger / commissions → test_foundation2,
private media → apps/core/tests_private_media)."""
from django.test import TestCase

from apps.control.datasets import base as ds_base
from apps.control.models import AuditLog
from apps.control.permissions import grant_for

from .helpers import staff


def _ds(key):
    import apps.control.datasets as d

    d.load_all()
    return ds_base.REGISTRY[key]


class MakerCheckerTests(TestCase):
    def test_b8_an_approve_only_role_never_files_or_acts(self):
        from rest_framework.test import APIClient

        from apps.control import approvals
        from apps.control.models import ReconException

        from .helpers import investor

        ex = staff("exec@ex.com", "executive")                       # approve full, edit none
        inv = investor("i8@ex.com")
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals.request_approval("balance_adjustment", maker=ex, reason="Goodwill credit",
                                       payload={"user_id": str(inv.pk), "direction": "credit", "amount": "10"})
        self.assertEqual(e.exception.code, "forbidden")
        exc = ReconException.objects.create(kind="ledger_diff", key="k8", expected="1", actual="2")
        c = APIClient()
        c.force_authenticate(ex)
        self.assertEqual(c.post(f"/api/control/exceptions/{exc.pk}/action/", {"action": "start"},
                                format="json").status_code, 403)
        self.assertEqual(c.post("/api/control/finance/reconciliation/run/", {}, format="json").status_code, 403)
        self.assertEqual(c.post("/api/control/approvals/distribution-preview/", {"property_slug": "x", "pool_amount_usd": "5"},
                                format="json").status_code, 403)

    def test_b3_lp_withdrawal_transfer_and_estate_settlements_need_a_second_person(self):
        from decimal import Decimal

        from apps.control import approvals
        from apps.lp import payouts
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus

        from .helpers import investor

        fin1, fin2 = staff("f1@ex.com", "finance"), staff("f2@ex.com", "finance")
        lpu = investor("lp3@ex.com")
        lp = LiquidityProvider.objects.create(user=lpu, contact_name="LP", email=lpu.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED, current_balance=Decimal("1000"))
        paid = payouts.request_lp_withdrawal(lp.pk, "300", method="bank")
        failed = payouts.request_lp_withdrawal(lp.pk, "200", method="bank")
        r1 = approvals.request_approval("manual_settlement", maker=fin1, reason="Paid by bank transfer",
                                        payload={"action": "lp_withdrawal_paid", "target_id": str(paid.pk),
                                                 "payout_reference": "FT-1"})
        r2 = approvals.request_approval("manual_settlement", maker=fin1, reason="Bank rejected the payout",
                                        payload={"action": "lp_withdrawal_failed", "target_id": str(failed.pk)})
        paid.refresh_from_db()
        self.assertEqual(paid.status, "pending")                     # nothing happens before approval
        with self.assertRaises(approvals.ApprovalError):
            approvals.approve(r1.pk, checker=fin1)                   # never the same person
        # the LP is the one whose money moves → may be neither maker nor checker
        self.assertEqual(approvals._beneficiaries("manual_settlement", r1.payload, r1.after), {str(lpu.pk)})
        approvals.approve(r1.pk, checker=fin2)
        approvals.approve(r2.pk, checker=fin2)
        paid.refresh_from_db()
        failed.refresh_from_db()
        lp.refresh_from_db()
        self.assertEqual((paid.status, failed.status), ("completed", "failed"))
        self.assertEqual(lp.current_balance, Decimal("700"))         # 1000 − 300 − 200 + 200 returned

    def test_b3_admin_actions_file_requests_instead_of_settling(self):
        from decimal import Decimal
        from unittest import mock

        from django.contrib.admin.sites import site
        from django.test import RequestFactory

        from apps.control.models import ApprovalRequest
        from apps.lp import payouts
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus, LPTransaction

        from .helpers import investor

        fin = staff("fa@ex.com", "finance")
        lpu = investor("lp4@ex.com")
        lp = LiquidityProvider.objects.create(user=lpu, contact_name="LP", email=lpu.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED, current_balance=Decimal("500"))
        tx = payouts.request_lp_withdrawal(lp.pk, "100", method="bank")
        req = RequestFactory().post("/admin/")
        req.user = fin
        admin_obj = site._registry[LPTransaction]
        with mock.patch.object(admin_obj, "message_user"):
            admin_obj.action_paid(req, LPTransaction.objects.filter(pk=tx.pk))
            admin_obj.action_failed(req, LPTransaction.objects.filter(pk=tx.pk))
        tx.refresh_from_db()
        self.assertEqual(tx.status, "pending")
        self.assertEqual(sorted(ApprovalRequest.objects.filter(target_id=str(tx.pk)).values_list("payload__action", flat=True)),
                         ["lp_withdrawal_failed", "lp_withdrawal_paid"])


class InvestorDefinitionTests(TestCase):
    """A1 / A2 / A5 — who bought, who bought again, and who is active (§06 definition)."""

    def setUp(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.investments.models import Investment
        from apps.kyc.models import UserKYC
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor, prop

        self.gm = grant_for(staff("gm@ex.com", superuser=True))
        p = prop("defp")
        self.d = lambda y, m, day: timezone.make_aware(dt.datetime(y, m, day, 12))
        self.seller = investor("seller@ex.com")
        self.peer = investor("peer@ex.com")          # buys ONLY on the secondary market (no Investment row)
        self.late = investor("late@ex.com")          # first purchase on 10 June
        self.gifted = investor("gift@ex.com")        # only received units as a gift
        self.holder = investor("holder@ex.com")      # verified, holds units, no trade in the period
        for u in (self.seller, self.late, self.holder):
            inv = Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal("100"),
                                            token_amount=1, token_symbol="DEF", price_per_token=Decimal("100"),
                                            ownership_percentage=Decimal("0.1"), payment_method="card",
                                            payment_status="completed")
            when = self.d(2026, 6, 10) if u is self.late else self.d(2026, 1, 5)
            Investment.objects.filter(pk=inv.pk).update(created_at=when)
        Investment.objects.create(user=self.gifted, property=p, property_name=p.name, amount_invested=Decimal("0"),
                                  token_amount=1, token_symbol="DEF", price_per_token=Decimal("100"),
                                  ownership_percentage=Decimal("0.1"), payment_method="gift", payment_status="completed")
        for day in (3, 20):
            SecondaryMarketListing.objects.create(seller=self.seller, buyer=self.peer, property_id=p.slug,
                                                  property_name=p.name, token_symbol="DEF", token_amount=1,
                                                  total_value=Decimal("100"), status="completed",
                                                  completed_at=self.d(2026, 6, day))
        for u in (self.holder, self.seller, self.peer, self.late):
            UserKYC.objects.update_or_create(user=u, defaults={"status": "approved", "approved_at": self.d(2026, 1, 1)})
        # K-DEF: the definition is of a VERIFIED investor — one who traded without completed verification is not
        self.unverified = investor("unverified@ex.com")
        SecondaryMarketListing.objects.create(seller=self.seller, buyer=self.unverified, property_id=p.slug,
                                              property_name=p.name, token_symbol="DEF", token_amount=1,
                                              total_value=Decimal("100"), status="completed",
                                              completed_at=self.d(2026, 6, 25))
        from apps.wallets.models import OwnershipToken, UserWallet

        w, _ = UserWallet.objects.get_or_create(user=self.holder, defaults={"wallet_address": "0x" + "1" * 40})
        OwnershipToken.objects.create(wallet=w, property_id=p.slug, property_name=p.name, token_symbol="DEF",
                                      token_amount=1, status="active")
        from apps.core.models import User

        User.objects.filter(pk__in=[u.pk for u in (self.seller, self.peer, self.late, self.gifted, self.holder)]) \
            .update(date_joined=self.d(2026, 1, 1))     # registered before every period tested

    def _users(self, flt, period=None):
        ds = _ds("investors")
        params = {"filters": flt, "page_size": 100}
        rows = ds_base.query(ds, params, self.gm)["rows"]
        return {r["_id"] for r in rows}

    def test_a2_market_buyers_count_and_gifts_do_not(self):
        got = self._users({"buyer": True})
        self.assertIn(str(self.peer.pk), got)
        self.assertNotIn(str(self.gifted.pk), got)
        self.assertIn(str(self.peer.pk), self._users({"repeat": True}))     # two market purchases

    def test_a5_up_to_period_end_ignores_later_purchases(self):
        upto_9 = self._users({"buyer": {"to": "2026-06-09"}})
        self.assertNotIn(str(self.late.pk), upto_9)                         # bought on 10 June
        self.assertIn(str(self.peer.pk), upto_9)                            # first market buy on 3 June
        self.assertNotIn(str(self.peer.pk), self._users({"repeat": {"to": "2026-06-09"}}))  # 2nd buy on 20 June
        from apps.control import kpis

        k03 = kpis.compute(kpis.BY_CODE["K-03"], self.gm, {"from": "2026-06-01", "to": "2026-06-09"})
        self.assertEqual(k03["drill"]["params"]["filters"]["buyer"], {"to": "2026-06-09"})
        self.assertEqual(k03["value"], "3")             # seller + holder (January) + peer (market, 3 June); not late

    def test_a1_active_investor_is_the_approved_definition(self):
        from apps.control import kpis
        from django.utils import timezone

        today = timezone.localdate()
        june = {"from": "2026-06-01", "to": "2026-06-30"}
        got = self._users({"active": june})
        # bought or sold in June: late (primary 10 Jun), peer (bought), seller (sold)
        self.assertTrue({str(self.late.pk), str(self.peer.pk), str(self.seller.pk)} <= got)
        self.assertNotIn(str(self.gifted.pk), got)
        self.assertNotIn(str(self.unverified.pk), got)      # bought in June but never verified
        # a verified holder with no trade counts when the period ends today (current holdings)
        now = {"from": today.replace(day=1).isoformat(), "to": today.isoformat()}
        self.assertIn(str(self.holder.pk), self._users({"active": now}))
        k05 = kpis.compute(kpis.BY_CODE["K-05"], self.gm, june)
        self.assertEqual(k05["drill"]["dataset"], "investors")
        # M14-C3: no closing snapshot holds the units held on 30 June → unavailable, not the traders alone
        self.assertIsNone(k05["value"])
        self.assertIn("No closing snapshot", k05["unavailable_en"])
        # with the run that closed 30 June, the KPI counts exactly the investors the filter lists
        import datetime as dt

        from apps.control import snapshots
        from apps.control.models import Snapshot

        snapshots.take(kind=Snapshot.Kind.MONTH_END, as_of=timezone.make_aware(dt.datetime(2026, 7, 1, 0, 5)))
        got = self._users({"active": june})
        k05 = kpis.compute(kpis.BY_CODE["K-05"], self.gm, june)
        self.assertEqual(int(k05["value"]), len(got))
        self.assertIn(str(self.holder.pk), got)        # a verified holder on 30 June, from that snapshot


class SearchAndTextMaskingTests(TestCase):
    def test_b9_search_only_uses_fields_the_role_sees_raw(self):
        from apps.control.models import BankStatementLine, PlatformBankAccount

        acc = PlatformBankAccount.objects.create(code="cm", label="Client money", currency="USD")
        import datetime as dt
        from decimal import Decimal

        BankStatementLine.objects.create(account=acc, booked_on=dt.date(2026, 11, 2), amount=Decimal("50"),
                                         reference="SECRETREF9", counterparty="ACME LLC", description="Wire ACME")
        ds = _ds("statement_lines")
        cs = grant_for(staff("cs9@ex.com", "customer_service"))      # bank masked
        fin = grant_for(staff("fin9@ex.com", "finance"))             # bank full
        for q in ("SECRETREF9", "ACME"):
            self.assertEqual(ds_base.query(ds, {"q": q}, cs)["total"], 0, q)
            self.assertEqual(ds_base.query(ds, {"q": q}, fin)["total"], 1, q)
        # identity-document fields are not searchable without that permission
        self.assertNotIn("verification_ref", ds_base.search_fields_for(_ds("documents"), cs))
        # an investor's bank name cannot be used to find people by a role that sees bank data masked
        self.assertFalse([f for f in ds_base.search_fields_for(_ds("bank_accounts"), cs) if "bank" in f])

    def test_b10_exception_text_follows_the_figures_permission(self):
        from apps.control.models import ReconException

        ReconException.objects.create(kind="bank_unmatched", key="b10", expected="a platform deposit",
                                      actual="2026-11-20 500.00 UNKNOWN-REF-77")
        ds = _ds("exceptions")
        cs = grant_for(staff("cs10@ex.com", "customer_service"))     # numbers none
        row = ds_base.query(ds, {"columns": ["expected", "actual", "kind"]}, cs)["rows"][0]
        self.assertNotIn("actual", row)
        dd = grant_for(staff("dd10@ex.com", "external_dd"))          # numbers masked
        row = ds_base.query(ds, {"columns": ["actual"]}, dd)["rows"][0]
        self.assertEqual(row["actual"], "•••")
        fin = grant_for(staff("fin10@ex.com", "finance"))
        self.assertIn("UNKNOWN-REF-77", ds_base.query(ds, {"columns": ["actual"]}, fin)["rows"][0]["actual"])


class StatementSubjectTests(TestCase):
    def test_e2_e3_subject_is_a_name_masked_like_the_lists(self):
        from decimal import Decimal

        from apps.broker.models import BrokerProfile
        from apps.control import reports
        from apps.core.models import Profile
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus

        from .helpers import investor

        inv = investor("investor@demo.capimaxbrx.com")
        Profile.objects.update_or_create(user=inv, defaults={"full_name": "Sara Adel"})
        lpu = investor("lpe@ex.com")
        lp = LiquidityProvider.objects.create(user=lpu, contact_name="Omar", company_name="Gulf Liquidity LLC",
                                              email=lpu.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED, current_balance=Decimal("0"))
        bu = investor("bro@ex.com")
        br = BrokerProfile.objects.create(user=bu, contact_name="Hany Broker", email=bu.email)
        gm = grant_for(staff("gm@ex.com", superuser=True))
        dd = grant_for(staff("dd@ex.com", "external_dd"))
        r07, r25, r39 = (reports.BY_CODE[c] for c in ("R-07", "R-25", "R-39"))
        self.assertEqual(reports.run(r07, gm, subject_id=str(inv.pk))["subject"]["label"], "Sara Adel")
        masked = reports.run(r07, dd, subject_id=str(inv.pk))["subject"]["label"]
        self.assertNotIn("Sara", masked)
        self.assertNotIn("@", masked)
        self.assertEqual(reports.run(r25, gm, subject_id=str(lp.pk))["subject"]["label"], "Gulf Liquidity LLC")
        self.assertEqual(reports.run(r39, gm, subject_id=str(br.pk))["subject"]["label"], "Hany Broker")
        # the file header carries the same masked label
        data, _name, _n = reports.build_report_file(r07, staff("dd2@ex.com", "external_dd"), "csv",
                                                    subject_id=str(inv.pk))
        text = data.decode("utf-8-sig")
        self.assertNotIn("investor@demo.capimaxbrx.com", text)
        self.assertNotIn("Sara Adel", text)


class AuditMaskingTests(TestCase):
    def test_b2_values_inside_a_diff_follow_their_own_permission(self):
        """A role that sees personal data but not figures / bank data must not read an amount or a bank
        reference inside an audit diff."""
        AuditLog.objects.create(action="update", target_type="control.bankstatementline", target_id="x",
                                actor_label="fin@ex.com",
                                changes={"amount": {"before": "0", "after": "500.00"},
                                         "reference": {"before": "", "after": "UNKNOWN-REF-77"},
                                         "counterparty": {"before": "", "after": "ACME LLC"},
                                         "matched_type": {"before": "", "after": "wallets.deposit"}},
                                meta={"document_type": "passport", "rows": 3})
        ds = _ds("audit")
        cols = ["changes"]
        only = {"filters": {"target_type": "bankstatementline"}}
        # M15-C1: a role without figures (customer service) no longer opens the audit trail at all
        cs = grant_for(staff("cs@ex.com", "customer_service"))
        self.assertEqual(ds_base.query(ds, {"columns": cols, **only}, cs)["total"], 0)
        ex = grant_for(staff("ex@ex.com", "executive"))               # numbers full, bank masked
        ch = ds_base.query(ds, {"columns": cols, **only}, ex)["rows"][0]["changes"]
        self.assertEqual(ch["amount"], {"before": "0", "after": "500.00"})
        self.assertEqual(ch["reference"], "•••")
        self.assertEqual(ch["counterparty"], "•••")
        self.assertEqual(ch["matched_type"], {"before": "", "after": "wallets.deposit"})
        fin = grant_for(staff("fn@ex.com", "finance"))                # numbers + bank full
        ch = ds_base.query(ds, {"columns": cols, **only}, fin)["rows"][0]["changes"]
        self.assertEqual(ch["reference"], {"before": "", "after": "UNKNOWN-REF-77"})
        # access-log detail: the identity-document kind is hidden from a role without that permission
        AuditLog.objects.create(action="view_document", target_type="private_file", target_id="y",
                                meta={"document_type": "passport", "folder": "kyc_documents"})
        det = ds_base.query(_ds("access_log"), {"columns": ["detail"], "filters": {"target_type": "private_file"}}, ex)["rows"][0]["detail"]
        self.assertEqual(det["document_type"], "•••")


class PlanSplitSoldTests(TestCase):
    """C5 — a partial plan sale keeps its share of the primary sale: units sold / remaining /
    sales are unchanged by the split, and the period's figures stay on the original purchase date."""

    def setUp(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.installments.models import InstallmentPlan
        from apps.investments.models import Investment

        from .helpers import investor, prop

        self.p = prop("c5prop", token_supply=100, token_price=Decimal("10"))
        a, b = investor("c5a@ex.com"), investor("c5b@ex.com")

        def plan(u, **kw):
            return InstallmentPlan.objects.create(
                investor=u, property=self.p, property_name=self.p.name, total_amount=Decimal("60"),
                down_payment_amount=Decimal("0"), down_payment_percent=Decimal("0"), number_of_installments=3,
                installment_amount=Decimal("20"), duration_months=3, **kw)

        p1 = plan(a)
        p2 = plan(b, split_from=p1)
        orig = Investment.objects.create(user=a, property=self.p, property_name=self.p.name, amount_invested=Decimal("60"),
                                         token_amount=6, price_per_token=Decimal("10"), ownership_percentage=Decimal("6"), payment_method="card",
                                         payment_status="completed", is_installment=True, installment_plan=p1)
        split = Investment.objects.create(user=b, property=self.p, property_name=self.p.name, amount_invested=Decimal("40"),
                                          token_amount=4, price_per_token=Decimal("10"), ownership_percentage=Decimal("4"), payment_method="plan_split",
                                          payment_status="completed", is_installment=True, installment_plan=p2)
        jan = timezone.make_aware(dt.datetime(2026, 1, 15, 12))
        mar = timezone.make_aware(dt.datetime(2026, 3, 10, 12))
        Investment.objects.filter(pk=orig.pk).update(created_at=jan)
        Investment.objects.filter(pk=split.pk).update(created_at=mar)
        self.gm = grant_for(staff("gm5@ex.com", "general_manager"))

    def test_c5_units_sold_and_remaining_keep_the_split_share(self):
        res = ds_base.query(_ds("properties"), {"filters": {}, "q": "c5prop",
                                                "columns": ["name", "sold", "remaining", "sales"]}, self.gm)
        row = res["rows"][0]
        self.p.refresh_from_db()
        self.assertEqual((row["sold"], row["remaining"]), (10, self.p.token_supply - 10))
        self.assertEqual(str(row["sales"]), "100.00")

    def test_c5_period_figures_stay_on_the_original_purchase_date(self):
        from apps.control import kpis

        k08 = kpis.BY_CODE["K-08"]
        jan = kpis.eval_spec(k08.num, self.gm, {"from": "2026-01-01", "to": "2026-01-31"})[0]
        mar = kpis.eval_spec(k08.num, self.gm, {"from": "2026-03-01", "to": "2026-03-31"})[0]
        self.assertEqual((int(jan or 0), int(mar or 0)), (10, 0))
        g = ds_base.group(_ds("purchases"), {"filters": {"status": ["completed"], "primary": True},
                                             "group_by": ["period:month@sold_at"],
                                             "measures": [{"fn": "sum", "column": "units", "as": "u"}]}, self.gm)
        months = {str(r["period:month@sold_at"])[:7]: int(r["u"]) for r in g["groups"]}
        self.assertEqual(months, {"2026-01": 10})

    def test_a8_test_accounts_are_not_sales_but_still_take_units(self):
        from decimal import Decimal

        from apps.investments.models import Investment

        from .helpers import investor

        t = investor("tester8@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        Investment.objects.create(user=t, property=self.p, property_name=self.p.name, amount_invested=Decimal("30"),
                                  token_amount=3, price_per_token=Decimal("10"), ownership_percentage=Decimal("3"),
                                  payment_method="card", payment_status="completed")
        res = ds_base.query(_ds("properties"), {"q": "c5prop", "columns": ["sold", "test_units", "remaining",
                                                                          "sales", "buyers"]}, self.gm)
        row = res["rows"][0]
        self.p.refresh_from_db()
        self.assertEqual((row["sold"], row["test_units"], row["remaining"]), (10, 3, self.p.token_supply - 13))
        # the part buyer's 4 units are in "sold" and their $40 in "sales", so they are one of the buyers — as R-11
        # counts them (a part split off a plan already handed over whole is not: test_m04_followup)
        self.assertEqual((str(row["sales"]), row["buyers"]), ("100.00", 2))


class SmallFixTests(TestCase):
    """A11, A13, B11, B12, B14, B15, E5, E6, E8, E9, E10, E11."""

    def test_b11_a_rate_with_nothing_to_divide_by_is_unavailable(self):
        from decimal import Decimal

        from apps.control import kpis

        self.assertIsNone(kpis._rate(Decimal("3"), Decimal("0")))
        self.assertEqual(Decimal(str(kpis._rate(Decimal("1"), Decimal("4")))), Decimal("25"))

    def test_a11_a13_cancelled_installments_and_unapproved_lps_are_left_out(self):
        from apps.control import kpis

        self.assertEqual(kpis.BY_CODE["K-17"].num.params["filters"]["status"], ["pending", "paid", "missed"])
        self.assertEqual(kpis.BY_CODE["K-23"].num.params["filters"]["status"], ["approved"])

    def test_b14_no_figures_role_gets_no_counts_through_group(self):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(staff("cs14@ex.com", "customer_service"))
        r = c.post("/api/control/datasets/investors/group/", {"group_by": ["residence"],
                                                              "measures": [{"fn": "count", "as": "n"}]}, format="json")
        if r.status_code == 405:
            r = c.get("/api/control/datasets/investors/group/", {"group_by": "residence"})
        self.assertEqual(r.status_code, 403)

    def test_b15_staff_directory_only_for_roles_that_assign_work(self):
        from rest_framework.test import APIClient

        c = APIClient()
        for role in ("external_dd", "executive"):
            c.force_authenticate(staff(f"{role}15@ex.com", role))
            self.assertEqual(c.get("/api/control/staff/directory/").status_code, 403)
        c.force_authenticate(staff("ops15@ex.com", "operations"))
        self.assertEqual(c.get("/api/control/staff/directory/").status_code, 200)

    def test_b12_a_file_is_not_downloadable_after_the_role_sees_less(self):
        from django.core.files.base import ContentFile
        from rest_framework.test import APIClient

        from apps.control.models import ControlJob, StaffRole, StaffRoleAssignment

        fin = staff("fin12@ex.com", "finance")
        job = ControlJob.objects.create(kind="export", status="done", requested_by=fin, file_name="x.csv",
                                        params={"_modes": {"numbers": "raw", "personal": "raw",
                                                           "id_documents": "hidden", "bank": "raw"}})
        job.file.save("x.csv", ContentFile(b"a,b\n"), save=True)
        c = APIClient()
        c.force_authenticate(fin)
        self.assertEqual(c.get(f"/api/control/jobs/{job.pk}/download/").status_code, 200)
        StaffRoleAssignment.objects.filter(user=fin).update(role=StaffRole.objects.get(code="executive"))  # bank masked
        self.assertEqual(c.get(f"/api/control/jobs/{job.pk}/download/").status_code, 403)

    def _schedule(self, creator, recipients=()):
        from django.utils import timezone

        from apps.control.models import ReportSchedule, ReportTemplate

        t = ReportTemplate.objects.create(name="T", config={}, library_code="R-15", owner=creator)
        return ReportSchedule.objects.create(template=t, frequency="daily", recipients=list(recipients),
                                             next_run_at=timezone.now(), created_by=creator)

    def test_e5_recipient_emails_match_whatever_their_case(self):
        from apps.control import reports

        gm = staff("gm5b@ex.com", "general_manager")
        fin = staff("fin5@ex.com", "finance")
        s = self._schedule(gm, ["FIN5@Ex.com"])
        self.assertIn(fin.pk, {u.pk for u in reports.recipients_of(s)})

    def test_e6_a_schedule_stops_when_its_creator_loses_figures_or_downloads(self):
        from django.utils import timezone

        from apps.control import reports

        cs = staff("cs6@ex.com", "customer_service")
        s = self._schedule(cs)
        reports._enqueue_due_schedules(timezone.now())
        s.refresh_from_db()
        self.assertFalse(s.is_active)
        self.assertIsNone(s.last_job_id)

    def test_e8_e9_e10_report_files(self):
        from apps.control import reports

        dd = grant_for(staff("dd8@ex.com", "external_dd"))
        gm = grant_for(staff("gm8@ex.com", "general_manager"))
        period = {"from": "2026-01-01", "to": "2026-12-31"}
        sec = reports.BY_CODE["R-38"].sections[0]
        _en, _ar, cols, rows, totals, _p = reports.section_rows(sec, dd, period, None, lang="en")   # no ExportError
        keys = [(c[0] if isinstance(c, tuple) else c).key for c in cols]
        self.assertEqual(keys, ["note"])
        r35 = reports.BY_CODE["R-35"].sections[0]
        self.assertTrue(r35.no_totals)
        self.assertEqual(reports.section_rows(r35, gm, period, None, lang="en")[4], {})
        runs = [s for s in reports.BY_CODE["R-31"].sections if s.dataset == "recon_runs"]
        self.assertEqual(runs[0].params["filters"]["kind"], ["bank"])

    def test_e11_a_wallet_whose_whole_balance_is_reserved_is_listed(self):
        from decimal import Decimal

        from apps.wallets.models import UserBalance

        from .helpers import investor

        u = investor("res11@ex.com")
        b, _ = UserBalance.objects.update_or_create(user=u, defaults={"current_balance": Decimal("0"),
                                                                      "reserved": Decimal("50")})
        gm = grant_for(staff("gm11@ex.com", "general_manager"))
        rows = ds_base.query(_ds("wallets"), {"filters": {"nonzero": True}, "page_size": 100}, gm)["rows"]
        self.assertIn(str(b.pk), {r["_id"] for r in rows})


class InvestorPropertiesHeldTests(TestCase):
    def test_a2_a_market_only_buyer_shows_the_property_held(self):
        from apps.wallets.models import OwnershipToken, UserWallet

        from .helpers import investor, prop

        p = prop("heldp")
        peer = investor("peer2@ex.com")      # no Investment row at all (an older market deal)
        w, _ = UserWallet.objects.get_or_create(user=peer, defaults={"wallet_address": "0x" + "2" * 40})
        OwnershipToken.objects.create(wallet=w, property_id=p.slug, property_name=p.name, token_symbol="HLD",
                                      token_amount=2, status="active")
        gm = grant_for(staff("gm2b@ex.com", superuser=True))
        rows = ds_base.query(_ds("investors"), {"q": "peer2@ex.com", "columns": ["email", "properties"]}, gm)["rows"]
        self.assertEqual(rows[0]["properties"], 1)


class ChainTraceTests(TestCase):
    """C1, C2, C3, C8 — chain facts come from real chain records only."""

    def setUp(self):
        from apps.properties.models import TokenMetadata

        from .helpers import holder, prop

        self.p = prop("chainp")
        TokenMetadata.objects.update_or_create(property=self.p, defaults={
            "deployed_contract_address": "0x" + "a" * 40, "deployment_tx": "0x" + "b" * 64,
            "deployment_chain_id": 97, "deployment_network": "bsc-testnet"})
        self.u = holder("chainh@ex.com", self.p, 5)
        self.gm = grant_for(staff("gmc@ex.com", superuser=True))

    def test_c1_an_rpc_failure_is_not_checked_and_never_clears_a_difference(self):
        from unittest import mock

        from apps.control import reconciliation
        from apps.control.models import ReconException, ReconciliationRun
        from apps.wallets.models import OwnershipToken

        h = OwnershipToken.objects.get(wallet__user=self.u)
        with mock.patch("apps.chain.service.read_balance", return_value=3):
            r1 = reconciliation.run(ReconciliationRun.Kind.ONCHAIN)
        exc = ReconException.objects.get(key=f"ownership_diff:{h.pk}")
        self.assertTrue(exc.still_present)
        self.assertEqual((r1.checked, r1.matched), (1, 0))
        with mock.patch("apps.chain.service.read_balance", side_effect=ConnectionError("rpc down")),                 mock.patch("apps.chain.service.read_total_supply", side_effect=ConnectionError("rpc down")):
            r2 = reconciliation.run(ReconciliationRun.Kind.ONCHAIN)
        exc.refresh_from_db()
        self.assertTrue(exc.still_present)                      # not cleared by a check that never happened
        self.assertEqual((r2.checked, r2.matched), (0, 0))      # nothing counted as matched
        self.assertEqual(r2.summary.get("not_checked"), 2)      # the holding, and the contract's supply (M11)

    def _purchase(self):
        from decimal import Decimal

        from apps.investments.models import Investment

        return Investment.objects.create(user=self.u, property=self.p, property_name=self.p.name,
                                         amount_invested=Decimal("500"), token_amount=5, token_symbol="BRX1",
                                         price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
                                         payment_method="card", payment_status="completed", tokens_minted=True)

    def test_c2_issued_on_chain_needs_a_real_mint_record(self):
        from apps.wallets.chain_log import log_mint

        inv = self._purchase()
        q = {"filters": {"on_chain": True}, "columns": ["ref", "minted", "on_chain"], "page_size": 50}
        self.assertEqual(ds_base.query(_ds("purchases"), q, self.gm)["rows"], [])     # ledger-only so far
        log_mint(self._wallet(), tx_hash="0x" + "c" * 64, block=10, chain_id=97, amount=inv.amount_invested,
                 symbol="BRX1", units=5, property_slug=self.p.slug, source=inv)
        rows = ds_base.query(_ds("purchases"), q, self.gm)["rows"]
        self.assertEqual([r["_id"] for r in rows], [str(inv.pk)])
        self.assertTrue(rows[0]["on_chain"])

    def _wallet(self):
        from apps.wallets.models import UserWallet

        return UserWallet.objects.get(user=self.u)

    def test_c8_a_chain_movement_names_both_wallets_and_its_record_and_offchain_is_not_listed(self):
        from decimal import Decimal

        from .helpers import investor
        from apps.wallets.chain_log import log_transfer
        from apps.wallets.services import get_or_create_custodial_wallet

        other, _ = get_or_create_custodial_wallet(investor("chainb@ex.com"))
        inv = self._purchase()
        log_transfer(self._wallet(), other, tx_hash="0x" + "d" * 64, block=11, chain_id=97, amount=Decimal("200"),
                     symbol="BRX1", units=2, property_slug=self.p.slug, source=inv)
        log_transfer(self._wallet(), other, tx_hash=f"offchain:{inv.pk}", block=None, chain_id=None,
                     amount=Decimal("100"), symbol="BRX1", units=1, property_slug=self.p.slug, source=inv)
        rows = ds_base.query(_ds("chain_txs"), {"columns": ["hash", "direction", "wallet", "counterparty", "units",
                                                            "linked", "contract"], "page_size": 50}, self.gm)["rows"]
        self.assertEqual(len(rows), 2)                                     # the off-chain pair is not listed
        sides = {r["direction"]: r for r in rows}
        self.assertEqual(sides["out"]["counterparty"], other.wallet_address)
        self.assertEqual(sides["in"]["counterparty"], self._wallet().wallet_address)
        self.assertEqual({r["units"] for r in rows}, {2})
        from apps.control.refs import ref

        self.assertEqual({r["linked"] for r in rows}, {ref(inv)})
        self.assertEqual({r["contract"] for r in rows}, {"0x" + "a" * 40})

    def test_c3_contract_register_shows_the_real_standard_and_no_placeholder_verified(self):
        ds = _ds("contracts")
        self.assertIsNone(ds.col("verified"))
        rows = ds_base.query(ds, {"columns": ["address", "standard"]}, self.gm)["rows"]
        self.assertEqual([r["standard"] for r in rows], ["ERC-20"])

    def test_c8_backfill_links_only_unambiguous_old_rows(self):
        import datetime as dt
        import importlib
        from decimal import Decimal

        from django.apps import apps as registry
        from django.utils import timezone

        from apps.investments.models import Investment
        from apps.secondary_market.models import SecondaryMarketListing
        from apps.wallets.models import WalletTransaction
        from apps.wallets.services import get_or_create_custodial_wallet

        from .helpers import investor

        mig = importlib.import_module("apps.wallets.migrations.0018_wallettransaction_trace")
        buyer = investor("bf_buyer@ex.com")
        bw, _ = get_or_create_custodial_wallet(buyer)
        sw = self._wallet()
        h = "0x" + "e" * 64
        lst = SecondaryMarketListing.objects.create(seller=self.u, buyer=buyer, property_id=self.p.slug,
                                                    property_name=self.p.name, token_symbol="BRX1", token_amount=2,
                                                    total_value=Decimal("200"), status="completed",
                                                    settlement_tx_hash=h)
        old = lambda w: WalletTransaction.objects.create(wallet=w, tx_hash=h, tx_type="transfer",
                                                        amount=Decimal("200"), token_symbol="BRX1")
        out_row, in_row = old(sw), old(bw)
        inv = self._purchase()
        Investment.objects.filter(pk=inv.pk).update(wallet=sw, minted_at=timezone.now())
        mint = WalletTransaction.objects.create(wallet=sw, tx_hash="0x" + "f" * 64, tx_type="mint",
                                                amount=Decimal("500"), token_symbol="BRX1")
        twin = WalletTransaction.objects.create(wallet=sw, tx_hash="0x" + "1" * 64, tx_type="mint",
                                                amount=Decimal("999"), token_symbol="BRX1")   # no matching purchase
        WalletTransaction.objects.filter(pk=twin.pk).update(created_at=timezone.now() - dt.timedelta(days=3))
        mig.backfill(registry, None)
        for r in (out_row, in_row, mint, twin):
            r.refresh_from_db()
        self.assertEqual((out_row.direction, out_row.counterparty, out_row.source_id),
                         ("out", bw.wallet_address, str(lst.pk)))
        self.assertEqual((in_row.direction, in_row.counterparty), ("in", sw.wallet_address))
        self.assertEqual((mint.source_type, mint.source_id, mint.units), ("investments.investment", str(inv.pk), 5))
        self.assertEqual((twin.source_type, twin.source_id), ("", ""))                # left blank, not guessed
        self.assertEqual(mint.tx_hash, "0x" + "f" * 64)                                # chain values untouched

    def test_a3_search_finds_addresses_and_hashes(self):
        from rest_framework.test import APIClient

        from apps.wallets.chain_log import log_mint

        inv = self._purchase()
        log_mint(self._wallet(), tx_hash="0x" + "9" * 64, block=12, chain_id=97, amount=inv.amount_invested,
                 symbol="BRX1", units=5, property_slug=self.p.slug, source=inv)
        c = APIClient()
        c.force_authenticate(staff("gma3@ex.com", "general_manager"))

        def found(q):
            r = c.get("/api/control/search/", {"q": q})
            self.assertEqual(r.status_code, 200)
            return {g["dataset"] for g in r.json()["results"]}

        self.assertIn("chain_txs", found("0x" + "9" * 64))                       # chain transaction hash
        self.assertIn("contracts", found("0x" + "a" * 40))                       # contract address
        addr = self._wallet().wallet_address
        self.assertTrue({"investors", "chain_wallets"} <= found(addr))           # wallet address → the person

    def test_a4_a_payment_links_to_its_purchase_and_payer(self):
        from decimal import Decimal

        from apps.control.refs import ref
        from apps.payments.models import Payment

        inv = self._purchase()
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_a4",
                                     amount=Decimal("500"), status="succeeded")
        rows = ds_base.query(_ds("payments"), {"q": "pi_a4", "columns": ["ref", "payer", "purchase"]}, self.gm)["rows"]
        self.assertEqual(rows[0]["_id"], str(pay.pk))
        self.assertEqual(rows[0]["purchase"], ref(inv))
        self.assertEqual(rows[0]["_links"]["purchase"], {"entity": "investment", "id": str(inv.pk)})
        self.assertEqual(rows[0]["_links"]["payer"], {"entity": "investor", "id": str(self.u.pk)})


class ReportScopeTests(TestCase):
    """E1 — library reports filtered by property / country / party / residence and by each section's
    own filters; E4 — the file says what it was filtered by."""

    def setUp(self):
        from decimal import Decimal

        from apps.investments.models import Investment

        from .helpers import investor, prop

        self.a = prop("scopea", country="AE")
        self.b = prop("scopeb", country="EG")
        self.u1, self.u2 = investor("sc1@ex.com"), investor("sc2@ex.com")
        for u, p, method, units in ((self.u1, self.a, "card", 2), (self.u1, self.b, "crypto", 3),
                                    (self.u2, self.a, "crypto", 4)):
            Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal(units * 100),
                                      token_amount=units, price_per_token=Decimal("100"),
                                      ownership_percentage=Decimal("1"), payment_method=method,
                                      payment_status="completed")
        self.gm = grant_for(staff("gme1@ex.com", "general_manager"))
        self.period = {"from": "2020-01-01", "to": "2030-12-31"}

    def _units(self, out):
        sec = out["sections"][0]
        return sum(int(g["u"]) for g in sec["groups"])

    def test_e1_scope_and_section_filters_narrow_every_section(self):
        from apps.control import reports

        r11 = reports.BY_CODE["R-11"]
        self.assertEqual(self._units(reports.run(r11, self.gm, self.period)), 9)
        self.assertEqual(self._units(reports.run(r11, self.gm, self.period, options={"scope": {"property": self.a.slug}})), 6)
        self.assertEqual(self._units(reports.run(r11, self.gm, self.period, options={"scope": {"country": "EG"}})), 3)
        self.assertEqual(self._units(reports.run(r11, self.gm, self.period, options={"scope": {"party": str(self.u2.pk)}})), 4)
        by_channel = reports.run(r11, self.gm, self.period, options={"section_filters": {"0": {"channel": ["card"]}}})
        self.assertEqual(self._units(by_channel), 2)
        # a person's filter never replaces what defines the report (completed primary sales)
        same = reports.run(r11, self.gm, self.period, options={"section_filters": {"0": {"primary": False,
                                                                                         "status": ["pending"]}}})
        self.assertEqual(self._units(same), 9)

    def test_e1_a_section_that_cannot_be_scoped_says_so(self):
        from apps.control import reports

        out = reports.run(reports.BY_CODE["R-29"], self.gm, self.period, options={"scope": {"property": self.a.slug}})
        self.assertEqual(out["sections"][0]["scope_not_applied"], ["property"])

    def test_e1_picking_a_person_needs_the_personal_data_permission(self):
        from rest_framework.test import APIClient

        c = APIClient()
        c.force_authenticate(staff("dde1@ex.com", "external_dd"))
        r = c.post("/api/control/reports/R-11/run/", {"period": self.period, "scope": {"party": str(self.u1.pk)}},
                   format="json")
        self.assertEqual(r.status_code, 403)
        r = c.post("/api/control/reports/R-11/run/", {"period": self.period, "scope": {"property": self.a.slug}},
                   format="json")
        self.assertEqual(r.status_code, 200)

    def test_e4_the_file_states_its_filters(self):
        from apps.control import reports

        fin = staff("fine4@ex.com", "finance")
        data, _name, n = reports.build_report_file(
            reports.BY_CODE["R-11"], fin, "csv", "en", period=self.period,
            options={"scope": {"property": self.a.slug}, "section_filters": {"0": {"channel": ["crypto"]}}})
        text = data.decode("utf-8-sig") if isinstance(data, bytes) else data
        self.assertIn("Filters", text)
        self.assertIn(f"Property: {self.a.name}", text)
        self.assertIn("Channel = Crypto", text)   # the filter value by its label (M13-C5)
        plain, _n2, _ = reports.build_report_file(reports.BY_CODE["R-11"], fin, "csv", "en", period=self.period)
        plain = plain.decode("utf-8-sig") if isinstance(plain, bytes) else plain
        self.assertIn("Filters,None", plain)


class PeriodSnapshotAndTestDataTests(TestCase):
    """A6, A7, A9, B4, B6, C10."""

    def setUp(self):
        self.gm = grant_for(staff("gmp@ex.com", "general_manager"))

    def test_a6_compare_uses_calendar_months(self):
        from apps.control.kpis import previous_period as pp

        self.assertEqual(pp({"from": "2026-11-01", "to": "2026-11-30"}), {"from": "2026-10-01", "to": "2026-10-31"})
        self.assertEqual(pp({"from": "2026-03-01", "to": "2026-03-31"}), {"from": "2026-02-01", "to": "2026-02-28"})
        self.assertEqual(pp({"from": "2026-07-01", "to": "2026-09-30"}), {"from": "2026-04-01", "to": "2026-06-30"})
        self.assertEqual(pp({"from": "2026-01-01", "to": "2026-12-31"}), {"from": "2025-01-01", "to": "2025-12-31"})
        self.assertEqual(pp({"from": "2026-03-01", "to": "2026-03-31"})["to"], "2026-02-28")
        self.assertEqual(pp({"from": "2026-03-01", "to": "2026-03-30"}), {"from": "2026-02-01", "to": "2026-02-28"})
        self.assertEqual(pp({"from": "2026-12-01", "to": "2026-12-07"}), {"from": "2026-11-01", "to": "2026-11-07"})
        self.assertEqual(pp({"from": "2026-12-05", "to": "2026-12-11"}), {"from": "2026-11-28", "to": "2026-12-04"})

    def test_b4_a_date_never_reads_its_own_morning_run_as_its_close(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import history, snapshots

        day = timezone.localdate() - dt.timedelta(days=3)
        morning = timezone.make_aware(dt.datetime.combine(day, dt.time(0, 5)))          # = close of day − 1
        snapshots.take(as_of=morning)
        self.assertIsNone(history.closing_snapshot(day))
        self.assertFalse(history.as_of(day, self.gm)["available"])
        manual = snapshots.take(kind="manual", as_of=timezone.make_aware(dt.datetime.combine(day, dt.time(15, 0))))
        r = history.as_of(day, self.gm)
        self.assertEqual(r["snapshot"]["id"], str(manual.pk))
        self.assertFalse(r["is_close"])
        self.assertIn("15:00", r["note_en"])
        close = snapshots.take(as_of=timezone.make_aware(dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0, 5))))
        r = history.as_of(day, self.gm)
        self.assertEqual((r["snapshot"]["id"], r["is_close"]), (str(close.pk), True))

    def test_a9_holdings_are_valued_at_the_current_unit_price(self):
        from decimal import Decimal

        from apps.control import snapshots
        from apps.wallets.models import OwnershipToken

        from .helpers import holder, prop

        p = prop("valp", token_price=Decimal("250"))
        u = holder("valh@ex.com", p, 4)
        OwnershipToken.objects.filter(wallet__user=u).update(token_value_usd=0)           # stale stored value
        p.refresh_from_db()
        rows = ds_base.query(_ds("holdings"), {"q": "valh@ex.com", "columns": ["units", "value"]}, self.gm)["rows"]
        self.assertEqual(Decimal(str(rows[0]["value"])), Decimal(4) * p.token_price)
        snap = snapshots.take(kind="manual")
        self.assertEqual(Decimal(str(snap.totals["holdings_value"])), Decimal(4) * p.token_price)

    def test_a7_settlement_time_counts_only_purchases_that_issued_their_units(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import kpis
        from apps.investments.models import Investment

        from .helpers import investor, prop

        p = prop("k24p")
        u = investor("k24@ex.com")
        now = timezone.now()

        def buy(method, created, minted):
            i = Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal("100"),
                                          token_amount=1, price_per_token=Decimal("100"),
                                          ownership_percentage=Decimal("1"), payment_method=method,
                                          payment_status="completed", tokens_minted=minted is not None,
                                          minted_at=minted)
            Investment.objects.filter(pk=i.pk).update(created_at=created)

        buy("card", now - dt.timedelta(hours=10), now - dt.timedelta(hours=8))      # 2 h
        buy("plan_split", now - dt.timedelta(hours=1), now - dt.timedelta(days=30))  # inherited: would be negative
        buy("secondary_market", now - dt.timedelta(hours=2), now - dt.timedelta(days=9))
        buy("card", now - dt.timedelta(hours=3), None)                               # not issued yet
        period = {"from": (now - dt.timedelta(days=1)).date().isoformat(), "to": now.date().isoformat()}
        v = kpis.compute(kpis.BY_CODE["K-24"], self.gm, period)["value"]
        self.assertEqual(Decimal(str(v)).quantize(Decimal("0.1")), Decimal("2.0"))

    def test_b6_payments_events_and_distributions_of_test_data_are_left_out(self):
        from decimal import Decimal

        from apps.control.models import PaymentEvent
        from apps.distributions.models import Distribution
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        from .helpers import investor, prop

        t = investor("tpay@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        p = prop("b6p")
        inv = Investment.objects.create(user=t, property=p, property_name=p.name, amount_invested=Decimal("100"),
                                        token_amount=1, price_per_token=Decimal("100"),
                                        ownership_percentage=Decimal("1"), payment_method="card",
                                        payment_status="completed")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_b6",
                                     amount=Decimal("100"), status="succeeded")
        PaymentEvent.objects.create(provider="stripe", event_type="payment_intent.succeeded", event_id="evt_b6",
                                    external_ref="pi_b6", payment=pay)
        tp = prop("b6test")
        tp.is_test = True
        tp.save(update_fields=["is_test"])
        self.assertEqual(ds_base.query(_ds("payments"), {"q": "pi_b6"}, self.gm)["total"], 0)
        self.assertEqual(ds_base.query(_ds("payments"), {"q": "pi_b6", "include_test": True}, self.gm)["total"], 1)
        self.assertEqual(ds_base.query(_ds("gateway_events"), {"q": "evt_b6"}, self.gm)["total"], 0)
        self.assertEqual(ds_base.query(_ds("gateway_events"), {"q": "evt_b6", "include_test": True}, self.gm)["total"], 1)
        import datetime as dt

        for slug in (p.slug, tp.slug):
            Distribution.objects.create(property_id=slug, property_name=slug, pool_amount_usd=Decimal("10"),
                                        pay_date=dt.date(2026, 6, 1))
        live = {r["_id"] for r in ds_base.query(_ds("distributions"), {"page_size": 50}, self.gm)["rows"]}
        every = {r["_id"] for r in ds_base.query(_ds("distributions"), {"page_size": 50, "include_test": True},
                                                 self.gm)["rows"]}
        test_one = str(Distribution.objects.get(property_id=tp.slug).pk)
        self.assertNotIn(test_one, live)
        self.assertIn(test_one, every)
        self.assertIn(str(Distribution.objects.get(property_id=p.slug).pk), live)

    def test_c10_published_properties_without_statuses_are_raised(self):
        from apps.control import quality

        from .helpers import prop

        p = prop("c10p")
        p.is_published, p.offering_status, p.construction_status = True, "", ""
        p.save(update_fields=["is_published", "offering_status", "construction_status"])
        checks = {c["code"]: c for c in quality.run(self.gm)}
        self.assertGreaterEqual(checks["property_no_offering_status"]["failing"], 1)
        self.assertGreaterEqual(checks["property_no_construction_status"]["failing"], 1)
        p.offering_status, p.construction_status = "open", "completed"
        p.save(update_fields=["offering_status", "construction_status"])
        after = {c["code"]: c for c in quality.run(self.gm)}
        self.assertEqual(after["property_no_offering_status"]["failing"],
                         checks["property_no_offering_status"]["failing"] - 1)


class BankRevealTests(TestCase):
    def test_b7_full_bank_details_only_for_full_bank_roles_and_audited(self):
        from rest_framework.test import APIClient

        from apps.control.models import AuditLog

        fin = staff("finb7@ex.com", "finance")
        c = APIClient()
        c.force_authenticate(fin)
        r = c.post("/api/control/finance/accounts/", {"label": "Client money USD", "code": "cm-usd",
                                                       "account_number": "0123 4567 8901", "iban": "AE070331234567890123456",
                                                       "purpose": "client_money"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        acc = r.json()
        self.assertNotIn("4567", str(acc["account_number"]))                  # the list shows it masked
        rev = c.post("/api/control/finance/bank-reveal/", {"kind": "platform_account", "id": acc["id"]}, format="json")
        self.assertEqual(rev.status_code, 200)
        self.assertEqual(rev.json(), {"account_number": "012345678901", "iban": "AE070331234567890123456"})
        self.assertEqual(rev["Cache-Control"], "no-store")
        self.assertTrue(AuditLog.objects.filter(action="view_sensitive", target_id=acc["id"], actor=fin).exists())
        for role in ("executive", "compliance", "auditor"):
            c.force_authenticate(staff(f"{role}b7@ex.com", role))
            self.assertEqual(c.post("/api/control/finance/bank-reveal/", {"kind": "platform_account", "id": acc["id"]},
                                    format="json").status_code, 403)


class AuditAppendOnlyTests(TestCase):
    def test_b16_audit_entries_cannot_be_changed_or_removed_even_in_sql(self):
        from django.db import DatabaseError, connection, transaction

        from apps.control import audit
        from apps.control.models import AuditLog

        from .helpers import investor

        who = staff("aud16@ex.com", "finance")
        audit.log_event(AuditLog.Action.EXPORT, target_type="control.report", target_id="R-01", actor=who)
        e = AuditLog.objects.filter(actor=who).latest("at")
        e.meta = {"tampered": True}
        with self.assertRaises(PermissionError):
            e.save()
        with self.assertRaises(PermissionError):
            e.delete()
        with self.assertRaises(PermissionError):
            AuditLog.objects.filter(pk=e.pk).update(meta={})
        with self.assertRaises(PermissionError):
            AuditLog.objects.filter(pk=e.pk).delete()
        if connection.vendor == "postgresql":
            for sql in ("UPDATE control_auditlog SET action = 'login' WHERE id = %s",
                        "DELETE FROM control_auditlog WHERE id = %s"):
                with self.assertRaises(DatabaseError), transaction.atomic():
                    with connection.cursor() as cur:
                        cur.execute(sql, [e.pk])
        # deleting a person's account keeps their entries (the link is cleared, the label stays)
        gone = investor("gone16@ex.com")
        audit.log_event(AuditLog.Action.LOGIN, target_type="core.user", target_id=str(gone.pk), actor=gone)
        gone_pk = gone.pk
        gone.delete()
        kept = AuditLog.objects.get(target_id=str(gone_pk), action="login")
        self.assertIsNone(kept.actor_id)
        self.assertEqual(kept.actor_label, "gone16@ex.com")


class BulkChangeAuditTests(TestCase):
    def test_b13_overdue_installments_marked_missed_are_audited(self):
        import datetime as dt
        from decimal import Decimal

        from apps.control.models import AuditLog
        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.installments.services import mark_overdue_missed

        from .helpers import investor, prop

        p = prop("b13p")
        u = investor("b13@ex.com")
        plan = InstallmentPlan.objects.create(investor=u, property=p, property_name=p.name, total_amount=Decimal("300"),
                                              down_payment_amount=Decimal("0"), down_payment_percent=Decimal("0"),
                                              number_of_installments=3, installment_amount=Decimal("100"),
                                              duration_months=3, status="active")
        row = InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=dt.date(2026, 1, 1),
                                                amount=Decimal("100"), fee_amount=Decimal("0"))
        self.assertEqual(mark_overdue_missed(today=dt.date(2026, 2, 1)), 1)
        row.refresh_from_db()
        self.assertEqual(row.status, "missed")
        e = AuditLog.objects.get(target_type="installments.installmentpayment", target_id=str(row.pk), action="update")
        self.assertEqual(e.changes["status"], {"before": "pending", "after": "missed"})
        self.assertEqual(e.meta.get("via"), "bulk update")


class QualityExportTests(TestCase):
    def test_b17_the_quality_summary_downloads_in_every_format(self):
        from rest_framework.test import APIClient

        from apps.control.models import AuditLog

        c = APIClient()
        fin = staff("finq@ex.com", "finance")
        c.force_authenticate(fin)
        for fmt in ("xlsx", "csv", "pdf"):
            r = c.get("/api/control/quality/export/", {"file_format": fmt, "lang": "ar" if fmt == "pdf" else "en"})
            self.assertEqual(r.status_code, 200, fmt)
            self.assertIn("attachment", r["Content-Disposition"])
            self.assertGreater(len(r.content), 100)
        csv_text = c.get("/api/control/quality/export/", {"file_format": "csv"}).content.decode("utf-8-sig")
        self.assertIn("Properties without a country", csv_text)
        self.assertEqual(AuditLog.objects.filter(action="export", target_type="control.quality", actor=fin).count(), 4)
        c.force_authenticate(staff("csq@ex.com", "customer_service"))
        self.assertEqual(c.get("/api/control/quality/export/", {"file_format": "csv"}).status_code, 403)


class ArchiveRefreshTests(TestCase):
    """C6 + A12: archived copies follow the source, a replaced file becomes a new version, and the
    expired-documents figure counts current documents only."""

    def _kyc_doc(self, u, content, status="approved", doc_type="passport"):
        from django.core.files.base import ContentFile

        from apps.kyc.models import KYCDocument, UserKYC

        kyc = UserKYC.objects.get_or_create(user=u)[0]
        d = KYCDocument(kyc=kyc, document_type=doc_type, status=status)
        d.file.save("p.pdf", ContentFile(content), save=True)
        return d

    def test_c6_status_refresh_and_new_version(self):
        from django.core.files.base import ContentFile

        from apps.control import archive
        from apps.control.models import ArchivedDocument

        from .helpers import investor

        u = investor("c6@ex.com")
        d = self._kyc_doc(u, b"%PDF-1.4 one", status="pending")
        self.assertEqual(archive.run_archive(sumsub=False)["local"]["kyc.KYCDocument"], {"archived": 1})
        doc = ArchivedDocument.objects.get(origin="kyc.kycdocument.file", origin_id=str(d.pk))
        self.assertEqual((doc.review_status, doc.is_approved_version, doc.version), ("pending", False, 1))
        first_sha, first_file = doc.sha256, doc.file.name
        # approved at the source -> the archived copy follows
        type(d).objects.filter(pk=d.pk).update(status="approved")
        self.assertEqual(archive.run_archive(sumsub=False)["local"]["kyc.KYCDocument"], {"refreshed": 1})
        doc.refresh_from_db()
        self.assertEqual((doc.review_status, doc.is_approved_version, doc.sha256), ("approved", True, first_sha))
        self.assertEqual(archive.run_archive(sumsub=False)["local"]["kyc.KYCDocument"], {"skipped": 1})
        # the file is replaced at the source -> old copy kept, new file archived as version 2
        d.refresh_from_db()
        d.file.save("p2.pdf", ContentFile(b"%PDF-1.4 two"), save=True)
        self.assertEqual(archive.run_archive(sumsub=False)["local"]["kyc.KYCDocument"], {"new_version": 1})
        doc.refresh_from_db()
        self.assertEqual(doc.version, 2)
        self.assertNotEqual(doc.sha256, first_sha)
        old = ArchivedDocument.objects.get(origin="kyc.kycdocument.file", origin_id=f"{d.pk}@v1")
        self.assertEqual((old.sha256, old.file.name, old.is_approved_version, old.version),
                         (first_sha, first_file, False, 1))
        with old.file.open("rb") as fh:
            self.assertEqual(fh.read(), b"%PDF-1.4 one")
        rows = ds_base.query(_ds("documents"), {"filters": {"current": True}, "columns": ["version", "current"]},
                             grant_for(staff("gm6@ex.com", "general_manager")))["rows"]
        self.assertEqual(len(rows), 1)

    def test_c6_sumsub_archived_image_refreshes_its_review(self):
        from unittest import mock

        from django.test import override_settings

        from apps.control import archive
        from apps.control.models import ArchivedDocument
        from apps.kyc.models import UserKYC

        from .helpers import investor

        u = investor("c6s@ex.com")
        kyc = UserKYC.objects.get_or_create(user=u)[0]
        kyc.sumsub_applicant_id = "app6"
        kyc.save()
        answer = {"v": ""}

        def fake(path, binary=False):
            if path.endswith("/one"):
                return {"inspectionId": "ins6", "info": {"idDocs": []}}
            if path.endswith("/metadata/resources"):
                return {"items": [{"id": 61, "idDocDef": {"idDocType": "PASSPORT", "country": "EGY"},
                                   "reviewResult": {"reviewAnswer": answer["v"]}}]}
            return (b"img", "image/jpeg")

        with override_settings(SUMSUB_APP_TOKEN="t", SUMSUB_SECRET_KEY="s", SUMSUB_BASE_URL="https://x"), \
                mock.patch("apps.control.archive._sumsub_get", side_effect=fake) as g:
            self.assertEqual(archive.archive_sumsub_applicant(kyc)["archived"], 1)
            answer["v"] = "GREEN"
            calls = g.call_count
            out = archive.archive_sumsub_applicant(kyc)
            self.assertEqual((out.get("refreshed"), out["archived"]), (1, 0))
            self.assertEqual(g.call_count - calls, 2)  # applicant + metadata only; the image is not downloaded again
        doc = ArchivedDocument.objects.get(origin="sumsub", origin_id="61")
        self.assertEqual((doc.review_status, doc.is_approved_version), ("approved", True))

    def test_a12_expired_count_ignores_replaced_documents(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import kpis
        from apps.control.models import ArchivedDocument

        from .helpers import investor

        u = investor("a12@ex.com")
        now = timezone.now()
        past = now.date() - dt.timedelta(days=5)
        common = dict(party_type="investor", party_user=u, document_type="passport", archive_status="archived",
                      origin="test")
        ArchivedDocument.objects.create(origin_id="old", submitted_at=now - dt.timedelta(days=400),
                                        expires_on=past, **common)
        ArchivedDocument.objects.create(origin_id="new", submitted_at=now - dt.timedelta(days=3),
                                        expires_on=now.date() + dt.timedelta(days=900), **common)
        v2 = investor("a12b@ex.com")
        ArchivedDocument.objects.create(origin_id="only", submitted_at=now, expires_on=past,
                                        **{**common, "party_user": v2})
        gm = grant_for(staff("gm12@ex.com", "general_manager"))
        self.assertEqual(str(kpis.compute(kpis.BY_CODE["K-34"], gm, {})["value"]), "1")
        self.assertEqual(ds_base.query(_ds("documents"), {"filters": {"expired": True}}, gm)["total"], 2)


class CollectionTests(TestCase):
    """A14: total collection = full purchases + down payments + installments paid; installments alone beside it."""

    def test_a14_total_collection_and_installments_only(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import dashboard, kpis
        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.investments.models import Investment

        from .helpers import investor, prop

        p = prop("a14prop", token_price=Decimal("10"))
        a, b = investor("a14a@ex.com"), investor("a14b@ex.com")
        jun = timezone.make_aware(dt.datetime(2026, 6, 10, 12))
        base = dict(property=p, property_name=p.name, price_per_token=Decimal("10"), payment_status="completed")
        full = Investment.objects.create(user=a, amount_invested=Decimal("100"), token_amount=10,
                                         ownership_percentage=Decimal("1"), payment_method="card", **base)
        plan = InstallmentPlan.objects.create(
            investor=b, property=p, property_name=p.name, total_amount=Decimal("200"),
            down_payment_amount=Decimal("50"), down_payment_percent=Decimal("25"), number_of_installments=3,
            installment_amount=Decimal("50"), duration_months=3)
        inst = Investment.objects.create(user=b, amount_invested=Decimal("200"), token_amount=20,
                                         ownership_percentage=Decimal("2"), payment_method="card", is_installment=True,
                                         down_payment_amount=Decimal("50"), installment_plan=plan, **base)
        Investment.objects.filter(pk__in=[full.pk, inst.pk]).update(created_at=jun)
        for seq, st, paid in ((1, "paid", jun + dt.timedelta(days=5)), (2, "paid", jun + dt.timedelta(days=35)),
                              (3, "pending", None)):
            InstallmentPayment.objects.create(plan=plan, sequence=seq, due_date=jun.date(), amount=Decimal("50"),
                                              status=st, paid_at=paid)
        gm = grant_for(staff("gm14@ex.com", "general_manager"))
        k = kpis.compute(kpis.BY_CODE["K-13"], gm, {"from": "2026-06-01", "to": "2026-06-30"})
        # June: 100 full purchase + 50 down payment + 50 installment = 200; installments alone 50
        self.assertEqual((k["value"], k["extra"]["value"]), ("200.00", "50.00"))
        self.assertEqual([x["value"] for x in k["parts"]], ["150.00", "50.00"])
        july = kpis.compute(kpis.BY_CODE["K-13"], gm, {"from": "2026-07-01", "to": "2026-07-31"})
        self.assertEqual((july["value"], july["extra"]["value"]), ("50.00", "50.00"))
        c = dashboard.collection_trend(gm, {"from": "2026-06-01", "to": "2026-07-31"})
        months = {str(r["key"])[:7]: (str(r["values"]["upfront"]), str(r["values"]["installments"])) for r in c["rows"]}
        self.assertEqual((months["2026-06"], months["2026-07"]), (("150.00", "50.00"), ("0", "50.00")))
        # The second figure is named, and the dashboard file and approved archive carry it too.
        self.assertEqual((k["extra"]["en"], k["extra"]["ar"]), ("installments only", "الأقساط وحدها"))
        from apps.control import dashboard_file

        data = {"kpis": [k], "charts": []}
        rows = dashboard_file.tables(data, ar=False)[0][2]
        self.assertIn(["K-13", "Collection in period — installments only", dashboard_file._v("50.00", "money", False), "—", "—"],
                      [[str(c) for c in r] for r in rows])
        rows_ar = dashboard_file.tables(data, ar=True)[0][2]
        self.assertTrue(any(r[1].endswith("— الأقساط وحدها") for r in rows_ar))


class MarketValueTests(TestCase):
    """D20 + A15: an installment position trades at the full value of its units with the seller's
    cash beside it, and an investor's market purchases join their total invested."""

    def test_d20_a15(self):
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import kpis
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor, prop

        p = prop("d20prop", token_price=Decimal("10"))
        s1, b1 = investor("d20s@ex.com"), investor("d20b@ex.com")
        now = timezone.now()
        common = dict(seller=s1, buyer=b1, property_id=p.slug, property_name=p.name, token_symbol="D20",
                      status="completed", completed_at=now)
        SecondaryMarketListing.objects.create(token_amount=5, unit_price=Decimal("12"), total_value=Decimal("60"), **common)
        SecondaryMarketListing.objects.create(token_amount=10, unit_price=Decimal("10"), total_value=Decimal("30"),
                                              position_value=Decimal("100"), assumed_principal=Decimal("70"), **common)
        gm = grant_for(staff("gm20@ex.com", "general_manager"))
        res = ds_base.query(_ds("secondary_deals"), {"columns": ["value", "seller_cash", "assumed"]}, gm)
        self.assertEqual({k: str(v) for k, v in res["totals"].items() if k in ("value", "seller_cash", "assumed")},
                         {"value": "160.00", "seller_cash": "90.00", "assumed": "70.00"})
        today = timezone.localdate().isoformat()
        self.assertEqual(kpis.compute(kpis.BY_CODE["K-19"], gm, {"from": today, "to": today})["value"], "160.00")
        row = ds_base.query(_ds("investors"), {"q": "d20b@ex.com", "columns": ["invested", "market_invested",
                                                                           "total_invested"]}, gm)["rows"][0]
        self.assertEqual((Decimal(str(row["invested"])), Decimal(str(row["market_invested"])),
                          Decimal(str(row["total_invested"]))), (Decimal("0"), Decimal("160"), Decimal("160")))


class StatementPerPropertyTests(TestCase):
    def test_a16_wallet_movements_follow_their_source_property(self):
        from decimal import Decimal

        from apps.control import reports
        from apps.investments.models import Investment
        from apps.wallets.services import credit_user_balance

        from .helpers import investor, prop

        u = investor("a16@ex.com")
        pa, pb = prop("a16a", token_price=Decimal("10")), prop("a16b", token_price=Decimal("10"))
        mk = lambda p_: Investment.objects.create(user=u, property=p_, property_name=p_.name, amount_invested=Decimal("10"),
                                                  token_amount=1, price_per_token=Decimal("10"),
                                                  ownership_percentage=Decimal("1"), payment_method="card",
                                                  payment_status="completed")
        credit_user_balance(u, 5, source="reinvestment", link=mk(pa))
        credit_user_balance(u, 7, source="reinvestment", link=mk(pb))
        credit_user_balance(u, 9, source="deposit")
        gm = grant_for(staff("gm16@ex.com", "general_manager"))
        ds = _ds("wallet_entries")
        self.assertEqual(ds_base.query(ds, {"scope": {"property": pa.slug}}, gm)["total"], 1)
        self.assertEqual(ds_base.query(ds, {"scope": {"property": str(pb.pk)}}, gm)["total"], 1)
        self.assertEqual(ds_base.query(ds, {}, gm)["total"], 3)
        out = reports.run(reports.BY_CODE["R-07"], gm, {"from": "2020-01-01", "to": "2030-12-31"}, subject_id=str(u.pk),
                          options={"scope": {"property": pa.slug}})
        secs = {s["dataset"]: s for s in out["sections"]}
        self.assertEqual(secs["wallet_entries"]["total"], 1)
        self.assertIn("property", secs["withdrawals"].get("scope_not_applied") or [])


class ContractRegisterTests(TestCase):
    """C14 / E13: version, audit report, state and on-chain units come from real records only."""

    def test_c14_state_is_read_from_the_contract_and_kept_on_failure(self):
        from unittest import mock

        from apps.control import reconciliation, reports
        from apps.control.models import ContractCheck
        from apps.properties.models import TokenMetadata

        from .helpers import prop

        p, q = prop("c14prop"), prop("c14none")
        tm = TokenMetadata.objects.create(property=p, deployed_contract_address="0x" + "a" * 40, total_supply=1000,
                                          deployment_chain_id=56, previous_deployments=[{"chain_id": 97}])
        gm = grant_for(staff("gm14c@ex.com", "general_manager"))
        ds = _ds("contracts")
        cols = ["version", "supply", "onchain_supply", "state", "audit_ref", "explorer"]
        row = ds_base.query(ds, {"columns": cols}, gm)["rows"][0]
        self.assertEqual((row["version"], row["state"], row["onchain_supply"]), (2, "not_checked", None))
        self.assertEqual(row["explorer"], "https://bscscan.com/address/0x" + "a" * 40)
        with mock.patch("apps.chain.service.is_paused", return_value=True), \
                mock.patch("apps.chain.service.read_total_supply", return_value=990), \
                mock.patch("apps.chain.service.read_max_supply", return_value=1000):
            reconciliation._contract_state(tm)
        ContractCheck.objects.filter(token=tm).update(audit_report_ref="Auditor X — R-1 / 2026-11")
        row = ds_base.query(ds, {"columns": cols}, gm)["rows"][0]
        self.assertEqual((row["state"], row["onchain_supply"], row["audit_ref"]), ("paused", 990, "Auditor X — R-1 / 2026-11"))
        self.assertEqual(ds_base.query(ds, {"filters": {"supply_differs": True}}, gm)["total"], 1)
        with mock.patch("apps.chain.service.is_paused", side_effect=ConnectionError("rpc down")):
            reconciliation._contract_state(tm)
        rec = ContractCheck.objects.get(token=tm)
        self.assertEqual((rec.paused, rec.onchain_supply, rec.check_error), (True, 990, "ConnectionError"))
        out = reports.run(reports.BY_CODE["R-40"], gm)
        self.assertEqual([s["total"] for s in out["sections"]], [1, ds_base.query(
            _ds("properties"), {"filters": {"no_contract": True}}, gm)["total"]])
        self.assertGreaterEqual(out["sections"][1]["total"], 1)
        _ = q


class ExportDateTests(TestCase):
    def test_e15_dates_are_real_dates_in_excel_and_readable_in_csv(self):
        import datetime as dt
        import io

        from openpyxl import load_workbook

        from apps.control import exports

        ds = _ds("purchases")
        c_dt, c_d = ds.col("date"), ds.col("date")
        self.assertEqual(c_dt.type, "datetime")
        v = "2026-11-04T09:30:12.123456+00:00"
        self.assertEqual(exports.xl_value(v, c_dt, "en"), dt.datetime(2026, 11, 4, 9, 30))
        self.assertEqual(exports._label(v, c_dt, "en"), "2026-11-04 09:30")
        self.assertEqual(exports._label("2026-11-04T13:30:00+04:00", c_dt, "ar"), "2026-11-04 09:30")
        self.assertTrue(exports._header(c_dt, "en").endswith("(UTC)"))
        _ = c_d
        meta = [("Platform", "x"), ("Report", "y")]
        data = exports.to_xlsx(ds, meta, [(c_dt, "raw")], [{"date": v}], {}, "en", "me")
        ws = load_workbook(io.BytesIO(data)).active
        cells = [c for row in ws.iter_rows() for c in row if isinstance(c.value, dt.datetime)]
        self.assertEqual(len(cells), 1)
        self.assertEqual(cells[0].number_format, "yyyy-mm-dd hh:mm")


class FundingBuiltOnTests(TestCase):
    def test_e17_a_rebuilt_pack_says_when_it_was_rebuilt(self):
        import datetime as dt

        from apps.control.funding import built_on
        from apps.control.models import FundingPack

        pack = FundingPack.objects.create(title="P", period_start=dt.date(2026, 1, 1), period_end=dt.date(2026, 1, 31))
        FundingPack.objects.filter(pk=pack.pk).update(prepared_at=dt.datetime(2026, 2, 1, 8, tzinfo=dt.timezone.utc))
        pack.refresh_from_db()
        self.assertEqual(built_on(pack), "2026-02-01 08:00 UTC")
        pack.figures = {"built_at": "2026-03-05T10:15:00+00:00"}
        self.assertEqual(built_on(pack), "2026-03-05 10:15 UTC")


class SectionPagingTests(TestCase):
    def test_e16_each_section_pages_and_sorts_on_its_own(self):
        from apps.control import reports

        r = reports.BY_CODE["R-07"]
        o = reports.clean_options(r.sections, {"section_pages": {"1": 3, "9": 2, "0": "x"},
                                               "section_sort": {"0": "-date", "1": "nope", "2": "units"}})
        self.assertEqual(o["section_pages"], {"1": 3})
        self.assertEqual(o["section_sort"]["0"], "-date")
        self.assertNotIn("1", o["section_sort"])
        self.assertEqual(reports.section_extra(o, 0)["sort"], "-date")
        from .helpers import investor

        u = investor("e16@ex.com")
        gm = grant_for(staff("gm16e@ex.com", "general_manager"))
        out = reports.run(r, gm, None, str(u.pk), page_size=5, options={"section_pages": {"1": 3}})
        self.assertEqual([s.get("page") for s in out["sections"][:2]], [1, 3])


class PartialExitTests(TestCase):
    def test_e7_d14_partial_exits_on_both_markets(self):
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import reports
        from apps.lp.models import KYBStatus, LiquidityProvider, LPMarketListing, LPStatus
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import holder, investor, prop

        p = prop("e7prop", token_price=Decimal("10"))
        keeps = holder("e7keep@ex.com", p, 4)          # sold some, still holds 4
        gone = investor("e7gone@ex.com")                # sold everything
        buyer = investor("e7buy@ex.com")
        now = timezone.now()
        mk = dict(buyer=buyer, property_id=p.slug, property_name=p.name, token_symbol="E7", status="completed",
                  completed_at=now, unit_price=Decimal("10"))
        SecondaryMarketListing.objects.create(seller=keeps, token_amount=2, total_value=Decimal("20"), **mk)
        SecondaryMarketListing.objects.create(seller=gone, token_amount=3, total_value=Decimal("30"), **mk)
        lpu = investor("e7lp@ex.com")
        lp = LiquidityProvider.objects.create(user=lpu, contact_name="LP", email=lpu.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED)
        LPMarketListing.objects.create(seller=keeps, lp=lp, property_id=p.slug, property_name=p.name, token_symbol="E7",
                                       token_amount=1, unit_price=Decimal("10"), total_value=Decimal("10"),
                                       status="completed", completed_at=now)
        gm = grant_for(staff("gm7@ex.com", "general_manager"))
        rows = ds_base.query(_ds("secondary_deals"), {"filters": {"partial": True},
                                                      "columns": ["seller_units_now", "units"]}, gm)["rows"]
        self.assertEqual([(r["units"], r["seller_units_now"]) for r in rows], [(2, 4)])
        # D14: once the units at the sale are recorded they decide — "gone" kept 1 right after
        # their sale (sold since), "keeps" had none left at the time (bought again since)
        SecondaryMarketListing.objects.filter(seller=gone).update(seller_units_after=1)
        SecondaryMarketListing.objects.filter(seller=keeps).update(seller_units_after=0)
        rows = ds_base.query(_ds("secondary_deals"), {"filters": {"partial": True},
                                                      "columns": ["seller_units_after", "offered_units", "units"]}, gm)["rows"]
        self.assertEqual([(r["units"], r["seller_units_after"], r["offered_units"]) for r in rows], [(3, 1, 3)])
        SecondaryMarketListing.objects.update(seller_units_after=None)
        today = timezone.localdate().isoformat()
        out = reports.run(reports.BY_CODE["R-23"], gm, {"from": today, "to": today})
        self.assertEqual([s["total"] for s in out["sections"]], [1, 1])


class FeePayerTests(TestCase):
    def test_d15_an_older_seller_paid_fee_is_a_seller_fee(self):
        from decimal import Decimal

        from django.utils import timezone

        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor, prop

        p = prop("d15prop", token_price=Decimal("10"))
        s1, b1 = investor("d15s@ex.com"), investor("d15b@ex.com")
        mk = dict(seller=s1, buyer=b1, property_id=p.slug, property_name=p.name, token_symbol="D15", token_amount=1,
                  unit_price=Decimal("100"), total_value=Decimal("100"), status="completed", completed_at=timezone.now())
        SecondaryMarketListing.objects.create(fee_payer="seller", platform_fee_amount=Decimal("1"), **mk)
        SecondaryMarketListing.objects.create(fee_payer="buyer", platform_fee_amount=Decimal("2"), **mk)
        SecondaryMarketListing.objects.create(fee_payer="both", platform_fee_amount=Decimal("3"),
                                              seller_fee_amount=Decimal("4"), **mk)
        gm = grant_for(staff("gm15@ex.com", "general_manager"))
        t = ds_base.query(_ds("secondary_deals"), {"columns": ["buyer_fee", "seller_fee"]}, gm)["totals"]
        self.assertEqual((str(t["buyer_fee"]), str(t["seller_fee"])), ("5.00", "5.00"))


class UniqueTradersTests(TestCase):
    def test_d18_unique_sellers_and_buyers(self):
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import dashboard
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor, prop

        p = prop("d18prop", token_price=Decimal("10"))
        s1, s2, b1 = investor("d18s1@ex.com"), investor("d18s2@ex.com"), investor("d18b@ex.com")
        mk = dict(buyer=b1, property_id=p.slug, property_name=p.name, token_symbol="D18", token_amount=1,
                  unit_price=Decimal("10"), total_value=Decimal("10"), status="completed", completed_at=timezone.now())
        for s_ in (s1, s1, s2):
            SecondaryMarketListing.objects.create(seller=s_, **mk)
        gm = grant_for(staff("gm18@ex.com", "general_manager"))
        today = timezone.localdate().isoformat()
        c = {x["key"]: x["value"] for x in dashboard.build("secondary", gm, {"from": today, "to": today})["counts"]}
        self.assertEqual((int(c["unique_sellers"]), int(c["unique_buyers"])), (2, 1))


class LPStatementTests(TestCase):
    def test_d6_money_in_and_out_have_their_own_totals(self):
        from decimal import Decimal

        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus, LPTransaction

        from .helpers import investor

        u = investor("d6lp@ex.com")
        lp = LiquidityProvider.objects.create(user=u, contact_name="LP", email=u.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED)
        for t, a in (("deposit", "1000"), ("fee_share", "5"), ("withdrawal", "300"), ("purchase", "200")):
            LPTransaction.objects.create(lp=lp, tx_type=t, amount=Decimal(a), status="completed")
        gm = grant_for(staff("gm6l@ex.com", "general_manager"))
        t = ds_base.query(_ds("lp_transactions"), {"columns": ["amount", "money_in", "money_out", "net"]}, gm)["totals"]
        self.assertEqual({k: str(v) for k, v in t.items() if k in ("money_in", "money_out", "net")},
                         {"money_in": "1005.00", "money_out": "500.00", "net": "505.00"})
        self.assertNotIn("amount", t)


class StatementBalanceTests(TestCase):
    def test_d7_opening_and_closing_balance(self):
        import datetime as dt

        from apps.control import reports
        from apps.wallets.models import BalanceTransaction
        from apps.wallets.services import credit_user_balance, debit_user_balance

        from .helpers import investor

        u = investor("d7@ex.com")
        credit_user_balance(u, 100, source="test")
        BalanceTransaction.objects.filter(balance__user=u).update(
            created_at=dt.datetime(2026, 1, 5, tzinfo=dt.timezone.utc))
        credit_user_balance(u, 50, source="test")
        debit_user_balance(u, 20, source="test")
        gm = grant_for(staff("gm7b@ex.com", "general_manager"))
        today = dt.date.today().isoformat()
        out = reports.run(reports.BY_CODE["R-07"], gm, {"from": "2026-02-01", "to": today}, subject_id=str(u.pk))
        b = out["balances"]
        self.assertEqual((b["opening"], b["money_in"], b["money_out"], b["closing"], b["balance_now"]),
                         ("100.00", "50.00", "20.00", "130.00", "130.00"))
        self.assertTrue(b["ledger_matches_balance"])
        meta = reports.balances_meta(b, "en")
        self.assertEqual(meta[0], ("Opening balance (USD)", "100.00"))


class ExceptionFiltersTests(TestCase):
    def test_d11_resolution_owner_and_still_present(self):
        from django.utils import timezone

        from apps.control.models import ReconException

        fin = staff("fin11@ex.com", "finance")
        ReconException.objects.create(kind="ledger_diff", key="d11a", assignee=fin, still_present=True)
        ReconException.objects.create(kind="ledger_diff", key="d11b", still_present=False, status="resolved",
                                      resolution="Bank fee booked", resolved_at=timezone.now(), resolved_by=fin)
        gm = grant_for(staff("gm11@ex.com", "general_manager"))
        ds = _ds("exceptions")
        self.assertEqual(ds_base.query(ds, {"filters": {"still_present": True}}, gm)["total"], 1)
        self.assertEqual(ds_base.query(ds, {"filters": {"owner": str(fin.pk)}}, gm)["total"], 1)
        self.assertEqual(ds_base.query(ds, {"filters": {"unassigned": True}}, gm)["total"], 1)
        row = ds_base.query(ds, {"filters": {"status": ["resolved"]}, "columns": ["resolution", "resolved_by"]},
                            gm)["rows"][0]
        self.assertEqual((row["resolution"], row["resolved_by"]), ("Bank fee booked", "fin11@ex.com"))


class OneReferenceTests(TestCase):
    def test_d10_a_withdrawal_has_one_reference_everywhere(self):
        from decimal import Decimal

        from apps.control.refs import ref, ref_for
        from apps.wallets.services import credit_user_balance, request_withdrawal

        from .helpers import investor

        u = investor("d10@ex.com")
        credit_user_balance(u, 20, source="test")
        wd = request_withdrawal(u, Decimal("5"), method="bank")
        self.assertTrue(ref(wd).startswith("WD"))
        self.assertEqual(ref_for("wallets.withdrawal", wd.pk), ref(wd))
        self.assertEqual(ref_for("wallets.withdrawal", str(wd.pk)), ref(wd))
        from apps.control.datasets.transactions import _linked_ref
        from apps.wallets.models import BalanceTransaction

        entry = BalanceTransaction.objects.filter(source_type="wallets.withdrawal", source_id=str(wd.pk)).first()
        self.assertIsNotNone(entry)
        self.assertEqual(_linked_ref(entry), ref(wd))


class TraceLinkTests(TestCase):
    def test_d9_a_withdrawal_and_an_exception_lead_to_their_records(self):
        from decimal import Decimal

        from rest_framework.test import APIClient

        from apps.control.models import ReconException
        from apps.control.refs import ref
        from apps.wallets.services import credit_user_balance, request_withdrawal

        from .helpers import investor

        u = investor("d9@ex.com")
        credit_user_balance(u, 20, source="test")
        wd = request_withdrawal(u, Decimal("5"), method="bank")
        exc = ReconException.objects.create(kind="unmatched_withdrawal", key="d9", subject_type="wallets.withdrawal",
                                            subject_id=str(wd.pk), subject_ref=ref(wd))
        c = APIClient()
        c.force_authenticate(staff("gm9@ex.com", superuser=True))
        prof = c.get(f"/api/control/profile/withdrawal/{wd.pk}/").json()
        secs = {s["key"]: s["total"] for s in prof["sections"]}
        self.assertGreaterEqual(secs["wallet_entries"], 1)
        self.assertEqual((secs["exceptions"], secs["bank_lines"]), (1, 0))
        row = ds_base.query(_ds("exceptions"), {"columns": ["subject"]},
                            grant_for(staff("gm9b@ex.com", "general_manager")))["rows"][0]
        link = row["_links"]["subject"]
        self.assertEqual(link["entity"], "source")
        r = c.get(f"/api/control/profile/source/{link['id']}/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["dataset"], r.json()["ref"]), ("withdrawals", ref(wd)))
        _ = exc


class ActivationPathTests(TestCase):
    def test_e12_first_deposit_first_purchase_and_stage(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import reports
        from apps.investments.models import Investment
        from apps.kyc.models import UserKYC
        from apps.wallets.models import Deposit

        from .helpers import investor, prop

        p = prop("e12prop", token_price=Decimal("10"))
        reg, ver, fun, bou = (investor(f"e12{x}@ex.com") for x in "rvfb")
        for u in (ver, fun, bou):
            UserKYC.objects.create(user=u, status="approved", approved_at=timezone.now())
        t = timezone.now() - dt.timedelta(days=2)
        Deposit.objects.create(user=fun, amount=Decimal("50"), status="completed", credited=True, credited_at=t)
        inv = Investment.objects.create(user=bou, property=p, property_name=p.name, amount_invested=Decimal("10"),
                                        token_amount=1, price_per_token=Decimal("10"), ownership_percentage=Decimal("1"),
                                        payment_method="card", payment_status="completed")
        gm = grant_for(staff("gm12e@ex.com", "general_manager"))
        rows = ds_base.query(_ds("investors"), {"q": "e12", "columns": ["email", "first_deposit", "first_purchase",
                                                                         "stage"]}, gm)["rows"]
        by = {r["email"]: r for r in rows}
        self.assertEqual({e: by[e]["stage"] for e in by},
                         {"e12r@ex.com": "registered", "e12v@ex.com": "verified", "e12f@ex.com": "funded",
                          "e12b@ex.com": "bought"})
        self.assertIsNotNone(by["e12f@ex.com"]["first_deposit"])
        self.assertEqual(by["e12b@ex.com"]["first_purchase"][:10], inv.created_at.isoformat()[:10])
        today = timezone.localdate().isoformat()
        out = reports.run(reports.BY_CODE["R-03"], gm, {"from": "2000-01-01", "to": today})
        stage = next(s for s in out["sections"] if s.get("by") == ["stage"])
        self.assertEqual(sorted(g["stage"] for g in stage["groups"]), ["bought", "funded", "registered", "verified"])
        _ = reg


class PaymentReconTests(TestCase):
    def test_d17_executed_date_and_reconciliation_result(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control.models import ReconException
        from apps.payments.models import Payment

        a = Payment.objects.create(provider="stripe", stripe_payment_intent_id="pi_d17a", amount=Decimal("5"),
                                   status="succeeded", succeeded_at=timezone.now() - dt.timedelta(days=40))
        b = Payment.objects.create(provider="stripe", stripe_payment_intent_id="pi_d17b", amount=Decimal("6"),
                                   status="succeeded", succeeded_at=timezone.now())
        ReconException.objects.create(kind="amount_mismatch", key="d17", subject_type="payments.payment",
                                      subject_id=str(a.pk))
        gm = grant_for(staff("gm17@ex.com", "general_manager"))
        ds = _ds("payments")
        rows = {r["_id"]: r for r in ds_base.query(ds, {"q": "pi_d17", "columns": ["recon", "executed"]}, gm)["rows"]}
        self.assertEqual((rows[str(a.pk)]["recon"], rows[str(b.pk)]["recon"]), ("difference", "clear"))
        today = timezone.localdate().isoformat()
        self.assertEqual(ds_base.query(ds, {"q": "pi_d17", "filters": {"executed": {"from": today, "to": today}}},
                                       gm)["total"], 1)
        self.assertEqual(ds_base.query(ds, {"q": "pi_d17", "filters": {"recon": ["difference"]}}, gm)["total"], 1)


class TicketActionTests(TestCase):
    def test_d13_assign_and_link_a_support_request(self):
        from decimal import Decimal

        from rest_framework.test import APIClient

        from apps.control.models import AuditLog
        from apps.control.refs import ref
        from apps.support.models import SupportTicket
        from apps.wallets.services import credit_user_balance, request_withdrawal

        from .helpers import investor

        u = investor("d13@ex.com")
        credit_user_balance(u, 20, source="test")
        wd = request_withdrawal(u, Decimal("5"), method="bank")
        t = SupportTicket.objects.create(user=u, subject="Where is my money", category="payments", details="…")
        cs = staff("cs13@ex.com", "customer_service")
        c = APIClient()
        c.force_authenticate(cs)
        url = f"/api/control/tickets/{t.pk}/action/"
        self.assertEqual(c.post(url, {"action": "assign", "assignee_id": str(cs.pk)}, format="json").status_code, 200)
        r = c.post(url, {"action": "link", "ref": ref(wd)}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["linked"], {"type": "wallets.withdrawal", "id": str(wd.pk), "ref": ref(wd)})
        self.assertEqual(c.post(url, {"action": "link", "ref": "WD-NOPE"}, format="json").status_code, 400)
        t.refresh_from_db()
        self.assertEqual((t.assignee_id, t.linked_id), (cs.pk, str(wd.pk)))
        self.assertTrue(AuditLog.objects.filter(target_type="support.supportticket", target_id=str(t.pk)).exists())
        row = ds_base.query(_ds("tickets"), {"columns": ["linked"]}, grant_for(cs))["rows"][0]
        self.assertEqual(row["_links"]["linked"], {"entity": "source", "id": f"wallets.withdrawal:{wd.pk}"})
        c.force_authenticate(staff("dd13@ex.com", "external_dd"))
        self.assertEqual(c.post(url, {"action": "unlink"}, format="json").status_code, 403)


class LPScreenTests(TestCase):
    def test_d16_money_used_units_fees_active_and_masked_bank(self):
        from decimal import Decimal

        from rest_framework.test import APIClient

        from apps.control import dashboard
        from apps.lp.models import KYBStatus, LiquidityProvider, LPHolding, LPMarketListing, LPStatus, LPTransaction

        from .helpers import investor

        a, b, s = investor("d16a@ex.com"), investor("d16b@ex.com"), investor("d16s@ex.com")
        lp = LiquidityProvider.objects.create(
            user=a, contact_name="LP A", email=a.email, status=LPStatus.APPROVED, kyb_status=KYBStatus.APPROVED,
            investment_amount=Decimal("50000"), current_balance=Decimal("0"),
            bank_name="Emirates NBD", bank_iban="AE070331234567890123456", bank_account_number="0123456789")
        idle = LiquidityProvider.objects.create(user=b, contact_name="LP B", email=b.email, status=LPStatus.APPROVED,
                                                kyb_status=KYBStatus.APPROVED, investment_amount=Decimal("90000"))
        common = dict(seller=s, property_id="p", property_name="P", token_symbol="P", unit_price=Decimal("100"))
        LPMarketListing.objects.create(lp=lp, status="completed", token_amount=10, total_value=Decimal("950"),
                                       lp_fee_share_amount=Decimal("4.75"), **common)
        LPMarketListing.objects.create(lp=lp, status="cancelled", token_amount=99, total_value=Decimal("9900"), **common)
        LPHolding.objects.create(lp=lp, property_id="p", property_name="P", token_symbol="P", token_amount=10,
                                 purchase_price=Decimal("950"), current_value=Decimal("1000"))
        LPHolding.objects.create(lp=lp, property_id="p", property_name="P", token_symbol="P", token_amount=7,
                                 purchase_price=Decimal("1"), current_value=Decimal("1"), status="sold")
        # M08: the fee share earned is what reached its account (on either market)
        LPTransaction.objects.create(lp=lp, tx_type="fee_share", amount=Decimal("4.75"), status="completed")
        gm = grant_for(staff("gm16@ex.com", "general_manager"))
        cols = ["registered", "balance", "used", "deals", "units", "positions_value", "fee_share", "active", "bank_iban"]
        res = ds_base.query(_ds("lps"), {"columns": cols}, gm)
        rows = {r["_id"]: r for r in res["rows"]}
        r = rows[str(lp.pk)]
        self.assertEqual((str(r["used"]), r["deals"], r["units"], str(r["positions_value"]), str(r["fee_share"]),
                          r["active"]), ("950.00", 1, 10, "1000.00", "4.75", True))   # cancelled + sold left out
        self.assertFalse(rows[str(idle.pk)]["active"])            # registered 90k but holds nothing
        self.assertNotIn("4567890123", r["bank_iban"])           # never in full on a list
        self.assertEqual(r["bank_iban"], "•••• 3456")
        act = ds_base.query(_ds("lps"), {"columns": ["ref"], "filters": {"active": True}}, gm)["rows"]
        self.assertEqual([x["_id"] for x in act], [str(lp.pk)])
        counts = {c["key"]: c["value"] for c in dashboard.lp_counts(gm)}
        self.assertEqual((counts["active_lps"], counts["approved_lps"], str(counts["lp_units"]), str(counts["lp_used"])),
                         (1, 2, "10", "950.00"))
        c = APIClient()
        c.force_authenticate(staff("fin16@ex.com", "finance"))
        rev = c.post("/api/control/finance/bank-reveal/", {"kind": "lp", "id": str(lp.pk)}, format="json")
        self.assertEqual(rev.status_code, 200, rev.content)
        self.assertEqual(rev.json(), {"account_number": "0123456789", "iban": "AE070331234567890123456"})


class D19Tests(TestCase):
    def test_d19_live_exceptions_totals_per_currency_and_quote_date(self):
        import datetime as dt
        from decimal import Decimal
        from types import SimpleNamespace

        from apps.control import fx, kpis
        from apps.control.models import BankStatementLine, PlatformBankAccount, ReconException

        gm = grant_for(staff("gm19@ex.com", "general_manager"))
        ReconException.objects.create(kind="ledger_diff", key="d19a", expected="1", actual="2")
        ReconException.objects.create(kind="ledger_diff", key="d19b", expected="1", actual="2", still_present=False)
        self.assertEqual(str(kpis.compute(kpis.BY_CODE["K-31"], gm)["value"]), "1")
        self.assertEqual(str(kpis.compute(kpis.BY_CODE["K-29"], gm)["value"]), "1")

        usd = PlatformBankAccount.objects.create(code="u19", label="USD", currency="USD")
        aed = PlatformBankAccount.objects.create(code="a19", label="AED", currency="AED")
        day = dt.date(2026, 11, 2)
        for acc, amt in ((usd, "100"), (usd, "-30"), (aed, "500")):
            BankStatementLine.objects.create(account=acc, booked_on=day, amount=Decimal(amt), currency=acc.currency,
                                             reference=f"r{acc.code}{amt}")
        ds = _ds("statement_lines")
        cols = {"columns": ["amount", "money_in", "money_out", "currency"]}
        self.assertEqual(ds_base.query(ds, cols, gm)["totals"], {})                    # USD + AED never added up
        t = ds_base.query(ds, dict(cols, filters={"account": str(usd.pk)}), gm)["totals"]
        ccy = t.pop("_ccy")                                                            # one currency → shown with it
        self.assertEqual(ccy, {"amount": "USD", "money_in": "USD", "money_out": "USD"})
        self.assertEqual({k: str(v) for k, v in t.items()}, {"amount": "70.00", "money_in": "100.00", "money_out": "30.00"})

        opened = dt.datetime(2026, 11, 30, 23, 50, tzinfo=dt.timezone.utc)
        pay = SimpleNamespace(status="succeeded", pay_currency="usdttrc20", pay_amount=Decimal("100.2"),
                              amount=Decimal("100"), received_amount=Decimal("100"), currency="usd",
                              created_at=opened, succeeded_at=opened + dt.timedelta(hours=2))
        self.assertEqual(fx.payment_fx(pay)[2], dt.date(2026, 11, 30))                # the quote day, not settlement


class LPLedgerAndOrphanTests(TestCase):
    def test_d8_d21_lp_balance_explained_by_its_ledger_orphans_raised_and_in_client_money(self):
        import uuid
        from decimal import Decimal

        from apps.control import kpis, reconciliation
        from apps.control.models import ReconciliationRun, ReconException
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus, LPTransaction
        from apps.lp.payouts import request_lp_withdrawal
        from apps.wallets.models import BalanceTransaction
        from apps.wallets.services import credit_user_balance

        from .helpers import investor

        a, b = investor("d8a@ex.com"), investor("d8b@ex.com")
        ok = LiquidityProvider.objects.create(user=a, contact_name="A", email=a.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED, current_balance=Decimal("1000"))
        LPTransaction.objects.create(lp=ok, tx_type="deposit", amount=Decimal("1000"), status="completed")
        request_lp_withdrawal(ok.pk, Decimal("200"), method="bank")              # 800 left, 200 held
        bad_ = LiquidityProvider.objects.create(user=b, contact_name="B", email=b.email, status=LPStatus.APPROVED,
                                                kyb_status=KYBStatus.APPROVED, current_balance=Decimal("125000"))
        credit_user_balance(a, 50, source="test")
        e = BalanceTransaction.objects.filter(balance__user=a).first()
        BalanceTransaction.objects.filter(pk=e.pk).update(source_type="wallets.withdrawal", source_id=str(uuid.uuid4()))
        reconciliation.run(ReconciliationRun.Kind.LEDGER)
        keys = set(ReconException.objects.filter(still_present=True).values_list("key", flat=True))
        self.assertIn(f"ledger_diff:lp:{bad_.pk}", keys)                         # balance with no ledger behind it
        self.assertNotIn(f"ledger_diff:lp:{ok.pk}", keys)                        # deposit − held withdrawal = 800
        self.assertIn(f"ledger_diff:orphan:{e.pk}", keys)                        # its withdrawal no longer exists
        gm = grant_for(staff("gm8@ex.com", "general_manager"))
        k27 = kpis.compute(kpis.BY_CODE["K-27"], gm)
        parts = [str(p["value"]) for p in k27["parts"]]
        self.assertEqual(parts[1:], ["125800.00", "200.00"])                    # LP balances + unpaid LP withdrawals


class LegalEntityTests(TestCase):
    def test_d4_ledger_entries_name_their_legal_entity_and_country(self):
        from decimal import Decimal

        from django.test import override_settings
        from django.utils import timezone

        from apps.control import platform_ledger
        from apps.control.models import PlatformBankAccount, PlatformLedgerEntry
        from apps.wallets.models import Deposit

        from .helpers import investor

        u = investor("d4@ex.com")
        acc = PlatformBankAccount.objects.create(code="d4", label="Client money", currency="USD",
                                                 legal_entity="CapiMax BRX Holdings LLC", country="AE")
        t = timezone.now()
        via = Deposit.objects.create(user=u, amount=Decimal("100"), status="completed", credited=True, credited_at=t,
                                     platform_account=acc)
        bare = Deposit.objects.create(user=u, amount=Decimal("40"), status="completed", credited=True, credited_at=t)
        with override_settings(CONTROL_PLATFORM_ENTITY="CapiMax BRX LLC (Wyoming)"):
            for d in (via, bare):
                platform_ledger.project(d)
        e1 = PlatformLedgerEntry.objects.get(source_id=str(via.pk))
        e2 = PlatformLedgerEntry.objects.get(source_id=str(bare.pk))
        self.assertEqual((e1.legal_entity, e1.country), ("CapiMax BRX Holdings LLC", "AE"))
        self.assertEqual((e2.legal_entity, e2.country), ("CapiMax BRX LLC (Wyoming)", ""))
        self.assertEqual(platform_ledger.entity_for(SimpleProp("SPV 7 Ltd"), acc), "SPV 7 Ltd")


class SimpleProp:
    def __init__(self, entity):
        self.legal_entity = entity


class BlindSpotTests(TestCase):
    def test_d12_lp_withdrawals_gateway_payouts_unhandled_events_and_double_charges(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import bank, reconciliation
        from apps.control.models import (BankStatementLine, PaymentEvent, PlatformBankAccount, ReconciliationRun,
                                         ReconException)
        from apps.investments.models import Investment
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus, LPTransaction
        from apps.payments.models import Payment

        from .helpers import investor, prop

        u = investor("d12@ex.com")
        acc = PlatformBankAccount.objects.create(code="d12", label="Payouts", currency="USD")
        lp = LiquidityProvider.objects.create(user=u, contact_name="LP", email=u.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED)
        now = timezone.now()
        paid = LPTransaction.objects.create(lp=lp, tx_type="withdrawal", amount=Decimal("250"), status="completed",
                                            withdrawal_method="bank", bank_reference="LPW-778", processed_at=now,
                                            platform_account=acc)
        lost = LPTransaction.objects.create(lp=lp, tx_type="withdrawal", amount=Decimal("90"), status="completed",
                                            withdrawal_method="bank", processed_at=now, platform_account=acc)
        today = now.date()
        out = BankStatementLine.objects.create(account=acc, booked_on=today, amount=Decimal("-250"), currency="USD",
                                               reference="LPW-778")
        po = BankStatementLine.objects.create(account=acc, booked_on=today, amount=Decimal("4200"), currency="USD",
                                              reference="STRIPE PAYOUT")
        reconciliation.run(ReconciliationRun.Kind.BANK)
        out.refresh_from_db()
        self.assertEqual((out.matched_type, out.matched_id), ("lp.lptransaction", str(paid.pk)))
        live = set(ReconException.objects.filter(still_present=True).values_list("key", flat=True))
        self.assertIn(f"bank_missing:lpwd:{lost.pk}", live)
        self.assertNotIn(f"bank_missing:lpwd:{paid.pk}", live)
        self.assertIn(f"bank_unmatched:{po.pk}", live)
        bank.set_match(po, "gateway_payout", "po_1QxYz")                          # staff name the payout
        reconciliation.run(ReconciliationRun.Kind.BANK)
        self.assertFalse(ReconException.objects.get(key=f"bank_unmatched:{po.pk}").still_present)
        with self.assertRaises(bank.StatementError):
            bank.set_match(out, "gateway_payout", "po_1")                        # money out is never a payout

        p = prop("d12p")
        inv = Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal("500"),
                                        token_amount=5, token_symbol="BRX1", price_per_token=Decimal("100"),
                                        ownership_percentage=Decimal("1"), payment_method="card",
                                        payment_status="completed", tokens_minted=True)
        a = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_d12a",
                                   amount=Decimal("500"), status="succeeded")
        b = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_d12b",
                                   amount=Decimal("500"), status="succeeded")
        ev = PaymentEvent.objects.create(provider="stripe", event_id="evt_d12", event_type="charge.updated",
                                         signature_valid=True, handled=False, handling_error="KeyError: 'x'")
        PaymentEvent.objects.create(provider="stripe", event_id="evt_fake", event_type="charge.succeeded",
                                    signature_valid=False, handled=False, handling_error="invalid signature")
        r = reconciliation.run(ReconciliationRun.Kind.GATEWAY)
        dc = ReconException.objects.get(key=f"double_charge:investment:{inv.pk}:{b.pk}")   # one per extra charge
        self.assertEqual((dc.subject_id, str(dc.amount_usd), dc.party_id), (str(b.pk), "500.00", u.pk))
        self.assertEqual(dc.details["payments"], [str(a.pk), str(b.pk)])
        self.assertTrue(ReconException.objects.filter(key=f"unhandled_event:{ev.pk}").exists())
        self.assertEqual(ReconException.objects.filter(kind="unhandled_event").count(), 1)   # forged one only counted
        self.assertEqual(r.summary["unsigned_events"], 1)
        self.assertEqual(reconciliation.exception_text("2 payments confirmed", "ar"), "2 دفعات مؤكدة")
        del dt


class DefinitionTests(TestCase):
    def test_c15_one_offering_value_commission_currency_and_lp_payout_account_kept(self):
        from decimal import Decimal

        from apps.control.models import Project
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus
        from apps.lp.payouts import request_lp_withdrawal

        from .helpers import investor, prop

        gm = grant_for(staff("gm15@ex.com", "general_manager"))
        proj = Project.objects.create(name="Marina")
        p = prop("c15p", token_price=Decimal("100"), token_supply=1000, total_value=Decimal("5000000"))
        p.project = proj
        p.save(update_fields=["project"])
        p.refresh_from_db()
        Property = type(p)
        Property.objects.filter(pk=p.pk).update(total_value=Decimal("7777777"))   # approved value ≠ offering
        prow = ds_base.query(_ds("properties"), {"columns": ["offering_value"], "q": p.name}, gm)["rows"][0]
        jrow = ds_base.query(_ds("projects"), {"columns": ["offering_value", "approved_value"]}, gm)["rows"][0]
        expected = f"{p.token_price * p.token_supply:.2f}"
        self.assertEqual((str(prow["offering_value"]), str(jrow["offering_value"])), (expected, expected))
        self.assertEqual(str(jrow["approved_value"]), "7777777.00")

        u = investor("c15@ex.com")
        lp = LiquidityProvider.objects.create(user=u, contact_name="LP", email=u.email, status=LPStatus.APPROVED,
                                              kyb_status=KYBStatus.APPROVED, current_balance=Decimal("500"),
                                              bank_name="Mashreq", bank_iban="AE070331234567890123456")
        tx = request_lp_withdrawal(lp.pk, Decimal("100"), method="bank")
        LiquidityProvider.objects.filter(pk=lp.pk).update(bank_name="ADCB", bank_iban="AE990000000000000009999")
        tx.refresh_from_db()
        self.assertEqual(tx.destination_label, "Mashreq · •••• 3456")              # the account it went to
        row = ds_base.query(_ds("lp_transactions"), {"columns": ["destination"]}, gm)["rows"][0]
        self.assertEqual(row["destination"], "Mashreq · •••• 3456")
        res = ds_base.query(_ds("commissions"), {"columns": ["commission", "currency"]}, gm)
        self.assertEqual(res["total"], 0)


class DocumentPolicyTests(TestCase):
    def test_c13_warning_window_parties_without_documents_and_retention(self):
        import datetime as dt

        from django.utils import timezone

        from apps.control import reports
        from apps.control.archive import RetentionError
        from apps.control.models import ArchivedDocument, ArchivePolicy
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus

        from .helpers import investor

        u = investor("c13@ex.com")
        today = timezone.localdate()
        doc = ArchivedDocument.objects.create(party_type="investor", party_user=u, document_type="PASSPORT",
                                              archive_status="archived", origin="sumsub", origin_id="img-c13",
                                              expires_on=today + dt.timedelta(days=45),
                                              archived_at=timezone.now())
        gm = grant_for(staff("gm13@ex.com", "general_manager"))
        q = {"columns": ["type"], "filters": {"expiring": True}}
        self.assertEqual(ds_base.query(_ds("documents"), q, gm)["total"], 0)       # 45 days > default 30
        pol = ArchivePolicy.get()
        pol.expiry_warning_days = 60
        pol.save()
        self.assertEqual(ds_base.query(_ds("documents"), q, gm)["total"], 1)       # the setting is used

        lpu = investor("c13lp@ex.com")
        LiquidityProvider.objects.create(user=lpu, contact_name="LP", email=lpu.email, status=LPStatus.APPROVED,
                                         kyb_status=KYBStatus.APPROVED)
        out = reports.run(reports.BY_CODE["R-44"], gm, {})
        lp_sec = next(s for s in out["sections"] if s["en"].startswith("Liquidity providers"))
        self.assertEqual(lp_sec["total"], 1)

        from django.db import transaction

        with self.assertRaises(RetentionError), transaction.atomic():
            doc.delete()                                                       # inside the 7-year period
        with self.assertRaises(RetentionError), transaction.atomic():
            u.delete()                                                         # not through the account either
        self.assertTrue(ArchivedDocument.objects.filter(pk=doc.pk, party_user=u).exists())   # all rolled back
        ArchivedDocument.objects.filter(pk=doc.pk).update(archived_at=timezone.now() - dt.timedelta(days=365 * 8))
        old = ds_base.query(_ds("documents"), {"columns": ["type"], "filters": {"past_retention": True}}, gm)
        self.assertEqual(old["total"], 1)                                      # listed for review, never auto-deleted
        ArchivedDocument.objects.get(pk=doc.pk).delete()                       # allowed after the period


class DeveloperMoneyTests(TestCase):
    def test_c9_a_developer_sees_sales_collection_credits_and_payouts(self):
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import platform_ledger
        from apps.developer.models import DeveloperProfile
        from apps.investments.models import Investment
        from apps.wallets.models import Withdrawal
        from apps.wallets.services import credit_user_balance

        from .helpers import investor, prop

        du, buyer = investor("c9dev@ex.com"), investor("c9buy@ex.com")
        dev = DeveloperProfile.objects.create(user=du, company_name="Dev Co", contact_name="D", email=du.email,
                                              status="approved")
        p = prop("c9p")
        p.developer_account = dev
        p.save(update_fields=["developer_account"])
        common = dict(user=buyer, property=p, property_name=p.name, token_symbol="C9", price_per_token=Decimal("100"),
                      ownership_percentage=Decimal("1"), payment_method="card", payment_status="completed")
        Investment.objects.create(amount_invested=Decimal("1000"), token_amount=10, **common)
        Investment.objects.create(amount_invested=Decimal("500"), token_amount=5, **{**common, "payment_method":
                                                                                    "secondary_market"})  # resale
        credit_user_balance(du, 900, source="primary_sale")
        from apps.wallets.models import BalanceTransaction
        e = BalanceTransaction.objects.filter(balance__user=du).first()
        platform_ledger.project(e)
        Withdrawal.objects.create(user=du, amount=Decimal("300"), currency="USD", method="bank", status="completed",
                                  processed_at=timezone.now())
        gm = grant_for(staff("gm9@ex.com", "general_manager"))
        cols = ["sales", "units_sold", "collected_upfront", "credited", "paid_out"]
        r = ds_base.query(_ds("developers"), {"columns": cols}, gm)["rows"][0]
        self.assertEqual({k: str(r[k]) for k in cols},
                         {"sales": "1000.00", "units_sold": "10", "collected_upfront": "1000.00",
                          "credited": "900.00", "paid_out": "300.00"})


class PropertyRecordsTests(TestCase):
    def test_c11_documents_valuations_and_insurance_are_listed(self):
        import datetime as dt
        from decimal import Decimal

        from apps.control.api import profiles
        from apps.properties.models import InsuranceInfo, PropertyDocument, ValuationReport

        from .helpers import prop

        p = prop("c11p")
        p.insurance_active = True
        p.save(update_fields=["insurance_active"])
        PropertyDocument.objects.create(property=p, name_en="Title deed", doc_type="legal")
        PropertyDocument.objects.create(property=p, name_en="Policy", doc_type="insurance", url="https://ex.com/p.pdf")
        ValuationReport.objects.create(property=p, date=dt.date(2026, 1, 10), valuation=Decimal("900000"), appraiser="A")
        ValuationReport.objects.create(property=p, date=dt.date(2026, 6, 10), valuation=Decimal("950000"), appraiser="B")
        InsuranceInfo.objects.create(property=p, provider="Oman Insurance", policy_number="POL-1",
                                     coverage_amount=Decimal("1000000"))
        gm = grant_for(staff("gm11@ex.com", "general_manager"))
        docs = ds_base.query(_ds("property_documents"), {"columns": ["name", "type", "has_file"]}, gm)["rows"]
        self.assertEqual(sorted((r["name"], r["has_file"]) for r in docs), [("Policy", True), ("Title deed", False)])
        self.assertEqual(ds_base.query(_ds("property_documents"), {"filters": {"no_file": True}}, gm)["total"], 1)
        row = ds_base.query(_ds("properties"), {"columns": ["last_valuation", "last_valuation_date", "insured"],
                                                 "q": p.name}, gm)["rows"][0]
        self.assertEqual((str(row["last_valuation"]), str(row["last_valuation_date"]), row["insured"]),
                         ("950000.00", "2026-06-10", True))
        ins = ds_base.query(_ds("insurance"), {"columns": ["provider", "coverage"]}, gm)["rows"][0]
        self.assertEqual((ins["provider"], str(ins["coverage"])), ("Oman Insurance", "1000000.00"))
        keys = [k for k, *_ in profiles.RELATED["property"]]
        self.assertTrue({"valuations", "insurance", "property_documents"} <= set(keys))


class ScopeTests(TestCase):
    def test_a10_kpis_and_dashboard_by_residence_and_property(self):
        from decimal import Decimal

        from rest_framework.test import APIClient

        from apps.core.models import Profile
        from apps.investments.models import Investment

        from .helpers import investor, prop

        ae, sa = investor("a10ae@ex.com"), investor("a10sa@ex.com")
        Profile.objects.filter(user=ae).update(country="AE")
        Profile.objects.filter(user=sa).update(country="SA")
        p = prop("a10p")
        for u, amt in ((ae, "1000"), (sa, "300")):
            Investment.objects.create(user=u, property=p, property_name=p.name, amount_invested=Decimal(amt),
                                      token_amount=int(Decimal(amt) / 100), token_symbol="A10",
                                      price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
                                      payment_method="card", payment_status="completed", tokens_minted=True)
        c = APIClient()
        c.force_authenticate(staff("gm10@ex.com", "general_manager"))
        r = c.post("/api/control/kpis/compute/", {"codes": ["K-07", "K-27"], "scope": {"residence": "AE"}},
                   format="json")
        self.assertEqual(r.status_code, 200, r.content)
        k07, k27 = r.json()
        self.assertEqual((k07["value"], k07["scope"]), ("1000.00", {"residence": "AE"}))
        self.assertNotIn("scope_not_applied", k27)                       # wallets can be scoped by residence
        r = c.post("/api/control/kpis/compute/", {"codes": ["K-27"], "scope": {"property": str(p.pk)}}, format="json")
        k27p = r.json()[0]
        self.assertEqual((k27p["value"], k27p["scope_not_applied"]), (None, ["property"]))   # never unscoped
        d = c.post("/api/control/dashboard/sales/", {}, format="json").json()
        res = next(ch for ch in d["charts"] if ch["key"] == "sales_by_residence")
        self.assertEqual({r_["key"]: r_["values"]["v"] for r_ in res["rows"]}, {"AE": "1000.00", "SA": "300.00"})
        d = c.post("/api/control/dashboard/sales/", {"scope": {"residence": "SA"}}, format="json").json()
        self.assertEqual(d["scope"], {"residence": "SA"})
        res = next(ch for ch in d["charts"] if ch["key"] == "sales_by_residence")
        self.assertEqual([r_["key"] for r_ in res["rows"]], ["SA"])
        self.assertEqual(res["drill"]["params"]["scope"], {"residence": "SA"})   # the drill keeps the scope


class DashboardFileTests(TestCase):
    def test_a17_a_dashboard_screen_as_a_file_and_an_approved_pdf(self):
        from rest_framework.test import APIClient

        from apps.control import dashboard_file, history
        from apps.control.models import ApprovedReport, AuditLog, ControlJob

        gm_user = staff("gm17@ex.com", "general_manager")
        for fmt, magic in (("pdf", b"%PDF"), ("xlsx", b"PK"), ("csv", b"\xef\xbb\xbf")):
            for lang in ("en", "ar"):
                data, name, n = dashboard_file.build_file("sales", gm_user, fmt, lang, scope={"residence": "AE"})
                self.assertTrue(data.startswith(magic), (fmt, lang))
                self.assertTrue(name.endswith(f".{fmt}") and n > 0)
        data, _n, _c = dashboard_file.build_file("sales", gm_user, "csv", "en", scope={"residence": "AE"})
        text = data.decode("utf-8-sig")
        self.assertIn("Indicators", text)
        self.assertIn("Primary sales by investor residence", text)
        self.assertIn("Filters,Residence: United Arab Emirates", text)   # the scope is the file's filter line (M13-C5)

        c = APIClient()
        c.force_authenticate(gm_user)
        r = c.post("/api/control/dashboard/summary/export/", {"file_format": "pdf", "lang": "ar"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        job = ControlJob.objects.get(pk=r.json()["id"])
        self.assertEqual(job.params["dashboard"], "summary")
        r = c.post("/api/control/history/approved/", {"dashboard": "summary", "note": "Board pack"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a = ApprovedReport.objects.get(pk=r.json()["id"])
        self.assertEqual(a.config["dashboard"], "summary")
        self.assertTrue(a.file.name.startswith("control_exports/") and a.file.name.endswith(".pdf"))
        self.assertIn("kpi.K-01", a.figures)
        self.assertEqual(history.compare(a, grant_for(gm_user))["changed"], 0)
        self.assertTrue(AuditLog.objects.filter(action="approve", target_id=str(a.pk)).exists())
        cs = APIClient()
        cs.force_authenticate(staff("cs17@ex.com", "customer_service"))      # no export right
        self.assertEqual(cs.post("/api/control/dashboard/summary/export/", {}, format="json").status_code, 403)


class RebuiltMonthEndTests(TestCase):
    """B5: month ends before the first snapshot are rebuilt from the dated records — wallet
    ledger, installment schedule / payment dates (a later split counts with its plan), provider
    ledger; holdings are unavailable (never 0); the not-yet-due installments are a subject too."""

    def test_b5_month_ends_rebuilt_from_records_and_marked(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import history, snapshots
        from apps.control.models import Snapshot
        from apps.control.permissions import grant_for
        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.lp.models import LiquidityProvider, LPTransaction
        from apps.wallets.models import BalanceTransaction
        from apps.wallets.services import credit_user_balance, debit_user_balance

        from .helpers import investor, prop, staff

        at = lambda y, m, d: timezone.make_aware(dt.datetime(y, m, d, 12))  # noqa: E731
        p, u, lpu = prop("b5p"), investor("b5@ex.com"), investor("b5lp@ex.com")
        credit_user_balance(u, Decimal("100"), source="test")
        debit_user_balance(u, Decimal("30"), source="test")
        e_in, e_out = BalanceTransaction.objects.order_by("created_at")
        BalanceTransaction.objects.filter(pk=e_in.pk).update(created_at=at(2026, 1, 10))
        BalanceTransaction.objects.filter(pk=e_out.pk).update(created_at=at(2026, 2, 5))
        plan = InstallmentPlan.objects.create(
            investor=u, property=p, property_name=p.name, total_amount=Decimal("300"), down_payment_amount=Decimal("0"),
            down_payment_percent=Decimal("0"), number_of_installments=3, installment_amount=Decimal("100"), duration_months=3,
            status="active", down_paid_at=at(2026, 1, 5))
        InstallmentPlan.objects.filter(pk=plan.pk).update(created_at=at(2026, 1, 5))
        # an abandoned checkout: its draft plan never started and owes nothing, then or now
        draft = InstallmentPlan.objects.create(
            investor=u, property=p, property_name=p.name, total_amount=Decimal("900"), down_payment_amount=Decimal("0"),
            down_payment_percent=Decimal("0"), number_of_installments=3, installment_amount=Decimal("300"), duration_months=3)
        InstallmentPlan.objects.filter(pk=draft.pk).update(created_at=at(2026, 1, 6))
        for i, d in enumerate((dt.date(2026, 1, 25), dt.date(2026, 2, 25), dt.date(2026, 5, 25)), 1):
            InstallmentPayment.objects.create(plan=draft, sequence=i, due_date=d, amount=Decimal("300"))
        r1 = InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=dt.date(2026, 1, 20), amount=Decimal("100"),
                                               fee_amount=Decimal("2"), status="paid", paid_at=at(2026, 2, 10))
        InstallmentPayment.objects.create(plan=plan, sequence=2, due_date=dt.date(2026, 2, 20), amount=Decimal("60"))
        InstallmentPayment.objects.create(plan=plan, sequence=3, due_date=dt.date(2026, 3, 20), amount=Decimal("100"))
        # a part of row 2 sold off in April: its rows sit on a later child plan but count with the original
        child = InstallmentPlan.objects.create(
            investor=lpu, property=p, property_name=p.name, total_amount=Decimal("40"), down_payment_amount=Decimal("0"),
            down_payment_percent=Decimal("0"), number_of_installments=1, installment_amount=Decimal("40"),
            duration_months=1, split_from=plan, status="active", down_paid_at=at(2026, 1, 5))
        InstallmentPlan.objects.filter(pk=child.pk).update(created_at=at(2026, 4, 2))
        InstallmentPayment.objects.create(plan=child, sequence=2, due_date=dt.date(2026, 2, 20), amount=Decimal("40"))
        lp = LiquidityProvider.objects.create(user=lpu, contact_name="LP", email="b5lp@ex.com", status="approved")
        t = LPTransaction.objects.create(lp=lp, tx_type="deposit", amount=Decimal("500"), status="completed")
        LPTransaction.objects.filter(pk=t.pk).update(created_at=at(2026, 1, 15))
        # withdrawals take the money at request (rule live since 2025): one requested 20 Jan that
        # failed on 10 Feb held the money on 1 Feb only; one paid 3 Mar was out from its request
        from django.db.migrations.recorder import MigrationRecorder

        MigrationRecorder.Migration.objects.filter(app="lp", name__startswith="0004_lptransaction_balance_debited")             .update(applied=at(2025, 1, 1))
        w1 = LPTransaction.objects.create(lp=lp, tx_type="withdrawal", amount=Decimal("100"), status="failed",
                                          processed_at=at(2026, 2, 10))
        w2 = LPTransaction.objects.create(lp=lp, tx_type="withdrawal", amount=Decimal("50"), status="completed",
                                          processed_at=at(2026, 3, 3))
        LPTransaction.objects.filter(pk__in=(w1.pk, w2.pk)).update(created_at=at(2026, 1, 20))
        # the first snapshot actually taken: 15 April
        snapshots.take(kind=Snapshot.Kind.DAILY, as_of=at(2026, 4, 15))

        self.assertEqual(snapshots.backfill_month_ends(now=at(2026, 5, 1)), {"rebuilt": 3})   # 1 Feb, 1 Mar, 1 Apr
        self.assertEqual(snapshots.backfill_month_ends(now=at(2026, 5, 1)), {"rebuilt": 0})   # idempotent
        feb = Snapshot.objects.get(as_of=timezone.make_aware(dt.datetime(2026, 2, 1)))
        self.assertTrue(feb.reconstructed)
        self.assertEqual(feb.kind, Snapshot.Kind.MONTH_END)
        self.assertEqual(Decimal(feb.totals["balances"]), Decimal("100"))
        self.assertEqual(Decimal(feb.totals["arrears"]), Decimal("102"))         # row 1 + fee, paid only on 10 Feb
        self.assertEqual(Decimal(feb.totals["outstanding"]), Decimal("200"))     # rows 2 (60 + split 40) and 3
        self.assertEqual(Decimal(feb.totals["lp_balances"]), Decimal("350"))     # 500 − 100 held − 50
        self.assertIsNone(feb.totals["holdings_units"])
        self.assertIsNone(feb.totals["reserved"])
        mar = Snapshot.objects.get(as_of=timezone.make_aware(dt.datetime(2026, 3, 1)))
        self.assertEqual(Decimal(mar.totals["balances"]), Decimal("70"))
        self.assertEqual(Decimal(mar.totals["arrears"]), Decimal("100"))         # row 2 (60 + 40), row 1 paid
        self.assertEqual(Decimal(mar.totals["outstanding"]), Decimal("100"))
        self.assertEqual(Decimal(mar.totals["lp_balances"]), Decimal("450"))     # the failed one given back
        # as of 31 Jan: available, flagged as rebuilt, holdings unavailable (not zero)
        g = grant_for(staff("b5gm@ex.com", superuser=True))
        r = history.as_of(dt.date(2026, 1, 31), g)
        self.assertTrue(r["available"])
        self.assertTrue(r["snapshot"]["reconstructed"])
        self.assertIn("Rebuilt afterwards", r["note_en"])
        hold = next(s for s in r["subjects"] if s["subject"] == "holding")
        self.assertEqual((hold["available"], hold["amount"], hold["drill"]), (False, None, None))
        outs = next(s for s in r["subjects"] if s["subject"] == "outstanding")
        self.assertEqual(Decimal(str(outs["amount"])), Decimal("200"))
        # before the first record: still unavailable, not zero
        self.assertFalse(history.as_of(dt.date(2025, 12, 31), g)["available"])
        # the snapshot actually taken keeps not-yet-due rows as their own subject
        apr = Snapshot.objects.get(reconstructed=False)
        self.assertFalse(apr.rows.filter(subject="outstanding").exists())   # all of these were due by 15 Apr
        self.assertEqual(apr.rows.filter(subject="arrears").count(), 3)     # none from the draft plan
        # the live installment lists and the overdue check leave the draft out too
        from apps.control.datasets import base as dsb

        owed = dsb.query(dsb.get("installments"), {"filters": {"outstanding": True}, "columns": ["amount"]}, g)
        self.assertEqual(owed["total"], 3)
        late = dsb.query(dsb.get("installments"), {"filters": {"overdue": True}, "columns": ["amount"]}, g)
        self.assertEqual(late["total"], 3)
        # a backfill on the 1st leaves that midnight to the regular run; a manual snapshot does not stop it
        Snapshot.objects.all().delete()
        snapshots.take(kind=Snapshot.Kind.MANUAL, as_of=at(2026, 2, 15))
        self.assertEqual(snapshots.backfill_month_ends(now=timezone.make_aware(dt.datetime(2026, 4, 1, 0, 3))),
                         {"rebuilt": 2})                                     # 1 Feb, 1 Mar — not 1 Apr
        self.assertFalse(Snapshot.objects.filter(as_of=timezone.make_aware(dt.datetime(2026, 4, 1))).exists())
        self.assertTrue(snapshots._due(timezone.make_aware(dt.datetime(2026, 4, 1, 0, 10))))
        # a rebuilt snapshot dated today never stands in for the regular run
        snapshots.reconstruct(timezone.make_aware(dt.datetime(2026, 4, 1)))
        self.assertTrue(snapshots._due(timezone.make_aware(dt.datetime(2026, 4, 1, 0, 10))))
        self.assertNotEqual(r1.status, "pending")


class TinyRateTests(TestCase):
    """A real but tiny rate (24 of 6.5 million units) is never shown or exported as a flat 0 %."""

    def test_tiny_offering_completion_keeps_its_digits_and_units(self):
        from decimal import Decimal

        from apps.control import dashboard_file, kpis
        from apps.investments.models import Investment

        from .helpers import investor, prop

        p = prop("tinyrate", token_price=Decimal("10"), is_published=True)
        Investment.objects.create(user=investor("tiny@ex.com"), property=p, property_name=p.name,
                                  price_per_token=Decimal("10"), payment_status="completed",
                                  amount_invested=Decimal("240"), token_amount=24,
                                  ownership_percentage=Decimal("0.0004"), payment_method="card")
        gm = grant_for(staff("gmtiny@ex.com", "general_manager"))
        k = kpis.compute(kpis.BY_CODE["K-10"], gm)
        self.assertGreater(Decimal(k["value"]), 0)            # 0.000366 %, not "0.00"
        self.assertLess(Decimal(k["value"]), Decimal("0.01"))
        self.assertEqual((k["numerator_unit"], k["denominator_unit"]), ("count", "count"))
        p.refresh_from_db()
        self.assertEqual((Decimal(k["numerator"]), Decimal(k["denominator"])), (Decimal("24"), Decimal(p.token_supply)))
        self.assertEqual(dashboard_file.num(k["value"], "percent"), "<0.01")
        # ordinary rates are unchanged
        self.assertEqual(kpis._pct(Decimal("12.3456")), Decimal("12.35"))
        self.assertEqual(kpis._pct(Decimal("0")), Decimal("0.00"))


class AuditRoleNameTests(TestCase):
    """The audit trail names the staff role (screen, filters and files), never its code."""

    def test_role_column_reads_role_names_live(self):
        from apps.control import exports
        from apps.control.datasets import base as ds_base
        from apps.control.models import StaffRole

        col = ds_base.get("audit").col("role")
        gm = StaffRole.objects.get(code="general_manager")
        self.assertEqual(exports._label("general_manager", col, "en"), gm.name_en)
        self.assertEqual(exports._label("general_manager", col, "ar"), gm.name_ar)
        meta = ds_base.get("audit").meta(grant_for(staff("gmrole@ex.com", "general_manager")))
        self.assertEqual(next(c for c in meta["columns"] if c["key"] == "role")["choices"]["general_manager"],
                         [gm.name_en, gm.name_ar])
        # A role created later is named too (after the short refresh window).
        StaffRole.objects.create(code="night_desk", name_en="Night desk", name_ar="المناوبة الليلية", permissions={})
        col.choices._at = 0
        self.assertEqual(exports._label("night_desk", col, "ar"), "المناوبة الليلية")


class ProviderLabelTests(TestCase):
    """Providers without a company name are named by their own LPR-… reference — never merged into
    one "(none)" bar — and a record with no provider stays empty."""

    def test_unnamed_providers_stay_apart(self):
        from decimal import Decimal

        from apps.control import dashboard
        from apps.control.refs import ref
        from apps.lp.models import KYBStatus, LiquidityProvider, LPStatus

        from .helpers import investor

        made = []
        for i, (company, bal) in enumerate((("", "20000"), ("", "99900"), ("Acme Capital", "5"))):
            u = investor(f"lpname{i}@ex.com")
            made.append(LiquidityProvider.objects.create(
                user=u, contact_name="Private person", email=u.email, company_name=company,
                status=LPStatus.APPROVED, kyb_status=KYBStatus.APPROVED, current_balance=Decimal(bal)))
        gm = grant_for(staff("gmlp@ex.com", "general_manager"))
        res = ds_base.group(ds_base.get("lps"), {"group_by": ["provider"],
                                                 "measures": [{"fn": "sum", "column": "balance", "as": "v"}]}, gm)
        got = {g["provider"]: g["v"] for g in res["groups"]}
        self.assertEqual(got, {ref(made[0]): "20000.00", ref(made[1]): "99900.00", "Acme Capital": "5.00"})
        self.assertNotIn("Private person", str(got))     # the fallback is never personal data
        ch = next(c for c in dashboard.build("liquidity", gm)["charts"] if c["key"] == "lp_balances")
        self.assertEqual(len(ch["rows"]), 3)


class RevenueByMonthTests(TestCase):
    """Revenue by month is ONE bar per month (empty months included), stacked by source, and each
    segment opens exactly that month and that source — never the same month twice."""

    def test_stacked_by_source(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.control import dashboard
        from apps.control.models import PlatformLedgerEntry as PLE

        def entry(day, cat, amt, n):
            PLE.objects.create(book="revenue", category=cat, amount_usd=Decimal(amt), source_type="test",
                               source_id=str(n), occurred_at=timezone.make_aware(dt.datetime(*day, 12)))

        entry((2026, 6, 3), "lp_fee", "2.00", 1)
        entry((2026, 6, 9), "secondary_fee", "1.00", 2)
        entry((2026, 8, 1), "secondary_fee", "0.50", 3)
        gm = grant_for(staff("gmrev@ex.com", "general_manager"))
        win = {"from": "2026-06-01", "to": "2026-09-30"}
        c = dashboard.stacked_months(gm, "t", "T", "T", "platform_ledger", "category", "amount", "money",
                                     {"filters": {"book": ["revenue"]}}, win)
        self.assertTrue(c["stacked"])
        self.assertEqual([r["key"][:7] for r in c["rows"]], ["2026-06", "2026-07", "2026-08", "2026-09"])
        names = {s["key"]: s["en"] for s in c["series"]}
        self.assertEqual(sorted(names.values()), ["Liquidity market fee", "Secondary market fee"])
        june = {names[k]: Decimal(str(v)) for k, v in c["rows"][0]["values"].items()}
        self.assertEqual(june, {"Liquidity market fee": Decimal("2.00"), "Secondary market fee": Decimal("1.00")})
        # a segment opens only its own month and source
        lp_key = next(k for k, v in names.items() if v == "Liquidity market fee")
        drill = c["rows"][0]["series_drill"][lp_key]["params"]
        res = ds_base.query(ds_base.get("platform_ledger"), dict(drill, columns=["amount"]), gm)
        self.assertEqual((res["total"], Decimal(str(res["rows"][0]["amount"]))), (1, Decimal("2.00")))
        # the file and the approved archive keep one row per month with a column per source
        from apps.control import dashboard_file

        t = dashboard_file.tables({"kpis": [], "charts": [c]}, ar=False)
        self.assertTrue(any(len(rows) == 4 for _t, _h, rows in t))


class StatementPartsTests(TestCase):
    """M02-D — a statement of only some of its parts (investments / installments / wallet / withdrawals),
    for a period or a property; M02-C1 — part of a reference finds the record; a property is named
    in the reader's language in the property list too."""

    def setUp(self):
        from decimal import Decimal

        from apps.investments.models import Investment

        from .helpers import investor, prop

        self.a = prop("stma", country="AE", name_ar="برج أ")
        self.b = prop("stmb", country="EG")
        self.u = investor("stm1@ex.com")
        self.inv = []
        for p, units in ((self.a, 2), (self.b, 3)):
            self.inv.append(Investment.objects.create(
                user=self.u, property=p, property_name=p.name, amount_invested=Decimal(units * 100),
                token_amount=units, price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
                payment_method="card", payment_status="completed"))
        self.gm = grant_for(staff("gmstm@ex.com", "general_manager"))
        self.r07 = __import__("apps.control.reports", fromlist=["BY_CODE"]).BY_CODE["R-07"]
        self.period = {"from": "2020-01-01", "to": "2030-12-31"}

    def test_only_some_sections_on_screen_and_in_the_file(self):
        from apps.control import reports

        names = [s.dataset for s in self.r07.sections]
        i_purch, i_wd = names.index("purchases"), names.index("withdrawals")
        out = reports.run(self.r07, self.gm, self.period, str(self.u.pk), options={"only": [i_purch]})
        self.assertEqual([(s["dataset"], s["index"]) for s in out["sections"]], [("purchases", i_purch)])
        self.assertEqual(out["sections"][0]["total"], 2)
        full = reports.run(self.r07, self.gm, self.period, str(self.u.pk))
        self.assertEqual(len(full["sections"]), len(names))
        self.assertEqual([s["index"] for s in full["sections"]], list(range(len(names))))
        fin = staff("finstm@ex.com", "finance")
        data, _name, n = reports.build_report_file(self.r07, fin, "csv", "en", period=self.period,
                                                   subject_id=str(self.u.pk), options={"only": [i_purch]})
        text = data.decode("utf-8-sig") if isinstance(data, bytes) else data
        self.assertEqual(n, 2)
        self.assertIn("Sections: Purchases", text)
        self.assertNotIn("Withdrawals", text.split("Sections:")[1].split("\n")[0])
        # a scope note names only the sections that are in the statement
        both = reports.options_text(self.r07.sections, reports.clean_options(
            self.r07.sections, {"only": [i_purch, i_wd], "scope": {"property": self.a.slug}}), "en")
        self.assertIn("not applicable to: Withdrawals", both)
        alone = reports.options_text(self.r07.sections, reports.clean_options(
            self.r07.sections, {"only": [i_purch], "scope": {"property": self.a.slug}}), "en")
        self.assertNotIn("not applicable", alone)

    def test_only_is_cleaned(self):
        from apps.control import reports

        n = len(self.r07.sections)
        self.assertEqual(reports.clean_options(self.r07.sections, {"only": [1, "0", 99, -1, "x", 1]})["only"], [0, 1])
        self.assertNotIn("only", reports.clean_options(self.r07.sections, {"only": list(range(n))}))
        self.assertNotIn("only", reports.clean_options(self.r07.sections, {"only": "0"}))

    def test_for_one_property_and_balances_say_they_are_the_whole_account(self):
        from apps.control import reports

        out = reports.run(self.r07, self.gm, self.period, str(self.u.pk), options={"scope": {"property": self.a.slug}})
        purch = next(s for s in out["sections"] if s["dataset"] == "purchases")
        self.assertEqual(purch["total"], 1)
        self.assertTrue(out["balances"]["whole_account"])
        self.assertFalse(reports.run(self.r07, self.gm, self.period, str(self.u.pk))["balances"]["whole_account"])
        meta = reports.balances_meta(out["balances"], "en")
        self.assertIn(("Balances", "The whole account — not narrowed by the filters above."), meta)

    def test_api_takes_only_for_run_export_and_template(self):
        from rest_framework.test import APIClient

        from apps.control.models import ControlJob, ReportTemplate

        c = APIClient()
        c.force_authenticate(staff("gmapi@ex.com", "general_manager"))
        body = {"period": self.period, "subject_id": str(self.u.pk), "only": [0]}
        r = c.post("/api/control/reports/R-07/run/", body, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual([s["index"] for s in r.json()["sections"]], [0])
        r = c.post("/api/control/reports/R-07/export/", dict(body, format="csv"), format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(ControlJob.objects.get(pk=r.json()["id"]).params["options"]["only"], [0])
        r = c.post("/api/control/reports/templates/", {"name": "Purchases only", "library_code": "R-07",
                                                       "config": {"subject_id": str(self.u.pk), "only": [0]}},
                   format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(ReportTemplate.objects.get(pk=r.json()["id"]).config["only"], [0])

    def test_part_of_a_reference_finds_the_record(self):
        from apps.control import refs

        inv = self.inv[0]
        full = refs.ref(inv)
        for part in (full, full[:12], full[:8]):   # INV-+12, INV-+8, INV-+4
            label, qs = refs.resolve(part.lower())
            self.assertIn(inv.pk, list(qs.values_list("pk", flat=True)), part)
        self.assertIsNone(refs.resolve(full[:7]))   # fewer than 4 characters: not a reference

    def test_property_list_names_the_property_in_arabic(self):
        tok = ds_base.LANG.set("ar")
        try:
            res = ds_base.query(ds_base.get("properties"), {"columns": ["name"], "pin": {"pk": str(self.a.pk)},
                                                            "include_test": True}, self.gm)
        finally:
            ds_base.LANG.reset(tok)
        self.assertEqual(res["rows"][0]["name"], "برج أ")


class ReviewGapTests(TestCase):
    """M02 reviewer gaps: record types read as names (M15-S3), a broker's name is personal data in the
    investor list (P-05), only an active plan has money outstanding (M02-C5), a payment is found by
    its own ID (M02-C1), statement PDFs keep the columns that matter (M02-D), the trace (M02-T)."""

    def setUp(self):
        from decimal import Decimal

        from apps.investments.models import Investment

        from .helpers import investor, prop

        self.p = prop("gapp", country="AE")
        self.u = investor("gap1@ex.com")
        self.inv = Investment.objects.create(
            user=self.u, property=self.p, property_name=self.p.name, amount_invested=Decimal("300"),
            token_amount=3, price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
            payment_method="card", payment_status="completed")
        self.gm = grant_for(staff("gmgap@ex.com", "general_manager"))

    def _rows(self, key, grant=None, **params):
        return ds_base.query(ds_base.get(key), {"page_size": 100, "include_test": True, **params},
                             grant or self.gm)["rows"]

    def test_record_types_and_descriptions_read_as_names(self):
        from apps.control.record_types import RecordTypeNames, type_name

        names = RecordTypeNames()
        self.assertIn("control.archiveddocument", names)
        self.assertEqual(names["control.archiveddocument"], ("Archived document", "مستند مؤرشف"))
        # a type with no entry still reads as a name, never as the code
        self.assertTrue("installments.installmentplan" in names)
        self.assertEqual(type_name("no.suchthing")[0], "Suchthing")
        col = ds_base.get("audit").col("target_type")
        self.assertIs(col.choices.__class__, RecordTypeNames)
        # a model without a readable name is described by its reference, not "X object (uuid)"
        from apps.control import audit
        from apps.control.models import ArchivedDocument

        doc = ArchivedDocument(party_type="investor", document_type="selfie")
        t_type, _id, ref, label = audit._target(doc)
        self.assertEqual(t_type, "control.archiveddocument")
        self.assertNotIn("object (", label)
        self.assertEqual(label, ref)
        old = AuditLog(target_type="control.archiveddocument", target_ref="DOC-1A2B3C4D5E6F",
                       target_label="ArchivedDocument object (1a2b3c4d-0000-0000-0000-000000000000)")
        from apps.control.datasets.control import audit_description

        self.assertEqual(audit_description(old), "DOC-1A2B3C4D5E6F")

    def test_broker_name_in_the_investor_list_is_personal(self):
        self.assertEqual(ds_base.get("investors").col("broker").category, "personal")

    def test_verification_not_started_and_returns_due_vs_distributed(self):
        from decimal import Decimal

        from apps.distributions.models import Distribution, DistributionPayout
        from apps.kyc.models import UserKYC

        from .helpers import investor

        none = investor("gapnokyc@ex.com")
        UserKYC.objects.filter(user=none).delete()
        UserKYC.objects.update_or_create(user=self.u, defaults={"status": "approved"})
        rows = {r["_id"]: r for r in self._rows("investors", columns=["kyc", "returns_paid", "returns_due"])}
        self.assertEqual(rows[str(none.pk)]["kyc"], "not_started")
        self.assertEqual(rows[str(self.u.pk)]["kyc"], "approved")
        ids = {r["_id"] for r in self._rows("investors", filters={"kyc": ["not_started"]})}
        self.assertIn(str(none.pk), ids)
        self.assertNotIn(str(self.u.pk), ids)
        ids = {r["_id"] for r in self._rows("investors", filters={"kyc": ["approved", "not_started"]})}
        self.assertTrue({str(none.pk), str(self.u.pk)} <= ids)
        self.assertEqual(ds_base.get("investors").col("kyc").choices["not_started"], ("Not started", "لم يبدأ"))
        import datetime as dt

        dist = Distribution.objects.create(property_id=self.p.slug, property_name=self.p.name, period_label="Q1",
                                           pool_amount_usd=Decimal("100"), pay_date=dt.date.today())
        DistributionPayout.objects.create(distribution=dist, user=self.u, tokens_at_snapshot=3,
                                          ownership_pct_at_snapshot=Decimal("1"), share_amount_usd=Decimal("40"),
                                          credited=True)
        later = Distribution.objects.create(property_id=self.p.slug, property_name=self.p.name, period_label="Q2",
                                            pool_amount_usd=Decimal("100"), pay_date=dt.date.today())
        DistributionPayout.objects.create(distribution=later, user=self.u, tokens_at_snapshot=3,
                                          ownership_pct_at_snapshot=Decimal("1"), share_amount_usd=Decimal("15"),
                                          credited=False)
        row = next(r for r in self._rows("investors", columns=["returns_paid", "returns_due"])
                   if r["_id"] == str(self.u.pk))
        self.assertEqual(Decimal(row["returns_paid"]), Decimal("40"))
        self.assertEqual(Decimal(row["returns_due"]), Decimal("15"))

    def test_investor_profile_lists_each_installment_and_names_exit_requests(self):
        from apps.control.api import profiles

        keys = [k for k, _d, _p in profiles.RELATED["investor"]]
        self.assertIn("installments", keys)
        self.assertIn("Exit requests", profiles.SECTION_TITLES["lp_sales"][0])
        self.assertIn("التخارج", profiles.SECTION_TITLES["lp_sales"][1])

    def test_only_an_active_plan_has_money_outstanding(self):
        import datetime as dt
        from decimal import Decimal

        from apps.installments.models import InstallmentPayment, InstallmentPlan

        today = dt.date.today()
        plans = {}
        for status in ("active", "cancelled", "draft"):
            plan = InstallmentPlan.objects.create(
                investor=self.u, property=self.p, property_name=self.p.name, total_amount=Decimal("300"),
                down_payment_amount=Decimal("100"), down_payment_percent=Decimal("33"),
                number_of_installments=2, installment_amount=Decimal("100"), duration_months=2, status=status)
            InstallmentPayment.objects.create(plan=plan, sequence=1, amount=Decimal("100"),
                                              due_date=today - dt.timedelta(days=5), status="pending",
                                              fee_amount=Decimal("0"))
            InstallmentPayment.objects.create(plan=plan, sequence=2, amount=Decimal("100"),
                                              due_date=today, status="pending", fee_amount=Decimal("0"))
            plans[status] = plan
        rows = {r["_id"]: r for r in self._rows("installment_plans")}
        active = rows[str(plans["active"].pk)]
        self.assertEqual(Decimal(str(active["outstanding"])), Decimal("200"))
        # due today is not overdue yet — same rule as the installments list
        self.assertEqual(Decimal(str(active["overdue"])), Decimal("100"))
        for status in ("cancelled", "draft"):
            r = rows[str(plans[status].pk)]
            self.assertEqual(Decimal(str(r["outstanding"] or 0)), Decimal("0"), status)
            self.assertEqual(Decimal(str(r["overdue"] or 0)), Decimal("0"), status)
            self.assertIsNone(r["next_due"], status)
        for status, inv_status in (("active", "pending"), ("cancelled", "refunded")):
            from apps.investments.models import Investment

            inv = Investment.objects.create(
                user=self.u, property=self.p, property_name=self.p.name, amount_invested=Decimal("300"),
                token_amount=3, price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
                payment_method="card", payment_status="completed", is_installment=True,
                installment_plan=plans[status], down_payment_amount=Decimal("100"))
            row = next(r for r in self._rows("purchases") if r["_id"] == str(inv.pk))
            self.assertEqual(Decimal(str(row["remaining"] or 0)),
                             Decimal("200") if status == "active" else Decimal("0"), status)

    def test_a_sold_plan_is_no_longer_owed_or_paid_by_its_first_buyer(self):
        import datetime as dt
        from decimal import Decimal

        from django.utils import timezone

        from apps.installments.models import InstallmentPayment, InstallmentPlan
        from apps.investments.models import Investment
        from apps.secondary_market.models import SecondaryMarketListing

        from .helpers import investor

        buyer = investor("gapbuyer@ex.com")
        plan = InstallmentPlan.objects.create(
            investor=self.u, property=self.p, property_name=self.p.name, total_amount=Decimal("1000"),
            down_payment_amount=Decimal("200"), down_payment_percent=Decimal("20"), number_of_installments=4,
            installment_amount=Decimal("200"), duration_months=4, status="active")
        inv = Investment.objects.create(
            user=self.u, property=self.p, property_name=self.p.name, amount_invested=Decimal("1000"),
            token_amount=10, price_per_token=Decimal("100"), ownership_percentage=Decimal("1"),
            payment_method="card", payment_status="completed", is_installment=True, installment_plan=plan,
            down_payment_amount=Decimal("200"))
        now = timezone.now()
        due = dt.date.today()
        rows = [InstallmentPayment.objects.create(plan=plan, sequence=n, amount=Decimal("200"), fee_amount=Decimal("0"),
                                                  due_date=due + dt.timedelta(days=30 * n), status="pending")
                for n in range(1, 5)]
        InstallmentPayment.objects.filter(pk=rows[0].pk).update(status="paid", paid_at=now - dt.timedelta(days=10))

        def row():
            return next(r for r in self._rows("purchases", columns=["paid", "remaining"]) if r["_id"] == str(inv.pk))

        r = row()
        self.assertEqual((Decimal(r["paid"]), Decimal(r["remaining"])), (Decimal("400"), Decimal("600")))
        # the whole plan is sold, then the new holder pays the next installment
        SecondaryMarketListing.objects.create(
            seller=self.u, buyer=buyer, property_id=self.p.slug, property_name=self.p.name, token_symbol="GAP",
            token_amount=10, total_value=Decimal("300"), status="completed", plan=plan,
            completed_at=now - dt.timedelta(days=5))
        # record_acquisition_cost(plan=…): the seller's holding is frozen, then the takeover row written
        from apps.investments.services import close_plan_holding

        close_plan_holding(plan, at=now - dt.timedelta(days=5))
        taken = Investment.objects.create(   # the new holder's takeover row (record_acquisition_cost)
            user=buyer, property=self.p, property_name=self.p.name, amount_invested=Decimal("1100"),
            token_amount=10, price_per_token=Decimal("110"), ownership_percentage=Decimal("1"),
            payment_method="secondary_market", payment_status="completed", assumed_plan=plan)
        Investment.objects.filter(pk=taken.pk).update(created_at=now - dt.timedelta(days=5))
        InstallmentPlan.objects.filter(pk=plan.pk).update(investor=buyer)
        InstallmentPayment.objects.filter(pk=rows[1].pk).update(status="paid", paid_at=now - dt.timedelta(days=1))
        r = row()
        self.assertEqual(Decimal(r["paid"]), Decimal("400"))       # down payment + the one they paid
        self.assertEqual(Decimal(r["remaining"]), Decimal("0"))    # owed by the new holder now
        plan_row = next(x for x in self._rows("installment_plans") if x["_id"] == str(plan.pk))
        self.assertEqual(Decimal(plan_row["outstanding"]), Decimal("400"))
        # the new holder: the seller's cash (1100 − the 600 then unpaid) + the 200 they paid; owes 400
        t = next(x for x in self._rows("purchases", columns=["paid", "remaining"]) if x["_id"] == str(taken.pk))
        self.assertEqual((Decimal(t["paid"]), Decimal(t["remaining"])), (Decimal("700"), Decimal("400")))

    def test_a_payment_is_found_by_its_own_id(self):
        from decimal import Decimal

        from apps.control import refs
        from apps.payments.models import Payment

        pay = Payment.objects.create(investment=self.inv, amount=Decimal("300"), currency="usd",
                                     provider="stripe", status="succeeded")
        for text in (str(pay.pk), str(pay.pk).upper(), str(pay.pk).replace("-", "")):
            label, qs = refs.resolve(text)
            self.assertEqual(label, "payments.payment")
            self.assertEqual(list(qs), [pay])
        self.assertIsNone(refs.resolve("00000000-0000-0000-0000-000000000000"))

    def test_statement_pdf_keeps_the_columns_that_matter(self):
        from apps.control import reports

        r07 = reports.BY_CODE["R-07"]
        purchases = next(s for s in r07.sections if s.dataset == "purchases")
        self.assertIn("fees", purchases.pdf)
        self.assertIn("remaining", purchases.pdf)
        self.assertIn("status", purchases.pdf)
        for s in r07.sections:
            ds = ds_base.get(s.dataset)
            for key in s.pdf:
                self.assertIsNotNone(ds.col(key), f"{s.dataset}.{key}")
            # every row is the same investor — the statement's header names them once
            self.assertFalse({"investor", "holder", "party"} & set(s.pdf), s.dataset)
        data, _name, _n = reports.build_report_file(r07, staff("pdfgap@ex.com", "finance"), "pdf", "en",
                                                    period={"from": "2020-01-01", "to": "2030-12-31"},
                                                    subject_id=str(self.u.pk))
        self.assertTrue(data.startswith(b"%PDF"))
        meta = dict(reports.balances_meta({"opening": "0", "money_in": "31305", "money_out": "417.5",
                                           "closing": "30887.50", "ledger_matches_balance": True}, "en"))
        self.assertEqual(meta["Money in (USD)"], "31,305.00")
        self.assertEqual(meta["Closing balance (USD)"], "30,887.50")

    def test_trace_payment_to_purchase_investor_wallet_entry_and_certificate(self):
        """M02-T: the payment reference finds the payment; it opens the purchase; the purchase opens the
        investor; the investor's wallet entry and certificate both lead back to the same purchase."""
        from decimal import Decimal

        from rest_framework.test import APIClient

        from apps.certificates.models import Certificate
        from apps.control import refs
        from apps.payments.models import Payment
        from apps.wallets.models import BalanceTransaction, UserBalance

        pay = Payment.objects.create(investment=self.inv, provider="stripe", stripe_payment_intent_id="pi_gaptrace",
                                     amount=Decimal("300"), status="succeeded")
        entry = BalanceTransaction.objects.create(
            balance=UserBalance.objects.get_or_create(user=self.u)[0], entry_type="debit", amount=Decimal("300"), source="investment",
            source_type="investments.investment", source_id=str(self.inv.pk), status="completed")
        cert = Certificate.objects.create(user=self.u, investment=self.inv, property=self.p,
                                          certificate_id="CERT-GAP-000001", units_purchased=3)
        client = APIClient()
        client.force_authenticate(staff("tracegap@ex.com", "general_manager"))
        res = client.get("/api/control/search/", {"q": "pi_gaptrace"}).json()
        hit = next(h for g in res["results"] if g["dataset"] == "payments" for h in g["hits"])
        self.assertEqual(hit["id"], str(pay.pk))

        def link(entity, rid, key):
            prof = client.get(f"/api/control/profile/{entity}/{rid}/").json()
            return next(f for f in prof["fields"] if f["key"] == key)["link"], prof

        to_purchase, _ = link("payment", pay.pk, "purchase")
        self.assertEqual(to_purchase, {"entity": "investment", "id": str(self.inv.pk)})
        to_investor, _ = link("investment", self.inv.pk, "investor")
        self.assertEqual(to_investor, {"entity": "investor", "id": str(self.u.pk)})
        _l, prof = link("investor", self.u.pk, "email")
        pins = {s["key"]: s["pin"] for s in prof["sections"]}
        entries = ds_base.query(ds_base.get("wallet_entries"), {"pin": pins["wallet_entries"],
                                                                 "include_test": True}, self.gm)["rows"]
        mine = next(r for r in entries if r["_id"] == str(entry.pk))
        self.assertEqual(mine["linked"], refs.ref(self.inv))
        from apps.control.api.profiles import resolve_target

        _ds, obj, _from = resolve_target(mine["_links"]["linked"]["entity"], mine["_links"]["linked"]["id"])
        self.assertEqual(obj, self.inv)
        certs = ds_base.query(ds_base.get("certificates"), {"pin": pins["certificates"],
                                                             "include_test": True}, self.gm)["rows"]
        self.assertEqual([r["_id"] for r in certs], [str(cert.pk)])
