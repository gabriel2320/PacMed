import unittest

from pacmed.registry import parse_handover_text


class RegistryParsingTests(unittest.TestCase):
    def test_handover_table_rows_extract_patient_rows(self):
        text = """
ENTREGA DE TURNO MEDICO
DATOS DEL PACIENTE
DIAGNOSTICOS
EXAMENES
PLAN
263
Ana
Perez
Soto
12345678-5
59
01.04.23
Urgencia
1. Shock septico urinario
2. Diabetes mellitus
139
26.8/8.9
4.13
Pendiente traslado a sala
ATB ertapenem
262
Luis
Diaz
Rojas
11111111-1
73 anos
20.03.23
UCI
1. Compromiso de consciencia
2. ERC en HD
129
25/8.3
Dialisis trisemanal
"""
        rows = parse_handover_text(text)

        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0].bed, "263")
        self.assertEqual(rows[0].patient_label, "Ana Perez Soto")
        self.assertEqual(rows[0].rut_norm, "12345678-5")
        self.assertEqual(rows[0].document_date.isoformat(), "2023-04-01")
        self.assertEqual(rows[0].unit, "Urgencia")
        self.assertIn("Shock septico", rows[0].diagnosis_text or "")
        self.assertIn("Pendiente traslado", rows[0].pending_text or "")
        self.assertIn("ertapenem", rows[0].treatment_text or "")
        self.assertEqual(rows[1].bed, "262")
        self.assertEqual(rows[1].patient_label, "Luis Diaz Rojas")
        self.assertEqual(rows[1].unit, "UCI")


if __name__ == "__main__":
    unittest.main()
