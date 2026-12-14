"""M15 review (Permissions, audit & approvals): what each role may open and see follows the matrix on every
path — screens, files, reports, record pages and the platform's own back office — every sensitive view is in
the access log, and no money moves on one person's word."""
import tempfile

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.control.datasets import base as ds_base
from apps.control.models import ApprovalRequest, AuditLog
from apps.control.permissions import grant_for

from .helpers import investor, staff

MEDIA = tempfile.mkdtemp(prefix="cc-m15-")


def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class RoleAccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm15@ex.com", superuser=True)
        cls.fin = staff("fin15@ex.com", "finance")
        cls.cs = staff("cs15@ex.com", "customer_service")
        cls.dd = staff("dd15@ex.com", "external_dd")
        cls.aud = staff("aud15@ex.com", "auditor")
        cls.inv = investor("client15@ex.com")
        cls.req = ApprovalRequest.objects.create(
            kind="balance_adjustment", target_type="core.profile", target_id="1", target_ref="USR-15",
            target_label="client15@ex.com", payload={"amount": "250.00"}, reason="Refund of client15@ex.com",
            maker=cls.fin, decision_note="")

    def setUp(self):
        cache.clear()

    def _rows(self, key, user, **params):
        return ds_base.query(ds_base.get(key), {"include_test": True, **params}, grant_for(user))

    def test_an_approval_request_shows_people_and_amounts_only_to_who_may_see_them(self):
        got = {u.email: self._rows("approvals", u)["rows"][0] for u in (self.fin, self.cs, self.dd)}
        fin, cs, dd = got["fin15@ex.com"], got["cs15@ex.com"], got["dd15@ex.com"]
        self.assertEqual((fin["label"], fin["maker"], fin["reason"]),
                         ("client15@ex.com", "fin15@ex.com", "Refund of client15@ex.com"))
        # customer service sees people but no figures: the description may carry an amount
        self.assertEqual(cs["label"], "")
        self.assertNotIn("amount", cs)
        # an external due-diligence party sees neither the client, the staff nor the free text
        for k in ("label", "maker", "reason"):
            self.assertNotIn("client15@ex.com", str(dd.get(k, "")))
            self.assertNotIn("fin15@ex.com", str(dd.get(k, "")))
        # and the queue screen says the same
        r = client(self.cs).get("/api/control/approvals/").json()
        items = r["results"] if isinstance(r, dict) and "results" in r else r
        mine = [x for x in (items if isinstance(items, list) else items.get("items", [])) if x["id"] == str(self.req.pk)]
        if mine:
            self.assertEqual(mine[0]["target"]["label"], "")

    def test_a_role_with_figures_but_no_personal_data_reads_the_request_without_people(self):
        from apps.control.models import StaffRole, StaffRoleAssignment

        role = StaffRole.objects.create(code="figs15", name_en="F", name_ar="ف", permissions={
            "numbers": "view", "personal": "masked", "id_documents": "none", "bank": "none",
            "edit": "none", "approve": "none", "export": "none"})
        u = staff("figs15@ex.com")
        StaffRoleAssignment.objects.create(user=u, role=role)
        # every column asked for by name (the requester and decider are not shown by default)
        row = self._rows("approvals", u, columns=["label", "amount", "maker", "checker", "reason"])["rows"][0]
        self.assertIn("maker", row)
        self.assertEqual(row["amount"], "250.00")                 # the figure is read
        for k in ("label", "maker", "reason"):                     # the people and the free text are not
            self.assertNotIn("15@ex.com", str(row.get(k, "")), k)
        self.assertEqual(row["reason"], "•••")

    def test_the_audit_trail_and_access_log_open_only_to_roles_that_read_figures(self):
        AuditLog.objects.create(action="update", actor_label="fin15@ex.com", target_type="core.profile",
                                target_id="1", target_label="client15@ex.com", changes={"x": [1, 2]})
        for key in ("audit", "access_log"):
            for u in (self.cs, self.dd):
                self.assertEqual(client(u).post(f"/api/control/datasets/{key}/query/", {}, format="json").status_code, 403, key)
                self.assertEqual(client(u).get(f"/api/control/datasets/{key}/").status_code, 403, key)
                self.assertEqual(self._rows(key, u)["total"], 0)
                self.assertEqual(ds_base.visible_columns(ds_base.get(key), grant_for(u)), [])
            for u in (self.gm, self.fin, self.aud):
                self.assertEqual(client(u).post(f"/api/control/datasets/{key}/query/", {}, format="json").status_code, 200, key)
        listed = {d["key"] for d in client(self.cs).get("/api/control/datasets/").json()}
        self.assertFalse({"audit", "access_log"} & listed)
        self.assertIn("investors", listed)
        # the reports that read them are not offered, nor run, nor built as files
        lib = {r["code"] for r in client(self.dd).get("/api/control/reports/").json()["reports"]}
        self.assertFalse({"R-46", "R-47"} & lib)
        self.assertIn("R-46", {r["code"] for r in client(self.aud).get("/api/control/reports/").json()["reports"]})
        from apps.control import reports
        from apps.control.exports import ExportError

        with self.assertRaises(reports.ReportError):
            reports.run(reports.BY_CODE["R-46"], grant_for(self.cs))
        with self.assertRaises(ExportError):
            reports.build_report_file(reports.BY_CODE["R-47"], self.dd, "csv")
        # an audit entry's own page, and a record's history section
        entry = AuditLog.objects.first()
        self.assertEqual(client(self.cs).get(f"/api/control/profile/audit/{entry.pk}/").status_code, 403)
        prof = client(self.cs).get(f"/api/control/profile/investor/{self.inv.pk}/").json()
        self.assertNotIn("audit", [s["key"] for s in prof.get("sections", [])])
        prof = client(self.aud).get(f"/api/control/profile/investor/{self.inv.pk}/").json()
        self.assertIn("audit", [s["key"] for s in prof.get("sections", [])])

    def test_review_round_1_the_audit_trail_has_no_side_doors(self):
        """Search, exact search, approved copies and a masked export do not reach the audit trail."""
        import datetime as dt

        from django.utils import timezone

        from apps.control import refs
        from apps.control.models import ApprovedReport, StaffRole, StaffRoleAssignment

        # searching the approvals for what only the description holds (it can carry an amount)
        ApprovalRequest.objects.create(kind="balance_adjustment", target_type="core.profile", target_id="2",
                                       target_ref="USR-16", target_label="Credit $2,500 to a client",
                                       payload={"amount": "2500.00"}, reason="goodwill", maker=self.fin)
        self.assertEqual(self._rows("approvals", self.cs, q="2,500")["total"], 0)
        self.assertEqual(self._rows("approvals", self.fin, q="2,500")["total"], 1)
        # an exact reference of an audit entry is not a hit for a role that cannot open the trail
        entry = AuditLog.objects.create(action="update", actor_label="fin15@ex.com", target_type="core.profile",
                                        target_id="1", target_label="x", changes={})
        # (an audit entry's number is not resolved by the exact search today — the guard is checked by
        # making it resolve, so a future reference to the trail stays closed to these roles)
        from unittest import mock

        found = ("control.auditlog", AuditLog.objects.filter(pk=entry.pk))
        with mock.patch.object(refs, "resolve", return_value=found):
            self.assertEqual(client(self.cs).get("/api/control/search/", {"q": "AUD-x"}).json()["exact"], [])
            self.assertEqual(len(client(self.fin).get("/api/control/search/", {"q": "AUD-x"}).json()["exact"]), 1)
        # an approved copy of the audit-trail report is not listed, opened or downloaded by such a role
        a = ApprovedReport.objects.create(title="Audit", library_code="R-46", as_of=timezone.now(),
                                          config={"period": {"from": str(dt.date.today()), "to": str(dt.date.today())}})
        ids = [x["id"] for x in client(self.dd).get("/api/control/history/approved/").json()["results"]]
        self.assertNotIn(str(a.pk), ids)
        self.assertEqual(client(self.dd).get(f"/api/control/history/approved/{a.pk}/?compare=1").status_code, 403)
        self.assertEqual(client(self.dd).get(f"/api/control/history/approved/{a.pk}/file/").status_code, 403)
        self.assertIn(str(a.pk), [x["id"] for x in client(self.aud).get("/api/control/history/approved/").json()["results"]])
        from apps.control import history, reports

        with self.assertRaises(reports.ReportError):        # nor are its figures recomputed for them
            history.figures(reports.BY_CODE["R-46"], grant_for(self.dd), a.config["period"])
        # a role that reads the trail but exports masked is refused, not handed a file with no rows
        role = StaffRole.objects.create(code="maskx15", name_en="M", name_ar="م", permissions={
            "numbers": "view", "personal": "view", "id_documents": "none", "bank": "none",
            "edit": "none", "approve": "none", "export": "masked"})
        u = staff("maskx15@ex.com")
        StaffRoleAssignment.objects.create(user=u, role=role)
        r = client(u).post("/api/control/datasets/audit/export/", {"format": "csv"}, format="json")
        self.assertEqual(r.status_code, 403)
        self.assertEqual(client(u).post("/api/control/datasets/investors/export/", {"format": "csv"},
                                        format="json").status_code, 201)


