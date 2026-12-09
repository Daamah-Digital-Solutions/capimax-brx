"""
M05 screen review — developers & owners read like the property register (P-02): a test account's
purchase is never a sale; units offered / sold / remaining and unique investors per developer and owner
(M05-C2), the investors opening exactly those it counts (P-01); a property owned jointly is shown in full
for each owner but never added up across owners; a property's developer account is its project's
developer (M05-C1 / M05-T), with a data-quality check for older links; listing-request types in words.
"""
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.control import quality
from apps.control.datasets import base as ds_base
from apps.control.models import Project, PropertyOwnerLink
from apps.control.permissions import grant_for
from apps.developer.models import DeveloperProfile
from apps.owner.models import OwnerProfile

from .helpers import investor, prop, staff


def _buy(user, p, units, method="card", status="completed"):
    from apps.investments.models import Investment

    return Investment.objects.create(
        user=user, property=p, property_name=p.name, amount_invested=Decimal(units) * 100, token_amount=units,
        token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0"),
        payment_method=method, payment_status=status)


def _dev(email, name):
    u = investor(email)
    return DeveloperProfile.objects.create(user=u, company_name=name, contact_name=name, email=email,
                                           status="approved")


class DeveloperFiguresTests(TestCase):
    def setUp(self):
        self.gm = grant_for(staff("gm05@ex.com", "general_manager"))
        self.dev = _dev("dev05@ex.com", "Dev Five")
        self.p = prop("m05-p")
        self.q = prop("m05-q", total_value=Decimal("2500000"))     # a property's units follow its value / price
        for x in (self.p, self.q):
            x.developer_account = self.dev
            x.save(update_fields=["developer_account"])
        self.a, self.b = investor("m05a@ex.com"), investor("m05b@ex.com")
        _buy(self.a, self.p, 10)
        _buy(self.a, self.q, 4)                     # the same investor in two of its properties: counted once
        _buy(self.b, self.p, 6)
        _buy(self.b, self.p, 3, method="secondary_market")    # a resale: not a sale of the offering
        _buy(self.b, self.p, 2, status="pending")             # not completed
        t = investor("m05t@ex.com")
        t.is_test = True
        t.save(update_fields=["is_test"])
        _buy(t, self.p, 5)                          # a test account: never a sale

    def _row(self, ds, pk, **params):
        rows = ds_base.query(ds_base.get(ds), {"page_size": 200, "include_test": True, **params}, self.gm)["rows"]
        return next(r for r in rows if r["_id"] == str(pk))

    def test_developer_reads_like_the_property_register(self):
        d = self._row("developers", self.dev.pk, columns=["ref", "supply", "units_sold", "remaining", "investors",
                                                          "sales", "collected_upfront"])
        supply = self.p.token_supply + self.q.token_supply
        self.assertNotEqual(self.p.token_supply, self.q.token_supply)
        # sold: a's 10 + 4 and b's 6 (not the resale, the pending one or the test account's 5);
        # remaining: what is left to sell — the test account's 5 units are out of the offering too
        self.assertEqual((d["supply"], d["units_sold"], d["remaining"], d["investors"]), (supply, 20, supply - 25, 2))
        # the test account's 5 units are shown, so offered = sold + held by test accounts + remaining on screen
        t = self._row("developers", self.dev.pk, columns=["ref", "test_units"])
        self.assertEqual(t["test_units"], 5)
        self.assertEqual(d["units_sold"] + t["test_units"] + d["remaining"], d["supply"])
        self.assertEqual(Decimal(str(d["sales"])), Decimal("2000"))
        self.assertEqual(Decimal(str(d["collected_upfront"])), Decimal("2000"))
        # the register, property by property, adds up to the same
        regs = [self._row("properties", x.pk, columns=["ref", "supply", "sold", "test_units", "remaining", "sales"])
                for x in (self.p, self.q)]
        self.assertEqual(sum(r["supply"] for r in regs), d["supply"])
        self.assertEqual(sum(r["sold"] for r in regs), d["units_sold"])
        self.assertEqual(sum(r["remaining"] for r in regs), d["remaining"])
        self.assertEqual(sum(Decimal(str(r["sales"])) for r in regs), Decimal(str(d["sales"])))
        self.assertEqual(sum(r["supply"] - r["sold"] - r["test_units"] - r["remaining"] for r in regs), 0)

    def test_unique_investors_open_exactly_those_investors(self):
        d = self._row("developers", self.dev.pk, columns=["ref", "investors"])
        drill = d["_drills"]["investors"]
        self.assertEqual(drill["dataset"], "investors")
        res = ds_base.query(ds_base.get("investors"), {"page_size": 50, **drill["params"]}, self.gm)
        self.assertEqual({r["_id"] for r in res["rows"]}, {str(self.a.pk), str(self.b.pk)})
        self.assertEqual(res["pins"][0]["en"], "Bought from the properties of")
        self.assertEqual(res["pins"][0]["value_en"], "Dev Five")

    def test_a_jointly_owned_property_is_never_added_up_across_owners(self):
        o1 = OwnerProfile.objects.create(user=investor("m05o1@ex.com"), contact_name="O1", email="m05o1@ex.com",
                                         status="approved")
        o2 = OwnerProfile.objects.create(user=investor("m05o2@ex.com"), contact_name="O2", email="m05o2@ex.com",
                                         status="approved")
        PropertyOwnerLink.objects.create(property=self.p, owner=o1, share_percent=Decimal("60"))
        PropertyOwnerLink.objects.create(property=self.p, owner=o2, share_percent=Decimal("40"))
        res = ds_base.query(ds_base.get("owners"), {"page_size": 50, "include_test": True,
                                                    "columns": ["ref", "supply", "units_sold", "sales", "credited", "investors"]},
                            self.gm)
        rows = {r["_id"]: r for r in res["rows"]}
        for o in (o1, o2):                                      # each sees its property in full
            self.assertEqual((rows[str(o.pk)]["supply"], rows[str(o.pk)]["units_sold"]), (self.p.token_supply, 16))
        for k in ("supply", "units_sold", "sales"):             # but 2 × the same property is never a total
            self.assertNotIn(k, res["totals"])
        self.assertIn("credited", res["totals"])                # each owner's own money still adds up
        investors = rows[str(o1.pk)]["_drills"]["investors"]
        ids = {r["_id"] for r in ds_base.query(ds_base.get("investors"), {"page_size": 50, **investors["params"]},
                                               self.gm)["rows"]}
        self.assertEqual(ids, {str(self.a.pk), str(self.b.pk)})


