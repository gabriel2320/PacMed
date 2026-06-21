import unittest

from pacmed.literature import chunk_literature


class LiteratureChunkTests(unittest.TestCase):
    def test_avoids_micro_chunks_from_headings(self):
        text = "\n".join(
            [
                "INTRODUCTION",
                "a" * 1200,
                "METHODS",
                "b" * 1200,
                "RESULTS",
                "c" * 1200,
            ]
        )
        chunks = chunk_literature(text, max_chars=12000, min_chars=2500)
        self.assertLessEqual(len(chunks), 2)
        self.assertGreaterEqual(chunks[0].token_estimate, 600)


if __name__ == "__main__":
    unittest.main()
