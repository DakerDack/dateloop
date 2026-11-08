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




def test_locked_test_list_matches_ids_and_hashes(tmp_path):
    document = {
        "rows": [
            {"sample_id": "s1", "group_id": "g1", "split": "train"},
            {"sample_id": "s2", "group_id": "g2", "split": "val"},
            {
                "sample_id": "s3",
                "group_id": "g3",
                "split": "locked_test",
                "image_sha256": "sha256:" + "a" * 64,
                "annotation_sha256": "sha256:" + "b" * 64,
            },
        ]
    }
    path = tmp_path / "locked.json"
    path.write_text(
        '{"rows":[{"sample_id":"s3","image_sha256":"sha256:'
        + "a" * 64
        + '","annotation_sha256":"sha256:'
        + "b" * 64
        + '"}]}',
        encoding="utf-8",
    )
    assert _module.check_locked_test_list(document, path) == []


def test_locked_test_list_rejects_missing_sample(tmp_path):
    document = {
        "rows": [
            {"sample_id": "s1", "group_id": "g1", "split": "train"},
            {"sample_id": "s2", "group_id": "g2", "split": "val"},
            {"sample_id": "s3", "group_id": "g3", "split": "locked_test"},
        ]
    }
    path = tmp_path / "locked.json"
    path.write_text('{"rows":[{"sample_id":"other"}]}', encoding="utf-8")
    errors = _module.check_locked_test_list(document, path)
    assert any("s3" in error for error in errors)
    assert any("other" in error for error in errors)




def _strict_locked_document():
    return {
        "rows": [
            {"sample_id": "s1", "group_id": "g1", "split": "train"},
            {"sample_id": "s2", "group_id": "g2", "split": "val"},
            {
                "sample_id": "s3",
                "group_id": "g3",
                "split": "locked_test",
                "image_sha256": "sha256:" + "a" * 64,
                "annotation_sha256": "sha256:" + "b" * 64,
            },
        ]
    }


def test_locked_test_strict_requires_group_and_hashes(tmp_path):
    path = tmp_path / "locked.json"
    path.write_text('{"rows":[{"sample_id":"s3"}]}', encoding="utf-8")
    errors = _module.check_locked_test_list(_strict_locked_document(), path, strict=True)
    assert any("group_id is required" in error for error in errors)
    assert any("image_sha256 is required" in error for error in errors)
    assert any("annotation_sha256 is required" in error for error in errors)


def test_locked_test_strict_accepts_matching_group_and_hashes(tmp_path):
    path = tmp_path / "locked.json"
    path.write_text(
        '{"rows":[{"sample_id":"s3","group_id":"g3",'
        '"image_sha256":"sha256:' + "a" * 64 + '",'
        '"annotation_sha256":"sha256:' + "b" * 64 + '"}]}',
        encoding="utf-8",
    )
    assert _module.check_locked_test_list(_strict_locked_document(), path, strict=True) == []


def test_locked_test_strict_rejects_group_change_and_bad_hash(tmp_path):
    path = tmp_path / "locked.json"
    path.write_text(
        '{"rows":[{"sample_id":"s3","group_id":"changed",'
        '"image_sha256":"bad","annotation_sha256":"sha256:' + "b" * 64 + '"}]}',
        encoding="utf-8",
    )
    errors = _module.check_locked_test_list(_strict_locked_document(), path, strict=True)
    assert any("invalid format" in error for error in errors)
    assert any("group_id mismatch" in error for error in errors)
