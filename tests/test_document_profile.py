import unittest

from pacmed.document_profile import build_document_profile, classify_ruts_by_role, split_document_sections


EPICRISIS_SAMPLE = """
EPICRISIS
Datos del Paciente
Nombre: Paciente Demo Cardiaco
Genero: Masculino
Edad: 61 anos
RUT: 17.654.321-3
Fecha de ingreso: 02/05/2025
Fecha de egreso: 05/05/2025
Hospital de origen: Hospital San Juan de Dios
Servicio tratante: Unidad de Paciente Critico

Diagnosticos de Ingreso
Sindrome coronario agudo con supradesnivel del segmento ST.
Hipertension arterial.
Diabetes mellitus tipo 2 insulino-requiriente.

Historia Clinica
Paciente masculino de 61 anos con antecedentes de hipertension arterial, diabetes mellitus tipo 2 y dislipidemia.
Usuario habitual de losartan 50 mg cada 12 horas, metformina 850 mg diarios e insulina glargina 20 UI.
El 02/05/2025 se realiza coronariografia con colocacion de stent medicado.

Evolucion
Troponina elevada 5.916 ng/L.
Ecocardiografia con FEVI del 46%.

Diagnosticos de Egreso
Sindrome coronario agudo con supradesnivel del segmento ST resuelto.
Enfermedad coronaria critica con stent medicado.

Indicaciones al Alta
Aspirina 100 mg diarios via oral.
Clopidogrel 75 mg diarios via oral por 1 ano.
Control con diabetologia en centro de referencia.
Signos de alarma: acudir a urgencias en caso de dolor toracico persistente.

Dra. Demo Medica Local
Rut: 18.456.789-K
RUT: Medico residente
"""


class DocumentProfileTests(unittest.TestCase):
    def test_segments_epicrisis_sections(self):
        sections = split_document_sections(EPICRISIS_SAMPLE)
        section_types = {section.section_type for section in sections}
        self.assertIn("patient_data", section_types)
        self.assertIn("admission_diagnoses", section_types)
        self.assertIn("discharge_diagnoses", section_types)
        self.assertIn("discharge_instructions", section_types)

    def test_classifies_patient_and_clinician_ruts(self):
        sections = split_document_sections(EPICRISIS_SAMPLE)
        mentions = classify_ruts_by_role(EPICRISIS_SAMPLE, sections)
        patient_ruts = [item["rut_norm"] for item in mentions if item["role"] == "patient"]
        clinician_ruts = [item["rut_norm"] for item in mentions if item["role"] == "clinician"]
        self.assertIn("17654321-3", patient_ruts)
        self.assertIn("18456789-K", clinician_ruts)

    def test_extracts_profile_facts_with_evidence(self):
        sections, profile, facts = build_document_profile(EPICRISIS_SAMPLE, document_kind="epicrisis")
        self.assertEqual(profile["patient"]["rut_norm"], "17654321-3")
        self.assertIn("18456789-K", profile["patient"]["clinician_ruts"])
        fact_types = {fact["fact_type"] for fact in facts}
        self.assertIn("diagnosis", fact_types)
        self.assertIn("medication", fact_types)
        self.assertIn("procedure", fact_types)
        self.assertIn("observation", fact_types)
        self.assertTrue(all(fact.get("evidence_text") for fact in facts))
        self.assertTrue(all(fact.get("section_type") for fact in facts))

    def test_clinician_only_rut_is_not_patient(self):
        text = "EPICRISIS\nDiagnostico: neumonia.\n\nDra. Demo Medica\nRut: 18.456.789-K\nRUT: Medico residente"
        _, profile, _ = build_document_profile(text, document_kind="epicrisis")
        self.assertIsNone(profile["patient"]["rut_norm"])
        self.assertIn("18456789-K", profile["patient"]["clinician_ruts"])


if __name__ == "__main__":
    unittest.main()
