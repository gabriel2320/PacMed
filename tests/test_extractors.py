import tempfile
import unittest
from pathlib import Path

from pacmed.extractors import is_supported_document, iter_supported_files


class ExtractorDiscoveryTests(unittest.TestCase):
    def test_ignores_office_lock_files(self):
        self.assertFalse(is_supported_document(Path("~$epicrisis.docx")))
        self.assertTrue(is_supported_document(Path("epicrisis.docx")))

    def test_iter_supported_files_skips_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "~$lock.docx").write_text("", encoding="utf-8")
            (root / "real.docx").write_text("", encoding="utf-8")
            files = iter_supported_files(root)
        self.assertEqual([item.name for item in files], ["real.docx"])


if __name__ == "__main__":
    unittest.main()
