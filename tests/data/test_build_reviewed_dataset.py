import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from scripts.build_reviewed_dataset import build, sha256
from scripts.check_review_readiness import DETECTION_FIELDS, detection_records
from scripts.plan_group_splits import make_plan, reviewed_rows
from scripts.refresh_ocr_review import refresh


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


class BuildReviewedDatasetTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        studio = root / "studio"
        (studio / "images").mkdir(parents=True)
        index, groups, tasks = [], [], []
        for i in range(3):
            rid = f"sample_{i}"
            archive = f"source/{rid}.jpg"
            filename = f"{rid}.jpg"
            Image.new("RGB", (80, 60), (i * 80, 20, 20)).save(studio / "images" / filename)
            index.append({
                "review_id": rid, "archive_path": archive, "image_file": filename,
                "oriented_width": 80, "oriented_height": 60,
            })
            groups.append({
                "review_id": rid, "archive_path": archive, "group_id": f"group_{i}",
                "group_review_status": "accepted",
            })
            tasks.append({
                "data": {"review_id": rid, "source_image": archive},
                "annotations": [{"id": i + 1, "was_cancelled": False, "result": [{
                    "id": "region", "type": "rectanglelabels", "original_width": 80, "original_height": 60,
                    "value": {"x": 20, "y": 20, "width": 30, "height": 20, "rectanglelabels": ["date_region"]},
                }]}],
            })
        write_csv(studio / "image_index.csv", index[0], index)
        group_path = root / "groups.csv"
        write_csv(group_path, groups[0], groups)
        plan = root / "split.json"
        plan.write_text(json.dumps(make_plan(reviewed_rows(group_path, studio), (7, 2, 1))), encoding="utf-8")
        export = root / "export.json"
        export.write_text(json.dumps(tasks), encoding="utf-8")
        issues = []
        records = detection_records(export, {row["review_id"]: row["archive_path"] for row in groups}, issues)
        self.assertFalse(issues)
        detection = root / "detection.csv"
        write_csv(detection, DETECTION_FIELDS, [
            dict(zip(DETECTION_FIELDS, (rid, annotation_id, digest, "accepted", "reviewer-a", "2026-11-11T06:00:00Z")))
            for rid, (annotation_id, digest) in records.items()
        ])
        old = root / "old.csv"
        old.write_text("review_id,annotation_region_id\n", encoding="utf-8")
        crops = root / "crops"
        refresh(export, studio, old, crops)
        ocr = crops / "ocr_review.csv"
        rows = read_csv(ocr)
        for row in rows:
            row["review_status"] = "accepted"
            row["confirmed_transcription"] = "EXP  2026/11/11"
        write_csv(ocr, rows[0], rows)
        self.args = SimpleNamespace(
            output=root / "release", groups=group_path, label_studio_dir=studio, split_plan=plan,
            detection_export=export, detection_review=detection, ocr_review=ocr,
            dataset_alias="dateloop-fixture", previous_locked_list=None, previous_locked_list_sha256=None,
        )

    def test_builds_traceable_model_inputs_and_keeps_locked_annotations(self):
        counts = build(self.args)
        self.assertEqual(counts, {"total": 3, "train": 1, "val": 1, "locked_test": 1, "ocr_crops_total": 3})
        out = self.args.output
        manifest = json.loads((out / "handoff_manifest_local.json").read_text(encoding="utf-8"))
        for row in manifest["rows"]:
            self.assertEqual(sha256((out / row["annotation_path"]).read_bytes()), row["annotation_sha256"])
            self.assertEqual((out / row["yolo_label_path"]).read_text(), "0 0.35 0.3 0.3 0.2\n")
            crop = row["ocr_paths"][0]
            self.assertEqual(sha256((out / crop["path"]).read_bytes()), crop["sha256"])
            labels = (out / "ocr" / f"{row['split']}.txt").read_text()
            self.assertEqual(labels, f"{crop['path'].removeprefix('ocr/')}\tEXP  2026/11/11\n")
        locked = next(row for row in manifest["rows"] if row["split"] == "locked_test")
        self.assertEqual((out / "ocr" / "test.txt").read_bytes(), (out / "ocr" / "locked_test.txt").read_bytes())
        rows = read_csv(self.args.ocr_review)
        next(row for row in rows if row["review_id"] == locked["review_id"])["confirmed_transcription"] = "changed"
        write_csv(self.args.ocr_review, rows[0], rows)
        self.args.previous_locked_list = out / "locked_test_list_local.json"
        self.args.previous_locked_list_sha256 = manifest["locked_test_list_sha256"]
        self.args.output = out.parent / "new-release"
        with self.assertRaisesRegex(ValueError, "locked test members, image hashes or annotation hashes changed"):
            build(self.args)
        self.assertFalse(self.args.output.exists())

    def test_rejects_edited_prior_list_even_when_rows_are_unchanged(self):
        build(self.args)
        out = self.args.output
        self.args.previous_locked_list = out / "locked_test_list_local.json"
        self.args.previous_locked_list_sha256 = sha256(self.args.previous_locked_list.read_bytes())
        with self.args.previous_locked_list.open("ab") as stream:
            stream.write(b"\n")
        self.args.output = out.parent / "new-release"
        with self.assertRaisesRegex(ValueError, "previous locked test list SHA-256 does not match"):
            build(self.args)
        self.assertFalse(self.args.output.exists())

    def test_rejects_crop_with_wrong_pixels_even_when_its_hash_matches(self):
        rows = read_csv(self.args.ocr_review)
        row = rows[0]
        path = self.args.ocr_review.parent / row["crop_path"]
        with Image.open(path) as crop:
            size = crop.size
        Image.new("RGB", size, (255, 255, 255)).save(path)
        row["crop_sha256"] = sha256(path.read_bytes())
        write_csv(self.args.ocr_review, rows[0], rows)
        with self.assertRaisesRegex(ValueError, "crop pixels do not match"):
            build(self.args)
        self.assertFalse(self.args.output.exists())


if __name__ == "__main__":
    unittest.main()
