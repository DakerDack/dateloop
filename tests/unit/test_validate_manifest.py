from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

_spec = spec_from_file_location("validate_manifest", Path(__file__).parents[2] / "scripts" / "validate_manifest.py")
_module = module_from_spec(_spec)
_spec.loader.exec_module(_module)


def test_manifest_requires_nonempty_rows_and_all_splits():
    errors = _module.check_rows({"rows": []}, "manifest")
    assert "manifest rows must be non-empty" in errors
    assert "manifest is missing non-empty train split" in errors
    assert "manifest is missing non-empty val split" in errors
    assert "manifest is missing non-empty locked_test split" in errors


def test_manifest_requires_each_split_when_rows_exist():
    rows = [{"sample_id": "s1", "group_id": "g1", "split": "train"}]
    errors = _module.check_rows({"rows": rows}, "manifest")
    assert "manifest is missing non-empty val split" in errors
    assert "manifest is missing non-empty locked_test split" in errors


def test_manifest_with_all_splits_passes_new_nonempty_checks():
    rows = [
        {"sample_id": "s1", "group_id": "g1", "split": "train"},
        {"sample_id": "s2", "group_id": "g2", "split": "val"},
        {"sample_id": "s3", "group_id": "g3", "split": "locked_test"},
    ]
    assert _module.check_rows({"rows": rows}, "manifest") == []


def test_candidate_pool_may_be_empty_until_real_pool_exists():
    assert _module.check_rows({"rows": []}, "candidate_pool") == []


def test_non_object_row_is_reported_without_crashing():
    errors = _module.check_rows({"rows": [None]}, "manifest")
    assert "rows[0] must be an object" in errors
