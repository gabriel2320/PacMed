import unittest

from pacmed.rut import calculate_dv, find_ruts, normalize_rut, validate_rut


class RutTests(unittest.TestCase):
    def test_calculate_dv(self):
        self.assertEqual(calculate_dv("12345678"), "5")

    def test_normalize_rut(self):
        self.assertEqual(normalize_rut("12.345.678-5"), "12345678-5")
        self.assertEqual(normalize_rut("123456785"), "12345678-5")

    def test_validate_invalid(self):
        self.assertFalse(validate_rut("12.345.678-9"))

    def test_find_ruts(self):
        text = "Paciente Demo RUN: 12.345.678-5 ingresa por fiebre."
        matches = find_ruts(text)
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].rut_norm, "12345678-5")


if __name__ == "__main__":
    unittest.main()
