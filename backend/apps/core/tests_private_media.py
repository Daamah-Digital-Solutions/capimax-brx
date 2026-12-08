"""Private uploads: random names, served to signed-in admins only (apps/core/private_media.py)."""
import os
import shutil
import tempfile

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings

from apps.core.models import User
from apps.core.private_media import PRIVATE_PREFIXES, PrivateUpload

_MEDIA = tempfile.mkdtemp(prefix="capimax-media-")


@override_settings(MEDIA_ROOT=_MEDIA)
class PrivateMediaTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_MEDIA, ignore_errors=True)

    def setUp(self):
        os.makedirs(os.path.join(_MEDIA, "kyc_documents", "2026", "10"), exist_ok=True)
        with open(os.path.join(_MEDIA, "kyc_documents", "2026", "10", "abc.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 secret")
        self.url = "/media/kyc_documents/2026/10/abc.pdf"

    def test_names_are_random_and_keep_the_extension(self):
        a = PrivateUpload("deposit_proofs")(None, "My Bank Receipt.PDF")
        b = PrivateUpload("deposit_proofs")(None, "My Bank Receipt.PDF")
        self.assertNotEqual(a, b)
        self.assertTrue(a.startswith("deposit_proofs/") and a.endswith(".pdf"))
        self.assertNotIn("Receipt", a)

    def test_anonymous_and_investors_get_404(self):
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.client.force_login(User.objects.create_user(email="inv@ex.com", password="pw-12345-strong"))
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_admin_gets_the_file(self):
        self.client.force_login(User.objects.create_user(email="adm@ex.com", password="pw-12345-strong",
                                                         is_staff=True, is_superuser=True))
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(b"".join(resp.streaming_content), b"%PDF-1.4 secret")
        self.assertEqual(resp["Cache-Control"], "private, no-store")

    def test_identity_documents_need_the_role_permission_and_are_audited(self):
        """B1: an identity document opened through the admin media link follows the same rule as the
        Control Center archive (role may view identity documents) and is written to the audit log."""
        from apps.control.models import AuditLog
        from apps.control.tests.helpers import staff

        for email, role in (("plain@ex.com", None), ("cs@ex.com", "customer_service"), ("ops@ex.com", "operations")):
            u = staff(email, role) if role else User.objects.create_user(email=email, password="pw-12345-strong",
                                                                         is_staff=True)
            self.client.force_login(u)
            self.assertEqual(self.client.get(self.url).status_code, 404, role)
        self.client.force_login(staff("comp@ex.com", "compliance"))
        before = AuditLog.objects.filter(action="view_document").count()
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, 200)
        b"".join(resp.streaming_content)
        row = AuditLog.objects.filter(action="view_document").latest("at")
        self.assertEqual(AuditLog.objects.filter(action="view_document").count(), before + 1)
        self.assertEqual((row.target_label, row.actor.email), ("kyc_documents", "comp@ex.com"))

    def test_no_escape_from_the_folder(self):
        self.client.force_login(User.objects.create_user(email="adm2@ex.com", password="pw-12345-strong",
                                                         is_staff=True, is_superuser=True))
        self.assertEqual(self.client.get("/media/kyc_documents/../../settings.py").status_code, 404)

    def test_every_private_field_uses_private_upload(self):
        from django.apps import apps
        from django.db.models import FileField

        for model in apps.get_models():
            for f in model._meta.fields:
                public = model._meta.app_label == "properties" or (model.__name__, f.name) == ("Profile", "avatar")
                if isinstance(f, FileField) and not public:
                    self.assertIsInstance(f.upload_to, PrivateUpload, f"{model.__name__}.{f.name}")
                    self.assertIn(f.upload_to.prefix, PRIVATE_PREFIXES)

    def test_saving_a_file_uses_the_random_name(self):
        from apps.owner_documents.models import OwnerDocument

        f = OwnerDocument._meta.get_field("file")
        name = f.generate_filename(None, "contract.pdf").replace("\\", "/")
        self.assertRegex(name, r"^owner_documents/\d{4}/\d{2}/[0-9a-f]{64}\.pdf$")
        self.assertIsInstance(ContentFile(b""), ContentFile)
