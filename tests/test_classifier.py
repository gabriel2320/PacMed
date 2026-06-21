import unittest

from pacmed.classifier import classify_text
from pacmed.pipeline import infer_role


class ClassifierTests(unittest.TestCase):
    def test_clinical_epicrisis(self):
        result = classify_text(
            "EPICRISIS\nPaciente con RUT 12.345.678-5. Diagnostico: neumonia. Alta medica.",
            rut_count=1,
        )
        self.assertEqual(result.category, "clinical")
        self.assertEqual(result.kind, "epicrisis")

    def test_literature(self):
        result = classify_text(
            "Abstract\nIntroduction\nMethods\nResults\nDiscussion\nReferences\nDOI: 10.1000/test",
            rut_count=0,
        )
        self.assertEqual(result.category, "literature")

    def test_urgency_kind(self):
        result = classify_text(
            "Dato de atencion de urgencia\nPaciente con dolor toracico. Diagnostico: observacion.",
            rut_count=1,
        )
        self.assertEqual(result.category, "clinical")
        self.assertEqual(result.kind, "urgencia")

    def test_single_clinician_rut_is_not_patient(self):
        classification = classify_text("EPICRISIS\nDiagnostico: neumonia\nDra. Demo Medica Rut: 18.456.789-K", rut_count=1)
        role, confidence = infer_role("Dra. Demo Medica Rut: 18.456.789-K RUT: Medico residente", classification, single_rut=True)
        self.assertEqual(role, "physician")
        self.assertGreaterEqual(confidence, 0.8)


if __name__ == "__main__":
    unittest.main()
