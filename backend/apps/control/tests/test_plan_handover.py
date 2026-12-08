"""
A whole installment plan changing hands (review B1–B4): the purchases list's paid / remaining for the
first buyer AND for the new holder, every channel that hands a plan over (the market's whole-position
sale, a part sale of every unit), the backfill of takeovers made before the link existed, the next due
date counting a missed installment, and an investor's installments being the ones they paid or owe.
Driven through the real market services, then read back through the Control Center datasets.
"""
import importlib
from decimal import Decimal

from django.apps import apps as django_apps
from django.test import TestCase, override_settings

from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.installments.models import InstallmentPlan
from apps.installments.position import position_figures
from apps.installments.services import settle_installment_payment
from apps.installments.split import part_figures
from apps.installments.tests_offplan_economics import _investor, _prop
from apps.installments.tests_split import _rows, _seller
from apps.investments.models import Investment
from apps.secondary_market import services as market
from apps.secondary_market.tests import LEGACY_FEES
from apps.wallets.services import credit_user_balance

from .helpers import staff

D = Decimal
CENT = D("0.01")


def _q(v):
    return D(str(v or 0)).quantize(CENT)


_FROZEN = ("assumed_plan_id", "closed_at", "closed_units", "closed_value", "closed_paid", "closed_upfront")


def _frozen(with_amounts=False):
    """Every purchase's link and frozen figures (closed_at only as set / not set)."""
    out = {}
    for i in Investment.objects.all():
        v = (i.assumed_plan_id, i.closed_at is not None, i.closed_units, i.closed_value, i.closed_paid,
             i.closed_upfront)
        out[i.pk] = v + ((i.amount_invested, i.token_amount) if with_amounts else ())
    return out


def _wipe():
    Investment.objects.update(assumed_plan=None, closed_at=None, closed_units=None, closed_value=None,
                              closed_paid=None, closed_upfront=None)


