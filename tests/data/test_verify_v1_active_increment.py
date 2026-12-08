import copy
import hashlib
import unittest

from scripts.verify_v1_active_increment import added_rows


def fixture_row(number, split, group, dataset):
    """Synthetic manifest metadata; no image objects or private inputs."""
    sample_id = "smp_" + f"{number:026d}"
    annotation_id = "ann_" + f"{number:026d}"
    image_hash = hashlib.sha256(f"synthetic-image-{number}".encode()).hexdigest()
    annotation_hash = hashlib.sha256(f"synthetic-annotation-{number}".encode()).hexdigest()
    return {
        "sample_id": sample_id,
        "annotation_id": annotation_id,
        "split": split,
        "group_id": group,
        "image_sha256": "sha256:" + image_hash,
        "annotation_sha256": "sha256:" + annotation_hash,
        "image_uri": f"s3://synthetic-fixtures/{dataset}/images/{sample_id}.jpg",
        "annotation_uri": f"s3://synthetic-fixtures/{dataset}/annotations/{annotation_id}.json",
        "lineage": {"source": "synthetic-test", "ancestor": dataset},
    }


class V1ActiveIncrementRowsTests(unittest.TestCase):
    def setUp(self):
        self.parent = [
            fixture_row(1, "train", "parent-train", "parent"),
            fixture_row(2, "val", "parent-val", "parent"),
            fixture_row(3, "locked_test", "parent-locked", "parent"),
        ]
        self.additions = [
            fixture_row(number, "train", f"new-group-{number}", "child")
            for number in range(10, 18)
        ]

    def test_returns_only_eight_train_additions_without_changing_inputs(self):
        # Parent rows may be interleaved with additions in the sorted child manifest.
        child = [self.additions[-1], self.parent[2], *self.additions[:-1], *self.parent[:2]]
        original_parent, original_child = copy.deepcopy(self.parent), copy.deepcopy(child)
        result = added_rows(self.parent, child)
        self.assertIsInstance(result, dict)
        self.assertEqual(result, {row["sample_id"]: row for row in self.additions})
        self.assertEqual(self.parent, original_parent)
        self.assertEqual(child, original_child)

    def test_rejects_changed_parent_image_or_annotation_uri(self):
        for field in ("image_uri", "annotation_uri"):
            with self.subTest(field=field):
                child = copy.deepcopy(self.parent + self.additions)
                child[2][field] = child[2][field].replace("/parent/", "/child/")
                with self.assertRaises(ValueError):
                    added_rows(self.parent, child)

    def test_rejects_changed_parent_lineage_even_when_ids_and_hashes_match(self):
        child = copy.deepcopy(self.parent + self.additions)
        child[1]["lineage"]["ancestor"] = "rewritten"
        with self.assertRaises(ValueError):
            added_rows(self.parent, child)

    def test_rejects_missing_parent_row(self):
        with self.assertRaises(ValueError):
            added_rows(self.parent, self.parent[:-1] + self.additions)

    def test_rejects_duplicate_child_sample_id(self):
        child = copy.deepcopy(self.parent + self.additions)
        child[-1]["sample_id"] = child[-2]["sample_id"]
        with self.assertRaises(ValueError):
            added_rows(self.parent, child)

    def test_requires_exactly_eight_additions(self):
        for additions in (
            self.additions[:-1],
            self.additions + [fixture_row(18, "train", "new-group-18", "child")],
        ):
            with self.subTest(count=len(additions)), self.assertRaises(ValueError):
                added_rows(self.parent, self.parent + additions)

    def test_rejects_new_val_locked_test_or_candidate_pool_rows(self):
        for split in ("val", "locked_test", "candidate_pool"):
            with self.subTest(split=split):
                additions = copy.deepcopy(self.additions)
                additions[-1]["split"] = split
                with self.assertRaises(ValueError):
                    added_rows(self.parent, self.parent + additions)

    def test_rejects_parent_group_reuse_from_any_split(self):
        for parent in self.parent:
            with self.subTest(parent_split=parent["split"]):
                additions = copy.deepcopy(self.additions)
                additions[-1]["group_id"] = parent["group_id"]
                with self.assertRaises(ValueError):
                    added_rows(self.parent, self.parent + additions)

    def test_rejects_group_shared_by_two_additions(self):
        additions = copy.deepcopy(self.additions)
        additions[-1]["group_id"] = additions[-2]["group_id"]
        with self.assertRaises(ValueError):
            added_rows(self.parent, self.parent + additions)

    def test_rejects_parent_image_hash_reuse_from_any_split(self):
        for parent in self.parent:
            with self.subTest(parent_split=parent["split"]):
                additions = copy.deepcopy(self.additions)
                additions[-1]["image_sha256"] = parent["image_sha256"]
                with self.assertRaises(ValueError):
                    added_rows(self.parent, self.parent + additions)

    def test_rejects_image_hash_shared_by_two_additions(self):
        additions = copy.deepcopy(self.additions)
        additions[-1]["image_sha256"] = additions[-2]["image_sha256"]
        with self.assertRaises(ValueError):
            added_rows(self.parent, self.parent + additions)


if __name__ == "__main__":
    unittest.main()
