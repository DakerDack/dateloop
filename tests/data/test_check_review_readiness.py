import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_review_readiness.py"


class ReviewReadinessTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.review = Path(temp.name)
        self.log = self.review / "detection_review.csv"
        self.export = self.review / "label_studio_reviewed.json"
        (self.review / "image_groups.csv").write_text(
            "review_id,archive_path,group_id,group_review_status\n"
            "sample,source/sample.jpg,group,accepted\n",
            encoding="utf-8",
        )
        (self.review / "ocr_review.csv").write_text(
            "crop_id,review_id,crop_path,confirmed_transcription,review_status\n"
            "crop,sample,crop.png,2026/11/11,accepted\n",
            encoding="utf-8",
        )
        (self.review / "crop.png").touch()
        self.write_export(width=20)

    def write_export(self, width):
        self.export.write_text(
            json.dumps([{
                "data": {"review_id": "sample", "source_image": "source/sample.jpg"},
                "annotations": [{
                    "id": 42,
                    "was_cancelled": False,
                    "parent_prediction": 7,
                    "result": [{"id": "region", "value": {"width": width}}],
                }],
            }]),
            encoding="utf-8",
        )

    def run_check(self, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--review-dir", str(self.review), *extra],
            capture_output=True, text=True, encoding="utf-8",
        )

    def test_submitted_prediction_requires_review(self):
        missing = self.run_check()
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertEqual(json.loads(missing.stdout)["issues_by_type"], {"missing_detection_review_log": 1})
        prepared = self.run_check("--prepare-detection-review")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        pending = self.run_check()
        self.assertEqual(pending.returncode, 1, pending.stderr)
        self.assertEqual(json.loads(pending.stdout)["issues_by_type"], {"detection_review_pending": 1})

    def test_edit_with_same_annotation_id_invalidates_review(self):
        prepared = self.run_check("--prepare-detection-review")
        self.assertEqual(prepared.returncode, 0, prepared.stderr)
        with self.log.open(encoding="utf-8", newline="") as stream:
            header, row = list(csv.reader(stream))
        row[header.index("review_status")] = "accepted"
        with self.log.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([header, row])
        missing_provenance = self.run_check()
        self.assertEqual(missing_provenance.returncode, 1)
        self.assertEqual(json.loads(missing_provenance.stdout)["issues_by_type"],
                         {"detection_review_missing_provenance": 1})
        row[header.index("reviewer")] = "reviewer-a"
        row[header.index("reviewed_at")] = "2026-11-11T14:00:00+08:00"
        with self.log.open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([header, row])
        repeat = self.run_check("--prepare-detection-review")
        self.assertEqual(repeat.returncode, 1)
        accepted = self.run_check()
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertEqual(json.loads(accepted.stdout)["detection_images_accepted"], 1)
        self.write_export(width=25)
        changed = self.run_check()
        self.assertEqual(changed.returncode, 1, changed.stderr)
        self.assertEqual(json.loads(changed.stdout)["issues_by_type"], {"detection_review_export_mismatch": 1})


if __name__ == "__main__":
    unittest.main()
