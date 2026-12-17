"""
The registers (client request, Dec 2026): the five acceptance tests of the request, the permissions per
section and action, and the links to the Control Center's lists, KPIs, dashboard, reports, search and
audit log.

  AT-1  a fee — imported or entered — linked to its operation and an expense, counted once
  AT-2  an asset with its subscription, renewal and documents; the alerts before the due date
  AT-3  an expense with several documents, review, approval, part then full payment
  AT-4  a rights record with documents, versions and an owner; the permissions
  AT-5  section reports and the dashboard reconcile with the records; search, filter, download, audit log
"""
from __future__ import annotations

import datetime as dt
import io
import shutil
import tempfile
import zipfile
from decimal import Decimal

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.control import dashboard, kpis, reports
from apps.control.datasets import base as ds_base
from apps.control.models import AuditLog, FxRate, PlatformLedgerEntry, StaffRole
from apps.control.permissions import grant_for
from apps.control.refs import ref
from apps.control.tests.helpers import investor, prop, staff
from apps.investments.models import Investment
from apps.payments.models import Payment

from . import access
from . import services as S
from .models import (ApprovalRule, Expense, Option, Provider, ProviderFee, RegisterAlert, RegisterDocument,
                     RightRecord, TechAsset)

MEDIA = tempfile.mkdtemp(prefix="cc-registers-")
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
EICAR = S.EICAR


def client(user, lang="en"):
    c = APIClient()
    c.force_authenticate(user)
    c.credentials(HTTP_X_CONTROL_LANG=lang)
    return c


def opt(kind, code):
    return str(Option.objects.get(kind=kind, code=code).pk)


def upload(name, raw=PDF):
    return SimpleUploadedFile(name, raw, content_type="application/octet-stream")


def _content(resp):
    return b"".join(resp.streaming_content) if hasattr(resp, "streaming_content") else resp.content


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False, CLAMAV_SOCKET="", CLAMAV_HOST="",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RegistersBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm@reg.test", superuser=True)
        cls.fin = staff("fin@reg.test", "finance")
        cls.fin2 = staff("fin2@reg.test", "finance")
        cls.exe = staff("exe@reg.test", "executive")
        cls.tech = staff("tech@reg.test", "technical")
        cls.rights = staff("rights@reg.test", "rights_review")
        cls.cs = staff("cs@reg.test", "customer_service")
        cls.aud = staff("aud@reg.test", "auditor")
        cls.today = timezone.localdate()
        cls.stripe = Provider.objects.get(name="Stripe")
        cls.sumsub = Provider.objects.get(name="Sumsub")
        # legal entities are entered by the client; two test ones to split across
        cls.ent_a = str(Option.objects.create(kind="legal_entity", code="test_a", name_en="Test entity A").pk)
        cls.ent_b = str(Option.objects.create(kind="legal_entity", code="test_b", name_en="Test entity B").pk)
        cls.tech_cat = opt("expense_category", "technology")
        FxRate.objects.create(currency="EUR", rate_date=cls.today - dt.timedelta(days=60), rate_to_usd=Decimal("1.1"))

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def g(self, user):
        return grant_for(user)

    def expense(self, by=None, **kw):
        data = {"description": "Hosting", "category": self.tech_cat, "amount": "1000", "currency": "USD",
                "legal_entity": self.ent_a, "expense_date": self.today.isoformat()}
        data.update(kw)
        return S.create_expense(data, by or self.fin)


