"""
Independent review of M05 + M06 (at 547f45d) — the fixes:
- a developer's / owner's figures leave out test properties, as the property register; "Credited to it" is
  what was credited for its own properties; units sold, sales and credited open exactly the records they add
  up (P-01, M05-T);
- a developer / owner statement of sales and settlements (M05-D, R-51 / R-52);
- construction phases and milestones on the project, property and developer profiles (M05-C1);
- a broker's referred investors leave out test accounts, as the list they open; "Paid out" opens every
  commission with money paid out, including any withdrawn before approval, and says how (M06-C4);
- a withdrawal settles commissions only up to its amount, and they are paid on its payout date; the transfer
  reference is the payout's own (M06-C5); the commission PDFs print the settlement; R-38 adds paid and owed.
"""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.broker.models import BrokerCommission, BrokerProfile
from apps.control import approvals, reports
from apps.control.datasets import base as ds_base
from apps.control.linking import settle_commissions_fifo
from apps.control.models import PlatformLedgerEntry, Project
from apps.control.permissions import grant_for
from apps.investments.services import credit_broker_share
from apps.wallets.models import Withdrawal
from apps.wallets.services import debit_user_balance

from .helpers import investor, prop, staff
from .test_m05_review import _buy, _dev

D = Decimal


def _q(g, ds, **params):
    return ds_base.query(ds_base.get(ds), {"page_size": 200, **params}, g)


def _credit(user, p, amount, n):
    return PlatformLedgerEntry.objects.create(
        book="payable", category="owner_payable", amount_usd=D(amount), occurred_at=timezone.now(), party=user,
        property=p, source_type="investments.investment", source_id=f"m0506-{n}")