@override_settings(**LEGACY_FEES)
class PlanHandoverTests(TestCase):
    def setUp(self):
        self.prop = _prop("handover", token_price=D("103.33"))
        self.seller, self.plan = _seller(self.prop)
        self.buyer = _investor("taker@ex.com")
        credit_user_balance(self.buyer, D("5000"), source="test")
        self.gm = grant_for(staff("gmhand@ex.com", "general_manager"))
        self.original = Investment.objects.get(installment_plan=self.plan)
        # the seller pays their first installment before selling
        settle_installment_payment(_rows(self.plan)[0].id)
        self.first_paid = _q(_rows(self.plan)[0].amount)
        self.down = _q(self.plan.down_payment_amount)
        from apps.developer.models import DeveloperProfile

        self.dev = DeveloperProfile.objects.create(user=_investor("devhand@ex.com"), company_name="Dev Hand")
        self.prop.developer_account = self.dev
        self.prop.save(update_fields=["developer_account"])

    # ------------------------------------------------------------------ helpers
    def _purchase(self, inv):
        rows = ds_base.query(ds_base.get("purchases"),
                             {"page_size": 500, "include_test": True, "columns": ["ref", "value", "paid", "remaining"]},
                             self.gm)["rows"]
        r = next(x for x in rows if x["_id"] == str(inv.pk))
        return _q(r["value"]), _q(r["paid"]), _q(r["remaining"])

    def _plan_row(self):
        rows = ds_base.query(ds_base.get("installment_plans"), {"page_size": 500, "include_test": True}, self.gm)["rows"]
        return next(x for x in rows if x["_id"] == str(self.plan.pk))

    def _held(self, user):
        rows = ds_base.query(ds_base.get("installments"),
                             {"page_size": 500, "include_test": True, "pin": {"held_by_id": str(user.pk)}},
                             self.gm)["rows"]
        return sorted((r["sequence"], r["status"]) for r in rows)

    def _sell_part(self, seller, plan, units, email):
        buyer = _investor(email)
        credit_user_balance(buyer, D("5000"), source="test")
        listing = market.create_part_listing(user=seller, plan_id=plan.pk, units=units, price_per_unit=D("120"))
        f = part_figures(plan, units, D("120"))
        market.purchase_listing(buyer_user=buyer, listing_id=listing.pk, units=units,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        return buyer

    def _held_paid(self, user):
        rows = ds_base.query(ds_base.get("installments"),
                             {"page_size": 500, "include_test": True, "pin": {"held_by_id": str(user.pk)}},
                             self.gm)["rows"]
        return _q(sum((D(str(r["amount"])) for r in rows if r["status"] == "paid"), D("0")))

    def _collected_upfront(self):
        rows = ds_base.query(ds_base.get("developers"), {"page_size": 50, "include_test": True,
                                                         "columns": ["ref", "collected_upfront"]}, self.gm)["rows"]
        return _q(next(r for r in rows if r["_id"] == str(self.dev.pk))["collected_upfront"])

    def _primary(self):
        rows = ds_base.query(ds_base.get("purchases"), {
            "page_size": 500, "include_test": True, "columns": ["ref", "property", "units", "value"],
            "filters": {"status": ["completed"], "primary": True}}, self.gm)["rows"]
        mine = [r for r in rows if r["property"] == self.prop.name]
        return sum(int(r["units"]) for r in mine), _q(sum(D(str(r["value"])) for r in mine))

    def _amounts(self):
        rows = _rows(self.plan)
        return [D(r.amount) for r in rows], rows

    def _check_handover(self, taker_row, entry_value, cash):
        amounts, rows = self._amounts()
        down = D(self.plan.down_payment_amount)
        # the taker pays the next installment
        settle_installment_payment(rows[1].id)
        unpaid = sum(amounts[2:], D("0"))

        # first buyer: the down payment + the one installment they paid; owes nothing now
        self.assertEqual(self._purchase(self.original)[1:], (_q(down + amounts[0]), D("0.00")))
        # the taker: their entry value, the seller's cash + the installment they paid, the rest owed
        value, paid, remaining = self._purchase(taker_row)
        self.assertEqual(value, _q(entry_value))
        self.assertEqual(paid, _q(cash + amounts[1]))
        up = next(x for x in ds_base.query(ds_base.get("purchases"), {"page_size": 500, "include_test": True,
                                                                     "columns": ["upfront"]}, self.gm)["rows"]
                  if x["_id"] == str(taker_row.pk))
        self.assertEqual(_q(up["upfront"]), _q(cash))   # paid at the takeover = the seller's cash
        self.assertEqual(remaining, _q(unpaid))
        # what the purchases still owe = what the plans list has outstanding
        self.assertEqual(_q(self._plan_row()["outstanding"]), remaining)
        # each one's installments: the ones they paid; only the holder owes the rest
        self.assertEqual(self._held(self.seller), [(1, "paid")])
        self.assertEqual(self._held(self.buyer), [(2, "paid")] + [(n, "pending") for n in range(3, len(rows) + 1)])

    # ------------------------------------------------------------------ channels
    def test_whole_position_sold_on_the_market(self):
        listing = market.create_position_listing(user=self.seller, plan_id=self.plan.pk, price_per_unit=D("110"))
        f = position_figures(self.plan, D("110"))
        market.purchase_listing(buyer_user=self.buyer, listing_id=listing.pk,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        taker = Investment.objects.get(user=self.buyer)
        self.assertEqual(taker.assumed_plan_id, self.plan.pk)
        self.assertFalse(taker.is_installment)
        # the plan's own lookups still find the original purchase
        self.assertEqual(self.plan.investments.order_by("created_at").first(), self.original)
        self._check_handover(taker, f["position_value"], f["cash"])

    def test_profiles_list_each_ones_own_installments(self):
        from apps.control.api.profiles import RELATED, section_summary

        self._take(self.seller, self.buyer)
        n = len(_rows(self.plan))
        pin = dict((k, (ds, fn)) for k, ds, fn in RELATED["investor"])["installments"]
        self.assertEqual(pin[0], "installments")
        for user, count in ((self.seller, 1), (self.buyer, n - 1)):
            got = section_summary(self.gm, "installments", ds_base.get("installments"), pin[1](user))
            self.assertEqual(got["total"], count, user.email)
        # the property's profile: every installment of its plans, and the people who own it
        prop = dict((k, (ds, fn)) for k, ds, fn in RELATED["property"])
        self.assertIn("owners", prop)
        inst = section_summary(self.gm, "installments", ds_base.get(prop["installments"][0]),
                               prop["installments"][1](self.prop))
        self.assertEqual(inst["total"], n)

    def test_every_unit_sold_as_a_part_hands_the_plan_over(self):
        units = 7
        listing = market.create_part_listing(user=self.seller, plan_id=self.plan.pk, units=units,
                                             price_per_unit=D("110"))
        f = part_figures(self.plan, units, D("110"))
        res = market.purchase_listing(buyer_user=self.buyer, listing_id=listing.pk, units=units,
                                      expected_cash=f["cash"], expected_fee=f["fee"])
        self.assertEqual(str(res["plan_id"]), str(self.plan.pk))   # the same plan, not a new one
        taker = Investment.objects.get(user=self.buyer)
        self.assertEqual(taker.assumed_plan_id, self.plan.pk)
        self._check_handover(taker, D("770"), f["cash"])

    def test_takeovers_made_before_the_link_are_backfilled(self):
        listing = market.create_position_listing(user=self.seller, plan_id=self.plan.pk, price_per_unit=D("110"))
        f = position_figures(self.plan, D("110"))
        market.purchase_listing(buyer_user=self.buyer, listing_id=listing.pk,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        taker = Investment.objects.get(user=self.buyer)
        frozen = _frozen()
        self.assertIsNotNone(frozen[self.original.pk][1])
        _wipe()
        # an unrelated market purchase of the same property by the same buyer, a day later: never linked
        import datetime as dt

        other = Investment.objects.create(
            user=self.buyer, property=self.prop, property_name=self.prop.name, amount_invested=D("110"),
            token_amount=1, token_symbol="BRX", price_per_token=D("110"), ownership_percentage=D("0"),
            payment_method="secondary_market", payment_status="completed")
        Investment.objects.filter(pk=other.pk).update(created_at=taker.created_at + dt.timedelta(days=1))
        mig = importlib.import_module("apps.investments.migrations.0008_backfill_assumed_plan")
        mig.link_taken_over_plans(django_apps, None)
        taker.refresh_from_db()
        self.assertEqual(taker.assumed_plan_id, self.plan.pk)
        self.assertIsNone(Investment.objects.get(pk=other.pk).assumed_plan_id)
        self.assertIsNone(Investment.objects.get(pk=self.original.pk).assumed_plan_id)
        again = _frozen()
        again.pop(other.pk)
        self.assertEqual(again, frozen)

    def test_a_part_buyer_is_paid_only_what_they_paid(self):
        listing = market.create_part_listing(user=self.seller, plan_id=self.plan.pk, units=3,
                                             price_per_unit=D("110"))
        f = part_figures(self.plan, 3, D("110"))
        res = market.purchase_listing(buyer_user=self.buyer, listing_id=listing.pk, units=3,
                                      expected_cash=f["cash"], expected_fee=f["fee"])
        new = InstallmentPlan.objects.get(pk=res["plan_id"])
        self.assertNotEqual(new.pk, self.plan.pk)
        # the new plan's paid row was copied from the old one — the seller paid it, not the part buyer
        self.assertEqual(self._held(self.buyer), [(n, "pending") for n in range(2, len(_rows(new)) + 1)])
        self.assertIn((1, "paid"), self._held(self.seller))
        # the seller paid #1 in full before the sale: their list still adds up to it (the old plan's
        # share + the share copied into the new plan); nobody else is credited with it
        self.assertEqual(self._held_paid(self.seller), self.first_paid)
        self.assertEqual(self._held_paid(self.buyer), D("0"))
        # the developer collected the whole down payment at purchase, split or not
        self.assertEqual(self._collected_upfront(), self.down)


    # ------------------------------------------------------------------ a plan changing hands again
    def _take(self, seller, buyer, price=D("110")):
        listing = market.create_position_listing(user=seller, plan_id=self.plan.pk, price_per_unit=price)
        f = position_figures(self.plan, price)
        market.purchase_listing(buyer_user=buyer, listing_id=listing.pk,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        self.plan.refresh_from_db()
        return Investment.objects.filter(user=buyer, assumed_plan=self.plan).latest("created_at"), f

    def _figures(self, inv):
        rows = ds_base.query(ds_base.get("purchases"),
                             {"page_size": 500, "include_test": True,
                              "columns": ["ref", "units", "value", "paid", "upfront", "remaining"]}, self.gm)["rows"]
        r = next(x for x in rows if x["_id"] == str(inv.pk))
        return int(r["units"]), _q(r["value"]), _q(r["paid"]), _q(r["upfront"]), _q(r["remaining"])

    def _owed_everywhere(self):
        """What every purchase still owes, and what every plan has outstanding — always equal."""
        rows = ds_base.query(ds_base.get("purchases"), {"page_size": 500, "include_test": True,
                                                        "columns": ["ref", "remaining"]}, self.gm)["rows"]
        plans = ds_base.query(ds_base.get("installment_plans"), {"page_size": 500, "include_test": True}, self.gm)["rows"]
        return (_q(sum(D(str(r["remaining"] or 0)) for r in rows)),
                _q(sum(D(str(r["outstanding"] or 0)) for r in plans)))

    def _invested(self, user):
        rows = ds_base.query(ds_base.get("investors"), {"page_size": 500, "include_test": True,
                                                        "columns": ["ref", "invested"]}, self.gm)["rows"]
        return _q(next(r for r in rows if r["_id"] == str(user.pk))["invested"])

    def _primary_sales(self):
        rows = ds_base.query(ds_base.get("properties"), {"page_size": 500, "include_test": True,
                                                         "columns": ["ref", "sales"]}, self.gm)["rows"]
        return _q(next(r for r in rows if r["_id"] == str(self.prop.pk))["sales"])

    def test_the_taker_later_sells_a_part(self):
        from apps.investments.services import sold_tokens

        taker, _f = self._take(self.seller, self.buyer)
        first = self._figures(self.original)
        invested, sales = self._invested(self.seller), self._primary_sales()
        value_before = D(taker.amount_invested)
        part_buyer = _investor("partof@ex.com")
        credit_user_balance(part_buyer, D("5000"), source="test")
        listing = market.create_part_listing(user=self.buyer, plan_id=self.plan.pk, units=3,
                                             price_per_unit=D("120"))
        f = part_figures(self.plan, 3, D("120"))
        market.purchase_listing(buyer_user=part_buyer, listing_id=listing.pk, units=3,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        # the first buyer is untouched: they handed the plan over before
        self.assertEqual(self._figures(self.original), first)
        self.assertEqual(self._invested(self.seller), invested)
        # the taker now holds 4 of the 7 units, at their share of what they paid
        taker.refresh_from_db()
        self.assertEqual(taker.token_amount, 4)
        self.assertLessEqual(abs(D(taker.amount_invested) - value_before * 4 / 7), D("0.01"))
        self.assertEqual(self._figures(taker)[0], 4)
        # the part buyer's row is the offering's own units at the offering price — sales unchanged
        part = Investment.objects.get(user=part_buyer)
        self.assertEqual((part.payment_method, part.token_amount, part.price_per_token),
                         ("plan_split", 3, D("103.33")))
        self.assertEqual(self._primary_sales(), sales)
        self.assertEqual(sold_tokens(self.prop), 7)
        # "Primary sales only" (R-11) = the property's sales: the first buyer's 7 units, not 7 + the 3
        self.assertEqual(self._primary(), (7, sales))
        self.assertEqual(self._collected_upfront(), self.down)
        # …and still when the part buyer sells part of their part on (a chain of splits)
        self._sell_part(part_buyer, InstallmentPlan.objects.get(investor=part_buyer), 1, "partofpart@ex.com")
        self.assertEqual(self._primary(), (7, sales))
        self.assertEqual(self._primary_sales(), sales)
        self.assertEqual(self._collected_upfront(), self.down)
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)
        self.assertGreater(owed, 0)

    def test_round_trip_back_to_the_first_buyer(self):
        amounts, rows = self._amounts()
        down = D(self.plan.down_payment_amount)
        taker, f1 = self._take(self.seller, self.buyer)
        settle_installment_payment(rows[1].id)                      # the taker pays #2
        credit_user_balance(self.seller, D("5000"), source="test")
        back, f2 = self._take(self.buyer, self.seller, D("115"))
        settle_installment_payment(rows[2].id)                      # the first buyer, again, pays #3
        unpaid = sum(amounts[3:], D("0"))

        self.assertEqual(self._figures(self.original)[2:], (_q(down + amounts[0]), _q(down), D("0.00")))
        self.assertEqual(self._figures(taker)[2:], (_q(f1["cash"] + amounts[1]), _q(f1["cash"]), D("0.00")))
        self.assertEqual(self._figures(back)[2:], (_q(f2["cash"] + amounts[2]), _q(f2["cash"]), _q(unpaid)))
        self.assertIsNotNone(Investment.objects.get(pk=taker.pk).closed_at)
        self.assertIsNone(back.closed_at)
        self.assertEqual(self._owed_everywhere(), (_q(unpaid), _q(unpaid)))
        self.assertEqual(self._held(self.seller),
                         [(1, "paid"), (3, "paid")] + [(n, "pending") for n in range(4, len(rows) + 1)])
        self.assertEqual(self._held(self.buyer), [(2, "paid")])

        # the migration rebuilds the same links and the same frozen figures from the record alone
        keep = _frozen(with_amounts=True)
        _wipe()
        mig = importlib.import_module("apps.investments.migrations.0008_backfill_assumed_plan")
        mig.link_taken_over_plans(django_apps, None)
        self.assertEqual(_frozen(with_amounts=True), keep)

    def test_backfill_after_a_takeover_and_a_part_sale(self):
        """Records made before the change: a takeover row never reduced by a later part sale, no links,
        nothing frozen. The migration gives exactly what the live code records today."""
        amounts, rows = self._amounts()
        taker, _f = self._take(self.seller, self.buyer)
        settle_installment_payment(rows[1].id)                      # the taker pays #2
        legacy = (taker.amount_invested, taker.token_amount)
        part_buyer = _investor("partback@ex.com")
        credit_user_balance(part_buyer, D("5000"), source="test")
        listing = market.create_part_listing(user=self.buyer, plan_id=self.plan.pk, units=3,
                                             price_per_unit=D("120"))
        f = part_figures(self.plan, 3, D("120"))
        market.purchase_listing(buyer_user=part_buyer, listing_id=listing.pk, units=3,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        # the part buyer sells 1 of their 3 on: the part is smaller now than when it left the plan
        self._sell_part(part_buyer, InstallmentPlan.objects.get(investor=part_buyer), 1, "partpart@ex.com")
        settle_installment_payment(rows[2].id)                      # the taker pays #3 on the smaller plan
        third = _investor("thirdback@ex.com")
        credit_user_balance(third, D("5000"), source="test")
        last, _f3 = self._take(self.buyer, third, D("125"))         # and hands the rest on whole
        live = _frozen(with_amounts=True)
        figures = {i.pk: self._figures(i) for i in (self.original, taker, last)}

        _wipe()
        Investment.objects.filter(pk=taker.pk).update(amount_invested=legacy[0], token_amount=legacy[1])
        mig = importlib.import_module("apps.investments.migrations.0008_backfill_assumed_plan")
        mig.link_taken_over_plans(django_apps, None)
        self.assertEqual(_frozen(with_amounts=True), live)
        self.assertEqual({i.pk: self._figures(i) for i in (self.original, taker, last)}, figures)
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)

    def test_a_whole_gift_right_after_a_part_sale_is_a_handover(self):
        from apps.transfers import services as transfers

        self._sell_part(self.seller, self.plan, 3, "partfirst@ex.com")
        kid = _investor("kidrest@ex.com")
        kid.is_email_verified = True
        kid.save(update_fields=["is_email_verified"])
        credit_user_balance(self.seller, D("100"), source="test")   # the gift fee
        with self.captureOnCommitCallbacks(execute=True):
            transfers.create_gift(self.seller, recipient_email="kidrest@ex.com", asset="units", units=4,
                                  plan_id=self.plan.pk)
        self.assertEqual(Investment.objects.get(user=kid).assumed_plan_id, self.plan.pk)
        live = _frozen(with_amounts=True)
        _wipe()
        mig = importlib.import_module("apps.investments.migrations.0008_backfill_assumed_plan")
        mig.link_taken_over_plans(django_apps, None)
        self.assertEqual(_frozen(with_amounts=True), live)
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)

    def test_a_part_sale_is_never_taken_for_a_handover(self):
        """A part of the plan sold, and a minute later the same buyer's plain market purchase of the same
        number of units: the migration links neither, and the seller still holds (and owes) the plan."""
        listing = market.create_part_listing(user=self.seller, plan_id=self.plan.pk, units=3,
                                             price_per_unit=D("110"))
        f = part_figures(self.plan, 3, D("110"))
        market.purchase_listing(buyer_user=self.buyer, listing_id=listing.pk, units=3,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        plain = Investment.objects.create(
            user=self.buyer, property=self.prop, property_name=self.prop.name, amount_invested=D("330"),
            token_amount=3, token_symbol="BRX", price_per_token=D("110"), ownership_percentage=D("0"),
            payment_method="secondary_market", payment_status="completed")
        before = _frozen(with_amounts=True)
        mig = importlib.import_module("apps.investments.migrations.0008_backfill_assumed_plan")
        mig.link_taken_over_plans(django_apps, None)
        self.assertEqual(_frozen(with_amounts=True), before)
        self.assertIsNone(Investment.objects.get(pk=plain.pk).assumed_plan_id)
        self.assertIsNone(Investment.objects.get(pk=self.original.pk).closed_at)
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)

    @override_settings(INSTALLMENT_FORFEIT_ENABLED=True)
    def test_a_taken_plan_defaults(self):
        from apps.installments.services import default_plan

        Investment.objects.filter(pk=self.original.pk).update(tokens_minted=True)
        taker, _f = self._take(self.seller, self.buyer)
        first = self._figures(self.original)
        res = default_plan(self.plan.pk)
        self.assertTrue(res["defaulted"])
        kept = res["kept"]
        self.assertGreater(res["forfeited"], 0)
        taker.refresh_from_db()
        self.assertEqual(taker.token_amount, kept)                     # the holder keeps the paid units
        self.assertEqual(Investment.objects.get(pk=self.original.pk).token_amount, kept)  # supply freed once
        self.assertEqual(self._figures(self.original), first)          # the first buyer's record stands
        self.assertEqual(self._figures(taker)[0], kept)
        self.assertEqual(self._figures(taker)[4], D("0.00"))           # nothing owed on a defaulted plan
        from apps.certificates.models import Certificate

        for cert in Certificate.objects.filter(investment=taker):
            self.assertEqual(cert.units_purchased, kept)
        self.assertEqual(self._owed_everywhere(), (D("0.00"), D("0.00")))

    def test_a_whole_plan_given_away_hands_it_over(self):
        from apps.transfers import services as transfers

        kid = _investor("kidall@ex.com")
        kid.is_email_verified = True
        kid.save(update_fields=["is_email_verified"])
        credit_user_balance(self.seller, D("100"), source="test")   # the gift fee
        with self.captureOnCommitCallbacks(execute=True):
            transfers.create_gift(self.seller, recipient_email="kidall@ex.com", asset="units", units=7,
                                  plan_id=self.plan.pk)
        self.plan.refresh_from_db()
        self.assertEqual(self.plan.investor_id, kid.pk)
        got = Investment.objects.get(user=kid)
        self.assertEqual(got.assumed_plan_id, self.plan.pk)
        self.assertIsNotNone(Investment.objects.get(pk=self.original.pk).closed_at)
        self.assertEqual(self._figures(self.original)[4], D("0.00"))
        owed, outstanding = self._owed_everywhere()
        self.assertEqual(owed, outstanding)
        self.assertEqual(self._figures(got)[4], outstanding)


@override_settings(**LEGACY_FEES)
class PlanHandoverToLPTests(TestCase):
    def test_an_lp_buying_every_unit_takes_the_plan_over(self):
        from unittest import mock

        from apps.lp import market_services as lpm
        from apps.lp.tests import _FAKE_TRANSFER, _approved_lp_buyer
        from apps.properties.models import TokenMetadata

        prop = _prop("handover-lp", token_price=D("103.33"))
        meta, _ = TokenMetadata.objects.get_or_create(property=prop)
        meta.deployed_contract_address = "0x" + "11" * 20
        meta.deployment_chain_id = 97
        meta.save()
        seller, plan = _seller(prop, "lpseller@ex.com")
        lp_user, _lp = _approved_lp_buyer("lpall@ex.com", 5000)
        original = Investment.objects.get(installment_plan=plan)
        with mock.patch("apps.lp.market_services.chain_service.transfer", return_value=_FAKE_TRANSFER):
            listing = lpm.create_plan_listing(user=seller, plan_id=plan.pk, units=7)
            res = lpm.purchase_listing(buyer_user=lp_user, listing_id=listing.pk)
        self.assertTrue(res["completed"])
        plan.refresh_from_db()
        self.assertEqual(plan.investor_id, lp_user.pk)
        taker = Investment.objects.get(user=lp_user)
        self.assertEqual(taker.assumed_plan_id, plan.pk)
        self.assertIsNotNone(Investment.objects.get(pk=original.pk).closed_at)
        gm = grant_for(staff("gmlpall@ex.com", "general_manager"))
        rows = {r["_id"]: r for r in ds_base.query(ds_base.get("purchases"), {
            "page_size": 500, "include_test": True, "columns": ["ref", "paid", "remaining"]}, gm)["rows"]}
        plans = ds_base.query(ds_base.get("installment_plans"), {"page_size": 500, "include_test": True}, gm)["rows"]
        outstanding = _q(sum(D(str(r["outstanding"] or 0)) for r in plans))
        self.assertEqual(_q(rows[str(original.pk)]["remaining"]), D("0.00"))
        self.assertEqual(_q(rows[str(taker.pk)]["remaining"]), outstanding)
        self.assertGreater(outstanding, 0)
        self.assertEqual(_q(rows[str(taker.pk)]["paid"]), _q(listing.total_value))   # the LP's cash; nothing paid since


class NextDueTests(TestCase):
    def test_a_missed_installment_is_the_next_one_due(self):
        import datetime as dt

        from apps.installments.models import InstallmentPayment

        from .helpers import investor, prop

        p, u = prop("nextdue"), investor("nd@ex.com")
        plan = InstallmentPlan.objects.create(
            investor=u, property=p, property_name=p.name, total_amount=D("300"), down_payment_amount=D("100"),
            down_payment_percent=D("33"), number_of_installments=2, installment_amount=D("100"),
            duration_months=2, status="active")
        today = dt.date.today()
        InstallmentPayment.objects.create(plan=plan, sequence=1, amount=D("100"), fee_amount=D("0"),
                                          due_date=today - dt.timedelta(days=40), status="missed")
        InstallmentPayment.objects.create(plan=plan, sequence=2, amount=D("100"), fee_amount=D("0"),
                                          due_date=today + dt.timedelta(days=20), status="pending")
        gm = grant_for(staff("gmnd@ex.com", "general_manager"))
        row = next(r for r in ds_base.query(ds_base.get("installment_plans"), {"include_test": True}, gm)["rows"]
                   if r["_id"] == str(plan.pk))
        self.assertEqual(str(row["next_due"])[:10], str(today - dt.timedelta(days=40)))


class PdfColumnTests(TestCase):
    """A report PDF fits its page: a section wider than PDF_MAX_COLS names the columns it prints, and
    every named column exists in its dataset (M02-D / M04-D)."""

    def test_wide_sections_name_their_pdf_columns(self):
        from apps.control import reports

        gm = grant_for(staff("gmpdf@ex.com", "general_manager"))
        for (code, dataset), keys in reports.PDF_COLUMNS.items():
            report = reports.BY_CODE.get(code)
            self.assertIsNotNone(report, code)
            self.assertIn(dataset, [s.dataset for s in report.sections], (code, dataset))
            self.assertLessEqual(len(keys), reports.PDF_MAX_COLS, (code, dataset))
            ds = ds_base.get(dataset)
            for k in keys:
                self.assertIsNotNone(ds.col(k), (code, dataset, k))
        for report in reports.LIBRARY:
            for s in report.sections:
                if s.group_by:
                    continue
                ds = ds_base.get(s.dataset)
                for k in s.pdf:
                    self.assertIsNotNone(ds.col(k), (report.code, s.dataset, k))
                cols = ds_base.visible_columns(ds, gm, list(s.columns or ()) or None)
                if len(cols) > reports.PDF_MAX_COLS:
                    self.assertTrue(s.pdf or reports.PDF_COLUMNS.get((report.code, s.dataset)),
                                    f"{report.code} {s.dataset}: {len(cols)} columns, no PDF list")

    def test_grouped_sections_print_their_measures(self):
        """A grouped section is never cut down to a list's PDF columns: R-03 and R-37 put a wide list
        beside grouped sections of the same dataset, and the PDF of each group keeps every measure."""
        from unittest import mock

        from apps.control import reports

        for code in ("R-03", "R-37"):
            report = reports.BY_CODE[code]
            seen = {}

            def capture(parts, meta, lang, who, title, pdf_cols=None):
                seen["parts"], seen["cols"] = parts, pdf_cols
                return b"%PDF-stub"

            with mock.patch.object(reports, "_pdf", side_effect=capture):
                reports.build_report_file(report, staff(f"g{code}@ex.com", "general_manager"), "pdf", "en",
                                          period={"from": "2020-01-01", "to": "2030-12-31"})
            self.assertEqual(len(seen["cols"]), len(report.sections), code)
            for s, keys, part in zip(report.sections, seen["cols"], seen["parts"]):
                if s.group_by:
                    self.assertEqual(keys, (), (code, s.en))
                    self.assertLessEqual(len(part[2]), reports.PDF_MAX_COLS, (code, s.en))
                else:
                    self.assertEqual(keys, s.pdf or reports.PDF_COLUMNS.get((code, s.dataset), ()), code)

    def test_price_report_carries_secondary_market_prices(self):
        from apps.control import reports

        r13 = reports.BY_CODE["R-13"]
        sec = next(s for s in r13.sections if s.dataset == "secondary_deals")
        self.assertEqual(sec.params["filters"]["status"], ["completed"])
        self.assertEqual(sec.period_filter, "completed")
        ds = ds_base.get("secondary_deals")
        for k in sec.columns:
            self.assertIsNotNone(ds.col(k), k)
        self.assertIsNotNone(next((f for f in ds.filters if f.key == "completed"), None))
        data, _n, _c = reports.build_report_file(r13, staff("pdf13@ex.com", "finance"), "pdf", "ar",
                                                 period={"from": "2020-01-01", "to": "2030-12-31"})
        self.assertTrue(data.startswith(b"%PDF"))

    def test_phase_names_read_in_arabic(self):
        from apps.control.datasets.properties import _phase_name

        self.assertEqual(_phase_name("Phase 2", "ar"), "المرحلة 2")
        self.assertEqual(_phase_name("Phase 2", "en"), "Phase 2")


class CappedFilterTextTests(TestCase):
    """A filter a role may not use (document type is identity-document data) is not applied for that
    role, so it is neither offered in the report library nor named in a file's header."""

    def test_capped_filter_is_not_named_for_a_role_without_that_data(self):
        from apps.control import exports, reports

        ds = ds_base.get("documents")
        flt = next(f for f in ds.filters if f.key == "type")
        self.assertEqual(flt.cap, "id_documents")
        params = {"filters": {"type": ["passport"]}}
        finance = grant_for(staff("capfin@ex.com", "finance"))
        gm = grant_for(staff("capgm@ex.com", "general_manager"))
        text = lambda g: dict(exports.describe(ds, params, "en", g))["Filters"]
        self.assertNotIn(flt.en, text(finance))
        self.assertIn(flt.en, text(gm))

        report = next(r for r in reports.LIBRARY
                      if any(s.dataset == "documents" and not s.group_by for s in r.sections))
        i = next(i for i, s in enumerate(report.sections) if s.dataset == "documents" and not s.group_by)
        opts = reports.clean_options(report.sections, {"section_filters": {str(i): {"type": ["passport"]}}})
        self.assertNotIn(flt.en, reports.options_text(report.sections, opts, "en", finance))
        self.assertIn(flt.en, reports.options_text(report.sections, opts, "en", gm))
        lib = lambda g: next(x for x in reports.describe_report(report, g)["sections"]
                             if x["dataset"] == "documents" and not x["grouped"])["filters"]
        self.assertNotIn("type", lib(finance))
        self.assertIn("type", lib(gm))
        from apps.control.api.reporting import template_json
        from apps.control.models import ReportTemplate

        owner = staff("captpl@ex.com", "general_manager")
        t = ReportTemplate.objects.create(name="docs", config={}, library_code=report.code, owner=owner)
        secs = lambda g: next(x for x in template_json(t, owner, grant=g)["library"]["sections"]
                              if x["dataset"] == "documents" and not x["grouped"])["filters"]
        self.assertNotIn("type", secs(finance))
        self.assertIn("type", secs(gm))
