"""
M06 screen review against the proposal text: the brokers register splits referrals between investors and
properties and every count / sum opens its records (C1, P-01); the referrals statement names the referred
investors and the properties they bought and shows the referred properties with their status and sales
(C2); each commission shows its currency, the purchase that produced it and what it was earned on (C3,
T); what is not paid yet per broker (C4); how each commission was settled (C5, T).
Commissions are created through the platform's own commission service.
"""
from decimal import Decimal

from django.test import TestCase

from apps.broker.models import BrokerCommission, BrokerLead, BrokerProfile
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.investments.models import Investment
from apps.investments.services import credit_broker_share

from .helpers import investor, prop, staff

D = Decimal


def _q(grant, ds, **params):
    return ds_base.query(ds_base.get(ds), {"page_size": 200, **params}, grant)


def _buy(user, p, units, method="card"):
    return Investment.objects.create(
        user=user, property=p, property_name=p.name, amount_invested=D(units) * 100, token_amount=units,
        token_symbol="BRX1", price_per_token=D("100"), ownership_percentage=D("0"), payment_method=method,
        payment_status="completed")


class BrokerFiguresTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("gm06@ex.com", "general_manager"))
        bu = investor("broker06@ex.com")
        self.broker = BrokerProfile.objects.create(user=bu, contact_name="Hala Broker", email=bu.email,
                                                   status="approved", commission_rate=D("2"))
        other_u = investor("other06@ex.com")
        self.other = BrokerProfile.objects.create(user=other_u, contact_name="Other", email=other_u.email,
                                                  status="approved", commission_rate=D("2"))
        self.p = prop("m06-p", name_ar="برج الإحالة")
        self.q = prop("m06-q")
        for x in (self.p, self.q):              # no rate of its own: the broker's 2% applies
            x.broker_commission_rate = None
            x.save(update_fields=["broker_commission_rate"])
        self.a, self.b, self.c = investor("m06a@ex.com"), investor("m06b@ex.com"), investor("m06c@ex.com")
        for u, br in ((self.a, self.broker), (self.b, self.broker), (self.c, self.other)):
            u.profile.referred_by_broker = br
            u.profile.full_name = u.email.split("@")[0].upper()
            u.profile.save(update_fields=["referred_by_broker", "full_name"])
        self.ia = _buy(self.a, self.p, 10)          # $1,000 → 2% = $20
        self.ib = _buy(self.b, self.q, 5)           # $500 → $10
        _buy(self.b, self.p, 2, method="secondary_market")     # a resale: not a purchase from the offering
        _buy(self.c, self.p, 1)
        for inv in (self.ia, self.ib):
            credit_broker_share(inv, gross=inv.amount_invested, reference=str(inv.id))
        # the broker brought two properties; one is listed and selling
        BrokerLead.objects.create(broker=self.broker, kind="property", status="listed", name="Listed villa",
                                  property=self.p)
        BrokerLead.objects.create(broker=self.broker, kind="property", status="under_review", name="New villa")
        BrokerLead.objects.create(broker=self.broker, kind="client", status="invited", name="A friend",
                                  email="friend@ex.com")

    def _row(self, ds, pk, **params):
        return next(r for r in _q(self.gm, ds, include_test=True, **params)["rows"] if r["_id"] == str(pk))

    def test_register_splits_referrals_and_opens_each_figure(self):
        cols = ["ref", "referrals", "referred_properties", "commissions", "paid", "commission_remaining"]
        row = self._row("brokers", self.broker.pk, columns=cols)
        self.assertEqual((row["referrals"], row["referred_properties"]), (2, 2))
        self.assertEqual((D(str(row["commissions"])), D(str(row["paid"])), D(str(row["commission_remaining"]))),
                         (D("30"), D("0"), D("30")))
        d = row["_drills"]
        self.assertEqual({r["_id"] for r in _q(self.gm, "referrals", **d["referrals"]["params"])["rows"]},
                         {str(self.a.pk), str(self.b.pk)})
        props = _q(self.gm, "broker_leads", **d["referred_properties"]["params"])["rows"]
        self.assertEqual(sorted(r["name"] for r in props), ["Listed villa", "New villa"])
        comm = _q(self.gm, "commissions", **d["commissions"]["params"])
        self.assertEqual(D(str(comm["totals"]["commission"])), D(str(row["commissions"])))
        rem = _q(self.gm, "commissions", **d["commission_remaining"]["params"])
        self.assertEqual(D(str(rem["totals"]["remaining"])), D(str(row["commission_remaining"])))

    def test_referrals_statement_names_investors_and_properties(self):
        from apps.control.datasets.base import LANG

        cols = ["name", "investor", "kyc", "properties", "property_names", "purchases", "invested", "commission"]
        b = self._row("referrals", self.b.pk, columns=cols)
        self.assertEqual(b["name"], "M06B")
        # the resale on the market is not a purchase that resulted from the referral
        self.assertEqual((b["properties"], b["purchases"], D(str(b["invested"]))), (1, 1, D("500")))
        self.assertEqual(b["property_names"], "Prop m06-q")
        self.assertEqual(D(str(b["commission"])), D("10"))
        self.assertIn(b["kyc"], ds_base.get("referrals").col("kyc").choices)
        tok = LANG.set("ar")
        try:
            a = self._row("referrals", self.a.pk, columns=cols)
        finally:
            LANG.reset(tok)
        self.assertEqual(a["property_names"], "برج الإحالة")

    def test_referred_properties_show_what_they_produced(self):
        t = investor("m06t@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        _buy(t, self.p, 4)                       # a test account's purchase is never a sale
        rows = {r["name"]: r for r in _q(self.gm, "broker_leads", filters={"kind": ["property"]},
                                         columns=["name", "status", "date", "property", "units_sold", "sales"])["rows"]}
        listed = rows["Listed villa"]
        self.assertEqual((listed["units_sold"], D(str(listed["sales"]))), (11, D("1100")))   # 10 + 1, the resale left out
        self.assertEqual((rows["New villa"]["units_sold"], D(str(rows["New villa"]["sales"]))), (0, D("0")))
        kinds = {r["kind"] for r in _q(self.gm, "broker_leads", filters={"kind": ["client"]})["rows"]}
        self.assertEqual(kinds, {"client"})

    def test_each_commission_traces_to_its_purchase_and_settlement(self):
        from apps.control.refs import ref_for
        from apps.wallets.models import Withdrawal

        meta = {c["key"]: c for c in ds_base.get("commissions").meta(self.gm)["columns"]}
        self.assertTrue(meta["currency"]["default"])
        rows = {r["_id"]: r for r in _q(self.gm, "commissions", columns=[
            "ref", "purchase", "tranche", "basis", "rate", "commission", "currency", "status", "settlement"])["rows"]}
        ca = BrokerCommission.objects.get(investment=self.ia)
        r = rows[str(ca.pk)]
        self.assertEqual((r["purchase"], r["tranche"], r["currency"], r["settlement"]),
                         (ref_for("investments.investment", self.ia.pk), "purchase", "USD", "unpaid"))
        self.assertEqual(r["_links"]["purchase"], {"entity": "investment", "id": str(self.ia.pk)})
        self.assertEqual((D(str(r["basis"])), D(str(r["rate"])), D(str(r["commission"]))), (D("1000"), D("2"), D("20")))
        # paid through the broker's crypto withdrawal, or by a payout finance recorded
        w = Withdrawal.objects.create(user=self.broker.user, amount=D("20"), method="crypto", status="completed")
        BrokerCommission.objects.filter(pk=ca.pk).update(status="paid", paid_amount=D("20"), paid_via_withdrawal=w)
        cb = BrokerCommission.objects.get(investment=self.ib)
        BrokerCommission.objects.filter(pk=cb.pk).update(status="paid", paid_amount=D("10"), payout_reference="TRF-9")
        rows = {r["_id"]: r for r in _q(self.gm, "commissions",
                                        columns=["ref", "settlement", "payout", "transfer_ref"])["rows"]}
        self.assertEqual(rows[str(ca.pk)]["settlement"], "crypto")
        # a payout recorded without a withdrawal: no withdrawal to open, its own transfer reference
        self.assertEqual((rows[str(cb.pk)]["settlement"], rows[str(cb.pk)]["payout"], rows[str(cb.pk)]["transfer_ref"]),
                         ("recorded", "", "TRF-9"))
        row = self._row("brokers", self.broker.pk, columns=["ref", "paid", "commission_remaining"])
        self.assertEqual((D(str(row["paid"])), D(str(row["commission_remaining"]))), (D("30"), D("0")))

    def test_a_commission_on_an_installment_says_so(self):
        from apps.installments.tests_offplan_economics import _active_plan, _prop
        from apps.installments.tests_split import _rows

        plan = _active_plan(self.a, _prop("m06-inst"), units=6, months=3)
        inv = Investment.objects.get(installment_plan=plan)
        first = _rows(plan)[0]
        credit_broker_share(inv, gross=first.amount, reference=str(first.id))
        c = BrokerCommission.objects.get(investment=inv)
        row = next(r for r in _q(self.gm, "commissions", columns=["ref", "tranche"])["rows"] if r["_id"] == str(c.pk))
        self.assertEqual(row["tranche"], "installment")

    def test_reports_carry_the_referred_properties(self):
        from apps.control import reports

        r36 = reports.run(reports.BY_CODE["R-36"], self.gm, options={"include_test": True})
        props = next(s for s in r36["sections"] if s["dataset"] == "broker_leads")
        self.assertEqual(sorted(r["name"] for r in props["rows"]), ["Listed villa", "New villa"])
        r39 = reports.run(reports.BY_CODE["R-39"], self.gm, subject_id=str(self.broker.pk), options={"include_test": True})
        by_ds = {}
        for s in r39["sections"]:                       # the list of each dataset (not its summary by stage)
            by_ds.setdefault(s["dataset"], s)
        self.assertEqual({r["_id"] for r in by_ds["referrals"]["rows"]}, {str(self.a.pk), str(self.b.pk)})
        self.assertEqual(sorted(r["name"] for r in by_ds["broker_leads"]["rows"]), ["Listed villa", "New villa"])
        self.assertEqual(D(str(by_ds["commissions"]["totals"]["commission"])), D("30"))