class DeveloperFollowupTests(TestCase):
    def setUp(self):
        self.gm_user = staff("gm0506@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)
        self.dev = _dev("dev0506@ex.com", "Dev Review")
        self.live = prop("m0506-live")
        self.testp = prop("m0506-test")
        self.testp.is_test = True
        self.testp.save(update_fields=["is_test"])
        other = prop("m0506-other")
        for x in (self.live, self.testp):
            x.developer_account = self.dev
            x.save(update_fields=["developer_account"])
        a = investor("m0506a@ex.com")
        _buy(a, self.live, 7)
        _buy(a, self.testp, 4)                         # a test property is not one of its sales
        _credit(self.dev.user, self.live, "650", 1)
        _credit(self.dev.user, self.testp, "300", 2)   # a test property
        _credit(self.dev.user, other, "90", 3)         # it submitted it, now another developer's: still its money
        _credit(self.dev.user, None, "25", 4)          # no property recorded: still its proceeds

    def test_figures_leave_out_test_properties_and_open_their_records(self):
        row = next(r for r in _q(self.gm, "developers", include_test=True, columns=[
            "ref", "properties", "supply", "units_sold", "sales", "credited"])["rows"] if r["_id"] == str(self.dev.pk))
        self.assertEqual((row["properties"], row["units_sold"], D(str(row["sales"])), D(str(row["credited"]))),
                         (1, 7, D("700"), D("765")))
        self.assertEqual(row["supply"], self.live.token_supply)
        sold = _q(self.gm, "purchases", **row["_drills"]["units_sold"]["params"])
        self.assertEqual((D(str(sold["totals"]["units"])), D(str(sold["totals"]["value"]))), (D("7"), D("700")))
        self.assertEqual(row["_drills"]["sales"]["params"], row["_drills"]["units_sold"]["params"])
        cred = _q(self.gm, "platform_ledger", **row["_drills"]["credited"]["params"])
        self.assertEqual(D(str(cred["totals"]["amount"])), D("765"))
        # with test data shown, the opened sales still leave out a test buyer, as the figure does
        t = investor("m0506tb@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        _buy(t, self.live, 4)
        sold = _q(self.gm, "purchases", include_test=True, **row["_drills"]["units_sold"]["params"])
        self.assertEqual(D(str(sold["totals"]["units"])), D("7"))

    def test_credited_opens_an_entry_written_while_its_property_was_test(self):
        """An entry's test flag is set when it is written: a property made live after selling keeps it. The
        figure counts it by the property's flag now, and so do the list it opens and the statement."""
        import uuid

        PlatformLedgerEntry.objects.filter(source_id="m0506-1").update(is_test=True)
        row = next(r for r in _q(self.gm, "developers", columns=["ref", "credited"])["rows"]
                   if r["_id"] == str(self.dev.pk))
        self.assertEqual(D(str(row["credited"])), D("765"))
        cred = _q(self.gm, "platform_ledger", **row["_drills"]["credited"]["params"])
        self.assertEqual(D(str(cred["totals"]["amount"])), D("765"))
        out = reports.run(reports.BY_CODE["R-51"], self.gm, subject_id=str(self.dev.pk))
        led = next(s for s in out["sections"] if s["dataset"] == "platform_ledger")
        self.assertEqual(D(str(led["totals"]["amount"])), D("765"))
        # a link to no developer opens nothing — not every entry recorded without a party
        PlatformLedgerEntry.objects.create(book="payable", category="owner_payable", amount_usd=D("5"),
                                           occurred_at=timezone.now(), source_type="x", source_id="m0506-np")
        none = _q(self.gm, "platform_ledger", include_test=True,
                  pin={"credited_to_developer": str(uuid.uuid4())})
        self.assertEqual(none["total"], 0)

    def test_a_developer_without_a_company_name_reads_by_its_contact(self):
        self.dev.company_name = ""
        self.dev.save(update_fields=["company_name"])
        row = next(r for r in _q(self.gm, "properties", columns=["ref", "developer"])["rows"]
                   if r["_id"] == str(self.live.pk))
        self.assertEqual(row["developer"], "Dev Review")

    def test_project_count_leaves_out_test_projects(self):
        Project.objects.create(name="Live", developer=self.dev)
        Project.objects.create(name="QA", developer=self.dev, is_test=True)
        row = next(r for r in _q(self.gm, "developers", include_test=True, columns=["ref", "projects"])["rows"]
                   if r["_id"] == str(self.dev.pk))
        self.assertEqual(row["projects"], 1)

    def test_sales_and_settlements_statement(self):
        Withdrawal.objects.create(user=self.dev.user, amount=D("600"), method="bank", status="completed",
                                  payout_reference="BANK-51")
        out = reports.run(reports.BY_CODE["R-51"], self.gm, subject_id=str(self.dev.pk))
        by_ds = {s["dataset"]: s for s in out["sections"]}
        self.assertEqual([r["_id"] for r in by_ds["properties"]["rows"]], [str(self.live.pk)])
        self.assertEqual(D(str(by_ds["purchases"]["totals"]["value"])), D("700"))
        self.assertEqual(D(str(by_ds["platform_ledger"]["totals"]["amount"])), D("765"))
        self.assertEqual([r["payout_ref"] for r in by_ds["withdrawals"]["rows"]], ["BANK-51"])
        self.assertIsNotNone(out.get("balances"))
        self.assertEqual(reports.BY_CODE["R-52"].subject, "owner")

    def test_construction_phases_and_milestones(self):
        from apps.properties.models import ConstructionMilestone, PropertyPhase

        proj = Project.objects.create(name="Phased", developer=self.dev)
        self.live.project = proj
        self.live.construction_progress = 40
        self.live.save(update_fields=["project", "construction_progress"])
        today = timezone.localdate()
        PropertyPhase.objects.create(property=self.live, number=1, name="Foundations", token_price=D("90"), status="completed", start_date=today - timedelta(days=90),
                                     end_date=today - timedelta(days=30), progress=100)
        PropertyPhase.objects.create(property=self.live, number=2, name="Structure", token_price=D("100"), status="current", start_date=today - timedelta(days=60),
                                     end_date=today - timedelta(days=1), progress=70)
        PropertyPhase.objects.create(property=self.live, number=3, name="Finishing", token_price=D("110"), status="upcoming", start_date=today + timedelta(days=10),
                                     end_date=today + timedelta(days=200), progress=0)
        PropertyPhase.objects.create(property=self.live, number=4, name="Landscaping", token_price=D("110"),
                                     status="current", start_date=today - timedelta(days=10), end_date=today,
                                     progress=60)
        ConstructionMilestone.objects.create(property=self.live, name_en="Groundbreaking", threshold=10)
        ConstructionMilestone.objects.create(property=self.live, name_en="Handover", threshold=100)
        states = {r["phase"]: r["state"] for r in _q(self.gm, "construction_phases",
                                                     pin={"property__project_id": str(proj.pk)})["rows"]}
        self.assertEqual(states, {"Foundations": "done", "Structure": "late", "Finishing": "not_started",
                                  "Landscaping": "in_progress"})
        reached = {r["milestone"]: r["reached"] for r in _q(self.gm, "construction_milestones",
                                                            pin={"property_id": str(self.live.pk)})["rows"]}
        self.assertEqual(reached, {"Groundbreaking": True, "Handover": False})
        c = APIClient()
        c.force_authenticate(self.gm_user)
        for ent, pk in (("project", proj.pk), ("developer", self.dev.pk)):
            sec = {s["key"]: s["total"] for s in c.get(f"/api/control/profile/{ent}/{pk}/").json()["sections"]}
            self.assertEqual((sec["phases"], sec["milestones"]), (4, 2), ent)


class BrokerFollowupTests(TestCase):
    def setUp(self):
        self.gm_user = staff("gm0506b@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)
        bu = investor("broker0506@ex.com")
        self.broker = BrokerProfile.objects.create(user=bu, contact_name="Rev Broker", email=bu.email,
                                                   status="approved", commission_rate=D("2"))
        self.p = prop("m0506-b")
        self.p.broker_commission_rate = None
        self.p.save(update_fields=["broker_commission_rate"])
        self.a = investor("m0506ra@ex.com")
        t = investor("m0506rt@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        for u in (self.a, t):
            u.profile.referred_by_broker = self.broker
            u.profile.save(update_fields=["referred_by_broker"])
        inv = _buy(self.a, self.p, 10)                 # $1,000 → 2% = $20
        credit_broker_share(inv, gross=inv.amount_invested, reference=str(inv.id))
        self.c = BrokerCommission.objects.get(investment=inv)

    def _withdraw(self, amount, **kw):
        w = Withdrawal.objects.create(user=self.broker.user, amount=D(amount), method="bank", status="completed",
                                      processed_at=kw.pop("processed_at", timezone.now()), **kw)
        debit_user_balance(self.broker.user, D(amount), source="withdrawal", reference=str(w.pk), memo="payout")
        return w

    def _reg(self):
        return next(r for r in _q(self.gm, "brokers", include_test=True, columns=[
            "ref", "referrals", "paid", "commission_remaining", "accrued_open", "approved_open"])["rows"]
            if r["_id"] == str(self.broker.pk))

    def test_referred_investors_leave_out_test_accounts_as_their_list(self):
        row = self._reg()
        self.assertEqual(row["referrals"], 1)
        self.assertEqual(_q(self.gm, "referrals", **row["_drills"]["referrals"]["params"])["total"], 1)

    def test_money_withdrawn_before_approval_is_paid_out_and_opens(self):
        self._withdraw("5")
        settle_commissions_fifo(self.broker.pk)
        row = self._reg()
        self.assertEqual((D(str(row["paid"])), D(str(row["commission_remaining"])), D(str(row["accrued_open"]))),
                         (D("5"), D("15"), D("15")))
        opened = _q(self.gm, "commissions", columns=["ref", "paid_amount", "settlement"],
                    **row["_drills"]["paid"]["params"])
        self.assertEqual(D(str(opened["totals"]["paid_amount"])), D("5"))
        self.assertEqual([r["settlement"] for r in opened["rows"]], ["partly"])
        self._withdraw("15")
        settle_commissions_fifo(self.broker.pk)
        r = _q(self.gm, "commissions", columns=["ref", "status", "settlement"])["rows"][0]
        self.assertEqual((r["status"], r["settlement"]), ("accrued", "withdrawn_early"))

    def test_a_withdrawal_settles_commissions_only_up_to_its_amount_on_its_date(self):
        self.c.status = "approved"
        self.c.save(update_fields=["status"])
        small = Withdrawal.objects.create(user=self.broker.user, amount=D("10"), method="bank", status="completed",
                                          reference="WD-SMALL")
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                        "payout_reference": "WD-SMALL"})
        self.assertEqual(e.exception.code, "amount")
        when = timezone.now() - timedelta(days=3)
        BrokerCommission.objects.filter(pk=self.c.pk).update(created_at=when - timedelta(days=2))
        Withdrawal.objects.create(user=self.broker.user, amount=D("20"), method="bank", status="completed",
                                  reference="WD-OK", payout_reference="SWIFT-778", processed_at=when)
        _t, _b, _a, clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                                        "payout_reference": "WD-OK"})
        approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.paid_at), ("paid", when))
        r = _q(self.gm, "commissions", columns=["ref", "payout", "transfer_ref", "settlement"])["rows"][0]
        self.assertEqual((r["payout"], r["transfer_ref"], r["settlement"]), ("WD-OK", "SWIFT-778", "bank"))
        self.assertIsNotNone(small)

    def test_two_requests_on_one_withdrawal_cannot_both_be_carried_out(self):
        inv2 = _buy(self.a, self.p, 10)
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        BrokerCommission.objects.filter(pk__in=[self.c.pk, c2.pk]).update(status="approved")
        Withdrawal.objects.create(user=self.broker.user, amount=D("30"), method="bank", status="completed",
                                  reference="WD-30")
        reqs = [approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(x.pk)],
                                            "payout_reference": "WD-30"})[3] for x in (self.c, c2)]
        approvals._exec_commission(SimpleNamespace(payload=reqs[0], checker=self.gm_user))
        with self.assertRaises(approvals.ApprovalError) as e:      # $20 + $20 from a $30 withdrawal
            approvals._exec_commission(SimpleNamespace(payload=reqs[1], checker=self.gm_user))
        self.assertEqual(e.exception.code, "amount")
        c2.refresh_from_db()
        self.assertEqual(c2.status, "approved")

    def test_a_commission_finished_by_a_withdrawal_does_not_use_it_up_for_the_next(self):
        """Commissions settled across withdrawals (FIFO keeps only the last) do not count in full against the
        last one: the check is the withdrawal's own amount, and all paid against all withdrawn."""
        self.c.status = "approved"
        self.c.save(update_fields=["status"])
        inv2 = _buy(self.a, self.p, 10)                          # accrued before the withdrawals, left accrued
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        self._withdraw("15", reference="W-15")
        self._withdraw("25", reference="W-25")
        settle_commissions_fifo(self.broker.pk)       # $20 commission: $15 of W-15, $5 of W-25; c2 $20 of W-25
        self.c.refresh_from_db()
        self.assertEqual((self.c.status, self.c.paid_via_withdrawal.reference), ("paid", "W-25"))
        _t, _b, _a, clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                                        "payout_reference": "W-25"})    # $20 + $20 ≤ $40 out
        approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        c2.refresh_from_db()
        self.assertEqual(c2.status, "paid")

    def test_money_a_withdrawal_already_paid_out_cannot_pay_another_commission(self):
        """A $20 withdrawal already paid one $20 commission (matched by FIFO): a second $20 commission cannot
        be marked paid by it — the broker's withdrawals paid out $20 and $20 of commissions are paid."""
        self.c.status = "approved"
        self.c.save(update_fields=["status"])
        inv2 = _buy(self.a, self.p, 10)
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        self._withdraw("20", reference="W-20c")
        settle_commissions_fifo(self.broker.pk)
        self.c.refresh_from_db()
        self.assertEqual(self.c.status, "paid")
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                        "payout_reference": "W-20c"})
        self.assertEqual(e.exception.code, "amount")

    def test_a_withdrawal_cannot_pay_a_commission_that_accrued_after_it(self):
        self._withdraw("20", reference="W-early")
        inv2 = _buy(self.a, self.p, 10)
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                        "payout_reference": "W-early"})
        self.assertEqual(e.exception.code, "date")
        # requested before the commission accrued, completed after it: still not what paid it
        Withdrawal.objects.filter(reference="W-early").update(processed_at=timezone.now() + timedelta(days=2))
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                        "payout_reference": "W-early"})
        self.assertEqual(e.exception.code, "date")
        # … and a request whose commissions were removed since is not carried out
        clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                            "payout_reference": "W-early"})[3]
        BrokerCommission.objects.filter(pk=self.c.pk).delete()
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        self.assertEqual(e.exception.code, "state")

    def test_a_withdrawal_is_not_marked_as_paying_more_than_it_paid_out(self):
        """Two payouts marked by hand against one $30 withdrawal ($20 + $20), with more withdrawn elsewhere:
        the second is refused — the withdrawal itself paid out $30."""
        from apps.wallets.services import credit_user_balance

        inv2 = _buy(self.a, self.p, 10)
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        credit_user_balance(self.broker.user, D("100"), source="deposit", reference="m0506-dep2")
        self._withdraw("30", reference="W-30")
        self._withdraw("60", reference="W-60")
        first = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                            "payout_reference": "W-30"})[3]
        approvals._exec_commission(SimpleNamespace(payload=first, checker=self.gm_user))
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                        "payout_reference": "W-30"})
        self.assertEqual(e.exception.code, "amount")

    def test_an_older_payout_outside_the_wallet_does_not_block_the_next(self):
        """A commission recorded paid before payouts had to go through a withdrawal (a transfer reference, no
        withdrawal) never left the wallet: it is not counted against the broker's withdrawals."""
        inv0 = _buy(self.a, self.p, 50)
        credit_broker_share(inv0, gross=inv0.amount_invested, reference=str(inv0.id))
        BrokerCommission.objects.filter(investment=inv0).update(status="paid", paid_amount=D("100"),
                                                                payout_reference="TRF-OLD")
        self._withdraw("20", reference="W-20b")
        clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                            "payout_reference": "W-20b"})[3]
        approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        self.c.refresh_from_db()
        self.assertEqual(self.c.status, "paid")

    def test_marking_paid_rematches_the_other_commissions_at_once(self):
        """A $20 withdrawal had spent an accrued commission's credit; a second commission is then marked
        paid by that withdrawal: its money is taken, so the first one is no longer covered — at once."""
        inv2 = _buy(self.a, self.p, 10)
        credit_broker_share(inv2, gross=inv2.amount_invested, reference=str(inv2.id))
        c2 = BrokerCommission.objects.get(investment=inv2)
        self._withdraw("20", reference="W-20")
        settle_commissions_fifo(self.broker.pk)
        self.c.refresh_from_db()
        self.assertEqual(self.c.paid_amount, D("20"))
        clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(c2.pk)],
                                            "payout_reference": "W-20"})[3]
        approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        self.c.refresh_from_db()
        self.assertEqual(self.c.paid_amount, D("0"))

    def test_a_request_on_a_withdrawal_no_longer_completed_is_not_carried_out(self):
        self.c.status = "approved"
        self.c.save(update_fields=["status"])
        w = Withdrawal.objects.create(user=self.broker.user, amount=D("20"), method="bank", status="completed",
                                      reference="WD-REV")
        clean = approvals._prep_commission({"action": "mark_paid", "commission_ids": [str(self.c.pk)],
                                            "payout_reference": "WD-REV"})[3]
        Withdrawal.objects.filter(pk=w.pk).update(status="failed")
        with self.assertRaises(approvals.ApprovalError) as e:
            approvals._exec_commission(SimpleNamespace(payload=clean, checker=self.gm_user))
        self.assertEqual(e.exception.code, "state")

    def test_reports_print_the_settlement_and_owed(self):
        for code in ("R-37", "R-39"):
            cols = reports.PDF_COLUMNS[(code, "commissions")]
            for k in ("settlement", "transfer_ref", "remaining"):
                self.assertIn(k, cols, code)
        self.assertIn("paid_at", reports.PDF_COLUMNS[("R-39", "commissions")])      # M06-C5: date of each payout
        # M06-C4: the broker statement sums its commissions by stage, with what remains
        r39 = reports.run(reports.BY_CODE["R-39"], self.gm, subject_id=str(self.broker.pk))
        stage = next(s for s in r39["sections"] if s["dataset"] == "commissions" and s.get("groups") is not None)
        self.assertEqual([(g["status"], D(str(g["r"]))) for g in stage["groups"]], [("accrued", D("20"))])
        r38 = reports.run(reports.BY_CODE["R-38"], self.gm, options={"include_test": True})
        sec = next(s for s in r38["sections"] if s["dataset"] == "commissions")
        self.assertEqual([(g["broker"] if "broker" in g else None, D(str(g["r"]))) for g in sec["groups"]][0][1],
                         D("20"))