@override_settings(MEDIA_ROOT=MEDIA, CONTROL_JOBS_THREAD=False)
class MatrixAndApprovalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm15b@ex.com", superuser=True)
        cls.gm2 = staff("gm15c@ex.com", superuser=True)
        cls.fin = staff("fin15b@ex.com", "finance")
        cls.fin2 = staff("fin15c@ex.com", "finance")
        cls.exe = staff("exe15b@ex.com", "executive")
        cls.cs = staff("cs15b@ex.com", "customer_service")
        cls.inv = investor("client15b@ex.com")

    def setUp(self):
        cache.clear()

    def test_the_matrix_offers_only_the_levels_that_are_enforced(self):
        from apps.control.models import StaffRole

        r = client(self.gm).get("/api/control/roles/").json()
        self.assertEqual(r["allowed"]["edit"], ["full", "none"])
        self.assertEqual(r["allowed"]["approve"], ["full", "none"])
        self.assertEqual(r["allowed"]["export"], ["full", "masked", "none"])
        self.assertEqual(r["allowed"]["bank"], ["full", "view", "masked", "none"])
        role = StaffRole.objects.get(code="operations")
        perms = {c: role.level(c) for c in r["capabilities"]}
        for cap, lv in (("approve", "view"), ("edit", "masked"), ("export", "view")):
            got = client(self.gm).patch(f"/api/control/roles/{role.pk}/", {"permissions": {**perms, cap: lv}},
                                        format="json")
            self.assertEqual(got.status_code, 400, (cap, lv))
        ok = client(self.gm).patch(f"/api/control/roles/{role.pk}/", {"permissions": {**perms, "export": "masked"}},
                                   format="json")
        self.assertEqual(ok.status_code, 200, ok.content)
        # the built-in roles hold only enforced levels — the auditor and operations export in full, as before
        for b in StaffRole.objects.filter(code__in=("auditor", "general_manager")):
            self.assertEqual(b.level("export"), "full")

    def test_the_migration_reads_stored_levels_as_enforced(self):
        import importlib

        from django.apps import apps as django_apps

        from apps.control.models import StaffRole

        mig = importlib.import_module("apps.control.migrations.0020_role_levels_as_enforced")
        r = StaffRole.objects.create(code="legacy15", name_en="L", name_ar="ل", permissions={
            "numbers": "view", "personal": "masked", "id_documents": "none", "bank": "view",
            "edit": "view", "approve": "masked", "export": "view"})
        mig.forwards(django_apps, None)
        r.refresh_from_db()
        self.assertEqual((r.permissions["edit"], r.permissions["approve"], r.permissions["export"]),
                         ("none", "none", "full"))
        self.assertEqual((r.permissions["numbers"], r.permissions["bank"]), ("view", "view"))   # untouched

    def test_the_general_manager_counts_the_superusers_who_act_as_it(self):
        roles = {r["code"]: r for r in client(self.gm).get("/api/control/roles/").json()["roles"]}
        self.assertEqual(roles["general_manager"]["members"], 2)
        self.assertEqual(roles["finance"]["members"], 2)
        # a superuser who also holds a finance row acts as the general manager — counted and shown as such
        from apps.control.models import StaffRole, StaffRoleAssignment

        StaffRoleAssignment.objects.create(user=self.gm, role=StaffRole.objects.get(code="finance"))
        roles = {r["code"]: r for r in client(self.gm).get("/api/control/roles/").json()["roles"]}
        self.assertEqual((roles["general_manager"]["members"], roles["finance"]["members"]), (2, 2))
        staff_rows = {s["email"]: s for s in client(self.gm).get("/api/control/staff/").json()}
        self.assertEqual(staff_rows["gm15b@ex.com"]["role"], "general_manager")

    def test_a_staff_role_assignment_is_described_by_person_and_role(self):
        from apps.control.datasets.control import audit_description
        from apps.control.models import StaffRole, StaffRoleAssignment

        a = StaffRoleAssignment.objects.create(user=self.inv, role=StaffRole.objects.get(code="auditor"))
        row = AuditLog.objects.filter(target_type="control.staffroleassignment", target_id=str(a.pk)).first()
        self.assertEqual(row.target_label, "client15b@ex.com → auditor")      # stored named, not two ids
        self.assertEqual(audit_description(row), "client15b@ex.com → Auditor")
        # an entry written before the assignment named itself is named when read
        old = AuditLog(target_type="control.staffroleassignment",
                       target_label=f"{self.inv.pk} → {StaffRole.objects.get(code='finance').pk}")
        self.assertEqual(audit_description(old), "client15b@ex.com → Finance")
        token = ds_base.LANG.set("ar")
        try:
            self.assertEqual(audit_description(old), "client15b@ex.com → المالية")
        finally:
            ds_base.LANG.reset(token)

    def test_only_a_role_that_files_and_sees_figures_may_approve_and_the_balance_reads_at_execution(self):
        from apps.control import approvals
        from apps.wallets.services import credit_user_balance

        from .helpers import balance

        credit_user_balance(self.inv, __import__("decimal").Decimal("100"), source="test", reference="t15")
        req = approvals.request_approval("balance_adjustment", maker=self.fin, reason="Goodwill credit",
                                         payload={"user_id": str(self.inv.pk), "direction": "credit",
                                                  "amount": "25", "memo": "Goodwill"})
        self.assertEqual(req.before, {"balance": "100.00"})
        # an approver with figures hidden never approves a money request blind
        from apps.control.models import StaffRole

        blind = StaffRole.objects.create(code="blind15", name_en="B", name_ar="ب", permissions={
            "numbers": "none", "personal": "view", "id_documents": "none", "bank": "none",
            "edit": "none", "approve": "full", "export": "none"})
        checker = staff("blind15@ex.com")
        from apps.control.models import StaffRoleAssignment

        StaffRoleAssignment.objects.create(user=checker, role=blind)
        with self.assertRaises(approvals.ApprovalError):
            approvals.approve(req.pk, checker=checker)
        item = [x for x in client(checker).get("/api/control/approvals/?status=pending").json()
                if x["id"] == str(req.pk)]
        self.assertTrue(not item or item[0]["can_decide"] is False)
        # the wallet moves before the approval: the result keeps the balance before and after at execution
        credit_user_balance(self.inv, __import__("decimal").Decimal("10"), source="test", reference="t15b")
        done = approvals.approve(req.pk, checker=self.exe)
        self.assertEqual(done.status, "approved")
        self.assertEqual((done.result["balance_before"], done.result["balance_after"]), ("110.00", "135.00"))
        self.assertEqual(balance(self.inv), __import__("decimal").Decimal("135.00"))

    def test_the_new_request_rule_matches_the_server(self):
        # executive: approves, never files — the server refuses it, and the screen no longer offers it
        from apps.control import approvals

        with self.assertRaises(approvals.ApprovalError):
            approvals.request_approval("balance_adjustment", maker=self.exe, reason="Goodwill credit",
                                       payload={"user_id": str(self.inv.pk), "direction": "credit",
                                                "amount": "5", "memo": "x"})

    def test_a_definition_or_pack_is_approved_by_someone_other_than_who_changed_it(self):
        from apps.control import history
        from apps.control.models import DataDictionaryEntry

        history.seed_dictionary()
        e = DataDictionaryEntry.objects.get(key="kpi.k-07")
        r = client(self.fin).patch(f"/api/control/dictionary/{e.pk}/", {"owner_team": "finance",
                                   "definition_en": "Cash collected in the period, in dollars."}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["edited_by_me"])
        self.assertEqual(client(self.fin).post(f"/api/control/dictionary/{e.pk}/approve/").status_code, 403)
        bulk = client(self.fin).post("/api/control/dictionary/approve/", {"q": "kpi.k-07"}, format="json")
        self.assertEqual(bulk.status_code, 400)
        self.assertEqual(client(self.fin2).post(f"/api/control/dictionary/{e.pk}/approve/").status_code, 200)
        e.refresh_from_db()
        self.assertTrue(e.approved)
        self.assertEqual(e.approved_by, self.fin2)
        log = AuditLog.objects.filter(target_type="control.dictionary", target_id=e.key,
                                      changes__has_key="approved").latest("at")
        self.assertEqual(log.changes["approved"], {"before": False, "after": True})

    def test_whoever_last_writes_or_rebuilds_a_pack_cannot_approve_it(self):
        import datetime as dt

        from apps.control.models import FundingPack

        pack = FundingPack.objects.create(title="Q4", period_start=dt.date(2026, 10, 1),
                                          period_end=dt.date(2026, 12, 31), prepared_by=self.fin2)
        r = client(self.fin).patch(f"/api/control/packs/{pack.pk}/", {"data_completion_notes": "Edited by fin."},
                                   format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["prepared_by_me"])
        self.assertEqual(client(self.fin).post(f"/api/control/packs/{pack.pk}/approve/").status_code, 403)
        # the first preparer may now approve what a colleague wrote (refused here only for the missing files)
        self.assertEqual(client(self.fin2).post(f"/api/control/packs/{pack.pk}/approve/").status_code, 400)
        client(self.fin2).post(f"/api/control/packs/{pack.pk}/rebuild/", {}, format="json")
        pack.refresh_from_db()
        self.assertEqual(pack.prepared_by, self.fin2)


class ChangesTextTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gm15e@ex.com", superuser=True)
        cls.u = investor("moved15@ex.com")

    def test_the_values_before_and_after_read_in_words_with_linked_records_named(self):
        from apps.control import exports
        from apps.control.models import StaffRole, StaffRoleAssignment

        a = StaffRoleAssignment.objects.create(user=self.u, role=StaffRole.objects.get(code="auditor"))
        a.role = StaffRole.objects.get(code="finance")
        a.save()
        ds = ds_base.get("audit")
        col = ds.col("changes")
        self.assertEqual(col.type, "changes")
        self.assertTrue(col.default)                         # shown on screen without picking it
        row = ds_base.query(ds, {"filters": {"target_type": "control.staffroleassignment"}, "columns": ["changes"],
                                 "sort": "-at"}, grant_for(self.gm))["rows"][0]
        self.assertEqual(row["changes"]["role"], {"before": "Auditor", "after": "Finance"})
        self.assertNotIn("role_id", row["changes"])
        created = ds_base.query(ds, {"filters": {"target_type": "control.staffroleassignment", "action": ["create"]},
                                     "columns": ["changes"]}, grant_for(self.gm))["rows"][0]["changes"]
        self.assertNotIn("id", created)
        self.assertEqual(created["user"], {"after": "moved15@ex.com"})
        # a file reads the same, in its own language
        self.assertEqual(exports.changes_text(row["changes"], False), "Role: Auditor → Finance")
        self.assertEqual(exports.changes_text({"status": {"before": "pending", "after": "approved"}}, False),
                         "Status: Pending → Approved")
        ar = exports.changes_text({"status": {"before": None, "after": "approved"}, "include_test": False,
                                   "period": {"from": "2026-11-01", "to": "2026-11-30"}}, True)
        self.assertTrue(ar.startswith("الحالة: — ← "), ar)
        self.assertNotIn("approved", ar)
        self.assertIn("تشمل بيانات الاختبار: لا", ar)
        self.assertNotIn("{", ar)                               # the period is words, not JSON
        self.assertEqual(exports.changes_text({"created_at": {"after": "2026-12-14T06:12:11.066782+00:00"}}, False),
                         "Created: 2026-12-14 06:12")
        self.assertEqual(exports._label(row["changes"], col, "en"), "Role: Auditor → Finance")
        # older rows kept a change as [before, after]: read the same way
        self.assertEqual(exports.changes_text({"approved": [True, False]}, False), "Approved: Yes → No")
        # a definition's owner team reads by the team's name
        self.assertEqual(exports.changes_text({"owner_team": {"before": "executive", "after": "finance"}}, True),
                         "الفريق المسؤول: الإدارة التنفيذية ← المالية")
        # the screen gets the same field names, and the access log's detail reads the same way
        me = client(self.gm).get("/api/control/me/").json()
        self.assertEqual(me["field_labels"]["current_balance"], ["Current balance", "الرصيد الحالي"])
        self.assertEqual(me["labels"]["general_manager"], ["General manager", "المدير العام"])
        self.assertEqual(ds_base.get("access_log").col("detail").type, "changes")


