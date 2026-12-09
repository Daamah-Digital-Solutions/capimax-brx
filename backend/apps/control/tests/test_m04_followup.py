"""
Independent re-check of the M02–M04 fixes (060d06c): a property's / developer's buyers are the people
who bought the offering's own units — a staff or test account is neither counted nor listed, an
ordinary part of a plan bought from its first holder is a purchase from the offering (as R-11 counts
it), a part split off a plan already handed over whole is not; R-12's current holders are today's
holders only; a malformed value in a link is a 400, never a server error; two properties with the same
English name stay two, each with its own Arabic name; the failed-archive wording reads "Retrieval failed".
"""
from decimal import Decimal

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for

from .helpers import holder, investor, prop, staff
from .test_m04_review import _buy

D = Decimal


def _q(grant, ds, **params):
    return ds_base.query(ds_base.get(ds), {"page_size": 500, **params}, grant)


def _row(grant, ds, pk, **params):
    return next(r for r in _q(grant, ds, include_test=True, **params)["rows"] if r["_id"] == str(pk))


class StaffAndTestBuyersTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("gmfu@ex.com", "general_manager"))
        self.p = prop("fu-p")
        self.a = investor("fua@ex.com")
        _buy(self.a, self.p, 2)
        self.staffer = staff("fustaff@ex.com")             # a staff account that bought (a trial purchase)
        _buy(self.staffer, self.p, 1)
        self.admin = staff("fuadmin@ex.com", superuser=True)
        _buy(self.admin, self.p, 1)
        t = investor("futest@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        _buy(t, self.p, 1)

    def test_the_count_and_the_list_agree(self):
        row = _row(self.gm, "properties", self.p.pk)
        self.assertEqual(row["buyers"], 1)
        listed = {r["_id"] for r in _q(self.gm, "investors", **row["_drills"]["buyers"]["params"])["rows"]}
        self.assertEqual(listed, {str(self.a.pk)})

    def test_the_developer_counts_the_same_people(self):
        from apps.developer.models import DeveloperProfile

        dev = DeveloperProfile.objects.create(user=investor("fudev@ex.com"), company_name="FU Dev")
        self.p.developer_account = dev
        self.p.save(update_fields=["developer_account"])
        row = _row(self.gm, "developers", dev.pk, columns=["ref", "investors"])
        self.assertEqual(row["investors"], 1)
        listed = {r["_id"] for r in _q(self.gm, "investors", **row["_drills"]["investors"]["params"])["rows"]}
        self.assertEqual(listed, {str(self.a.pk)})


@override_settings(**__import__("apps.secondary_market.tests", fromlist=["LEGACY_FEES"]).LEGACY_FEES)
class PlanPartBuyerTests(TestCase):
    """Unique buyers = the distinct people behind R-11's "primary sales only" purchases."""

    def setUp(self):
        from apps.installments.tests_offplan_economics import _prop
        from apps.installments.tests_split import _seller

        self.gm = grant_for(staff("gmpart@ex.com", "general_manager"))
        self.prop = _prop("fu-part", token_price=D("103.33"))
        self.seller, self.plan = _seller(self.prop, "fuseller@ex.com")

    def _sell_part(self, seller, plan, units, email):
        from apps.installments.split import part_figures
        from apps.installments.tests_offplan_economics import _investor
        from apps.secondary_market import services as market
        from apps.wallets.services import credit_user_balance

        buyer = _investor(email)
        credit_user_balance(buyer, D("5000"), source="test")
        listing = market.create_part_listing(user=seller, plan_id=plan.pk, units=units, price_per_unit=D("120"))
        f = part_figures(plan, units, D("120"))
        market.purchase_listing(buyer_user=buyer, listing_id=listing.pk, units=units,
                                expected_cash=f["cash"], expected_fee=f["fee"])
        return buyer

    def _r11_buyers(self):
        rows = _q(self.gm, "purchases", include_test=True, columns=["ref", "investor", "property", "units"],
                  filters={"status": ["completed"], "primary": True}, pin={"property_id": str(self.prop.pk)})["rows"]
        return {r["investor"] for r in rows}

    def _buyers(self):
        row = _row(self.gm, "properties", self.prop.pk)
        listed = {r["email"] for r in _q(self.gm, "investors", columns=["ref", "email"],
                                         **row["_drills"]["buyers"]["params"])["rows"]}
        return row["buyers"], listed

    def test_an_ordinary_part_buyer_bought_from_the_offering(self):
        self._sell_part(self.seller, self.plan, 3, "fupart@ex.com")
        count, listed = self._buyers()
        self.assertEqual(listed, {"fuseller@ex.com", "fupart@ex.com"})
        self.assertEqual(count, 2)
        self.assertEqual(listed, self._r11_buyers())

    def test_a_part_of_a_plan_handed_over_whole_is_not(self):
        from apps.installments.position import position_figures
        from apps.installments.tests_offplan_economics import _investor
        from apps.secondary_market import services as market
        from apps.wallets.services import credit_user_balance

        taker = _investor("futaker@ex.com")
        credit_user_balance(taker, D("5000"), source="test")
        listing = market.create_position_listing(user=self.seller, plan_id=self.plan.pk, price_per_unit=D("110"))
        f = position_figures(self.plan, D("110"))
        market.purchase_listing(buyer_user=taker, listing_id=listing.pk, expected_cash=f["cash"], expected_fee=f["fee"])
        self.plan.refresh_from_db()
        self._sell_part(taker, self.plan, 3, "fulate@ex.com")
        count, listed = self._buyers()
        self.assertEqual(listed, {"fuseller@ex.com"})     # the 3 units are still in the first buyer's purchase
        self.assertEqual(count, 1)
        self.assertEqual(listed, self._r11_buyers())


class CurrentHoldersReportTests(TestCase):
    def test_r12_lists_todays_holders_only(self):
        from apps.control import reports
        from apps.wallets.models import OwnershipToken

        gm = grant_for(staff("gmr12@ex.com", "general_manager"))
        p = prop("fu-r12")
        holder("fuh1@ex.com", p, 3)
        gone = holder("fuh2@ex.com", p, 2)
        OwnershipToken.objects.filter(wallet__user=gone).update(status="sold")
        empty = holder("fuh3@ex.com", p, 1)
        OwnershipToken.objects.filter(wallet__user=empty).update(token_amount=0)
        sec = next(s for s in reports.BY_CODE["R-12"].sections if s.dataset == "holdings")
        self.assertEqual(sec.pin(p), {"held_units_of": p.slug})
        rows = _q(gm, "holdings", pin=sec.pin(p))["rows"]
        self.assertEqual([r["holder"] for r in rows], ["fuh1@ex.com"])
        self.assertEqual(_row(gm, "properties", p.pk)["holders"], len(rows))


class MalformedLinkTests(TestCase):
    def setUp(self):
        self.c = APIClient()
        self.c.force_authenticate(staff("gmbad@ex.com", "general_manager"))

    def test_a_bad_value_is_a_400_in_the_readers_language(self):
        for ds in ("properties", "investors", "purchases", "holdings"):
            for verb in ("query", "group"):
                body = {"ids": ["not-a-valid-id"]}
                if verb == "group":
                    body.update(group_by=[], measures=[{"fn": "count", "as": "n"}])
                r = self.c.post(f"/api/control/datasets/{ds}/{verb}/", body, format="json")
                self.assertEqual(r.status_code, 400, (ds, verb, r.status_code))
        r = self.c.post("/api/control/datasets/properties/query/?lang=ar", {"ids": ["not-a-valid-id"]}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("غير صالحة", str(r.json()))


class SameNameTests(TestCase):
    def test_two_properties_with_one_english_name_stay_two(self):
        from apps.control.datasets.base import LANG

        gm = grant_for(staff("gmsame@ex.com", "general_manager"))
        one = prop("fu-twin-1", name_ar="البرج الشمالي")
        two = prop("fu-twin-2", name_ar="البرج الجنوبي")
        for p in (one, two):
            p.name = "Twin Tower"
            p.save(update_fields=["name"])
        a = investor("futwin@ex.com")
        _buy(a, one, 1)
        _buy(a, two, 1)
        cols = ["ref", "invested_properties", "invested_property_names"]
        row = _row(gm, "investors", a.pk, columns=cols)
        self.assertEqual(row["invested_properties"], 2)
        self.assertEqual(row["invested_property_names"], "Twin Tower · Twin Tower")
        tok = LANG.set("ar")
        try:
            row = _row(gm, "investors", a.pk, columns=cols)
        finally:
            LANG.reset(tok)
        self.assertEqual(sorted(row["invested_property_names"].split(" · ")), ["البرج الجنوبي", "البرج الشمالي"])


class RetrievalWordingTests(TestCase):
    def test_r44_reads_retrieval_failed(self):
        from apps.control import reports

        r44 = reports.BY_CODE["R-44"]
        sec = next(s for s in r44.sections if (s.params.get("filters") or {}).get("archive") == ["failed"])
        self.assertIn("Retrieval failed", sec.en)
        self.assertIn("تعذّر الاسترجاع", sec.ar)
        self.assertNotIn("could not be archived", r44.desc_en)
