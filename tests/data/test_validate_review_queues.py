import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.validate_review_queues import validate_ocr


class ValidateReviewQueuesTest(unittest.TestCase):
    def test_ocr_queue_uses_review_csv_parent_for_crop_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            review_dir = root / "custom_review"
            crop_dir = review_dir / "ocr_crops"
            crop_dir.mkdir(parents=True)
            (crop_dir / "crop.png").write_bytes(b"crop")
            review_csv = review_dir / "ocr_review.csv"
            with review_csv.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=["review_id", "annotation_region_id", "crop_path", "review_status"])
                writer.writeheader()
                writer.writerow({"review_id": "img_1", "annotation_region_id": "b0001", "crop_path": "ocr_crops/crop.png", "review_status": "unreviewed"})
            manifest = review_dir / "manifest.json"
            manifest.write_text(json.dumps({"rows": [{"review_id": "img_1", "region_id": "b0001", "crop": "ocr_crops/crop.png"}]}), encoding="utf-8")

            report = validate_ocr(manifest, review_csv)

            self.assertEqual(report, {"rows": 1, "errors": []})


if __name__ == "__main__":
    unittest.main()
