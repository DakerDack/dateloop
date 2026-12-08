"""Synthetic checks that final metadata is bound to the accepted increment."""

import copy
import hashlib
import unittest

from scripts.finalize_v1_active_release import check_accepted_evidence


GATE2_VERSION_HASHES = ("parent_version_sha256", "dataset_version_draft_sha256")
GATE2_PREFIX_COUNTS = ("prefix_objects_verified", "prefix_objects_verified_before", "prefix_objects_verified_after")


def fixture_hash(value):
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


class FinalizeV1ActiveReleaseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.scope = {
            "scope": "v1_active_increment_only",
            "dataset_id": "ds_" + "1" * 26,
            "parent_dataset_id": "ds_" + "0" * 26,
            "manifest_sha256": fixture_hash("child-manifest"),
            "parent_manifest_sha256": fixture_hash("parent-manifest"),
            "parent_lock_sha256": fixture_hash("parent-lock"),
            "inventory_sha256": fixture_hash("increment-inventory"),
            "parent_version_sha256": fixture_hash("accepted-parent-version"),
            "dataset_version_draft_sha256": fixture_hash("child-version-draft"),
            "parent_rows_preserved": 1767,
        }
        self.objects = {f"synthetic/object-{number}.json": fixture_hash(str(number)) for number in range(36)}
        self.gate2 = dict(self.scope, status="remote_increment_pass", remote_objects_verified=36,
                          locked_sample_objects_read=0, parent_objects_read=0, errors=[])
        self.gate2.update(dict.fromkeys(GATE2_PREFIX_COUNTS, 36))
        self.training = {
            "status": "pass",
            "draft_dataset_id": self.scope["dataset_id"],
            "parent_dataset_id": self.scope["parent_dataset_id"],
            "draft_manifest_sha256": self.scope["manifest_sha256"],
            "draft_increment_inventory_sha256": self.scope["inventory_sha256"],
            "parent_manifest_sha256": self.scope["parent_manifest_sha256"],
            "parent_lock_sha256": self.scope["parent_lock_sha256"],
            "locked_sample_objects_read": 0,
        }

    def check(self, gate2=None, training=None):
        return check_accepted_evidence(self.scope, self.objects,
                                       self.gate2 if gate2 is None else gate2,
                                       self.training if training is None else training)

    def test_accepts_matching_gate2_with_complete_evidence(self):
        self.check()

    def test_rejects_gate2_missing_a_required_version_hash_or_prefix_count(self):
        for field in (*GATE2_VERSION_HASHES, *GATE2_PREFIX_COUNTS):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, f"missing {field}"):
                gate2 = self.gate2.copy()
                del gate2[field]
                self.check(gate2=gate2)

    def test_does_not_mutate_any_accepted_evidence(self):
        originals = copy.deepcopy((self.scope, self.objects, self.gate2, self.training))
        self.check()
        self.assertEqual((self.scope, self.objects, self.gate2, self.training), originals)

    def test_accepts_equivalent_bare_and_prefixed_sha256_evidence(self):
        gate2 = self.gate2.copy()
        training = self.training.copy()
        for report in (gate2, training):
            for key in report:
                if key.endswith("_sha256"):
                    report[key] = report[key].removeprefix("sha256:")
        self.check(gate2=gate2, training=training)

    def test_requires_actual_remote_increment_pass(self):
        for status in ("local_increment_pass", "failed", "remote_increment_failed", "pass"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.check(gate2=dict(self.gate2, status=status))

    def test_rejects_remote_verification_count_mismatch(self):
        for count in (0, 35, 37):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.check(gate2=dict(self.gate2, remote_objects_verified=count))

    def test_rejects_gate2_with_any_reported_error(self):
        with self.assertRaises(ValueError):
            self.check(gate2=dict(self.gate2, errors=[{"reason": "synthetic_failure"}]))

    def test_rejects_gate2_without_an_explicit_empty_errors_list(self):
        for invalid_report in ({}, {"errors": None}, {"errors": {}}):
            with self.subTest(invalid_report=invalid_report), self.assertRaises(ValueError):
                gate2 = self.gate2.copy()
                del gate2["errors"]
                gate2.update(invalid_report)
                self.check(gate2=gate2)

    def test_rejects_parent_or_locked_object_reads(self):
        for field in ("parent_objects_read", "locked_sample_objects_read"):
            for value in (-1, 1, 177):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    self.check(gate2=dict(self.gate2, **{field: value}))

    def test_rejects_wrong_gate2_scope_identity_or_parent_row_count(self):
        mismatches = {"scope": "full_dataset", "dataset_id": "ds_" + "2" * 26,
                      "parent_dataset_id": "ds_" + "3" * 26, "parent_rows_preserved": 1766}
        for field, value in mismatches.items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(gate2=dict(self.gate2, **{field: value}))

    def test_rejects_wrong_gate2_required_hash_binding(self):
        for field in ("manifest_sha256", "parent_manifest_sha256", "parent_lock_sha256", "inventory_sha256",
                      *GATE2_VERSION_HASHES):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(gate2=dict(self.gate2, **{field: fixture_hash("wrong-" + field)}))

    def test_rejects_any_prefix_listing_count_other_than_36(self):
        for field in GATE2_PREFIX_COUNTS:
            for count in (0, 35, 37):
                with self.subTest(field=field, count=count), self.assertRaisesRegex(ValueError, field):
                    self.check(gate2=dict(self.gate2, **{field: count}))

    def test_rejects_nonpassing_training_binding(self):
        for status in ("pending", "failed", "local_increment_pass"):
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.check(training=dict(self.training, status=status))

    def test_rejects_training_binding_that_read_locked_samples(self):
        for count in (-1, 1, 177):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.check(training=dict(self.training, locked_sample_objects_read=count))

    def test_rejects_training_binding_to_another_child_or_parent(self):
        for field in ("draft_dataset_id", "parent_dataset_id"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(training=dict(self.training, **{field: "ds_" + "2" * 26}))

    def test_rejects_wrong_training_hash_binding(self):
        for field in ("draft_manifest_sha256", "draft_increment_inventory_sha256",
                      "parent_manifest_sha256", "parent_lock_sha256"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check(training=dict(self.training, **{field: fixture_hash("wrong-" + field)}))


if __name__ == "__main__":
    unittest.main()
