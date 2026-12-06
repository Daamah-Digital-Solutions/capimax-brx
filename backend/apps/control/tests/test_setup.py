"""Master data (DF-02 / DF-09): projects, property → project / developer / owner accounts (shares
never above 100 %), rent periods collected vs distributed; all audited; role rules."""
import datetime as dt
from decimal import Decimal

from django.test import TestCase
from rest_framework.test import APIClient

from apps.control.datasets import base as ds_base
from apps.control.models import AuditLog, Project, RentPeriod
from apps.control.permissions import grant_for
from apps.developer.models import DeveloperProfile
from apps.distributions.models import Distribution
from apps.owner.models import OwnerProfile

from .helpers import investor, prop, staff


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


class SetupTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("setp")
        cls.ops = staff("ops@ex.com", "operations")
        cls.fin = staff("fin@ex.com", "finance")
        cls.aud = staff("aud@ex.com", "auditor")
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.dev = DeveloperProfile.objects.create(user=investor("dev@ex.com"), company_name="Dev Co",
                                                  contact_name="D", email="dev@ex.com")
        cls.o1 = OwnerProfile.objects.create(user=investor("o1@ex.com"), contact_name="O1", email="o1@ex.com")
        cls.o2 = OwnerProfile.objects.create(user=investor("o2@ex.com"), contact_name="O2", email="o2@ex.com")

    def test_project_and_property_links(self):
        self.assertEqual(client(self.aud).post("/api/control/projects/", {"name": "X"}, format="json").status_code, 403)
        r = client(self.ops).post("/api/control/projects/", {"name": "Marina Phase 1", "country": "UAE",
                                                             "developer": str(self.dev.pk), "completion_percent": 40,
                                                             "total_value_usd": "12000000"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        pid = r.json()["id"]
        self.assertEqual(client(self.ops).post("/api/control/projects/", {"name": "Y", "completion_percent": 140},
                                               format="json").status_code, 400)
        link = client(self.ops).patch(f"/api/control/property-links/{self.p.slug}/",
                                      {"project": pid, "developer_account": str(self.dev.pk)}, format="json")
        self.assertEqual(link.status_code, 200, link.content)
        self.p.refresh_from_db()
        self.assertEqual((str(self.p.project_id), self.p.developer_account_id), (pid, self.dev.pk))
        self.assertTrue(AuditLog.objects.filter(action="update", target_id=str(self.p.pk), meta__note="Linked in the Control Center").exists())
        # the property now shows its project; the data-quality gap closes
        g = grant_for(self.fin)
        row = ds_base.query(ds_base.get("properties"), {"pin": {"slug": self.p.slug}, "columns": ["project", "developer"]}, g)["rows"][0]
        self.assertEqual((row["project"], row["developer"]), ("Marina Phase 1", "Dev Co"))
        self.assertEqual(ds_base.query(ds_base.get("properties"), {"dq": "property_no_project", "pin": {"slug": self.p.slug}}, g)["total"], 0)
        # a project with properties cannot be deleted
        self.assertEqual(client(self.ops).delete(f"/api/control/projects/{pid}/").status_code, 400)

    def test_owner_shares_never_exceed_100(self):
        url = f"/api/control/property-links/{self.p.slug}/owners/"
        self.assertEqual(client(self.ops).post(url, {"owner": str(self.o1.pk), "share_percent": 60}, format="json").status_code, 201)
        self.assertEqual(client(self.ops).post(url, {"owner": str(self.o2.pk), "share_percent": 50}, format="json").status_code, 400)
        self.assertEqual(client(self.ops).post(url, {"owner": str(self.o2.pk), "share_percent": 40}, format="json").status_code, 201)
        # updating an owner's own share does not count it twice
        self.assertEqual(client(self.ops).post(url, {"owner": str(self.o1.pk), "share_percent": 55}, format="json").status_code, 201)
        links = client(self.ops).get(f"/api/control/property-links/{self.p.slug}/").json()["owners"]
        self.assertEqual(sorted(Decimal(x["share_percent"]) for x in links), [Decimal("40"), Decimal("55")])
        lid = next(x["id"] for x in links if x["owner"] == str(self.o2.pk))
        self.assertEqual(client(self.ops).delete(f"{url}?link={lid}").status_code, 204)

    def test_rent_periods_collected_vs_distributed(self):
        self.assertEqual(client(self.cs).post("/api/control/rent-periods/", {}, format="json").status_code, 403)
        body = {"property": self.p.slug, "period_start": "2026-07-01", "period_end": "2026-09-30",
                "rent_collected_usd": "12000", "expenses_usd": "2000", "expected_yield_percent": "8"}
        r = client(self.fin).post("/api/control/rent-periods/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(client(self.fin).post("/api/control/rent-periods/", body, format="json").status_code, 400)  # same dates
        bad = dict(body, period_start="2026-10-01", period_end="2026-09-01")
        self.assertEqual(client(self.fin).post("/api/control/rent-periods/", bad, format="json").status_code, 400)
        other = Distribution.objects.create(property_id="other", property_name="O", pool_amount_usd=Decimal("10"),
                                            pay_date=dt.date(2026, 10, 15))
        mine = Distribution.objects.create(property_id=self.p.slug, property_name=self.p.name,
                                           pool_amount_usd=Decimal("9000"), pay_date=dt.date(2026, 10, 15))
        rid = r.json()["id"]
        self.assertEqual(client(self.fin).patch(f"/api/control/rent-periods/{rid}/", {"distribution": str(other.pk)},
                                                format="json").status_code, 400)
        out = client(self.fin).patch(f"/api/control/rent-periods/{rid}/", {"distribution": str(mine.pk)}, format="json").json()
        self.assertEqual(out["distributed"], "9000.00")
        self.assertEqual(client(self.fin).delete(f"/api/control/rent-periods/{rid}/").status_code, 400)  # linked
        # the rent dataset shows collected, distributed and what remains
        row = ds_base.query(ds_base.get("rent_periods"), {"page_size": 5}, grant_for(self.fin))
        self.assertEqual(row["total"], 1)
        self.assertTrue(RentPeriod.objects.filter(pk=rid, created_by=self.fin).exists())
        self.assertTrue(Project is not None)
