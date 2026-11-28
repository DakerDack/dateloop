import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.prepare_ocr_review_batch import prepare


class PrepareOcrReviewBatchTest(unittest.TestCase):
    def test_prepares_only_unreviewed_rows_and_keeps_source_as_hint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current_dir = root / "ocr"
            current_dir.mkdir()
            crop_dir = current_dir / "ocr_crops"
            crop_dir.mkdir()
            crop = crop_dir / "img_1_box0001.png"
            crop.write_bytes(b"crop")
            digest = hashlib.sha256(b"crop").hexdigest()
            current = current_dir / "ocr_review.csv"
            with current.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=["review_id", "annotation_id", "annotation_region_id", "crop_path", "crop_sha256", "source_transcription", "confirmed_transcription", "review_status"])
                writer.writeheader()
                writer.writerow({"review_id":"img_1", "annotation_id":"1", "annotation_region_id":"b0001", "crop_path":"ocr_crops/img_1_box0001.png", "crop_sha256":digest, "source_transcription":"2025/01/28", "confirmed_transcription":"", "review_status":"unreviewed"})
                writer.writerow({"review_id":"img_2", "annotation_id":"2", "annotation_region_id":"b0001", "crop_path":"ocr_crops/img_2_box0001.png", "crop_sha256":digest, "source_transcription":"2025/01/29", "confirmed_transcription":"2025/01/29", "review_status":"accepted"})
            export = root / "export.json"
            export.write_text(json.dumps([{"id":1,"project":1,"data":{"review_id":"img_1"},"annotations":[{"id":1,"was_cancelled":False,"result":[{"id":"b0001","type":"rectanglelabels"}]}]}]), encoding="utf-8")
            output = root / "packet" / "index.html"
            self.assertEqual(prepare(current, export, output, 100), 1)
            text = output.read_text(encoding="utf-8")
            self.assertIn("2025/01/28", text)
            self.assertIn("confirmed_transcription", text)
            self.assertNotIn("2025/01/29", text)


if __name__ == "__main__":
    unittest.main()
