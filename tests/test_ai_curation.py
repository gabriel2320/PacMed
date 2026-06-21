import unittest
from types import SimpleNamespace

from pacmed.api import services


class AiCurationGuardrailsTests(unittest.TestCase):
    def test_ai_confidence_replaces_zero_template_artifact(self):
        self.assertEqual(services._ai_confidence(0.0, fallback=0.55), 0.55)
        self.assertEqual(services._ai_confidence("0", fallback=0.6), 0.6)
        self.assertEqual(services._ai_confidence(0.82, fallback=0.5), 0.82)

    def test_valid_evidence_rejects_boolean_placeholders(self):
        self.assertIsNone(services._valid_evidence_text("Si"))
        self.assertIsNone(services._valid_evidence_text("No"))
        self.assertIsNone(services._valid_evidence_text("N/A"))
        self.assertEqual(
            services._valid_evidence_text("Diagnostico: neumonia adquirida en la comunidad"),
            "Diagnostico: neumonia adquirida en la comunidad",
        )

    def test_fact_suggestions_require_textual_evidence(self):
        insight = SimpleNamespace(
            problems=[{"text": "neumonia", "evidence": "Diagnostico: neumonia basal derecha", "confidence": 0.8}],
            medications=[{"name": "paracetamol", "evidence": "Si", "confidence": 0.9}],
            exams=[],
            procedures=[],
            care_plan=[],
            warnings=[],
        )

        facts = services._fact_suggestions_from_insight(insight)

        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["fact_type"], "diagnosis")
        self.assertEqual(facts[0]["evidence"], "Diagnostico: neumonia basal derecha")


if __name__ == "__main__":
    unittest.main()