class BackOfficeTests(TestCase):
    """The platform's own back office (Django admin) follows the Control Center role."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Permission

        cls.gm = staff("gm15d@ex.com", superuser=True)
        cls.ops = staff("ops15d@ex.com", "operations")       # bank masked
        cls.aud = staff("aud15d@ex.com", "auditor")         # bank view
        cls.fin = staff("fin15d@ex.com", "finance")         # bank full
        perms = Permission.objects.filter(content_type__app_label__in=("lp", "core", "wallets"),
                                          codename__in=("view_liquidityprovider", "change_liquidityprovider",
                                                        "view_user", "change_user", "view_withdrawal",
                                                        "view_payout_details"))
        for u in (cls.ops, cls.aud, cls.fin):
            u.user_permissions.add(*perms)

    def _lp(self):
        from apps.lp.models import LiquidityProvider

        u = investor("lp15@ex.com")
        return LiquidityProvider.objects.create(user=u, company_name="LP Co", bank_iban="DE89370400440532013000",
                                                bank_account_holder="LP Co Ltd")

    def test_lp_bank_details_follow_the_bank_level_and_are_logged(self):
        from django.test import Client

        lp = self._lp()
        url = f"/admin/lp/liquidityprovider/{lp.pk}/change/"
        seen = {}
        for u in (self.ops, self.aud, self.fin):
            c = Client()
            c.force_login(u)
            r = c.get(url)
            self.assertEqual(r.status_code, 200)
            html = r.content.decode()
            seen[u.email] = ("DE89370400440532013000" in html, 'name="bank_iban"' in html)
        self.assertEqual(seen["ops15d@ex.com"], (False, False))     # masked → not shown at all
        self.assertEqual(seen["aud15d@ex.com"], (True, False))      # view → read-only
        self.assertEqual(seen["fin15d@ex.com"], (True, True))       # full → editable
        logged = set(AuditLog.objects.filter(action="view_sensitive", target_id=str(lp.pk))
                     .values_list("actor_label", flat=True))
        self.assertEqual(logged, {"aud15d@ex.com", "fin15d@ex.com"})
        # and the access log lists it
        rows = ds_base.query(ds_base.get("access_log"), {}, grant_for(self.gm))["rows"]
        self.assertTrue(any(r.get("target") for r in rows))

    def test_only_a_superuser_grants_superuser_groups_or_permissions_and_changes_are_audited(self):
        from django.contrib.auth.models import Group
        from django.test import Client

        target = investor("someone15@ex.com")
        c = Client()
        c.force_login(self.fin)
        html = c.get(f"/admin/core/user/{target.pk}/change/").content.decode()
        self.assertNotIn('name="is_superuser"', html)
        self.assertNotIn('name="groups"', html)
        self.assertNotIn('name="user_permissions"', html)
        c.force_login(self.gm)
        self.assertIn('name="is_superuser"', c.get(f"/admin/core/user/{target.pk}/change/").content.decode())
        # a group added and removed is in the audit trail, before and after
        g = Group.objects.create(name="Payouts")
        target.groups.add(g)
        target.groups.remove(g)
        rows = list(AuditLog.objects.filter(target_type="core.user", target_id=str(target.pk),
                                            changes__has_key="groups").order_by("id"))
        self.assertEqual([r.changes["groups"] for r in rows],
                         [{"before": [], "after": ["Payouts"]}, {"before": ["Payouts"], "after": []}])

    def test_review_round_1_no_way_to_a_superuser_account_or_a_group_s_permissions(self):
        from django.contrib.auth.models import Group, Permission
        from django.test import Client

        self.fin.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="auth", codename__in=("view_group", "change_group", "add_group")))
        c = Client()
        c.force_login(self.fin)
        # a superuser's password or e-mail (the login) is not changed by a staff member who is not one
        self.assertEqual(c.get(f"/admin/core/user/{self.gm.pk}/password/").status_code, 403)
        r = c.post(f"/admin/core/user/{self.gm.pk}/change/", {"email": "taken@ex.com"})
        self.assertEqual(r.status_code, 403)
        self.gm.refresh_from_db()
        self.assertEqual(self.gm.email, "gm15d@ex.com")
        self.assertNotIn('name="email"', c.get(f"/admin/core/user/{self.gm.pk}/change/").content.decode())
        # an ordinary account is still changed as before
        target = investor("plain15@ex.com")
        self.assertIn('name="email"', c.get(f"/admin/core/user/{target.pk}/change/").content.decode())
        # groups are managed by a superuser only
        g = Group.objects.create(name="Ops")
        self.assertEqual(c.get("/admin/auth/group/").status_code, 403)
        self.assertEqual(c.get(f"/admin/auth/group/{g.pk}/change/").status_code, 403)
        c.force_login(self.gm)
        self.assertEqual(c.get("/admin/auth/group/").status_code, 200)
        # and a permission given to a group is in the audit trail
        p = Permission.objects.get(content_type__app_label="wallets", codename="view_payout_details")
        g.permissions.add(p)
        row = AuditLog.objects.filter(target_type="auth.group", target_id=str(g.pk), changes__has_key="permissions").get()
        self.assertEqual(row.changes["permissions"], {"before": [], "after": ["wallets.view_payout_details"]})

    def test_payout_details_need_the_bank_level_and_are_in_the_access_log(self):
        from django.test import Client

        from apps.wallets.models import Withdrawal

        u = investor("wd15@ex.com")
        wd = Withdrawal.objects.create(user=u, amount="10.00", method="bank", destination_encrypted="x")
        url = f"/admin/wallets/withdrawal/{wd.pk}/beneficiary/"
        c = Client()
        c.force_login(self.ops)
        self.assertEqual(c.get(url).status_code, 403)
        from unittest import mock

        with mock.patch("apps.wallets.services.open_destination", return_value={"type": "bank", "iban": "DE00"}):
            c.force_login(self.aud)
            self.assertEqual(c.get(url).status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="view_sensitive", target_id=str(wd.pk),
                                                actor_label="aud15d@ex.com").exists())

    def test_other_private_folders_need_a_role_that_sees_people(self):
        import os

        from django.test import Client

        os.makedirs(os.path.join(MEDIA, "certificates"), exist_ok=True)
        with open(os.path.join(MEDIA, "certificates", "c15.pdf"), "wb") as f:
            f.write(b"%PDF-1.4")
        nobody = staff("norole15@ex.com")                   # a staff account with no Control Center role
        dd = staff("dd15d@ex.com", "external_dd")           # personal data masked
        with override_settings(MEDIA_ROOT=MEDIA):
            for u, code in ((nobody, 404), (dd, 404), (self.ops, 200)):
                c = Client()
                c.force_login(u)
                r = c.get("/media/certificates/c15.pdf")
                self.assertEqual(r.status_code, code, u.email)
                if getattr(r, "file_to_stream", None) is not None:
                    r.file_to_stream.close()      # not r.close(): that ends the request and its DB connection
