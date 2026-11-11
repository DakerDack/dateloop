import csv
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.refresh_ocr_review import refresh


def region(region_id, x):
    return {
        "id": region_id, "type": "rectanglelabels", "original_width": 80, "original_height": 60,
        "value": {"x": x, "y": 20, "width": 20, "height": 20, "rectanglelabels": ["date_region"]},
    }


def index_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return {row["annotation_region_id"]: row for row in csv.DictReader(stream)}


class RefreshOcrReviewTest(unittest.TestCase):
    def test_moved_and_new_regions_need_transcription_review(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            studio = root / "studio"
            (studio / "images").mkdir(parents=True)
            Image.new("RGB", (80, 60), "black").save(studio / "images" / "sample.jpg")
            (studio / "image_index.csv").write_text(
                "review_id,archive_path,image_file,oriented_width,oriented_height\n"
                "sample,archive/sample.jpg,sample.jpg,80,60\n", encoding="utf-8",
            )
            export = root / "export.json"
            regions = [region("keep", 10), region("move", 30)]
            annotation = {"id": 42, "was_cancelled": False, "result": regions}
            task = {"data": {"review_id": "sample", "source_image": "archive/sample.jpg"},
                    "annotations": [annotation]}
            export.write_text(json.dumps([task]), encoding="utf-8")
            old_csv = root / "empty.csv"
            old_csv.write_text("review_id,annotation_region_id\n", encoding="utf-8")
            original = root / "original"
            refresh(export, studio, old_csv, original)
            old_csv = original / "ocr_review.csv"
            rows = list(index_rows(old_csv).values())
            for row in rows:
                row["review_status"] = "accepted"
                row["confirmed_transcription"] = "EXP 2026/11/11"
            with old_csv.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
            regions[1]["value"]["width"] = 30
            regions.append(region("new", 50))
            export.write_text(json.dumps([task]), encoding="utf-8")
            current = root / "current"
            summary = refresh(export, studio, old_csv, current)
            result = index_rows(current / "ocr_review.csv")
            self.assertEqual(summary["transcriptions_carried_forward"], 1)
            self.assertEqual(result["keep"]["confirmed_transcription"], "EXP 2026/11/11")
            for region_id in ("move", "new"):
                self.assertEqual(result[region_id]["review_status"], "unreviewed")
                self.assertEqual(result[region_id]["confirmed_transcription"], "")


if __name__ == "__main__":
    unittest.main()
