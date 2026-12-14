"""DF — data foundation (proposal §05): stable unified identifiers on every list, found by search."""
from django.test import TestCase
from rest_framework.test import APIClient

from apps.control import refs
from apps.control.datasets import NO_OWN_REF, all_datasets
from apps.control.models import AuditLog

from .helpers import staff


class UnifiedReferencesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.gm = staff("gmdf@ex.com", superuser=True)

    def test_every_list_of_records_with_a_reference_shows_it_first(self):
        for key, ds in all_datasets().items():
            if key in NO_OWN_REF:
                continue
            try:
                label = ds.base_queryset().model._meta.label_lower
            except Exception:
                continue
            if label in refs.REF_SPEC:
                self.assertEqual(ds.columns[0].key, "ref", key)

    def test_documents_and_valuations_have_their_own_reference_and_record_page(self):
        ds = all_datasets()
        self.assertEqual(ds["property_documents"].entity, "property_document")
        self.assertEqual(ds["valuations"].entity, "valuation")
        self.assertEqual(refs.ref_for("properties.propertydocument", 56), "PDC-56")
        self.assertEqual(refs.ref_for("properties.valuationreport", 7), "VAL-7")
        # …and search reads the prefix back to its record type
        self.assertEqual(refs.PREFIX_TO_LABEL["PDC"], "properties.propertydocument")
        self.assertEqual(refs.PREFIX_TO_LABEL["VAL"], "properties.valuationreport")

    def test_search_finds_a_short_numeric_reference(self):
        entry = AuditLog.objects.create(action=AuditLog.Action.EXPORT, target_type="control.dashboard",
                                        target_id="summary")
        c = APIClient()
        c.force_authenticate(self.gm)
        r = c.get("/api/control/search/", {"q": refs.ref(entry)})
        self.assertEqual([h.get("ref") for h in r.json()["exact"]], [refs.ref(entry)])
        self.assertIsNone(refs.resolve("INV-AB"))        # a UUID reference still needs 4 characters
