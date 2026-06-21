import unittest
from types import SimpleNamespace

from pacmed.api import case_engine


class CaseEngineTests(unittest.TestCase):
    def test_patient_safe_slice_starts_near_target_rut_not_previous_patient(self):
        text = (
            "Paciente previo\n"
            "Nombre: Ana Ejemplo\n"
            "RUT: 11.111.111-1\n"
            "Evolucion extensa que no debe entrar al caso.\n\n"
            "Paciente objetivo\n"
            "Nombre: Bruno Ejemplo\n"
            "RUT: 22.222.222-2\n"
            "Diagnostico: neumonia grave.\n"
            "Plan: antibioticos y control.\n"
        )

        sliced, start, end = case_engine._patient_safe_text_slice(text, "22222222-2", "entrega_turno", len(text))

        self.assertGreater(start, 0)
        self.assertLess(end, len(text) + 1)
        self.assertIn("Bruno Ejemplo", sliced)
        self.assertIn("neumonia grave", sliced)
        self.assertNotIn("Ana Ejemplo", sliced)

    def test_patient_safe_slice_rejects_ambiguous_multi_patient_document(self):
        text = "RUT: 11.111.111-1\nDato A\nRUT: 22.222.222-2\nDato B"

        with self.assertRaises(ValueError):
            case_engine._patient_safe_text_slice(text, "33333333-3", "entrega_turno", len(text))

    def test_patient_safe_slice_rejects_clinician_rut_as_target(self):
        text = (
            "EPICRISIS\nPaciente sin RUT visible.\nDiagnostico: neumonia.\n\n"
            "Dra. Demo Medica\nRut: 18.456.789-K\nRUT: Medico residente\n"
        )

        with self.assertRaises(ValueError):
            case_engine._patient_safe_text_slice(text, "18456789-K", "epicrisis", len(text))

    def test_case_prompt_has_patient_header_and_source_labels(self):
        case = SimpleNamespace(id=9, title="Caso prueba")
        person = SimpleNamespace(id=7, rut_norm="22222222-2")
        sources = [
            case_engine.ContextSource(
                label="S1",
                source_kind="handover_row",
                source_id=1,
                file_id=10,
                patient_id=7,
                rut_norm="22222222-2",
                event_date=None,
                title="Entrega",
                text="Diagnostico: neumonia",
                source_hash="abc",
            )
        ]

        prompt, evidence_hash = case_engine.build_case_prompt(case, person, sources)

        self.assertIn("case_id=9", prompt)
        self.assertIn("patient_id=7", prompt)
        self.assertIn("rut_norm=22222222-2", prompt)
        self.assertIn("[S1]", prompt)
        self.assertTrue(evidence_hash)

    def test_extractive_summary_is_cited_and_not_ollama_dependent(self):
        case = SimpleNamespace(id=9, title="Caso prueba")
        person = SimpleNamespace(id=7, rut_norm="22222222-2")
        sources = [
            case_engine.ContextSource(
                label="S1",
                source_kind="fact",
                source_id=1,
                file_id=10,
                patient_id=7,
                rut_norm="22222222-2",
                event_date=None,
                title="Diagnostico",
                text="Diagnostico: neumonia grave\nTratamiento: antibioticos",
                source_hash="abc",
            )
        ]

        summary = case_engine.build_extractive_case_summary(case, person, sources, "abc123")

        self.assertIn("Resumen extractivo", summary)
        self.assertIn("[S1]", summary)
        self.assertIn("neumonia grave", summary)


if __name__ == "__main__":
    unittest.main()
