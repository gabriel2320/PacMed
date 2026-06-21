import unittest

from pacmed.exporters import _deidentify_text


class ExporterDeidentificationTests(unittest.TestCase):
    def test_masks_common_phi_patterns(self):
        text = (
            "Paciente: Persona Demo RUT 12.345.678-5 telefono +56 9 1234 5678 "
            "correo juan@example.cl domicilio Av Siempre Viva 123 fecha de nacimiento 01/02/1980"
        )
        masked = _deidentify_text(text)
        self.assertNotIn("12.345.678-5", masked)
        self.assertNotIn("juan@example.cl", masked)
        self.assertNotIn("+56 9 1234 5678", masked)
        self.assertIn("[NOMBRE]", masked)
        self.assertIn("[DIRECCION]", masked)
        self.assertIn("[FECHA_NACIMIENTO]", masked)


if __name__ == "__main__":
    unittest.main()
