import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "build_formal_freeze_from_confirmation.py"
DATASET_ID = "ds_" + "0" * 26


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
