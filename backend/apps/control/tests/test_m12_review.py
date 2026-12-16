"""M12 — after-sales, requests & customer service: the screen review against the proposal.

* every after-sales record opens what it is linked to (installment → payment and wallet entries, a claim → the
  estate's transfers, the holder's units, beneficiaries and certificates, a family account → its transfers…);
* an installment names who paid it, apart from who holds the plan now;
* support requests can be worked from the screens, filtered by owner, priority and link, and timed;
* an unlinked payment names its payer, so the trace runs exception → payment → investor → action and result;
* R-55 to R-59 download the operations, requests and exceptions by status and period.
"""
from __future__ import annotations

from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import reconciliation, reports
from apps.control.datasets import base as ds_base
from apps.control.ledger import attach
from apps.control.models import ReconException
from apps.control.permissions import grant_for

from .helpers import holder, investor, prop, staff
from .test_m10_review import _credit, _debit, _plan

D = Decimal


def _q(key, params, grant):
    return ds_base.query(ds_base.get(key), params, grant)


def _api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def _sections(c, entity, pk):
    j = c.get(f"/api/control/profile/{entity}/{pk}/").json()
    return {s["key"]: s["total"] for s in j["sections"]}


class InstallmentTests(TestCase):
    def setUp(self):
        from apps.installments.models import InstallmentPayment

        self.gm_user = staff("m12gm@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.p = prop("m12-i")
        self.a = investor("m12a@ex.com")
        self.plan = _plan(self.p, self.a, status="active")
        now = timezone.now()
        self.paid = InstallmentPayment.objects.create(plan=self.plan, sequence=1, due_date=now.date(), amount=D("100"),
                                                      status="paid", paid_at=now)
        self.open = InstallmentPayment.objects.create(plan=self.plan, sequence=2,
                                                      due_date=now.date() + timezone.timedelta(days=30),
                                                      amount=D("100"), status="pending")

    def _paid_by(self):
        rows = _q("installments", {"columns": ["sequence", "investor", "paid_by"], "include_test": True}, self.gm)["rows"]
        return {r["sequence"]: (r["investor"], r["paid_by"]) for r in rows}

    def test_the_payer_is_named_and_an_unpaid_row_names_no_one(self):
        self.assertEqual(self._paid_by(), {1: ("m12a@ex.com", "m12a@ex.com"), 2: ("m12a@ex.com", None)})

    def test_a_plan_handed_over_later_does_not_name_its_new_holder_as_payer(self):
        b = investor("m12b@ex.com")
        self.plan.investor, self.plan.acquired_at = b, timezone.now() + timezone.timedelta(minutes=5)
        self.plan.save(update_fields=["investor", "acquired_at"])
        self.assertEqual(self._paid_by()[1], ("m12b@ex.com", None))
        _credit(self.a, D("100"), source="test")
        e = _debit(self.a, D("100"), source="installment")
        attach(e, self.paid)
        self.assertEqual(self._paid_by()[1], ("m12b@ex.com", "m12a@ex.com"))   # the wallet it was paid from

    def test_an_installment_opens_its_payment_and_wallet_entries(self):
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        inv = Investment.objects.create(user=self.a, property=self.p, property_name=self.p.name,
                                        amount_invested=D("300"), token_amount=3, price_per_token=D("100"),
                                        ownership_percentage=D("1"), payment_method="card", payment_status="completed")
        Payment.objects.create(investment=inv, installment_payment=self.paid, provider="stripe",
                               stripe_payment_intent_id="pi_m12", amount=D("100"), status="succeeded")
        _credit(self.a, D("100"), source="test")
        attach(_debit(self.a, D("100"), source="installment"), self.paid)
        got = _sections(_api(self.gm_user), "installment", self.paid.pk)
        self.assertEqual((got["payments"], got["wallet_entries"]), (1, 1))

    def test_an_unlinked_installment_payment_names_its_payer_and_property(self):
        from apps.installments.models import InstallmentPayment
        from apps.investments.models import Investment
        from apps.payments.models import Payment

        inv = Investment.objects.create(user=self.a, property=self.p, property_name=self.p.name,
                                        amount_invested=D("300"), token_amount=3, price_per_token=D("100"),
                                        ownership_percentage=D("1"), payment_method="card", payment_status="completed")
        InstallmentPayment.objects.filter(pk=self.open.pk).update(status="pending")
        pay = Payment.objects.create(investment=inv, installment_payment=self.open, provider="stripe",
                                     stripe_payment_intent_id="pi_m12u", amount=D("100"), status="succeeded")
        reconciliation.run("gateway")
        exc = ReconException.objects.get(kind="unlinked_payment")
        self.assertEqual((exc.subject_id, exc.party_id, exc.property_id), (str(pay.pk), self.a.pk, self.p.pk))


class TransferTests(TestCase):
    def setUp(self):
        from apps.transfers.models import UnitTransfer

        self.gm_user = staff("m12t@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.p = prop("m12-t")
        self.s = holder("m12s@ex.com", self.p, 3)
        self.r = investor("m12r@ex.com")
        mk = lambda **kw: UnitTransfer.objects.create(  # noqa: E731
            sender=self.s, recipient=self.r, recipient_email=self.r.email, deliver_on=timezone.now().date(),
            reference=f"TRF-{UnitTransfer.objects.count() + 1:04d}", **kw)
        self.units = mk(kind="gift", asset="units", property_slug=self.p.slug, property_name=self.p.name, units=1,
                        status="cancelled")
        self.cash = mk(kind="gift", asset="cash", amount=D("25"), status="delivered")

    def test_units_and_amounts_apart_and_a_returned_transfer_says_so(self):
        self.assertEqual(_q("transfers", {"filters": {"asset": ["cash"]}}, self.gm)["total"], 1)
        self.assertEqual(_q("transfers", {"filters": {"property": self.p.slug}}, self.gm)["total"], 1)
        ch = next(c for c in ds_base.get("transfers").columns if c.key == "status").choices
        self.assertEqual(ch["cancelled"], ("Cancelled — returned", "ملغى — أُعيد للمرسل"))

    def test_a_transfer_opens_its_wallet_entries(self):
        _credit(self.s, D("30"), source="test")
        attach(_debit(self.s, D("25"), source="gift_sent"), self.cash)
        got = _sections(_api(self.gm_user), "transfer", self.cash.pk)
        self.assertEqual((got["wallet_entries"], got["exceptions"]), (1, 0))


class ClaimAndFamilyTests(TestCase):
    def setUp(self):
        from apps.transfers.models import Beneficiary, EstateClaim, UnitTransfer

        self.gm_user = staff("m12c@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.p = prop("m12-c")
        self.dead = holder("m12dead@ex.com", self.p, 4)
        self.heir = investor("m12heir@ex.com")
        Beneficiary.objects.create(holder=self.dead, full_name="Heir", email=self.heir.email, percent=D("100"),
                                   certificate_no="CPB-M12C-0001")
        self.claim = EstateClaim.objects.create(
            holder=self.dead, claimant=self.heir, certificate_number="DC-1", status="approved",
            death_certificate=SimpleUploadedFile("dc.pdf", b"%PDF-1.4", content_type="application/pdf"))
        UnitTransfer.objects.create(kind="estate", asset="units", sender=self.dead, recipient=self.heir,
                                    recipient_email=self.heir.email, property_slug=self.p.slug, units=4,
                                    deliver_on=timezone.now().date(), status="delivered", reference="TRF-EST1",
                                    estate_claim=self.claim)

    def test_a_claim_opens_the_estate(self):
        got = _sections(_api(self.gm_user), "claim", self.claim.pk)
        self.assertEqual((got["estate_transfers"], got["holder_holdings"], got["holder_beneficiaries"]), (1, 1, 1))
        row = _q("estate_claims", {"columns": ["status", "transfers"], "include_test": True}, self.gm)["rows"][0]
        self.assertEqual(row["transfers"], 1)
        ch = next(c for c in ds_base.get("estate_claims").columns if c.key == "status").choices
        self.assertEqual(ch["approved"][1], "معتمدة — وُزّعت التركة")

    def test_a_beneficiary_shows_whether_the_estate_was_claimed(self):
        self.assertEqual(_q("beneficiaries", {"filters": {"claimed": True}}, self.gm)["total"], 1)
        self.assertEqual(_q("beneficiaries", {"filters": {"claimed": False}}, self.gm)["total"], 0)

    def test_a_family_account_opens_its_transfers(self):
        from apps.family.models import FamilyAccount
        from apps.transfers.models import UnitTransfer

        fam = FamilyAccount.objects.create(investor=self.heir, member_name="Kid", member_email="kid@ex.com",
                                           relationship="child")
        UnitTransfer.objects.create(kind="family", asset="cash", sender=self.heir, recipient_email="kid@ex.com",
                                    amount=D("5"), deliver_on=timezone.now().date(), status="scheduled",
                                    reference="TRF-FAM1", family_account=fam)
        self.assertEqual(_sections(_api(self.gm_user), "family", fam.pk)["transfers"], 1)
        row = _q("family_accounts", {"columns": ["transfers"]}, self.gm)["rows"][0]
        self.assertEqual(row["transfers"], 1)


class DistributionTests(TestCase):
    def test_investors_paid_leave_test_accounts_out_and_the_cadence_reads_in_words(self):
        from apps.distributions.models import Distribution, DistributionPayout

        gm_user = staff("m12d@ex.com", superuser=True)
        gm = grant_for(gm_user)
        p = prop("m12-d")
        d = Distribution.objects.create(property_id=p.slug, property_name=p.name, pool_amount_usd=D("20"),
                                        dist_type="quarterly", pay_date=timezone.now().date(), status="paid")
        po = DistributionPayout.objects.create(distribution=d, user=investor("m12live@ex.com"), share_amount_usd=D("10"))
        t = investor("m12test@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        DistributionPayout.objects.create(distribution=d, user=t, share_amount_usd=D("10"))
        row = _q("distributions", {"columns": ["holders", "type"]}, gm)["rows"][0]
        self.assertEqual(row["holders"], 1)
        self.assertEqual(_q("distributions", {"filters": {"status": ["paid"], "property": p.slug}}, gm)["total"], 1)
        attach(_credit(po.user, D("10"), source="distribution"), po)
        self.assertEqual(_sections(_api(gm_user), "payout", po.pk)["wallet_entries"], 1)


class TicketTests(TestCase):
    def setUp(self):
        from apps.support.models import SupportTicket

        self.gm_user = staff("m12k@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.agent = staff("m12agent@ex.com", "customer_service")
        self.u = investor("m12u@ex.com")
        self.t = SupportTicket.objects.create(user=self.u, subject="Where is my money", category="payments",
                                              priority="high", details="…")
        SupportTicket.objects.create(user=self.u, subject="Other", category="account", priority="low", details="…")

    def test_a_request_is_worked_from_the_screen_and_found_by_owner_priority_and_link(self):
        from apps.investments.models import Investment
        from apps.control.refs import ref

        p = prop("m12-k")
        inv = Investment.objects.create(user=self.u, property=p, property_name=p.name, amount_invested=D("100"),
                                        token_amount=1, price_per_token=D("100"), ownership_percentage=D("1"),
                                        payment_method="card", payment_status="completed")
        c = _api(self.gm_user)
        url = f"/api/control/tickets/{self.t.pk}/action/"
        self.assertEqual(c.post(url, {"action": "assign", "assignee_id": str(self.agent.pk)}, format="json").status_code, 200)
        self.assertEqual(c.post(url, {"action": "link", "ref": ref(inv)}, format="json").status_code, 200)
        self.assertEqual(c.post(url, {"action": "status", "status": "resolved"}, format="json").status_code, 200)
        f = lambda **kw: _q("tickets", {"filters": kw}, self.gm)["total"]  # noqa: E731
        self.assertEqual((f(owner=str(self.agent.pk)), f(priority=["high"]), f(linked=True), f(linked=False)),
                         (1, 1, 1, 1))
        self.t.refresh_from_db()
        self.assertIsNotNone(self.t.closed_at)
        self.assertEqual(_sections(c, "ticket", self.t.pk)["requester_tickets"], 2)

    def test_first_response_and_handling_time(self):
        from apps.support.models import SupportTicket

        start = timezone.now() - timezone.timedelta(hours=10)
        SupportTicket.objects.filter(pk=self.t.pk).update(created_at=start,
                                                          first_response_at=start + timezone.timedelta(hours=2),
                                                          closed_at=start + timezone.timedelta(hours=6))
        row = [r for r in _q("tickets", {"columns": ["reference", "first_response_hours", "handling_hours"]},
                             self.gm)["rows"] if r["_id"] == str(self.t.pk)][0]
        self.assertEqual((round(float(row["first_response_hours"])), round(float(row["handling_hours"]))), (2, 6))


class ReportTests(TestCase):
    def test_the_after_sales_reports_carry_every_section_within_a_page(self):
        u = staff("m12rep@ex.com", superuser=True)
        g = grant_for(u)
        want = {"R-55": 2, "R-56": 2, "R-57": 3, "R-58": 2, "R-59": 3}
        for code, n in want.items():
            r = reports.BY_CODE[code]
            self.assertEqual((r.category, len(r.sections)), ("aftersales", n))
            self.assertTrue(all(len(s.pdf or ()) <= 9 for s in r.sections), code)
            out = reports.run(r, g, {"preset": "since_launch"})
            self.assertEqual(len(out["sections"]), n)
            for fmt in ("pdf", "xlsx", "csv"):
                self.assertTrue(reports.build_report_file(r, u, fmt, period={"preset": "since_launch"})[0])


class ReviewRoundOneTests(TestCase):
    def setUp(self):
        self.gm_user = staff("m12rv@ex.com", superuser=True)
        self.gm = grant_for(self.gm_user)
        self.p = prop("m12-rv")
        self.s = holder("m12rvs@ex.com", self.p, 3)

    def _transfer(self, ref, **kw):
        from apps.transfers.models import UnitTransfer

        return UnitTransfer.objects.create(kind="gift", asset="cash", sender=self.s, recipient_email="x@ex.com",
                                           amount=D("5"), reference=ref, **kw)

    def test_a_transfer_that_did_not_go_out_is_a_failed_settlement(self):
        today = timezone.now().date()
        late = self._transfer("TRF-L", deliver_on=today - timezone.timedelta(days=3), status="scheduled")
        self._transfer("TRF-T", deliver_on=today, status="scheduled")                       # due today: not late
        waiting = self._transfer("TRF-W", deliver_on=today - timezone.timedelta(days=9), status="waiting",
                                 expires_at=timezone.now() - timezone.timedelta(days=2))
        self._transfer("TRF-W2", deliver_on=today - timezone.timedelta(days=9), status="waiting",
                       expires_at=timezone.now() + timezone.timedelta(days=2))               # still inside its deadline
        failed = self._transfer("TRF-F", deliver_on=today, status="failed", closed_reason="chain down")
        self._transfer("TRF-D", deliver_on=today - timezone.timedelta(days=3), status="delivered")
        reconciliation.run("operations")
        got = set(ReconException.objects.filter(kind="transfer_stuck").values_list("subject_id", flat=True))
        self.assertFalse(ReconException.objects.filter(kind="settlement_failed").exists())   # K-29 / R-33 untouched
        self.assertEqual(got, {str(late.pk), str(waiting.pk), str(failed.pk)})
        exc = ReconException.objects.get(subject_id=str(failed.pk))
        self.assertEqual((exc.party_id, exc.actual), (self.s.pk, "failed: chain down"))
        self.assertEqual((reconciliation.exception_text(exc.actual, "ar"), reconciliation.exception_text(
            ReconException.objects.get(subject_id=str(late.pk)).actual, "ar")[:5]), ("فشل: chain down", "مجدول"))
        # resolved, a failed transfer stays resolved; a late one that is still late comes back
        ReconException.objects.filter(kind="transfer_stuck").update(status="resolved")
        reconciliation.run("operations")
        self.assertEqual(ReconException.objects.get(subject_id=str(failed.pk)).status, "resolved")
        self.assertEqual(ReconException.objects.get(subject_id=str(late.pk)).status, "open")

    def test_a_transfer_to_a_test_account_is_test_data_in_the_exceptions_too(self):
        r = investor("m12rvt@ex.com")
        r.is_test = True
        r.save(update_fields=["is_test"])
        t = self._transfer("TRF-TT", deliver_on=timezone.now().date(), status="failed", recipient=r)
        reconciliation.run("operations")
        self.assertTrue(ReconException.objects.get(subject_id=str(t.pk)).is_test)

    def test_a_request_closed_with_no_reply_has_no_first_response_figure(self):
        from apps.support.models import SupportTicket

        t = SupportTicket.objects.create(user=self.s, subject="x", category="other", details="…")
        SupportTicket.objects.filter(pk=t.pk).update(created_at=timezone.now() - timezone.timedelta(hours=5),
                                                     status="resolved", closed_at=timezone.now())
        row = _q("tickets", {"columns": ["first_response_hours", "handling_hours"]}, self.gm)["rows"][0]
        self.assertIsNone(row["first_response_hours"])
        self.assertEqual(round(float(row["handling_hours"])), 5)

    def test_test_data_stays_out_of_payouts_and_transfers(self):
        from apps.distributions.models import Distribution, DistributionPayout

        tp = prop("m12-test")
        tp.is_test = True
        tp.save(update_fields=["is_test"])
        d = Distribution.objects.create(property_id=tp.slug, property_name=tp.name, pool_amount_usd=D("5"),
                                        pay_date=timezone.now().date(), status="paid")
        DistributionPayout.objects.create(distribution=d, user=self.s, share_amount_usd=D("5"))
        self.assertEqual(_q("distribution_payouts", {}, self.gm)["total"], 0)
        r = investor("m12rvr@ex.com")
        r.is_test = True
        r.save(update_fields=["is_test"])
        self._transfer("TRF-X", deliver_on=timezone.now().date(), status="delivered", recipient=r)
        self.assertEqual(_q("transfers", {}, self.gm)["total"], 0)
        self.assertEqual(_q("transfers", {"include_test": True}, self.gm)["total"], 1)

    def test_a_rejected_claim_does_not_mark_the_estate_claimed(self):
        from apps.transfers.models import Beneficiary, EstateClaim

        Beneficiary.objects.create(holder=self.s, full_name="H", email="h@ex.com", percent=D("100"))
        EstateClaim.objects.create(holder=self.s, claimant=investor("m12rvc@ex.com"), certificate_number="DC-9",
                                   status="rejected",
                                   death_certificate=SimpleUploadedFile("dc.pdf", b"%PDF-1.4",
                                                                        content_type="application/pdf"))
        self.assertEqual(_q("beneficiaries", {"filters": {"claimed": True}}, self.gm)["total"], 0)

    def test_installments_collected_follow_the_day_they_were_paid(self):
        from apps.installments.models import InstallmentPayment

        plan = _plan(self.p, self.s, status="active")
        now = timezone.now()
        InstallmentPayment.objects.create(plan=plan, sequence=1, due_date=now.date() - timezone.timedelta(days=90),
                                          amount=D("100"), status="paid", paid_at=now)          # due long ago, paid now
        InstallmentPayment.objects.create(plan=plan, sequence=2, due_date=now.date(), amount=D("100"),
                                          status="pending")                                     # due now, unpaid
        start = (now - timezone.timedelta(days=1)).date().isoformat()
        out = reports.run(reports.BY_CODE["R-60"], self.gm, {"from": start, "to": now.date().isoformat()})
        self.assertEqual(out["sections"][0]["total"], 1)
        self.assertIn("action", reports.BY_CODE["R-55"].sections[1].pdf)
        self.assertEqual(reports.BY_CODE["R-58"].sections[0].params["filters"]["status"], ["paid"])


class ReviewRoundOneBrowserTests(TestCase):
    def test_beneficiaries_and_family_accounts_open_their_record(self):
        from apps.family.models import FamilyAccount
        from apps.transfers.models import Beneficiary

        gm = grant_for(staff("m12ref@ex.com", superuser=True))
        u = investor("m12refu@ex.com")
        Beneficiary.objects.create(holder=u, full_name="B", email="b@ex.com", percent=D("100"))
        FamilyAccount.objects.create(investor=u, member_name="K", member_email="k@ex.com", relationship="child")
        for key, entity in (("beneficiaries", "beneficiary"), ("family_accounts", "family")):
            row = _q(key, {}, gm)["rows"][0]
            self.assertEqual(row["_links"]["ref"]["entity"], entity)
            self.assertTrue(row["ref"])
