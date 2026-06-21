import unittest
from datetime import date

from pacmed.clinical import extract_clinical_assertions, extract_clinical_fields, extract_document_date


class ClinicalExtractionTests(unittest.TestCase):
    def test_extract_assertions_from_headers(self):
        text = "\n".join(
            [
                "Diagnostico: neumonia adquirida en la comunidad",
                "Medicamentos: amoxicilina/acido clavulanico",
                "Alergias: sin alergias conocidas",
                "Procedimientos: radiografia de torax",
            ]
        )
        assertions = extract_clinical_assertions(text)
        by_type = {item.assertion_type: item for item in assertions}

        self.assertEqual(by_type["diagnosis"].text_value, "neumonia adquirida en la comunidad")
        self.assertEqual(by_type["medication"].text_value, "amoxicilina/acido clavulanico")
        self.assertTrue(by_type["allergy"].negated)
        self.assertEqual(by_type["procedure"].text_value, "radiografia de torax")

    def test_extract_lab_observation(self):
        assertions = extract_clinical_assertions("Laboratorio: creatinina 1.2 mg/dL")
        self.assertTrue(any(item.assertion_type == "observation" for item in assertions))

    def test_extract_assertions_from_common_header_variants(self):
        text = "\n".join(
            [
                "Diagnostico de egreso: insuficiencia cardiaca descompensada",
                "Tratamiento al alta: furosemida 40 mg cada 12 horas",
                "Procedimiento realizado: cardioversion electrica",
                "Examenes de laboratorio: PCR 20 mg/L",
            ]
        )
        assertions = extract_clinical_assertions(text)
        values = {(item.assertion_type, item.text_value) for item in assertions}

        self.assertIn(("diagnosis", "insuficiencia cardiaca descompensada"), values)
        self.assertIn(("medication", "furosemida 40 mg cada 12 horas"), values)
        self.assertIn(("procedure", "cardioversion electrica"), values)
        self.assertTrue(any(item.assertion_type == "observation" for item in assertions))

    def test_extract_assertions_from_narrative_lines(self):
        text = "\n".join(
            [
                "Diagnosticos de egreso neumonia basal derecha",
                "Antecedentes morbidos hipertension arterial; diabetes mellitus tipo 2",
                "Se realiza colecistectomia laparoscopica",
                "Se indica control con cardiologia",
            ]
        )
        assertions = extract_clinical_assertions(text)
        values = {(item.assertion_type, item.text_value) for item in assertions}

        self.assertIn(("diagnosis", "neumonia basal derecha"), values)
        self.assertIn(("history", "hipertension arterial"), values)
        self.assertIn(("history", "diabetes mellitus tipo 2"), values)
        self.assertIn(("procedure", "colecistectomia laparoscopica"), values)
        self.assertIn(("care_plan", "control con cardiologia"), values)

    def test_fields_from_assertions(self):
        fields = extract_clinical_fields("Diagnostico: neumonia\nPlan: control")
        self.assertEqual(fields["diagnosticos"], ["neumonia"])
        self.assertEqual(fields["plan"], ["control"])

    def test_extract_document_date_prioritizes_clinical_date(self):
        text = "\n".join(
            [
                "Fecha nacimiento: 01/01/1980",
                "Fecha atencion: 20/06/2026",
                "Diagnostico: dolor abdominal",
            ]
        )
        self.assertEqual(extract_document_date(text, today=date(2026, 6, 20)), date(2026, 6, 20))

    def test_extract_document_date_month_name(self):
        self.assertEqual(
            extract_document_date("Fecha de ingreso: 5 de junio de 2025", today=date(2026, 6, 20)),
            date(2025, 6, 5),
        )


if __name__ == "__main__":
    unittest.main()
