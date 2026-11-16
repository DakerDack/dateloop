import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.merge_ocr_reviews import merge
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
                row["reviewer"] = "reviewer-a"
                row["reviewed_at"] = "2026-11-11T06:00:00Z"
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
            self.assertEqual(result["keep"]["reviewer"], "reviewer-a")
            for region_id in ("move", "new"):
                self.assertEqual(result[region_id]["review_status"], "unreviewed")
                self.assertEqual(result[region_id]["confirmed_transcription"], "")
                self.assertEqual(result[region_id]["reviewer"], "")

    def test_only_complete_transcriptions_bound_to_current_crop_are_merged(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            studio = root / "studio"
            (studio / "images").mkdir(parents=True)
            Image.new("RGB", (80, 60), "black").save(studio / "images" / "sample.jpg")
            (studio / "image_index.csv").write_text(
                "review_id,archive_path,image_file,oriented_width,oriented_height\n"
                "sample,archive/sample.jpg,sample.jpg,80,60\n", encoding="utf-8",
            )
            regions = [region("first", 10), region("second", 30)]
            task = {"data": {"review_id": "sample", "source_image": "archive/sample.jpg"},
                    "annotations": [{"id": 42, "was_cancelled": False, "result": regions}]}
            export = root / "export.json"
            export.write_text(json.dumps([task]), encoding="utf-8")
            old = root / "empty.csv"
            old.write_text("review_id,annotation_region_id\n", encoding="utf-8")
            review_dir = root / "review"
            refresh(export, studio, old, review_dir)
            current = review_dir / "ocr_review.csv"
            current_rows = index_rows(current)
            result_bytes = json.dumps(regions, sort_keys=True, separators=(",", ":")).encode()
            batch_rows = [{
                "review_id": "sample", "annotation_id": "42", "region_id": rid,
                "result_sha256": hashlib.sha256(result_bytes).hexdigest(), "crop_sha256": row["crop_sha256"],
                "confirmed_transcription": "", "reviewer": "", "reviewed_at": "",
            } for rid, row in current_rows.items()]
            batch_path = root / "batch.csv"
            output = review_dir / "merged.csv"

            def submit_batch():
                with batch_path.open("w", encoding="utf-8", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=batch_rows[0])
                    writer.writeheader()
                    writer.writerows(batch_rows)
                return merge(export, current, batch_path, output)

            with self.assertRaisesRegex(ValueError, "no completed OCR review rows"):
                submit_batch()
            first = batch_rows[0]
            first.update(confirmed_transcription="May  2022", reviewer="reviewer-a", reviewed_at="2026-11-11T06:00:00")
            with self.assertRaisesRegex(ValueError, "timezone"):
                submit_batch()
            first["reviewed_at"] += "+00:00"
            digest = first["result_sha256"]
            first["result_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "different annotation result"):
                submit_batch()
            first["result_sha256"] = digest
            crop_path = review_dir / current_rows["first"]["crop_path"]
            crop_bytes = crop_path.read_bytes()
            crop_path.write_bytes(crop_bytes + b"changed")
            with self.assertRaisesRegex(ValueError, "different crop bytes"):
                submit_batch()
            self.assertFalse(output.exists())
            crop_path.write_bytes(crop_bytes)
            self.assertEqual(submit_batch(), {"confirmed_rows": 1, "newly_accepted": 1, "accepted_total": 1})
            rows = index_rows(output)
            self.assertEqual(rows["first"]["confirmed_transcription"], "May  2022")
            self.assertEqual(rows["first"]["reviewer"], "reviewer-a")
            self.assertEqual(rows["second"]["review_status"], "unreviewed")
            self.assertEqual(index_rows(current)["first"]["review_status"], "unreviewed")


if __name__ == "__main__":
    unittest.main()