class PdfFigureTests(TestCase):
    def test_a_large_figure_shrinks_to_fit_and_is_never_cut(self):
        """The R-51 properties page found "170,…" in its totals: a figure now shrinks before it is cut."""
        import fitz

        from apps.reports import brand

        from datetime import date

        from apps.reports.doc_lang import doc_language

        cols = [brand.Col("name", "Property", weight=1.9, raw=True),
                brand.Col("when", "Date", fmt="date", weight=0.95)] + [
            brand.Col(k, k.upper(), align="right", fmt="int") for k in "abcdefg"]
        row = {"name": "Olaya Twin Towers", "when": date(2026, 12, 9), **{k: 169775 for k in "abcdefg"}}
        for lang in ("en", "ar"):                     # "ديسمبر" is the longest month name found cut
            with doc_language(lang):
                doc = brand.Doc(title="Fit check", ref="T-1")
                doc.table(cols, [row], totals={k: 17000000 for k in "abcdefg"})
                text = "".join(p.get_text() for p in fitz.open(stream=doc.finish(), filetype="pdf"))
            self.assertNotIn("…", text, lang)
            self.assertEqual(text.count("17,000,000"), 7, lang)
            self.assertEqual(text.count("169,775"), 7, lang)
            self.assertIn("2026", text, lang)
