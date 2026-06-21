import unittest
from datetime import date
from types import SimpleNamespace

from pacmed.api import services


class CaseReconstructionTests(unittest.TestCase):
    def test_rut_text_patterns_include_common_variants(self):
        patterns = services._rut_text_patterns("10642398-9")

        self.assertIn("%10642398-9%", patterns)
        self.assertIn("%106423989%", patterns)
        self.assertIn("%10.642.398-9%", patterns)

    def test_document_candidate_auto_eligible_requires_signal(self):
        eligible = SimpleNamespace(
            status="extracted",
            doc_category="clinical",
            extracted_chars=1200,
            document_date=date(2026, 6, 21),
            assertion_count=0,
        )
        weak = SimpleNamespace(
            status="extracted",
            doc_category="clinical",
            extracted_chars=1200,
            document_date=None,
            assertion_count=0,
        )

        self.assertTrue(services._document_candidate_auto_eligible(eligible))
        self.assertFalse(services._document_candidate_auto_eligible(weak))

    def test_document_candidate_reason_marks_rut_text(self):
        row = SimpleNamespace(
            status="extracted",
            doc_category="clinical",
            extracted_chars=900,
            document_date=None,
            assertion_count=3,
            match_type="rut_text",
        )

        self.assertEqual(services._document_candidate_reason(row, already=False, auto_eligible=True), "RUT encontrado en texto fuente")


if __name__ == "__main__":
    unittest.main()
