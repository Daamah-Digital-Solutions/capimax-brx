"""
M03 reviewer findings (A1–A7): the document-type filter covers Sumsub's own types and only for roles
that see document types; "no document archived" counts only copies kept for that kind of party; a
broker licence is dated by its submission; an unreadable Sumsub applicant is listed as failed until
read; an expired document is no longer the approved version; a card's front and back are both
current; a document's party opens that party's own profile.
"""
import datetime as dt
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from apps.control import archive
from apps.control.datasets import base as ds_base
from apps.control.models import ArchivedDocument as Doc
from apps.control.permissions import grant_for

from .helpers import investor, staff


def _doc(user, doc_type, *, party="investor", status="archived", label="", submitted=None, **kw):
    import uuid

    kw.setdefault("origin", "test")
    kw.setdefault("origin_id", uuid.uuid4().hex)
    return Doc.objects.create(party_type=party, party_user=user, document_type=doc_type,
                              document_label=label or doc_type, archive_status=status,
                              submitted_at=submitted or timezone.now(), **kw)


class DocumentArchiveReviewTests(TestCase):
    def setUp(self):
        self.u = investor("arch1@ex.com")
        self.gm = grant_for(staff("gmarch@ex.com", "general_manager"))

    def _ids(self, grant=None, **params):
        res = ds_base.query(ds_base.get("documents"), {"page_size": 200, "include_test": True, **params},
                            grant or self.gm)
        return {r["_id"] for r in res["rows"]}

    def test_type_filter_finds_platform_and_sumsub_types(self):
        mine, theirs = _doc(self.u, "passport"), _doc(self.u, "PASSPORT")
        card = _doc(self.u, "ID_CARD")
        odd = _doc(self.u, "TRADE_PERMIT")   # a type the list does not name
        self.assertEqual(self._ids(filters={"type": ["passport"]}), {str(mine.pk), str(theirs.pk)})
        self.assertEqual(self._ids(filters={"type": ["id"]}), {str(card.pk)})
        self.assertEqual(self._ids(filters={"type": ["other"]}), {str(odd.pk)})

    def test_type_filter_only_for_roles_that_see_document_types(self):
        _doc(self.u, "passport")
        _doc(self.u, "SELFIE")
        fin = grant_for(staff("finarch@ex.com", "finance"))   # identity documents: no access
        meta = ds_base.get("documents").meta(fin)
        self.assertNotIn("type", [f["key"] for f in meta["filters"]])
        self.assertIn("type", [f["key"] for f in ds_base.get("documents").meta(self.gm)["filters"]])
        # sent anyway: ignored, so the result cannot tell which types a party has
        self.assertEqual(len(self._ids(fin)), 2)   # finance does see the documents themselves
        self.assertEqual(self._ids(fin, filters={"type": ["passport"]}), self._ids(fin))

    def test_no_documents_means_none_kept_for_that_party(self):
        from apps.developer.models import DeveloperProfile

        failed = investor("archfail@ex.com")
        _doc(failed, "passport", status="failed")
        dev_user = investor("archdev@ex.com")
        _doc(dev_user, "passport")   # their investor KYC — not a developer document
        DeveloperProfile.objects.create(user=dev_user, company_name="Dev Co")
        kept = investor("archkept@ex.com")
        _doc(kept, "passport")

        inv = {r["_id"] for r in ds_base.query(ds_base.get("investors"), {
            "page_size": 500, "include_test": True, "filters": {"no_documents": True}}, self.gm)["rows"]}
        self.assertIn(str(failed.pk), inv)
        self.assertNotIn(str(kept.pk), inv)
        devs = ds_base.query(ds_base.get("developers"), {
            "page_size": 50, "include_test": True, "filters": {"no_documents": True}}, self.gm)["rows"]
        self.assertEqual(len(devs), 1)

    def test_broker_licence_is_dated_by_its_submission(self):
        from django.core.files.base import ContentFile

        from apps.broker.models import BrokerProfile

        bu = investor("archbroker@ex.com")
        br = BrokerProfile.objects.create(user=bu, contact_name="B", email=bu.email)
        sent = timezone.now() - dt.timedelta(days=3)
        br.license_document.save("lic.pdf", ContentFile(b"%PDF-1.4 licence"), save=False)
        br.license_submitted_at = sent
        br.save()
        BrokerProfile.objects.filter(pk=br.pk).update(created_at=sent - dt.timedelta(days=200))
        archive.run_archive(sumsub=False)
        doc = Doc.objects.get(origin="broker.brokerprofile.license_document", origin_id=str(br.pk))
        self.assertEqual(doc.submitted_at, sent)

    def test_an_unreadable_applicant_is_listed_as_failed_until_read(self):
        from apps.kyc.models import UserKYC

        kyc = UserKYC.objects.get_or_create(user=self.u)[0]
        kyc.sumsub_applicant_id = "app-x"
        kyc.save()
        with mock.patch("apps.kyc.sumsub.is_configured", return_value=True), \
                mock.patch("apps.control.archive.archive_sumsub_applicant", side_effect=RuntimeError("boom")):
            out = archive.run_archive(local=False)
        self.assertEqual(out["sumsub"]["failed_applicants"][0]["user_id"], str(self.u.pk))
        stand_in = Doc.objects.get(origin=archive.APPLICANT_ORIGIN, origin_id="app-x")
        self.assertEqual((stand_in.archive_status, stand_in.party_user_id), ("failed", self.u.pk))
        self.assertIn(str(stand_in.pk), self._ids(filters={"archive": ["failed"]}))
        with mock.patch("apps.kyc.sumsub.is_configured", return_value=True), \
                mock.patch("apps.control.archive.archive_sumsub_applicant", return_value={"archived": 0}):
            archive.run_archive(local=False)
        self.assertFalse(Doc.objects.filter(origin=archive.APPLICANT_ORIGIN).exists())

    def test_expired_document_is_no_longer_the_approved_version(self):
        d = _doc(self.u, "passport", review_status="approved", is_approved_version=True,
                 expires_on=timezone.now().date() - dt.timedelta(days=1))
        archive.run_archive(sumsub=False, local=False)
        d.refresh_from_db()
        self.assertEqual((d.review_status, d.is_approved_version), ("expired", False))

    def test_front_and_back_of_a_card_are_both_current(self):
        front = _doc(self.u, "ID_CARD", label="ID_CARD FRONT_SIDE")
        back = _doc(self.u, "ID_CARD", label="ID_CARD BACK_SIDE", submitted=timezone.now() + dt.timedelta(seconds=5))
        self.assertEqual(self._ids(filters={"current": True}), {str(front.pk), str(back.pk)})
        # a newer front replaces the older front only — the back stays current
        newer = _doc(self.u, "ID_CARD", label="ID_CARD FRONT_SIDE", submitted=timezone.now() + dt.timedelta(seconds=9))
        self.assertEqual(self._ids(filters={"current": True}), {str(newer.pk), str(back.pk)})

    def test_party_opens_that_partys_profile(self):
        from apps.control.api.profiles import resolve_target
        from apps.developer.models import DeveloperProfile

        dev_user = investor("archdev2@ex.com")
        dev = DeveloperProfile.objects.create(user=dev_user, company_name="Dev Two")
        d_dev = _doc(dev_user, "business_license", party="developer")
        d_inv = _doc(self.u, "passport")
        rows = {r["_id"]: r for r in ds_base.query(ds_base.get("documents"),
                                                   {"page_size": 50, "include_test": True}, self.gm)["rows"]}
        link = rows[str(d_dev.pk)]["_links"]["party"]
        self.assertEqual(link, {"entity": "developer_user", "id": str(dev_user.pk)})
        self.assertEqual(rows[str(d_inv.pk)]["_links"]["party"]["entity"], "investor")
        import json

        meta = ds_base.get("documents").meta(self.gm)
        json.dumps(meta)   # the column list is served as JSON
        self.assertEqual(next(c for c in meta["columns"] if c["key"] == "party")["link"], ["row", "party_user_id"])
        ds, obj, _x = resolve_target("developer_user", str(dev_user.pk))
        self.assertEqual((ds.key, obj.pk), ("developers", dev.pk))
        # a user with no developer account falls back to their investor profile
        ds, obj, _x = resolve_target("developer_user", str(self.u.pk))
        self.assertEqual((ds.key, obj.pk), ("investors", self.u.pk))
