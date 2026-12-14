"""G — general commitments (proposal §01–§03): answers on request — counts of investors, properties,
brokers and liquidity providers by status, country and period, from the same lists."""
from django.test import TestCase

from apps.broker.models import BrokerProfile
from apps.control.datasets import base as ds_base
from apps.control.permissions import grant_for
from apps.core.models import Profile

from .helpers import investor, staff


class CountsOnRequestTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gmg@ex.com", superuser=True)
        for i, country in enumerate(("UAE", "UAE", "Egypt")):
            u = investor(f"brk{i}@ex.com")
            Profile.objects.update_or_create(user=u, defaults={"country": country})
            BrokerProfile.objects.create(user=u, contact_name=f"B{i}", email=u.email,
                                         status="approved" if i < 2 else "pending")

    def _groups(self, ds, by, params=None):
        res = ds_base.group(ds_base.get(ds), dict(params or {}, group_by=by), grant_for(self.gm))
        return {tuple(g[k] for k in by): g["m0"] for g in res["groups"]}

    def test_brokers_are_counted_by_country_and_status(self):
        self.assertEqual(self._groups("brokers", ["residence"]), {("UAE",): 2, ("Egypt",): 1})
        self.assertEqual(self._groups("brokers", ["status", "residence"]),
                         {("approved", "UAE"): 2, ("pending", "Egypt"): 1})
        self.assertEqual(self._groups("brokers", ["status"], {"filters": {"residence": "uae"}}), {("approved",): 2})

    def test_every_party_list_answers_by_status_country_and_period(self):
        keys = {ds: {c.key for c in ds_base.get(ds).columns} for ds in ("investors", "properties", "brokers", "lps")}
        self.assertTrue({"kyc", "account_status", "residence"} <= keys["investors"])
        self.assertTrue({"offering", "construction", "published", "country"} <= keys["properties"])
        self.assertTrue({"status", "residence"} <= keys["brokers"])
        self.assertTrue({"status", "country"} <= keys["lps"])
        for ds in ("investors", "properties", "brokers", "lps"):
            self.assertTrue(ds_base.get(ds).date_field, ds)          # each counts by period
            self._groups(ds, ["period:month"])
