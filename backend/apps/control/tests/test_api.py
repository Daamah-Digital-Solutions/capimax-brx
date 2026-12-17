"""Control Center API (/api/control/): access, role masking end-to-end over HTTP, search,
exports & downloads, record profiles, maker–checker approvals, roles, exceptions, documents."""
import shutil
import tempfile
from decimal import Decimal

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.control import jobs, refs
from apps.control.models import (ApprovalRequest, ArchivedDocument, AuditLog, ControlJob, ReconException,
                                 StaffRole, StaffRoleAssignment)
from apps.investments.models import Investment
from apps.wallets.services import credit_user_balance

from .helpers import balance, investor, prop, staff

MEDIA = tempfile.mkdtemp(prefix="cc-api-")


def _purchase(p, u, amount):
    return Investment.objects.create(
        user=u, property=p, property_name=p.name, amount_invested=Decimal(amount),
        token_amount=int(Decimal(amount) / 100), token_symbol="BRX1", price_per_token=Decimal("100"),
        ownership_percentage=Decimal("0.1"), payment_method="card", payment_status="completed")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@override_settings(MEDIA_ROOT=MEDIA)
class ControlApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p = prop("apip")
        cls.alice = investor("alice@ex.com")
        cls.bob = investor("bob@ex.com")
        cls.inv = _purchase(cls.p, cls.alice, "1000")
        _purchase(cls.p, cls.bob, "300")
        credit_user_balance(cls.alice, 500, source="test")
        cls.gm = staff("gm@ex.com", superuser=True)
        cls.fin = staff("fin@ex.com", "finance")
        cls.cs = staff("cs@ex.com", "customer_service")
        cls.dd = staff("dd@ex.com", "external_dd")
        cls.exe = staff("exe@ex.com", "executive")
        cls.aud = staff("aud@ex.com", "auditor")
        cls.norole = staff("norole@ex.com")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    # ------------------------------------------------------------------ access
    def test_only_staff_with_a_role_get_in(self):
        self.assertEqual(APIClient().get("/api/control/me/").status_code, 401)
        self.assertEqual(client(self.alice).get("/api/control/me/").status_code, 403)
        self.assertEqual(client(self.norole).get("/api/control/me/").status_code, 403)
        r = client(self.fin).get("/api/control/me/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["grant"]["role"], "finance")
        self.assertEqual(len(r.json()["modules"]), 20)   # the proposal's 16 + the registers M17–M20
        # A deactivated assignment loses access at once.
        StaffRoleAssignment.objects.filter(user=self.fin).update(is_active=False)
        self.assertEqual(client(self.fin).get("/api/control/me/").status_code, 403)

    # ------------------------------------------------------------------ datasets
    def test_dataset_query_masks_over_http(self):
        r = client(self.dd).post("/api/control/datasets/purchases/query/", {"columns": ["investor", "value"]},
                                 format="json")
        self.assertEqual(r.status_code, 200)
        for row in r.json()["rows"]:
            self.assertIsNone(row["value"])
            self.assertNotIn("@ex.com", row["investor"])
        self.assertEqual(Decimal(str(r.json()["totals"]["value"])), Decimal("1300.00"))
        r = client(self.cs).post("/api/control/datasets/purchases/query/", {"columns": ["investor", "value"]},
                                 format="json")
        self.assertEqual(r.json()["columns"], ["investor"])
        self.assertEqual(client(self.gm).get("/api/control/datasets/nope/").status_code, 404)

    def test_masked_role_cannot_sort_or_search_by_what_it_cannot_see(self):
        # Sorting by a masked amount would reveal the ranking → ignored (default order).
        gm = client(self.dd).post("/api/control/datasets/purchases/query/",
                                  {"columns": ["ref"]}, format="json").json()["rows"]
        dd = client(self.dd).post("/api/control/datasets/purchases/query/",
                                  {"columns": ["ref"], "sort": "value"}, format="json").json()["rows"]
        self.assertEqual([r["ref"] for r in gm], [r["ref"] for r in dd])
        # Typing someone's e-mail must not reveal that they exist.
        r = client(self.dd).post("/api/control/datasets/purchases/query/", {"q": "alice@"}, format="json")
        self.assertEqual(r.json()["total"], 0)
        r = client(self.gm).post("/api/control/datasets/purchases/query/", {"q": "alice@"}, format="json")
        self.assertEqual(r.json()["total"], 1)

    def test_unified_search_by_text_and_reference(self):
        res = client(self.gm).get("/api/control/search/?q=alice@ex").json()
        sets = {r["dataset"] for r in res["results"]}
        self.assertTrue({"investors", "purchases"} <= sets)
        ref = refs.ref(self.inv)
        res = client(self.gm).get(f"/api/control/search/?q={ref}").json()
        self.assertEqual([h["ref"] for h in res["exact"]], [ref])
        self.assertEqual(res["exact"][0]["entity"], "investment")
        res = client(self.dd).get("/api/control/search/?q=alice@ex").json()
        self.assertEqual(res["results"], [])

    # ------------------------------------------------------------------ exports
    def test_export_job_download_only_by_requester_and_audited(self):
        self.assertEqual(client(self.cs).post("/api/control/datasets/purchases/export/",
                                              {"format": "csv"}, format="json").status_code, 403)
        r = client(self.gm).post("/api/control/datasets/purchases/export/",
                                 {"format": "csv", "columns": ["ref", "investor", "value"]}, format="json")
        self.assertEqual(r.status_code, 201)
        jid = r.json()["id"]
        jobs.run_job(jid)
        job = ControlJob.objects.get(pk=jid)
        self.assertEqual((job.status, job.row_count), (ControlJob.Status.DONE, 2))
        listed = client(self.gm).get("/api/control/jobs/").json()
        self.assertIn(jid, [j["id"] for j in listed])
        self.assertNotIn(jid, [j["id"] for j in client(self.fin).get("/api/control/jobs/").json()])
        self.assertEqual(client(self.fin).get(f"/api/control/jobs/{jid}/download/").status_code, 404)
        d = client(self.gm).get(f"/api/control/jobs/{jid}/download/")
        self.assertEqual(d.status_code, 200)
        content = b"".join(d.streaming_content).decode("utf-8-sig")
        self.assertIn("alice@ex.com", content)
        self.assertTrue(AuditLog.objects.filter(action="export", target_id=jid, meta__download=True).exists())

    def test_masked_export_never_contains_identities(self):
        r = client(self.dd).post("/api/control/datasets/purchases/export/",
                                 {"format": "csv", "columns": ["investor", "value"]}, format="json")
        self.assertEqual(r.status_code, 201)
        jobs.run_job(r.json()["id"])
        d = client(self.dd).get(f"/api/control/jobs/{r.json()['id']}/download/")
        content = b"".join(d.streaming_content).decode("utf-8-sig")
        self.assertNotIn("alice@ex.com", content)
        self.assertIn("1300", content.replace(",", ""))   # the total is still there

    # ------------------------------------------------------------------ profiles
    def test_investor_profile_sections_and_sensitive_view_audit(self):
        r = client(self.gm).get(f"/api/control/profile/investor/{self.alice.pk}/")
        self.assertEqual(r.status_code, 200)
        j = r.json()
        self.assertEqual(j["ref"], refs.ref(self.alice))
        sec = {s["key"]: s for s in j["sections"]}
        self.assertEqual(sec["purchases"]["total"], 1)
        self.assertEqual(Decimal(str(sec["purchases"]["totals"]["value"])), Decimal("1000.00"))
        self.assertGreaterEqual(sec["wallet_entries"]["total"], 1)
        self.assertTrue(AuditLog.objects.filter(action="view_sensitive", target_id=str(self.alice.pk)).exists())
        # Masked role: same page, identity hidden, no per-row money.
        j = client(self.dd).get(f"/api/control/profile/investor/{self.alice.pk}/").json()
        email = next(f for f in j["fields"] if f["key"] == "email")
        self.assertTrue(email["masked"])
        self.assertNotIn("alice@ex.com", str(j))

    def test_property_profile_and_link_aliases(self):
        r = client(self.gm).get(f"/api/control/profile/property/{self.p.pk}/")
        sec = {s["key"]: s["total"] for s in r.json()["sections"]}
        self.assertEqual(sec["purchases"], 2)
        r2 = client(self.gm).get(f"/api/control/profile/property_slug/{self.p.slug}/")
        self.assertEqual(r2.json()["id"], str(self.p.pk))
        self.assertEqual(client(self.gm).get("/api/control/profile/property/not-a-uuid/").status_code, 404)
        self.assertEqual(client(self.gm).get("/api/control/profile/nothing/1/").status_code, 404)

    # ------------------------------------------------------------------ approvals
    def test_balance_adjustment_maker_checker_over_http(self):
        start = balance(self.alice)
        payload = {"kind": "balance_adjustment", "reason": "Goodwill credit after a delayed payout",
                   "payload": {"user_id": str(self.alice.pk), "direction": "credit", "amount": "25", "memo": "Goodwill"}}
        self.assertEqual(client(self.cs).post("/api/control/approvals/", payload, format="json").status_code, 403)
        r = client(self.fin).post("/api/control/approvals/", payload, format="json")
        self.assertEqual(r.status_code, 201)
        rid = r.json()["id"]
        self.assertTrue(r.json()["can_cancel"])
        self.assertEqual(balance(self.alice), start)                      # nothing moved yet
        r = client(self.fin).post(f"/api/control/approvals/{rid}/approve/", {}, format="json")
        self.assertEqual(r.status_code, 403)                              # not by the maker
        self.assertEqual(client(self.gm).post(f"/api/control/approvals/{rid}/reject/", {}, format="json").status_code, 400)
        r = client(self.gm).post(f"/api/control/approvals/{rid}/approve/", {"note": "ok"}, format="json")
        self.assertEqual((r.status_code, r.json()["status"]), (200, "approved"))
        self.assertEqual(balance(self.alice), start + Decimal("25"))
        # The customer-service view of the same request shows no amounts.
        j = client(self.cs).get(f"/api/control/approvals/{rid}/").json()
        self.assertNotIn("payload", j)
        self.assertEqual(client(self.gm).get("/api/control/approvals/not-a-uuid/").status_code, 404)

    def test_cancel_only_by_maker(self):
        payload = {"kind": "balance_adjustment", "reason": "Correction of a duplicate credit",
                   "payload": {"user_id": str(self.alice.pk), "direction": "debit", "amount": "5", "memo": "Fix"}}
        rid = client(self.fin).post("/api/control/approvals/", payload, format="json").json()["id"]
        self.assertEqual(client(self.gm).post(f"/api/control/approvals/{rid}/cancel/").status_code, 403)
        r = client(self.fin).post(f"/api/control/approvals/{rid}/cancel/")
        self.assertEqual(r.json()["status"], "cancelled")
        self.assertEqual(ApprovalRequest.objects.get(pk=rid).status, "cancelled")

    # ------------------------------------------------------------------ roles
    def test_roles_managed_by_general_manager_only(self):
        perms = {"numbers": "view", "personal": "masked", "id_documents": "none", "bank": "none",
                 "edit": "none", "approve": "none", "export": "none"}
        body = {"name_en": "Board observer", "name_ar": "مراقب المجلس", "permissions": perms}
        self.assertEqual(client(self.fin).post("/api/control/roles/", body, format="json").status_code, 403)
        r = client(self.gm).post("/api/control/roles/", body, format="json")
        self.assertEqual(r.status_code, 201)
        role_id = r.json()["id"]
        bad = dict(body, name_en="X2", permissions=dict(perms, numbers="godmode"))
        self.assertEqual(client(self.gm).post("/api/control/roles/", bad, format="json").status_code, 400)
        gm_role = StaffRole.objects.get(code="general_manager")
        self.assertEqual(client(self.gm).patch(f"/api/control/roles/{gm_role.pk}/", {"permissions": perms},
                                               format="json").status_code, 400)
        self.assertEqual(client(self.gm).delete(f"/api/control/roles/{gm_role.pk}/").status_code, 400)
        # Assign it, the new grant applies at once; a role in use cannot be deleted.
        r = client(self.gm).put(f"/api/control/staff/{self.norole.pk}/role/", {"role": "board_observer"}, format="json")
        self.assertEqual(r.json()["role"], "board_observer")
        me = client(self.norole).get("/api/control/me/").json()
        self.assertEqual(me["grant"]["permissions"]["personal"], "masked")
        self.assertEqual(client(self.gm).delete(f"/api/control/roles/{role_id}/").status_code, 400)
        self.assertEqual(client(self.gm).put(f"/api/control/staff/{self.gm.pk}/role/", {"role": None},
                                             format="json").status_code, 400)
        r = client(self.gm).put(f"/api/control/staff/{self.norole.pk}/role/", {"role": None}, format="json")
        self.assertFalse(r.json()["assignment_active"])
        self.assertEqual(client(self.norole).get("/api/control/me/").status_code, 403)

    # ------------------------------------------------------------------ exceptions
    def test_exception_workflow(self):
        exc = ReconException.objects.create(kind="amount_mismatch", key="t-1", subject_type="payments.payment",
                                            subject_id="x")
        url = f"/api/control/exceptions/{exc.pk}/action/"
        self.assertEqual(client(self.cs).post(url, {"action": "start"}, format="json").status_code, 200)
        self.assertEqual(client(self.dd).post(url, {"action": "start"}, format="json").status_code, 403)
        self.assertEqual(client(self.fin).post(url, {"action": "resolve", "note": "ok"}, format="json").status_code, 400)
        r = client(self.fin).post(url, {"action": "resolve", "note": "Matched to bank line 42"}, format="json")
        self.assertEqual(r.json()["status"], "resolved")
        exc.refresh_from_db()
        self.assertEqual((exc.resolved_by_id, exc.resolution), (self.fin.pk, "Matched to bank line 42"))
        self.assertTrue(AuditLog.objects.filter(target_type="control.reconexception", target_id=str(exc.pk),
                                                action="update").exists())

    # ------------------------------------------------------------------ documents
    def test_document_preview_and_download_by_level_and_audited(self):
        doc = ArchivedDocument(party_type="investor", party_user=self.alice, document_type="passport",
                               archive_status="archived", file_name="passport.pdf", content_type="application/pdf")
        doc.file.save("passport.pdf", ContentFile(b"%PDF-1.4 test"), save=True)
        view, dl = f"/api/control/documents/{doc.pk}/view/", f"/api/control/documents/{doc.pk}/download/"
        self.assertEqual(client(self.exe).get(view).status_code, 403)     # executive: id documents none
        r = client(self.aud).get(view)                                     # auditor: view
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("attachment", r.get("Content-Disposition", ""))
        self.assertEqual(client(self.aud).get(dl).status_code, 403)
        r = client(self.gm).get(dl)
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r["Content-Disposition"])
        acts = set(AuditLog.objects.filter(target_id=str(doc.pk)).values_list("action", flat=True))
        self.assertTrue({"view_document", "download_document"} <= acts)

    def test_archive_policy_validation(self):
        self.assertEqual(client(self.exe).put("/api/control/archive/policy/", {"retention_years": 5},
                                              format="json").status_code, 403)
        self.assertEqual(client(self.gm).put("/api/control/archive/policy/", {"retention_years": 0},
                                             format="json").status_code, 400)
        r = client(self.gm).put("/api/control/archive/policy/", {"retention_years": 10, "legal_basis": "AML"},
                                format="json")
        self.assertEqual((r.json()["retention_years"], r.json()["updated_by"]), (10, "gm@ex.com"))


