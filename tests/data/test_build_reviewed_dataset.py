import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from scripts.build_reviewed_dataset import build, sha256
from scripts.check_review_readiness import DETECTION_FIELDS, detection_records, read_exclusions
from scripts.plan_group_splits import make_plan, reviewed_rows
from scripts.refresh_ocr_review import refresh
from scripts.verify_published_dataset import verify_inventory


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

    def test_build_excludes_only_audited_images_and_reserves_g2_relatives(self):
        args = self.args
        root = args.output.parent
        previous_plan = args.split_plan
        previous_bytes = previous_plan.read_bytes()
        frozen_id = next(row["review_id"] for row in json.loads(previous_bytes)["rows"] if row["split"] == "locked_test")
        excluded_id = "unreadable"
        archive = f"source/{excluded_id}.jpg"
        Image.new("RGB", (80, 60), "white").save(args.label_studio_dir / "images" / f"{excluded_id}.jpg")
        index = args.label_studio_dir / "image_index.csv"
        rows = read_csv(index)
        rows.append(dict(rows[0], review_id=excluded_id, archive_path=archive, image_file=f"{excluded_id}.jpg"))
        write_csv(index, rows[0], rows)
        groups = read_csv(args.groups)
        relative = next(row for row in groups if row["review_id"] == frozen_id)
        groups.append(dict(relative, review_id=excluded_id, archive_path=archive, group_review_status="unreviewed"))
        write_csv(args.groups, groups[0], groups)
        tasks = json.loads(args.detection_export.read_bytes())
        tasks.append({"data": {"review_id": excluded_id, "source_image": archive}, "annotations": []})
        args.detection_export.write_text(json.dumps(tasks), encoding="utf-8")
        log = read_csv(args.detection_review)
        log.append(dict.fromkeys(DETECTION_FIELDS, "") | {"review_id": excluded_id, "review_status": "unreviewed"})
        write_csv(args.detection_review, DETECTION_FIELDS, log)
        with self.assertRaisesRegex(ValueError, "images lack a confirmed group_id"):
            build(args)

        args.excluded_images = root / "exclusions.csv"
        approval = {"review_id": excluded_id, "reason": "Illegible date", "reviewer": "reviewer-a",
                    "reviewed_at": "2026-11-11T06:00:00Z"}
        write_csv(args.excluded_images, approval, [approval])
        exclusions = read_exclusions(args.excluded_images)
        refreshed = root / "new_ocr"
        summary = refresh(args.detection_export, args.label_studio_dir, args.ocr_review, refreshed, exclusions)
        self.assertEqual(summary["images"], 3)
        self.assertEqual(summary["excluded_images"], 1)
        self.assertEqual(summary["transcriptions_carried_forward"], 3)
        args.ocr_review = refreshed / "ocr_review.csv"

        trial = root / "train_only.txt"
        trial.write_text(excluded_id + "\n", encoding="utf-8")
        args.split_plan = root / "selected.json"
        plan_command = [sys.executable, "-m", "scripts.plan_group_splits", "--groups", str(args.groups),
                        "--label-studio-dir", str(args.label_studio_dir), "--excluded-images", str(args.excluded_images)]
        result = subprocess.run([*plan_command, "--output", str(args.split_plan), "--weights", "7", "2", "1",
                                 "--train-only-ids", str(trial)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        plan = json.loads(args.split_plan.read_bytes())
        self.assertEqual(plan["excluded_images"], exclusions)
        self.assertEqual(next(row for row in plan["rows"] if row["review_id"] == frozen_id)["split"], "train")
        self.assertNotIn(excluded_id, {row["review_id"] for row in plan["rows"]})

        write_csv(args.excluded_images, approval, [dict(approval, reason="Changed after planning")])
        with self.assertRaisesRegex(ValueError, "reviewed exclusion records differ"):
            build(args)
        self.assertFalse(args.output.exists())
        write_csv(args.excluded_images, approval, [approval])
        self.assertEqual(build(args)["total"], 3)
        local = json.loads((args.output / "handoff_manifest_local.json").read_bytes())
        self.assertEqual(local["excluded_images"], exclusions)
        self.assertFalse(list(args.output.rglob(f"{excluded_id}*")))
        self.assertTrue((args.label_studio_dir / "images" / f"{excluded_id}.jpg").is_file())

        write_csv(args.excluded_images, approval, [approval, dict(approval, review_id=frozen_id)])
        planned_output = root / "frozen_mutation.json"
        result = subprocess.run([*plan_command, "--output", str(planned_output), "--previous-plan", str(previous_plan),
                                 "--previous-plan-sha256", sha256(previous_bytes)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("locked test member missing", result.stderr)
        self.assertFalse(planned_output.exists())

    def test_stage_publication_with_contract_schema_and_trusted_previous_lock(self):
        schemas = Path(os.environ.get("DATELOOP_CONTRACT_SCHEMAS", "contracts/schemas"))
        schema = schemas / "annotation.schema.json"
        if not schema.is_file() or "preannotation_source" not in schema.read_text(encoding="utf-8"):
            self.skipTest("requires DateLoop contract schemas supporting public preannotations")

        args = self.args
        root = args.output.parent
        tasks = json.loads(args.detection_export.read_bytes())
        for task in tasks:
            task["annotations"][0].update(parent_prediction=None, created_at="2026-11-11T06:00:00Z")
        first = tasks[0]
        first["annotations"][0]["parent_prediction"] = 42
        args.detection_export.write_text(json.dumps(tasks), encoding="utf-8")
        ids = root / "platform.csv"
        namespace = "01J8Z3K4Q5R6S7T8V9W0X1Y2Z"
        columns = ["review_id", "sample_id", "annotation_id", "annotator_id", "source"]
        write_csv(ids, columns, [{
            "review_id": task["data"]["review_id"], "sample_id": f"smp_{namespace}{i}",
            "annotation_id": f"ann_{namespace}{i}", "annotator_id": "anon_test", "source": "public_dataset",
        } for i, task in enumerate(tasks)])
        provenance = root / "source.json"
        provenance.write_text(json.dumps({"status": "source_provenance_only", "count": 1,
            "export_sha256": "sha256:" + sha256(args.detection_export.read_bytes()), "rows": [{
                "review_id": first["data"]["review_id"], "label_studio_annotation_id": first["annotations"][0]["id"],
                "preannotation_source": {"archive_sha256": "sha256:" + "1" * 64,
                                         "annotation_sha256": "sha256:" + "2" * 64,
                                         "annotation_path": "source/annotations.json", "record_key": "sample_0.jpg"},
            }]}), encoding="utf-8")
        config_path = root / "publication.json"
        dataset_id = f"ds_{namespace}0"
        config = {"dataset_id": dataset_id, "parent_dataset_id": None, "created_at": "2026-11-11T06:00:00Z",
                  "s3_prefix": f"s3://test-fixtures/{dataset_id}", "label_config_version": "dates-v1",
                  "split_policy_version": "split-v1", "normalize_rule_version": "date-norm-v1", "created_by": "anon_test"}
        config_path.write_text(json.dumps(config), encoding="utf-8")
        args.publication_config, args.platform_ids, args.contracts_dir = config_path, ids, schemas
        args.source_provenance, args.previous_formal_locked_list = provenance, None
        build(args)
        out = args.output / "publication"
        raw_manifest = (out / "manifest.json").read_bytes()
        manifest = json.loads(raw_manifest)
        draft = json.loads((out / "dataset_version_draft.json").read_bytes())
        self.assertFalse(draft["frozen"])
        self.assertEqual(draft["manifest_sha256"], "sha256:" + sha256(raw_manifest))
        self.assertEqual(draft["source_composition"]["public_dataset"], 3)
        first_row = manifest["rows"][0]
        annotation = json.loads((out / "annotations" / (first_row["annotation_id"] + ".json")).read_bytes())
        self.assertEqual(annotation["preannotation_source"]["record_key"], "sample_0.jpg")
        self.assertEqual(annotation["ocr"][0]["raw_text"], "EXP  2026/11/11")
        self.assertEqual(annotation["boxes"][0], {"label": "date_region", "x1": 16, "x2": 40, "y1": 12, "y2": 24})
        self.assertEqual(first_row["annotation_sha256"], annotation["annotation_sha256"])
        image_path = args.output / first_row["image_uri"].removeprefix(config["s3_prefix"] + "/")
        self.assertEqual(first_row["image_sha256"], "sha256:" + sha256(image_path.read_bytes()))
        lock_bytes = (out / "locked_test_list.json").read_bytes()
        lock = json.loads(lock_bytes)
        locked_row = next(row for row in manifest["rows"] if row["split"] == "locked_test")
        self.assertEqual(lock["rows"], [{key: locked_row[key] for key in (
            "sample_id", "group_id", "image_sha256", "annotation_sha256",
        )}])

        inventory_path = out / "upload_inventory.json"
        inventory = json.loads(inventory_path.read_bytes())
        local_rows = json.loads((args.output / "handoff_manifest_local.json").read_bytes())["rows"]
        expected_paths = {"manifest.json", "yolo/data.yaml", "ocr/train.txt", "ocr/val.txt",
                          "ocr/locked_test.txt", "ocr/test.txt"}
        for local_row in local_rows:
            expected_paths.update((local_row["image_path"], local_row["yolo_label_path"]))
            expected_paths.update(crop["path"] for crop in local_row["ocr_paths"])
        expected_paths.update(f"annotations/{row['annotation_id']}.json" for row in manifest["rows"])
        self.assertEqual(inventory["objects"].keys(), expected_paths)
        uploaded = {}
        for name in expected_paths:
            root_dir = args.output if name.startswith(("yolo/", "ocr/")) else out
            uploaded[f"{dataset_id}/{name}"] = (root_dir / name).read_bytes()
        responses = []

        def get_object(bucket, name):
            self.assertEqual(bucket, "test-fixtures")
            data = uploaded[name]
            response = Mock()
            response.stream.return_value = iter((data[:10], data[10:]))
            responses.append(response)
            return response

        client = SimpleNamespace(get_object=get_object)
        report = verify_inventory(client, inventory_path)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["objects_verified"], len(expected_paths))
        self.assertEqual(report["manifest_sha256"], draft["manifest_sha256"])
        for response in responses:
            response.close.assert_called_once_with()
            response.release_conn.assert_called_once_with()

        uploaded[f"{dataset_id}/ocr/train.txt"] += b"changed"
        del uploaded[f"{dataset_id}/yolo/data.yaml"]
        report = verify_inventory(client, inventory_path)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["objects_verified"], len(expected_paths) - 2)
        self.assertEqual(report["errors"], [
            {"path": "ocr/train.txt", "reason": "sha256_mismatch"},
            {"path": "yolo/data.yaml", "reason": "read_failed (KeyError)"},
        ])

        args.previous_formal_locked_list = out / "locked_test_list.json"
        config.update(dataset_id=f"ds_{namespace}1", parent_dataset_id=dataset_id,
                      s3_prefix=f"s3://test-fixtures/ds_{namespace}1", previous_locked_list_sha256="sha256:" + "0" * 64)
        config_path.write_text(json.dumps(config), encoding="utf-8")
        args.output = root / "next_release"
        with self.assertRaisesRegex(ValueError, "previous formal locked list SHA-256 does not match"):
            build(args)
        self.assertFalse(args.output.exists())
        config["previous_locked_list_sha256"] = "sha256:" + sha256(lock_bytes)
        config_path.write_text(json.dumps(config), encoding="utf-8")
        build(args)
        next_lock = json.loads((args.output / "publication" / "locked_test_list.json").read_bytes())
        self.assertEqual(next_lock["rows"], lock["rows"])


if __name__ == "__main__":
    unittest.main()
