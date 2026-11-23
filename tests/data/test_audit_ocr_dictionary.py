import tempfile
import unittest
from pathlib import Path

from scripts.audit_ocr_dictionary import audit


class OcrDictionaryAuditTest(unittest.TestCase):
    def test_source_only_flags_do_not_change_accepted_text_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            dictionary = root / "dict.txt"
            dictionary.write_bytes(b"0\r\n1\r\n.\r\n")
            review = root / "review.csv"
            review_bytes = (
                "crop_id,source_transcription,confirmed_transcription,review_status\n"
                "a,0.1,0 1,accepted\n"
                "b,\u0660\u0661,,unreviewed\n"
            ).encode("utf-8-sig")
            review.write_bytes(review_bytes)

            report = audit(review, dictionary, True, 3)
            self.assertEqual(report["accepted"]["rows"], 1)
            self.assertEqual(report["accepted"]["flagged_rows"], 0)
            self.assertEqual(report["source_only"]["flagged_rows"], 1)
            self.assertEqual(set(report["source_only"]["missing_characters"]), {"U+0660", "U+0661"})
            strict = audit(review, dictionary, False, 2)
            self.assertEqual(strict["accepted"]["issues_by_type"], {"missing_dictionary_character": 1, "too_long": 1})
            self.assertEqual(review.read_bytes(), review_bytes)


if __name__ == "__main__":
    unittest.main()
