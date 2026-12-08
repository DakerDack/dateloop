import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_formal_freeze_from_confirmation.py"
DATASET_ID = "ds_" + "0" * 26
SAMPLE_1 = "smp_" + "1" * 26
SAMPLE_2 = "smp_" + "2" * 26


class FormalFreezeTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.groups = self.root / "groups.csv"
        self.groups.write_text("review_id,group_id\nsample_1,group_1\nsample_2,group_2\n", encoding="utf-8")
        self.handoff = self.root / "handoff.json"
        self.handoff.write_text(json.dumps({"rows": [
            {"sample_id": "sample_1", "split": "train", "image_sha256": "c" * 64},
            {"sample_id": "sample_2", "split": "locked_test", "image_sha256": "a" * 64, "annotation_sha256": "b" * 64},
        ]}), encoding="utf-8")
        self.output = self.root / "frozen"

    def run_freeze(self, *options):
        return subprocess.run([
            sys.executable, str(SCRIPT), "--groups", str(self.groups), "--handoff", str(self.handoff),
            "--output", str(self.output), "--reviewer", "reviewer", "--reviewed-at", "2026-01-01T00:00:00Z",
            *options,
        ], capture_output=True, text=True, check=False)

    def test_preserves_platform_id_and_alias_separately(self):
        result = self.run_freeze("--dataset-id", DATASET_ID, "--dataset-alias", "example-v0")
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("manifest.json", "freeze_record.json"):
            with self.subTest(name=name):
                record = json.loads((self.output / name).read_text(encoding="utf-8"))
                self.assertEqual(record["dataset_id"], DATASET_ID)
                self.assertEqual(record["dataset_alias"], "example-v0")
        lock = json.loads((self.output / "locked_test_list.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["dataset_id"], DATASET_ID)
        self.assertEqual(lock["rows"][0]["group_id"], "group_2")

    def test_requires_a_valid_platform_id_before_writing_outputs(self):
        for options in ((), ("--dataset-id", "example-v0"), ("--dataset-id", "ds_" + "I" * 26)):
            with self.subTest(options=options):
                result = self.run_freeze(*options)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--dataset-id", result.stderr)
                self.assertFalse(self.output.exists())

    def test_rejects_blank_and_missing_groups_with_sample_evidence(self):
        self.groups.write_text("review_id,group_id\nsample_1,   \n", encoding="utf-8")
        result = self.run_freeze("--dataset-id", DATASET_ID)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("blank or missing group_id for 2 handoff samples", result.stderr)
        self.assertIn("sample_1, sample_2", result.stderr)
        self.assertFalse(self.output.exists())

    def prepare_platform_inputs(self):
        self.groups.write_text("review_id,group_id\nlocal_1,group_1\nlocal_2,group_2\n", encoding="utf-8")
        self.handoff.write_text(json.dumps({"rows": [
            {"sample_id": SAMPLE_1, "annotation_id": "annotation_1", "group_id": "group_1", "split": "val", "image_sha256": "c" * 64},
            {"sample_id": SAMPLE_2, "annotation_id": "annotation_2", "group_id": "group_2", "split": "locked_test", "image_sha256": "a" * 64, "annotation_sha256": "b" * 64},
        ]}), encoding="utf-8")
        registry = self.root / "platform_ids.csv"
        registry.write_text(
            "review_id,sample_id,annotation_id,annotator_id,source\n"
            f"local_2,{SAMPLE_2},annotation_2,example,public_dataset\n"
            f"local_1,{SAMPLE_1},annotation_1,example,public_dataset\n",
            encoding="utf-8",
        )
        plan = self.root / "plan.json"
        plan.write_text(json.dumps({"rows": [
            {"review_id": "local_2", "group_id": "group_2", "split": "locked_test", "image_sha256": "a" * 64},
            {"review_id": "local_1", "group_id": "group_1", "split": "train", "image_sha256": "c" * 64},
        ]}), encoding="utf-8")
        return registry, plan

    def test_joins_platform_samples_to_review_ids_in_groups_and_split_plan(self):
        registry, plan = self.prepare_platform_inputs()
        result = self.run_freeze("--dataset-id", DATASET_ID, "--platform-ids", str(registry), "--plan", str(plan))
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads((self.output / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual([(row["sample_id"], row["group_id"], row["split"]) for row in manifest["rows"]],
                         [(SAMPLE_1, "group_1", "train"), (SAMPLE_2, "group_2", "locked_test")])
        frozen_plan = json.loads((self.output / "split_plan.json").read_text(encoding="utf-8"))
        self.assertEqual([row["review_id"] for row in frozen_plan["rows"]], ["local_1", "local_2"])
        lock = json.loads((self.output / "locked_test_list.json").read_text(encoding="utf-8"))
        self.assertEqual(lock["rows"][0]["sample_id"], SAMPLE_2)

    def test_rejects_missing_duplicate_and_wrong_platform_mappings(self):
        registry, plan = self.prepare_platform_inputs()
        original = registry.read_text(encoding="utf-8")
        for contents, message in (
            (None, "--platform-ids is required"),
            (original.rsplit("\n", 2)[0] + "\n", "sample_id coverage differs"),
            (original.replace("local_2,", "local_1,"), "duplicate review_id"),
            (original.replace(SAMPLE_2, SAMPLE_1), "duplicate sample_id"),
            (original.replace("annotation_1,", "unexpected_annotation,"), "annotation_id mismatch"),
            (original.replace("local_1,", "absent_review_id,"), "blank or missing group_id"),
        ):
            with self.subTest(message=message):
                options = ["--dataset-id", DATASET_ID, "--plan", str(plan)]
                if contents is not None:
                    registry.write_text(contents, encoding="utf-8")
                    options.extend(("--platform-ids", str(registry)))
                result = self.run_freeze(*options)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse(self.output.exists())

    def test_rejects_duplicate_group_review_rows(self):
        original = self.groups.read_text(encoding="utf-8")
        self.groups.write_text(original + "sample_1,group_3\n", encoding="utf-8")
        result = self.run_freeze("--dataset-id", DATASET_ID)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("duplicate review_id", result.stderr)
        self.assertFalse(self.output.exists())

    def test_checks_legacy_handoff_group_when_present(self):
        handoff = json.loads(self.handoff.read_text(encoding="utf-8"))
        row = handoff["rows"][1]
        for group in ("other_group", "unreviewed:sample_1"):
            with self.subTest(group=group):
                row["group_id"] = group
                self.handoff.write_text(json.dumps(handoff), encoding="utf-8")
                conflict = self.run_freeze("--dataset-id", DATASET_ID)
                self.assertNotEqual(conflict.returncode, 0)
                self.assertIn("handoff group_id does not match group review", conflict.stderr)
                self.assertFalse(self.output.exists())

        row["group_id"] = "group_2"
        self.handoff.write_text(json.dumps(handoff), encoding="utf-8")
        matching = self.run_freeze("--dataset-id", DATASET_ID)
        self.assertEqual(matching.returncode, 0, matching.stderr)

    def test_uses_reviewed_group_for_legacy_row_with_its_own_placeholder(self):
        handoff = json.loads(self.handoff.read_text(encoding="utf-8"))
        handoff["rows"][1]["group_id"] = "unreviewed:sample_2"
        self.handoff.write_text(json.dumps(handoff), encoding="utf-8")
        result = self.run_freeze("--dataset-id", DATASET_ID)
        self.assertEqual(result.returncode, 0, result.stderr)
        locked = json.loads((self.output / "locked_test_list.json").read_text(encoding="utf-8"))
        self.assertEqual(locked["rows"][0]["group_id"], "group_2")
