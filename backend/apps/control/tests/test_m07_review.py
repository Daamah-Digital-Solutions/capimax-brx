"""
M07 screen review against the proposal text: the secondary market dashboard shows the completed deals
and the trading fees as figures of their own (C1); a deal's fees show whoever paid them, and R-21 prints
them (C3, D); a deal's profile links it to the ownership register — the seller's and the buyer's holding
of the property — and an installment position to its plan's installments (C5, C6).
"""
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import dashboard, kpis, reports
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.secondary_market.models import SecondaryMarketListing

from .helpers import holder, investor, prop, staff

D = Decimal


def _deal(seller, buyer, p, units, price, fee_payer, fee, status="completed", **kw):
    return SecondaryMarketListing.objects.create(
        seller=seller, buyer=buyer, property_id=p.slug, property_name=p.name, token_symbol="BRX1",
        token_amount=units, unit_price=D(price), total_value=D(units) * D(price), status=status,
        fee_payer=fee_payer, platform_fee_amount=D(fee),
        completed_at=timezone.now() if status == "completed" else None, **kw)


class SecondaryFiguresTests(TestCase):
    def setUp(self):
        self.gm_user = staff("gm07@ex.com", "general_manager")
        self.gm = grant_for(self.gm_user)
        self.p = prop("m07-p")
        self.seller = holder("s07@ex.com", self.p, 6)          # holds 6 units after selling
        self.buyer = holder("b07@ex.com", self.p, 4)
        self.d1 = _deal(self.seller, self.buyer, self.p, 2, "100", "seller", "0.50")
        self.d2 = _deal(self.seller, self.buyer, self.p, 1, "110", "buyer", "0.56")
        _deal(self.seller, None, self.p, 3, "100", "seller", "0.70", status="cancelled")
        t = investor("t07@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        _deal(t, self.buyer, self.p, 5, "100", "seller", "9.00")            # a test account's deal

    def test_dashboard_shows_completed_deals_and_fees(self):
        deals = kpis.compute(kpis.BY_CODE["K-37"], self.gm, {"preset": "this_month"})
        self.assertEqual(str(deals["value"]), "2")
        fees = kpis.compute(kpis.BY_CODE["K-38"], self.gm, {"preset": "this_month"})
        self.assertEqual(D(str(fees["value"])), D("1.06"))
        self.assertEqual([D(str(x["value"])) for x in fees["parts"]], [D("0.56"), D("0.50")])
        codes = dashboard.SCREENS["secondary"][3]
        self.assertIn("K-37", codes)
        self.assertIn("K-38", codes)
        self.assertNotIn("K-24", codes)      # primary purchases' settlement time: not this dashboard's figure

    def test_each_deal_shows_its_fees_and_r21_prints_them(self):
        ds = ds_base.get("secondary_deals")
        meta = {c["key"]: c for c in ds.meta(self.gm)["columns"]}
        self.assertTrue(meta["seller_fee"]["default"])
        res = ds_base.query(ds, {"page_size": 50, "filters": {"status": ["completed"]},
                                 "columns": ["ref", "buyer_fee", "seller_fee", "fees"]}, self.gm)
        rows = {r["_id"]: r for r in res["rows"]}
        self.assertEqual(D(str(rows[str(self.d1.pk)]["fees"])), D("0.50"))
        self.assertEqual(D(str(rows[str(self.d2.pk)]["fees"])), D("0.56"))
        self.assertEqual(D(str(res["totals"]["fees"])), D("1.06"))
        out = reports.run(reports.BY_CODE["R-21"], self.gm)
        self.assertIn("fees", out["sections"][0]["columns"])
        self.assertIn("fees", reports.PDF_COLUMNS[("R-21", "secondary_deals")])

    def test_deal_profile_links_the_ownership_register(self):
        c = APIClient()
        c.force_authenticate(self.gm_user)
        j = c.get(f"/api/control/profile/secondary_deal/{self.d1.pk}/").json()
        sec = {s["key"]: s for s in j["sections"]}
        self.assertEqual(sec["seller_holding"]["total"], 1)
        self.assertEqual(sec["buyer_holding"]["total"], 1)
        self.assertNotIn("plan_installments", sec)            # not an installment position
        rows = ds_base.query(ds_base.get("holdings"), {"page_size": 10, "pin": sec["seller_holding"]["pin"]},
                             self.gm)["rows"]
        self.assertEqual([r["units"] for r in rows], [6])
        rows = ds_base.query(ds_base.get("holdings"), {"page_size": 10, "pin": sec["buyer_holding"]["pin"]},
                             self.gm)["rows"]
        self.assertEqual([r["units"] for r in rows], [4])      # the buyer's own units, not the seller's
        # an open offer has no buyer yet: no buyer's holding section
        o = _deal(self.seller, None, self.p, 1, "100", "seller", "0", status="listed")
        sec = {s["key"] for s in c.get(f"/api/control/profile/secondary_deal/{o.pk}/").json()["sections"]}
        self.assertIn("seller_holding", sec)
        self.assertNotIn("buyer_holding", sec)

    def test_installment_position_opens_its_plan_installments(self):
        from apps.installments.tests_offplan_economics import _active_plan, _prop

        ip = _prop("m07-inst")
        plan = _active_plan(self.seller, ip, units=6, months=3)
        d = _deal(self.seller, self.buyer, ip, 6, "100", "buyer", "1", plan=plan)
        c = APIClient()
        c.force_authenticate(self.gm_user)
        sec = {s["key"]: s for s in c.get(f"/api/control/profile/secondary_deal/{d.pk}/").json()["sections"]}
        self.assertEqual(sec["plan_installments"]["total"], plan.payments.count())
        self.assertGreater(sec["plan_installments"]["total"], 0)


from django.test import override_settings  # noqa: E402

from apps.secondary_market.tests import LEGACY_FEES  # noqa: E402


@override_settings(**LEGACY_FEES)
class PlanPartDealTests(TestCase):
    """A part of a plan sold through the platform's own flow: the deal opens the seller's plan as it stands
    and the buyer's own installments split from it; together they are the original schedule."""

    def test_part_of_a_plan_opens_both_sides_installments(self):
        from apps.installments.split import part_figures
        from apps.installments.tests_offplan_economics import _investor, _prop
        from apps.installments.tests_split import _seller
        from apps.secondary_market import services as market
        from apps.wallets.services import credit_user_balance

        p = _prop("m07-part", token_price=D("103.33"))
        seller, plan = _seller(p, "s07p@ex.com")
        buyer = _investor("b07p@ex.com")
        credit_user_balance(buyer, D("5000"), source="test")
        total_before = sum(r.amount for r in plan.payments.all())
        listing = market.create_part_listing(user=seller, plan_id=plan.pk, units=3, price_per_unit=D("110"))
        f = part_figures(plan, 3, D("110"))
        market.purchase_listing(buyer_user=buyer, listing_id=listing.pk, units=3,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        deal = SecondaryMarketListing.objects.get(plan_part=True, status="completed", buyer=buyer)
        gm = staff("gm07p@ex.com", "general_manager")
        c = APIClient()
        c.force_authenticate(gm)
        sec = {s["key"]: s for s in c.get(f"/api/control/profile/secondary_deal/{deal.pk}/").json()["sections"]}
        n = plan.payments.count()
        self.assertEqual((sec["plan_installments"]["total"], sec["buyer_plan_installments"]["total"]), (n, n))
        g = grant_for(gm)
        seller_sum = ds_base.query(ds_base.get("installments"), {"pin": sec["plan_installments"]["pin"],
                                                                 "include_test": True}, g)["totals"]["amount"]
        buyer_rows = ds_base.query(ds_base.get("installments"), {"pin": sec["buyer_plan_installments"]["pin"],
                                                                 "include_test": True}, g)
        self.assertEqual({r["investor"] for r in buyer_rows["rows"]}, {buyer.email})
        # the seller's rows as they stand plus the buyer's split rows: the original schedule, to the cent
        self.assertEqual(D(str(seller_sum)) + D(str(buyer_rows["totals"]["amount"])), total_before)
        # a second part of the same plan to the same buyer: each deal opens the plan it created, not both
        from apps.installments.models import InstallmentPlan

        plan.refresh_from_db()
        # (the same number of units again, so only the sale itself tells the two plans apart)
        listing2 = market.create_part_listing(user=seller, plan_id=plan.pk, units=3, price_per_unit=D("110"))
        f2 = part_figures(plan, 3, D("110"))
        market.purchase_listing(buyer_user=buyer, listing_id=listing2.pk, units=3,
                                expected_cash=f2["cash"], expected_fee=f2["fee"])
        deals = list(SecondaryMarketListing.objects.filter(plan_part=True, status="completed", buyer=buyer)
                     .order_by("completed_at"))
        self.assertEqual(len(deals), 2)
        opened = []
        for d in deals:
            s = {x["key"]: x for x in c.get(f"/api/control/profile/secondary_deal/{d.pk}/").json()["sections"]}
            opened.append(InstallmentPlan.objects.get(pk=s["buyer_plan_installments"]["pin"]["plan_id"]))
        self.assertNotEqual(opened[0].pk, opened[1].pk)
        for d, pl in zip(deals, opened):                 # each the plan created in that sale
            self.assertTrue(pl.acquired_at <= d.completed_at, d.pk)