class ProjectDeveloperTests(TestCase):
    def setUp(self):
        self.ops = staff("ops05@ex.com", "general_manager")
        self.c = APIClient()
        self.c.force_authenticate(self.ops)
        self.d1, self.d2 = _dev("d1@ex.com", "Dev One"), _dev("d2@ex.com", "Dev Two")

    def _project(self, dev=None):
        r = self.c.post("/api/control/projects/", {"name": "P05", **({"developer": str(dev.pk)} if dev else {})},
                        format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()["id"]

    def test_a_property_takes_its_projects_developer(self):
        pid = self._project(self.d1)
        p = prop("m05-link")
        r = self.c.patch(f"/api/control/property-links/{p.slug}/", {"project": pid}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        p.refresh_from_db()
        self.assertEqual(p.developer_account_id, self.d1.pk)
        # it shows under that developer's projects and properties
        g = grant_for(self.ops)
        row = ds_base.query(ds_base.get("developers"), {"page_size": 50, "include_test": True,
                                                        "columns": ["ref", "projects", "properties"]}, g)["rows"]
        mine = next(x for x in row if x["_id"] == str(self.d1.pk))
        self.assertEqual((mine["projects"], mine["properties"]), (1, 1))

    def test_two_different_developers_for_one_property_are_refused(self):
        pid = self._project(self.d1)
        p = prop("m05-other")
        p.developer_account = self.d2
        p.save(update_fields=["developer_account"])
        r = self.c.patch(f"/api/control/property-links/{p.slug}/", {"project": pid}, format="json")
        self.assertEqual(r.status_code, 400)
        p.refresh_from_db()
        self.assertIsNone(p.project_id)                          # nothing changed
        # nor can the property's developer be changed away from its project's
        q = prop("m05-in")
        self.c.patch(f"/api/control/property-links/{q.slug}/", {"project": pid}, format="json")
        r = self.c.patch(f"/api/control/property-links/{q.slug}/", {"developer_account": str(self.d2.pk)},
                         format="json")
        self.assertEqual(r.status_code, 400)
        r = self.c.patch(f"/api/control/property-links/{q.slug}/", {"developer_account": None}, format="json")
        self.assertEqual(r.status_code, 400)
        # moving it out of the project and choosing another developer together is fine
        r = self.c.patch(f"/api/control/property-links/{q.slug}/", {"project": None, "developer_account":
                                                                    str(self.d2.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

    def test_setting_a_projects_developer(self):
        pid = self._project()                                    # no developer yet
        p, q = prop("m05-a"), prop("m05-b")
        for x in (p, q):
            self.c.patch(f"/api/control/property-links/{x.slug}/", {"project": pid}, format="json")
        q.developer_account = self.d2
        q.save(update_fields=["developer_account"])
        r = self.c.patch(f"/api/control/projects/{pid}/", {"developer": str(self.d1.pk)}, format="json")
        self.assertEqual(r.status_code, 400)                     # one of its properties is Dev Two's
        self.assertIsNone(Project.objects.get(pk=pid).developer_id)
        q.developer_account = None
        q.save(update_fields=["developer_account"])
        r = self.c.patch(f"/api/control/projects/{pid}/", {"developer": str(self.d1.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        for x in (p, q):                                         # its properties take the developer
            x.refresh_from_db()
            self.assertEqual(x.developer_account_id, self.d1.pk)
        # the project card names its properties in both languages and links them by id (a slug is no record id)
        p.name_ar = "العقار أ"
        p.save(update_fields=["name_ar"])
        card = next(x for x in self.c.get("/api/control/projects/").json() if x["id"] == pid)
        self.assertEqual({x["id"]: x["name_ar"] for x in card["properties"]}[str(p.pk)], "العقار أ")

    def test_quality_check_finds_older_mismatches(self):
        proj = Project.objects.create(name="Old", developer=self.d1)
        ok, empty, other = prop("m05-ok"), prop("m05-empty"), prop("m05-x")
        for x, dev in ((ok, self.d1), (empty, None), (other, self.d2)):
            x.project = proj
            x.developer_account = dev
            x.save(update_fields=["project", "developer_account"])
        prop("m05-free")                                         # no project: not this check's business
        g = grant_for(self.ops)
        ds = ds_base.get("properties")
        ids = {r["_id"] for r in ds_base.query(ds, {"page_size": 50, "include_test": True,
                                                    "dq": "property_project_developer"}, g)["rows"]}
        self.assertEqual(ids, {str(empty.pk), str(other.pk)})
        check = next(c for c in quality.run(g, include_test=True) if c["code"] == "property_project_developer")
        self.assertEqual(check["failing"], 2)


class ListingTypeTests(TestCase):
    def test_the_property_type_reads_in_both_languages(self):
        col = ds_base.get("listing_requests").col("type")
        self.assertEqual(col.choices["residential"], ("Residential", "سكني"))
        self.assertEqual(col.choices["mixed"][1], "متعدد الاستخدامات")
        self.assertEqual(col.choices["land"], ("Land", "أرض"))


class WalletBalanceTests(TestCase):
    """No wallet record yet reads $0.00 — for an investor and a developer — never a blank."""

    def test_no_wallet_record_reads_zero(self):
        from apps.wallets.services import credit_user_balance

        gm = grant_for(staff("gmbal@ex.com", "general_manager"))
        empty, funded = _dev("bal0@ex.com", "Bal Zero"), _dev("bal1@ex.com", "Bal One")
        credit_user_balance(funded.user, Decimal("25"), source="test")
        rows = {r["_id"]: r for r in ds_base.query(ds_base.get("developers"), {
            "page_size": 50, "include_test": True, "columns": ["ref", "wallet_balance"]}, gm)["rows"]}
        self.assertEqual(Decimal(str(rows[str(empty.pk)]["wallet_balance"])), Decimal("0"))
        self.assertEqual(Decimal(str(rows[str(funded.pk)]["wallet_balance"])), Decimal("25"))
        inv = investor("bal2@ex.com")
        r = next(x for x in ds_base.query(ds_base.get("investors"), {
            "page_size": 50, "columns": ["ref", "balance", "reserved"]}, gm)["rows"] if x["_id"] == str(inv.pk))
        self.assertEqual((Decimal(str(r["balance"])), Decimal(str(r["reserved"]))), (Decimal("0"), Decimal("0")))
