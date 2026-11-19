import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.audit_a_downstream_blockers import audit


class AuditADownstreamBlockersTest(unittest.TestCase):
    def make_review_dir(self, root: Path) -> None:
        (root / "ocr_from_ls_20261111").mkdir(parents=True)
        (root / "dateloop_v0_auto_candidate" / "pool").mkdir(parents=True)
        with (root / "detection_review.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["review_id", "review_status"])
            writer.writeheader()
            writer.writerows([{"review_id": "a", "review_status": "accepted"}, {"review_id": "b", "review_status": "unreviewed"}])
        with (root / "image_groups.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["review_id", "group_review_status"])
            writer.writeheader()
            writer.writerows([{"review_id": "a", "group_review_status": "confirmed"}, {"review_id": "b", "group_review_status": "provisional"}])
        with (root / "ocr_from_ls_20261111" / "ocr_review.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["crop_id", "review_status"])
            writer.writeheader()
            writer.writerows([{"crop_id": "a", "review_status": "accepted"}, {"crop_id": "b", "review_status": "unreviewed"}])

    def test_reports_blockers_without_mutating_review_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_review_dir(root)
            result = audit(root)
            self.assertTrue(result["read_only"])
            self.assertEqual(result["counts"]["detection_accepted"], 1)
            self.assertEqual(result["counts"]["groups_provisional"], 1)
            self.assertEqual(result["counts"]["ocr_accepted"], 1)
            self.assertEqual({item["id"] for item in result["blockers"]}, {"detection_review", "group_freeze", "ocr_review", "candidate_pool_source"})

    def test_empty_pool_is_not_promoted_to_real_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_review_dir(root)
            result = audit(root)
            self.assertEqual(result["counts"]["candidate_pool_rows"], 0)
            self.assertTrue(result["source_predictions_are_not_human_truth"])


if __name__ == "__main__":
    unittest.main()