class ExceptionTextLanguageTests(TestCase):
    """An exception's expected / actual texts follow the reader's language — on screen and in files."""

    def test_arabic_reader_gets_arabic_texts(self):
        from apps.control.datasets import base as ds_base
        from apps.control.exports import _label
        from apps.control.reconciliation import exception_text

        self.assertEqual(exception_text("pending since 2026-06-15", "ar"), "معلّق منذ 2026-06-15")
        self.assertEqual(exception_text("12 days overdue", "ar"), "متأخر 12 يوم")
        self.assertEqual(exception_text("10 units (free 2)", "ar"), "10 وحدة (منها 2 حرة)")
        self.assertEqual(exception_text("pending since 2026-06-15", "en"), "pending since 2026-06-15")
        self.assertEqual(exception_text("stripe charge.refunded", "ar"), "stripe charge.refunded")  # data kept

        ReconException.objects.create(kind="unmatched_withdrawal", key="lang-1", subject_type="wallets.withdrawal",
                                      subject_id="x", expected="paid within 3 days",
                                      actual="pending since 2026-06-15")
        gm = staff("lang-gm@ex.com", superuser=True)
        url = "/api/control/datasets/exceptions/query/"
        ar = client(gm).post(f"{url}?lang=ar", {}, format="json").json()["rows"][0]
        self.assertEqual((ar["expected"], ar["actual"]), ("الصرف خلال 3 أيام", "معلّق منذ 2026-06-15"))
        en = client(gm).post(f"{url}?lang=en", {}, format="json").json()["rows"][0]
        self.assertEqual((en["expected"], en["actual"]), ("paid within 3 days", "pending since 2026-06-15"))
        col = ds_base.get("exceptions").col("actual")
        self.assertEqual(_label("pending since 2026-06-15", col, "ar"), "معلّق منذ 2026-06-15")
        self.assertEqual(_label("pending since 2026-06-15", col, "en"), "pending since 2026-06-15")

    def test_errors_and_labels_follow_the_reader_language(self):
        from apps.control.datasets import base as ds_base

        gm = staff("lang-gm2@ex.com", superuser=True)
        # A validation error from our own code comes back in Arabic for an Arabic reader.
        url = "/api/control/projects/"
        bad_body = {"name": "X", "total_value_usd": "8Olaya"}
        ar = client(gm).post(f"{url}?lang=ar", bad_body, format="json")
        en = client(gm).post(f"{url}?lang=en", bad_body, format="json")
        self.assertEqual(ar.status_code, 400)
        self.assertIn("أدخل رقماً.", str(ar.json()))
        self.assertIn("Enter a number.", str(en.json()))
        # A status column with no labels of its own takes the filter's (purchases → channel).
        ch = {c["key"]: c for c in ds_base.get("purchases").meta()["columns"]}["channel"]["choices"]
        self.assertEqual(ch["plan_split"], ["Plan split", "تقسيم خطة"])
        # /me/ carries the shared value labels used when a column has none.
        labels = client(gm).get("/api/control/me/").json()["labels"]
        self.assertEqual(labels["pending"], ["Pending", "قيد الانتظار"])
        self.assertEqual(labels["stripe"][0], "Stripe")
