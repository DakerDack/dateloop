import csv
import json
import tempfile
import unittest
from pathlib import Path

from scripts.score_annotation_efficiency_trial import match_count, score


def outcome(task, account, lead_time, offsets):
    def region(x):
        return {
            "type": "rectanglelabels",
            "value": {"x": x, "y": 10, "width": 20, "height": 10, "rectanglelabels": ["date_region"]},
        }

    annotation = {
        "id": account, "completed_by": account, "created_at": "2026-11-14T01:00:00Z",
        "lead_time": lead_time, "was_cancelled": False, "result": [region(x) for x in offsets],
    }
    return {**task, "id": account, "annotations": [annotation]}


class AnnotationEfficiencyTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.trial = root / "trial"
        self.exports = root / "exports"
        self.trial.mkdir()
        self.exports.mkdir()
        tasks = {
            rid: {"data": {"trial_id": rid, "image": f"/images/{rid}.jpg"}}
            for rid in ("one", "two")
        }
        self.write(self.trial / "reference_without_predictions.json", list(tasks.values()))
        first, second = outcome(tasks["one"], 5, None, [10]), outcome(tasks["two"], 5, None, [10, 40])
        second["id"] = second["annotations"][0]["id"] = 6
        self.write(self.exports / "reference.json", [first, second])
        with (self.trial / "assignments_private.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["trial_id", "review_id", "reviewer", "mode", "source_box_count_stratum"])
            for n, (rid, reviewer, mode, stratum, account, seconds, regions) in enumerate([
                ("one", "r1", "manual", "single", 1, 8, [10, 10]),
                ("one", "r2", "assisted", "single", 2, 4, [10]),
                ("two", "r1", "assisted", "multiple", 1, 5, [10, 40]),
                ("two", "r2", "manual", "multiple", 2, 0, [10]),
            ], 1):
                writer.writerow([rid, f"upload-{rid}", reviewer, mode, stratum])
                file_name = f"{reviewer}_{mode}.json"
                self.write(self.trial / file_name, [tasks[rid]])
                item = outcome(tasks[rid], account, seconds, regions)
                item["id"] = n
                self.write(self.exports / file_name, [item])

    @staticmethod
    def write(path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_real_export_fields_drive_paired_metrics(self):
        result = score(self.trial, self.exports)
        stats = result["overall"]
        self.assertEqual(stats["valid_time_pairs"], 1)
        self.assertEqual(stats["median_paired_assisted_minus_manual_seconds"], -4)
        self.assertEqual(stats["arms"]["manual"]["timing_exclusions"], {"missing_or_invalid_lead_time": 1})
        self.assertEqual(stats["arms"]["manual"]["missed_rate"], 1 / 3)
        self.assertEqual(stats["arms"]["manual"]["unmatched_submitted"], 1)
        self.assertEqual(stats["arms"]["assisted"]["missed"], 0)
        self.assertEqual(result["strata"]["multiple"]["arms"]["manual"]["missed_rate"], 0.5)

    def test_blank_reference_cannot_include_predictions(self):
        path = self.exports / "reference.json"
        data = json.loads(path.read_bytes())
        data[0]["predictions"] = [{"result": []}]
        self.write(path, data)
        with self.assertRaisesRegex(ValueError, "a blank task has predictions"):
            score(self.trial, self.exports)

    def test_matching_handles_an_overlapping_alternative(self):
        reference = [(0, 0, 10, 10), (4, 0, 14, 10)]
        submitted = [(2, 0, 12, 10), (0, 0, 10, 10)]
        self.assertEqual(match_count(submitted, reference), 2)


if __name__ == "__main__":
    unittest.main()