# --------------------------------------------------------------------------- #
# AT-1 — fees
# --------------------------------------------------------------------------- #
class FeeTests(RegistersBase):
    def _payment(self):
        p = prop("regp1")
        u = investor("buyer@reg.test")
        inv = Investment.objects.create(
            user=u, property=p, property_name=p.name, amount_invested=Decimal("500"), token_amount=5,
            token_symbol="BRX1", price_per_token=Decimal("100"), ownership_percentage=Decimal("0.1"),
            payment_method="card", payment_status="completed")
        pay = Payment.objects.create(investment=inv, provider="stripe", stripe_payment_intent_id="pi_reg1",
                                     amount=Decimal("500"), status="succeeded")
        return pay, u, p

    def test_manual_fee_links_the_operation_and_is_never_recorded_twice(self):
        pay, u, p = self._payment()
        c = client(self.fin)
        body = {"provider": str(self.stripe.pk), "occurred_on": self.today.isoformat(), "amount": "14.80",
                "currency": "USD", "gross_amount": "500", "transaction_ref": ref(pay), "source_ref": "txn_1",
                "payment_status": "deducted", "legal_entity": self.ent_a}
        r = c.post("/api/control/registers/fees/", body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        fee = ProviderFee.objects.get(pk=r.json()["id"])
        self.assertEqual(fee.payment_id, pay.pk)
        self.assertEqual((fee.investor_id, fee.property_id), (u.pk, p.pk))
        self.assertEqual(fee.net_amount, Decimal("485.20"))       # gross − fee
        self.assertEqual(fee.total_usd, Decimal("14.80"))
        r2 = c.post("/api/control/registers/fees/", body, format="json")
        self.assertEqual(r2.status_code, 400)
        self.assertIn("already recorded", str(r2.json()))
        self.assertEqual(ProviderFee.objects.count(), 1)
        # gross − fee must equal net
        bad = dict(body, source_ref="txn_2", net_amount="400")
        self.assertEqual(c.post("/api/control/registers/fees/", bad, format="json").status_code, 400)

    def test_file_import_skips_lines_already_recorded_and_reports_errors(self):
        csv = ("provider,service,date,kind,description,amount,tax,currency,reference\n"
               f"Sumsub,Identity verification,{self.today},charge,KYC checks,120,0,USD,inv-1\n"
               f"Stripe,,{self.today},refund,Refund of fee,3,0,USD,re_1\n"
               f"Nobody,,{self.today},charge,x,1,0,USD,n-1\n").encode()
        c = client(self.fin)
        dry = c.post("/api/control/registers/fees/import/", {"file": upload("fees.csv", csv), "dry_run": "true"},
                     format="multipart").json()
        self.assertEqual((dry["created"], len(dry["errors"])), (2, 1))
        self.assertEqual(ProviderFee.objects.count(), 0)
        res = c.post("/api/control/registers/fees/import/", {"file": upload("fees.csv", csv)}, format="multipart").json()
        self.assertEqual(res["created"], 2)
        self.assertEqual(ProviderFee.objects.get(source_ref="re_1").total, Decimal("-3.00"))   # refunds subtract
        again = c.post("/api/control/registers/fees/import/", {"file": upload("fees.csv", csv)}, format="multipart").json()
        self.assertEqual((again["created"], len(again["skipped"])), (0, 2))
        self.assertEqual(ProviderFee.objects.count(), 2)

    def test_fee_booked_as_expense_is_counted_once(self):
        fee = S.save_fee({"provider": str(self.sumsub.pk), "occurred_on": self.today.isoformat(), "amount": "200",
                          "currency": "USD", "invoice_no": "SS-1"}, by=self.fin)
        other = S.save_fee({"provider": str(self.stripe.pk), "occurred_on": self.today.isoformat(), "amount": "50",
                            "currency": "USD"}, by=self.fin)
        r = client(self.fin).post(f"/api/control/registers/fees/{fee.pk}/book-expense/", format="json")
        self.assertEqual(r.status_code, 200, r.content)
        fee.refresh_from_db()
        exp = fee.expense
        self.assertIsNotNone(exp)
        self.assertEqual((exp.total, exp.source), (Decimal("200.00"), "provider_fee"))
        S.submit_expense(exp, self.fin)
        S.approve_expense(exp, self.fin2, self.g(self.fin2))
        period = {"from": self.today.replace(day=1).isoformat(), "to": self.today.isoformat()}
        k41 = kpis.compute(kpis.BY_CODE["K-41"], self.g(self.gm), period)
        k44 = kpis.compute(kpis.BY_CODE["K-44"], self.g(self.gm), period)
        self.assertEqual(Decimal(k41["value"]), Decimal("200"))
        self.assertEqual(Decimal(k44["value"]), Decimal("50"))      # the booked fee is not counted again
        res = S.operating_result(self.today.replace(day=1), self.today)
        self.assertEqual((Decimal(res["expenses_usd"]), Decimal(res["provider_costs_usd"])),
                         (Decimal("200.00"), Decimal("50.00")))
        self.assertEqual(ref(exp), exp.number)
        self.assertEqual(other.expense_id, None)


# --------------------------------------------------------------------------- #
# AT-2 — assets, renewals, alerts
# --------------------------------------------------------------------------- #
class AssetTests(RegistersBase):
    def _asset(self, days=20, **kw):
        data = {"name": "capimaxbrx.com", "category": opt("asset_category", "domain"), "billing_cycle": "annual",
                "cost": "24", "currency": "USD", "renewal_date": (self.today + dt.timedelta(days=days)).isoformat(),
                "follow_up": str(self.tech.pk), "alert_days": [30, 15, 7],
                "secrets_location": "1Password › Infrastructure › Registrar", "start_date": self.today.isoformat()}
        data.update(kw)
        return S.save_asset(data, by=self.tech)

    def test_alerts_before_the_due_date_once_per_reminder_and_closed_by_the_renewal(self):
        a = self._asset(days=20)
        res = S.run_alerts(self.today)
        self.assertEqual(res["raised"], 1)
        al = RegisterAlert.objects.get(record_id=str(a.pk))
        self.assertEqual((al.kind, al.days_before, al.assignee_id), ("renewal", 30, self.tech.pk))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("capimaxbrx.com", mail.outbox[0].subject)
        self.assertEqual(S.run_alerts(self.today)["raised"], 0)                 # never twice
        a.refresh_from_db()
        self.assertEqual(a.status, "due")
        self.assertEqual(S.run_alerts(self.today + dt.timedelta(days=6))["raised"], 1)   # 14 days left → 15
        self.assertEqual(S.run_alerts(self.today + dt.timedelta(days=14))["raised"], 1)  # 6 days left → 7
        self.assertEqual(S.run_alerts(self.today + dt.timedelta(days=21))["raised"], 1)  # overdue
        self.assertTrue(RegisterAlert.objects.filter(record_id=str(a.pk), days_before=-1).exists())
        # the renewal is recorded (with its cost booked as an expense): the asset is active again, alerts closed
        r = client(self.tech).post(f"/api/control/registers/assets/{a.pk}/events/", {
            "kind": "renewed", "new_renewal_date": (self.today + dt.timedelta(days=385)).isoformat(),
            "amount": "24", "currency": "USD", "book_expense": False}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        a.refresh_from_db()
        self.assertEqual(a.status, "active")
        self.assertFalse(RegisterAlert.objects.filter(record_id=str(a.pk), status="open").exists())

    def test_daily_run_claims_the_day_once(self):
        self._asset(days=10)
        self.assertIsNotNone(S.daily_if_due())
        self.assertIsNone(S.daily_if_due())

    def test_secrets_are_never_stored_and_their_location_is_revealed_with_a_log(self):
        with self.assertRaises(Exception):
            self._asset(secrets_location="key sk_live_" + "a" * 24)
        a = self._asset()
        c = client(self.tech)
        d = c.get(f"/api/control/registers/assets/{a.pk}/").json()
        self.assertEqual(d["secrets_location"], "••••")
        d = c.get(f"/api/control/registers/assets/{a.pk}/?reveal=1").json()
        self.assertIn("1Password", d["secrets_location"])
        self.assertTrue(AuditLog.objects.filter(action="view_sensitive", target_id=str(a.pk)).exists())
        # an auditor sees the asset, not where its secrets are
        self.assertEqual(client(self.aud).get(f"/api/control/registers/assets/{a.pk}/?reveal=1").status_code, 403)

    def test_commitments_spread_annual_costs_per_month(self):
        self._asset(cost="120")
        self._asset(name="VPS", cost="40", billing_cycle="monthly")
        com = S.commitments()
        self.assertEqual(Decimal(com["monthly_usd"]), Decimal("50.00"))

    def test_documents_type_checked_scanned_versioned(self):
        a = self._asset()
        c = client(self.tech)
        r = c.post("/api/control/registers/documents/", {"record_type": "asset", "record_id": str(a.pk),
                                                         "doc_type": "invoice", "file": upload("inv.pdf")},
                   format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        first = r.json()["id"]
        bad = c.post("/api/control/registers/documents/", {"record_type": "asset", "record_id": str(a.pk),
                                                           "file": upload("fake.pdf", PNG)}, format="multipart")
        self.assertEqual(bad.status_code, 400)                                   # content ≠ type
        virus = c.post("/api/control/registers/documents/", {"record_type": "asset", "record_id": str(a.pk),
                                                             "file": upload("v.txt", EICAR)}, format="multipart")
        self.assertEqual(virus.status_code, 400)
        self.assertIn("blocked", str(virus.json()))
        v2 = c.post("/api/control/registers/documents/", {"record_type": "asset", "record_id": str(a.pk),
                                                          "replaces": first, "file": upload("inv2.pdf", PDF + b"2")},
                    format="multipart").json()
        self.assertEqual((v2["version"], len(v2["versions"])), (2, 1))
        self.assertFalse(RegisterDocument.objects.get(pk=first).is_current)


# --------------------------------------------------------------------------- #
# AT-3 — expenses
# --------------------------------------------------------------------------- #
class ExpenseTests(RegistersBase):
    def test_expense_documents_review_approval_partial_then_full_payment(self):
        c = client(self.fin)
        r = c.post("/api/control/registers/expenses/", {
            "description": "Cloud hosting — shared", "category": self.tech_cat, "amount": "900", "tax": "100",
            "currency": "USD", "legal_entity": self.ent_a, "due_date": (self.today + dt.timedelta(days=5)).isoformat(),
            "allocation_basis": "By active users",
            "allocations": [{"legal_entity": self.ent_a, "percent": "60"}, {"legal_entity": self.ent_b, "percent": "40"}]},
            format="json")
        self.assertEqual(r.status_code, 201, r.content)
        e = r.json()
        self.assertTrue(e["number"].startswith(f"EXP-{self.today.year}-"))
        self.assertEqual([a["amount"] for a in e["allocations"]], ["600.00", "400.00"])
        for name in ("invoice.pdf", "quote.png"):
            raw = PDF if name.endswith("pdf") else PNG
            up = c.post("/api/control/registers/documents/", {"record_type": "expense", "record_id": e["id"],
                                                              "doc_type": "invoice", "file": upload(name, raw)},
                        format="multipart")
            self.assertEqual(up.status_code, 201, up.content)
        self.assertEqual(len(c.get(f"/api/control/registers/expenses/{e['id']}/").json()["documents"]["items"]), 2)
        self.assertEqual(c.post(f"/api/control/registers/expenses/{e['id']}/submit/", format="json").status_code, 200)
        # the person who entered it cannot approve it
        self.assertEqual(c.post(f"/api/control/registers/expenses/{e['id']}/approve/", format="json").status_code, 403)
        a = client(self.fin2).post(f"/api/control/registers/expenses/{e['id']}/approve/", format="json")
        self.assertEqual(a.status_code, 200, a.content)
        self.assertEqual(a.json()["status"], "approved")
        p1 = c.post(f"/api/control/registers/expenses/{e['id']}/payments/", {
            "amount": "400", "paid_on": self.today.isoformat(), "method": "bank_transfer", "reference": "TRF-1"},
            format="json").json()
        self.assertEqual((p1["status"], p1["remaining"]), ("partly_paid", "600.00"))
        over = c.post(f"/api/control/registers/expenses/{e['id']}/payments/", {
            "amount": "700", "paid_on": self.today.isoformat()}, format="json")
        self.assertEqual(over.status_code, 400)
        p2 = c.post(f"/api/control/registers/expenses/{e['id']}/payments/", {
            "amount": "600", "paid_on": self.today.isoformat(), "reference": "TRF-2"}, format="json").json()
        self.assertEqual((p2["status"], p2["remaining"], p2["paid_date"]), ("paid", "0.00", self.today.isoformat()))
        # a later correction keeps the reason; a changed total goes back for approval
        no_reason = c.patch(f"/api/control/registers/expenses/{e['id']}/", {"notes": "x"}, format="json")
        self.assertEqual(no_reason.status_code, 400)
        fixed = c.patch(f"/api/control/registers/expenses/{e['id']}/", {"notes": "PO 77", "reason": "PO number added"},
                        format="json").json()
        self.assertEqual((fixed["status"], fixed["corrections"][0]["reason"]), ("paid", "PO number added"))
        self.assertEqual([d["action"] for d in fixed["decisions"]], ["submitted", "approved"])

    def test_split_must_add_up_and_name_its_basis(self):
        with self.assertRaises(Exception):
            self.expense(allocations=[{"legal_entity": self.ent_a, "percent": "60"}], allocation_basis="x")
        with self.assertRaises(Exception):
            self.expense(allocations=[{"legal_entity": self.ent_a, "percent": "50"},
                                      {"legal_entity": self.ent_b, "percent": "50"}])     # no basis

    def test_approval_limits_by_role_and_amount(self):
        rule = ApprovalRule.objects.create(min_usd=Decimal("5000"), max_usd=None)
        rule.roles.set([StaffRole.objects.get(code="executive")])
        big = self.expense(amount="8000")
        S.submit_expense(big, self.fin)
        ok, why = S.can_approve(big, self.fin2, self.g(self.fin2))
        self.assertFalse(ok)
        self.assertIn("Executive", why)
        ok, _ = S.can_approve(big, self.exe, self.g(self.exe))
        self.assertTrue(ok)

    def test_foreign_currency_keeps_original_rate_and_date_and_flags_missing_rates(self):
        e = self.expense(amount="100", currency="EUR")
        self.assertEqual((e.total_usd, e.fx_rate), (Decimal("110.00"), Decimal("1.1")))
        self.assertEqual(e.fx_date, self.today - dt.timedelta(days=60))
        no_rate = self.expense(amount="100", currency="GBP")
        self.assertIsNone(no_rate.total_usd)
        S.submit_expense(no_rate, self.fin)
        ok, why = S.can_approve(no_rate, self.fin2, self.g(self.fin2))
        self.assertFalse(ok)
        self.assertIn("exchange rate", why)
        res = S.operating_result(self.today.replace(day=1), self.today)
        self.assertIn(str(no_rate.pk), res["incomplete"]["expenses_not_approved"])

    def test_recurring_expenses_are_created_once_per_period(self):
        S.save_recurring({"description": "Office rent", "category": opt("expense_category", "administrative"),
                          "amount": "500", "currency": "USD", "frequency": "monthly",
                          "next_date": (self.today - dt.timedelta(days=40)).isoformat()}, by=self.fin)
        made = S.generate_recurring(self.today)
        self.assertEqual(len(made), 2)
        self.assertEqual(S.generate_recurring(self.today), [])
        self.assertTrue(all(x.status == "draft" and x.source == "recurring"
                            for x in Expense.objects.filter(number__in=made)))


# --------------------------------------------------------------------------- #
# AT-4 — rights and permissions
# --------------------------------------------------------------------------- #
class RightsTests(RegistersBase):
    def _right(self):
        return client(self.tech).post("/api/control/registers/rights/", {
            "title": "Capimax BRX platform source code", "subject": "source_code", "right_type": "ownership",
            "legal_holder": "Capimax", "repository_url": "https://github.com/example/brx",
            "release_covered": "v1.0", "completion_owner": str(self.tech.pk),
            "required_documents": ["development_contract", "assignment"]}, format="json")

    def test_rights_record_documents_versions_review_and_completeness(self):
        r = self._right()
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.json()["id"]
        self.assertEqual(r.json()["completeness"]["state"], "incomplete")
        c = client(self.tech)
        ids = []
        for t in ("development_contract", "assignment"):
            d = c.post("/api/control/registers/documents/", {"record_type": "right", "record_id": rid, "doc_type": t,
                                                             "file": upload(f"{t}.pdf", PDF + t.encode())},
                       format="multipart")
            self.assertEqual(d.status_code, 201, d.content)
            ids.append(d.json()["id"])
        self.assertEqual(c.post(f"/api/control/registers/documents/{ids[0]}/approve/", format="json").status_code, 403)
        rv = client(self.rights)
        for i in ids:
            self.assertEqual(rv.post(f"/api/control/registers/documents/{i}/approve/", format="json").status_code, 200)
        self.assertEqual(c.get(f"/api/control/registers/rights/{rid}/").json()["completeness"]["state"], "complete")
        # a new version replaces the contract: pending again until approved, the old one kept
        v2 = c.post("/api/control/registers/documents/", {"record_type": "right", "record_id": rid, "replaces": ids[0],
                                                          "file": upload("dev-v2.pdf", PDF + b"v2")},
                    format="multipart").json()
        self.assertEqual((v2["version"], v2["doc_type"], v2["status"]), (2, "development_contract", "pending"))
        self.assertEqual(c.get(f"/api/control/registers/rights/{rid}/").json()["completeness"]["state"], "incomplete")
        # review: the creator cannot, the rights reviewer can
        self.assertEqual(c.post(f"/api/control/registers/rights/{rid}/submit/", format="json").status_code, 200)
        self.assertEqual(c.post(f"/api/control/registers/rights/{rid}/approve/", format="json").status_code, 403)
        ok = rv.post(f"/api/control/registers/rights/{rid}/approve/", format="json")
        self.assertEqual((ok.status_code, ok.json()["status"]), (200, "approved"))

    def test_permissions_view_preview_download_per_section(self):
        rid = self._right().json()["id"]
        d = client(self.tech).post("/api/control/registers/documents/", {
            "record_type": "right", "record_id": rid, "doc_type": "assignment", "file": upload("a.pdf")},
            format="multipart").json()
        # customer service has no access to the registers at all
        self.assertEqual(client(self.cs).get(f"/api/control/registers/rights/{rid}/").status_code, 403)
        self.assertFalse(ds_base.allowed(ds_base.get("rights"), self.g(self.cs)))
        self.assertEqual(ds_base.query(ds_base.get("rights"), {}, self.g(self.cs))["total"], 0)
        # the auditor views and previews, never downloads
        aud = client(self.aud)
        self.assertEqual(aud.get(f"/api/control/registers/rights/{rid}/").status_code, 200)
        self.assertEqual(aud.get(f"/api/control/registers/documents/{d['id']}/preview/").status_code, 200)
        self.assertEqual(aud.get(f"/api/control/registers/documents/{d['id']}/download/").status_code, 403)
        self.assertTrue(AuditLog.objects.filter(action="view_document", target_id=d["id"]).exists())
        dl = client(self.gm).get(f"/api/control/registers/documents/{d['id']}/download/")
        self.assertEqual(_content(dl), PDF)
        self.assertTrue(AuditLog.objects.filter(action="download_document", target_id=d["id"]).exists())
        # a pack of the chosen records' documents (download right), each file logged
        pack = client(self.gm).post("/api/control/registers/rights/pack/", {"ids": [rid]}, format="json")
        self.assertEqual(pack.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(pack.content)).namelist()
        self.assertIn("index.csv", names)
        self.assertEqual(len(names), 2)
        # the general manager changes a role's register matrix; nobody else can
        self.assertEqual(client(self.fin).put("/api/control/registers/permissions/",
                                              {"role": "auditor", "matrix": {}}, format="json").status_code, 403)
        r = client(self.gm).put("/api/control/registers/permissions/", {
            "role": "auditor", "matrix": {"rights": ["download"]}}, format="json")
        self.assertEqual(r.json()["matrix"]["rights"], ["view", "download"])
        self.assertEqual(r.json()["matrix"]["fees"], [])
        self.assertEqual(client(self.aud).get(f"/api/control/registers/documents/{d['id']}/download/").status_code, 200)

    def test_matrix_defaults(self):
        self.assertEqual(access.matrix_for_role(StaffRole.objects.get(code="customer_service")),
                         {s: [] for s in access.SECTIONS})
        self.assertIn("approve", access.matrix_for_role(StaffRole.objects.get(code="rights_review"))["rights"])
        self.assertEqual(StaffRole.objects.filter(is_builtin=True).count(), 8)


# --------------------------------------------------------------------------- #
# AT-5 — reports, dashboard, search, exports and the audit log
# --------------------------------------------------------------------------- #
class ReconcileTests(RegistersBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        t = cls.today
        PlatformLedgerEntry.objects.create(book="revenue", category="purchase_fee", amount_usd=Decimal("1000"),
                                           occurred_at=timezone.now(), source_type="test", source_id="1")
        e1 = S.create_expense({"description": "Server", "category": opt("expense_category", "technology"),
                               "amount": "300", "legal_entity": cls.ent_a, "expense_date": t.isoformat()}, cls.fin)
        e2 = S.create_expense({"description": "Ads", "category": opt("expense_category", "marketing"),
                               "amount": "100", "currency": "EUR", "legal_entity": cls.ent_b,
                               "expense_date": t.isoformat()}, cls.fin)
        for e in (e1, e2):
            S.submit_expense(e, cls.fin)
            S.approve_expense(e, cls.fin2, grant_for(cls.fin2))
        S.record_payment(e1, {"amount": "100", "paid_on": t.isoformat()}, cls.fin)
        S.create_expense({"description": "Draft", "category": opt("expense_category", "legal"), "amount": "999",
                          "expense_date": t.isoformat()}, cls.fin)
        S.save_fee({"provider": str(cls.stripe.pk), "occurred_on": t.isoformat(), "amount": "40", "source_ref": "a"},
                   by=cls.fin)
        S.save_asset({"name": "VPS", "billing_cycle": "monthly", "cost": "30", "start_date": t.isoformat(),
                      "renewal_date": (t + dt.timedelta(days=10)).isoformat()}, by=cls.tech)
        cls.e1, cls.e2 = e1, e2

    def test_dashboard_and_operating_result_reconcile_with_the_records(self):
        period = {"from": self.today.replace(day=1).isoformat(), "to": self.today.isoformat()}
        out = dashboard.build("costs", self.g(self.gm), period)
        k = {x["code"]: x for x in out["kpis"]}
        self.assertEqual(Decimal(k["K-41"]["value"]), Decimal("410.00"))       # 300 + 100 EUR × 1.1
        self.assertEqual(Decimal(k["K-42"]["value"]), Decimal("100.00"))
        self.assertEqual(Decimal(k["K-43"]["value"]), Decimal("310.00"))       # 200 + 110
        self.assertEqual(Decimal(k["K-44"]["value"]), Decimal("40.00"))
        self.assertEqual(Decimal(k["K-45"]["value"]), Decimal("30.00"))
        self.assertEqual(Decimal(k["K-46"]["value"]), Decimal("1"))
        op = out["operating"]
        self.assertEqual(Decimal(op["result_usd"]), Decimal("550.00"))          # 1000 − 410 − 40
        self.assertEqual(len(op["incomplete"]["expenses_not_approved"]), 1)     # the draft, flagged not counted
        self.assertFalse(op["definition"]["approved"])
        # the drill-down of a KPI opens exactly the records it adds up
        rows = ds_base.query(ds_base.get("expenses"), dict(k["K-41"]["drill"]["params"], columns=["total_usd"]),
                             self.g(self.gm))
        self.assertEqual(sum(Decimal(r["total_usd"]) for r in rows["rows"]), Decimal("410.00"))
        # a role without the registers sees no figure (not a zero)
        cs = {x["code"]: x for x in dashboard.build("costs", self.g(self.cs), period)["kpis"]}
        self.assertTrue(cs["K-41"]["restricted"])
        self.assertIsNone(dashboard.build("costs", self.g(self.cs), period)["operating"])

    def test_section_reports_build_in_every_format_and_language(self):
        period = {"from": self.today.replace(day=1).isoformat(), "to": self.today.isoformat()}
        for code in ("R-61", "R-62", "R-63", "R-64", "R-65"):
            r = reports.BY_CODE[code]
            out = reports.run(r, self.g(self.gm), period)
            self.assertTrue(out["sections"], code)
            for fmt in ("pdf", "xlsx", "csv"):
                for lang in ("en", "ar"):
                    data, name, _n = reports.build_report_file(r, self.gm, fmt, lang, period)
                    self.assertTrue(data, f"{code} {fmt} {lang}")
        r62 = reports.run(reports.BY_CODE["R-62"], self.g(self.gm), period)
        by_cat = r62["sections"][0]
        total = sum(Decimal(str(g["v"])) for g in by_cat["groups"]) if "groups" in by_cat else None
        if total is not None:
            self.assertEqual(total, Decimal("410.00"))
        self.assertFalse(reports.report_allowed(reports.BY_CODE["R-62"], self.g(self.cs)))

    def test_search_filter_and_export_with_the_audit_log(self):
        c = client(self.gm)
        hits = c.get("/api/control/search/", {"q": self.e1.number}).json()["results"]
        self.assertIn("expenses", [h["dataset"] for h in hits])
        self.assertNotIn("expenses", [h["dataset"] for h in client(self.cs).get(
            "/api/control/search/", {"q": self.e1.number}).json()["results"]])
        rows = ds_base.query(ds_base.get("expense_shares"), {"filters": {"legal_entity": self.ent_b}},
                             self.g(self.gm))["rows"]
        self.assertEqual(len(rows), 1)
        from apps.control import jobs

        r = c.post("/api/control/datasets/expenses/export/", {"format": "csv", "params": {}}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        jobs.run_pending()
        f = c.get(f"/api/control/jobs/{r.json()['id']}/download/")
        self.assertEqual(f.status_code, 200)
        self.assertIn(self.e1.number.encode(), _content(f))
        self.assertTrue(AuditLog.objects.filter(action="export").exists())
        # every change to a register record is in the audit trail
        self.assertTrue(AuditLog.objects.filter(target_type="registers.expense", target_id=str(self.e1.pk)).exists())

    def test_arabic_lists_and_dictionary(self):
        from apps.control import dictionary_text

        token = ds_base.LANG.set("ar")
        try:
            rows = ds_base.query(ds_base.get("expenses"), {"columns": ["category", "status"]}, self.g(self.gm))["rows"]
            self.assertIn("تقنية", [r["category"] for r in rows])
        finally:
            ds_base.LANG.reset(token)
        for key, ds in ds_base.REGISTRY.items():
            if ds.module not in ("M17", "M18", "M19", "M20"):
                continue
            self.assertIsNotNone(dictionary_text.dataset_text(key), key)
            for c in ds.columns:
                t = c.description_en or dictionary_text.field_text(key, c.key)
                self.assertTrue(t, f"{key}.{c.key}")
        from apps.control.dictionary_text import registers as text

        for k in text.SPECIFIC:
            ds_key, col = k.split(".", 1)
            self.assertIsNotNone(ds_base.get(ds_key).col(col), f"stale dictionary entry {k}")


class MessagesArTests(TestCase):
    """Every message the registers raise reads in Arabic for an Arabic reader."""

    def test_every_literal_message_has_arabic(self):
        import pathlib
        import re

        from apps.control.messages_ar import translate

        root = pathlib.Path(__file__).resolve().parent
        missing = []
        rx = re.compile(r'(?:bad|PermissionDenied|NotFound)\(\s*("(?:[^"\\]|\\.)*"(?:\s*\n\s*"(?:[^"\\]|\\.)*")*)')
        for name in ("services.py", "api.py"):
            src = (root / name).read_text(encoding="utf-8")
            for m in rx.finditer(src):
                text = "".join(re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(1)))
                if translate(text) == text:
                    missing.append(text)
        self.assertEqual(missing, [])

    def test_built_messages_have_arabic(self):
        from apps.control.messages_ar import translate

        for text in ("Enter the provider name.", "Keep it under 255 characters.",
                     "Part 2: enter a percentage or an amount.", "The parts add up to 90 % — they must add up to 100 %.",
                     "The parts add up to 90.00 USD — they must add up to the expense total (100.00 USD).",
                     "Your role has no 'Approve' permission in Expenses & documents.",
                     "No exchange rate for GBP on or before 2026-12-01 — add one in Exchange rates so the approval "
                     "limit can be applied.", "Only 40.00 USD remains to be paid.",
                     "This fee is already recorded (FEE-1) — the same source reference is never counted twice."):
            self.assertNotEqual(translate(text), text, text)


# --------------------------------------------------------------------------- #
# The independent review's findings, each held by a test
# --------------------------------------------------------------------------- #
class ReviewFixTests(RegistersBase):
    def test_where_secrets_are_kept_is_never_in_a_list_or_the_audit_trail(self):
        a = S.save_asset({"name": "db", "secrets_location": "Vault Ops/db-root", "secrets_access": "CTO only"},
                         by=self.tech)
        ds = ds_base.get("tech_assets")
        self.assertIsNone(ds.col("secrets_location"))
        self.assertIsNone(ds.col("secrets_access"))
        from apps.control import audit

        self.assertTrue(audit.is_sensitive("secrets_location") and audit.is_sensitive("secrets_access"))
        rows = ds_base.query(ds, {"columns": [c.key for c in ds.columns]}, self.g(self.aud))["rows"]
        self.assertNotIn("Vault Ops", str(rows))
        self.assertEqual(a.secrets_location, "Vault Ops/db-root")

    def test_a_correction_of_what_was_approved_sends_it_back_for_approval(self):
        e = self.expense(amount="100")
        S.submit_expense(e, self.fin)
        S.approve_expense(e, self.gm, self.g(self.gm))
        e.refresh_from_db()
        S.update_expense(e, {"payee": "Someone else"}, self.fin, reason="typo")
        e.refresh_from_db()
        self.assertEqual(e.status, "in_review")
        # a note alone stays approved
        S.approve_expense(e, self.gm, self.g(self.gm))
        S.update_expense(e, {"notes": "PO 17"}, self.fin, reason="add PO")
        e.refresh_from_db()
        self.assertEqual(e.status, "approved")

    def test_whoever_changed_an_expense_under_review_cannot_approve_it(self):
        e = self.expense(amount="100")
        S.submit_expense(e, self.fin)
        S.update_expense(e, {"amount": "9000"}, self.fin2)
        e.refresh_from_db()
        ok, why = S.can_approve(e, self.fin2, self.g(self.fin2))
        self.assertFalse(ok)
        self.assertIn("cannot approve", why)
        self.assertTrue(S.can_approve(e, self.gm, self.g(self.gm))[0])

    def test_retyping_an_approved_document_needs_a_new_review(self):
        rid = client(self.tech).post("/api/control/registers/rights/", {
            "title": "Code", "subject": "source_code", "right_type": "ownership",
            "required_documents": ["assignment"]}, format="json").json()["id"]
        d = client(self.tech).post("/api/control/registers/documents/", {
            "record_type": "right", "record_id": rid, "doc_type": "other", "file": upload("x.pdf")},
            format="multipart").json()
        client(self.rights).post(f"/api/control/registers/documents/{d['id']}/approve/", format="json")
        r = client(self.tech).patch(f"/api/control/registers/documents/{d['id']}/", {"doc_type": "assignment"},
                                    format="json")
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(S.completeness(RightRecord.objects.get(pk=rid))["state"], "incomplete")

    def test_a_fee_booked_into_a_cancelled_expense_counts_again(self):
        fee = S.save_fee({"provider": str(self.sumsub.pk), "occurred_on": self.today.isoformat(), "amount": "80",
                          "currency": "USD"}, by=self.fin)
        exp = S.fee_as_expense(fee, self.fin)
        S.cancel_expense(exp, self.fin, self.g(self.fin), "duplicate")
        fee.refresh_from_db()
        self.assertIsNone(fee.expense_id)
        res = S.operating_result(self.today.replace(day=1), self.today)
        self.assertEqual(Decimal(res["provider_costs_usd"]), Decimal("80.00"))
        # a fee is linked to an expense only by booking it
        S.save_fee({"expense": str(exp.pk)}, fee, by=self.fin)
        fee.refresh_from_db()
        self.assertIsNone(fee.expense_id)

    def test_search_by_reference_never_shows_a_register_document_to_a_role_without_the_register(self):
        e = self.expense()
        d = S.add_document("expense", str(e.pk), upload("inv.pdf"), {"doc_type": "invoice", "title": "Secret"},
                           self.fin)
        r = client(self.cs).get("/api/control/search/", {"q": ref(d)}).json()
        self.assertEqual(r["exact"], [])
        r = client(self.gm).get("/api/control/search/", {"q": ref(d)}).json()
        self.assertEqual(len(r["exact"]), 1)

    def test_an_incomplete_rights_file_is_alerted_again_after_its_alert_was_closed(self):
        r = S.save_right({"title": "Brand", "subject": "source_code", "right_type": "ownership",
                          "required_documents": ["registration"], "completion_owner": str(self.tech.pk)},
                         by=self.tech)
        S.run_alerts(self.today)
        al = RegisterAlert.objects.get(record_id=str(r.pk), kind="incomplete")
        al.status = "done"
        al.save()
        S.run_alerts(self.today)
        self.assertEqual(RegisterAlert.objects.filter(record_id=str(r.pk), kind="incomplete", status="open").count(), 1)

    def test_a_failed_daily_run_is_retried(self):
        from unittest import mock

        from .models import RegisterSettings

        with mock.patch.object(S, "daily", side_effect=RuntimeError("boom")):
            self.assertIsNone(S.daily_if_due())
        self.assertNotEqual(RegisterSettings.get().last_daily_run, self.today)
        self.assertIsNotNone(S.daily_if_due())

    def test_operating_result_needs_the_fees_register_too(self):
        role = StaffRole.objects.get(code="executive")
        m = access.matrix_for_role(role)
        m["fees"] = []
        role.register_permissions = m
        role.save()
        r = client(self.exe).get("/api/control/registers/operating-result/")
        self.assertEqual(r.status_code, 403)
