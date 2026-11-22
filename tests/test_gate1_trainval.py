"""Synthetic-only B formal Gate 1 tests: no credentials, no real data."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import gate1_trainval as gate


DATASET_ID = "ds_" + "A" * 26
PREFIX = f"s3://{gate.BUCKET}/datasets/{DATASET_ID}"


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def image_bytes():
    out = io.BytesIO()
    Image.new("RGB", (20, 10), color=(255, 200, 50)).save(out, "PNG")
    return out.getvalue()


class DummyResponse:
    def __init__(self, data):
        self.input = io.BytesIO(data)

    def read(self, size=-1):
        return self.input.read(size)

    def close(self):
        self.input.close()

    def release_conn(self):
        pass


class FakeReadonlyMinio:
    def __init__(self, files):
        self.files = files
        self.keys_read = []

    def get_object(self, bucket, key):
        assert bucket == gate.BUCKET
        self.keys_read.append(key)
        if "locked_test" in key or key.endswith("ocr/test.txt"):
            raise AssertionError("B must never request locked_test data")
        return DummyResponse(self.files[key])


def make_case(tmp_path):
    files = {}
    inventory = []
    manifest_rows = []

    def register(path, content):
        object_key = f"datasets/{DATASET_ID}/{path}"
        files[object_key] = content
        local = "publication/" + path if path == "manifest.json" or path.startswith("annotations/") else path
        inventory.append({
            "path": local, "object_path": path, "bytes": len(content),
            "sha256": gate.sha256(content),
            "s3_key": f"s3://{gate.BUCKET}/{object_key}",
        })

    for index, split in enumerate(("train", "val", "locked_test"), 1):
        sample = f"smp_{index:026d}"
        ann_id = f"ann_{index:026d}"
        ann_obj = f"annotations/{ann_id}.json"
        image_obj = f"yolo/images/{split}/sample{index}.png"
        label_obj = f"yolo/labels/{split}/sample{index}.txt"
        image = image_bytes()
        annotation_content = {
            "sample_id": sample,
            "boxes": [{"x1": 1.0, "y1": 2.0, "x2": 10.0,
                       "y2": 8.0, "label": "date_region"}],
            "ocr": [{"box_index": 0, "raw_text": "2026/01/28",
                     "normalize_rule_version": "parse-1"}],
            "label_config_version": "ls-date-v1",
        }
        annotation_digest = "sha256:" + gate.sha256(encoded(annotation_content))
        annotation = {
            **annotation_content, "annotation_id": ann_id,
            "annotation_sha256": annotation_digest,
            "review_status": "accepted",
        }
        register(image_obj, image)
        register(label_obj, b"0 0.5 0.5 0.5 0.5\n")
        register(ann_obj, encoded(annotation))
        register(f"ocr/images/{split}/sample{index}_crop.png", image)
        manifest_rows.append({
            "sample_id": sample, "group_id": f"grp_{index}",
            "split": split, "image_uri": PREFIX + "/" + image_obj,
            "image_sha256": "sha256:" + gate.sha256(image),
            "annotation_id": ann_id,
            "annotation_sha256": annotation_digest,
            "annotation_uri": PREFIX + "/" + ann_obj,
        })
        if split != "locked_test":
            register(f"ocr/{split}.txt",
                     f"images/{split}/sample{index}_crop.png\t2026/01/28\n".encode())
    register("yolo/data.yaml",
             b"path: .\ntrain: images/train\nval: images/val\ntest: images/locked_test\nnc: 1\nnames: [date_region]\n")
    document = {
        "schema_version": "v1", "dataset_id": DATASET_ID,
        "parent_dataset_id": None, "created_at": "2026-11-21T00:00:00Z",
        "split_policy_version": "group-v1",
        "label_config_version": "ls-date-v1",
        "rows": manifest_rows,
    }
    manifest = encoded(document)
    register("manifest.json", manifest)
    inventory.sort(key=lambda item: item["object_path"])
    inv = {
        "schema_version": "formal-upload-inventory.v2",
        "dataset_id": DATASET_ID,
        "dataset_alias": "formal-test-only",
        "formal_freeze": True,
        "object_prefix": PREFIX + "/",
        "file_count": len(inventory),
        "total_bytes": sum(item["bytes"] for item in inventory),
        "files": inventory,
    }
    inventory_path = tmp_path / "inventory.json"
    inv_bytes = encoded(inv)
    inventory_path.write_bytes(inv_bytes)
    return {
        "client": FakeReadonlyMinio(files),
        "dataset_id": DATASET_ID,
        "inventory_path": inventory_path,
        "inventory_sha": gate.sha256(inv_bytes),
        "manifest_sha": gate.sha256(manifest),
        "dest": tmp_path / "private_snapshot",
    }


def test_gate1_complete_download_only_train_val(tmp_path):
    args = make_case(tmp_path)
    result = gate.run_gate1(**args)
    assert result["status"] == "passed"
    assert result["formal_train_allowed"] is True
    assert result["train_images"] == result["val_images"] == 1
    assert result["locked_test_membership_count"] == 1
    assert result["locked_test_image_reads"] == 0
    assert not (args["dest"] / "yolo/images/locked_test").exists()
    assert not (args["dest"] / "ocr/images/locked_test").exists()
    assert not (args["dest"] / "annotations/ann_00000000000000000000000003.json").exists()
    assert (args["dest"] / "gate1_verified.json").exists()
    assert "test:" not in (args["dest"] / "training/yolo_trainval.yaml").read_text()
    assert result["selected_objects"] == 12
    assert len(args["client"].keys_read) == 15  # manifest/lists preflight plus selected objects


def test_gate1_metadata_only_does_not_read_images(tmp_path):
    args = make_case(tmp_path)
    result = gate.run_gate1(**{**args, "metadata_only": True})
    assert result["status"] == "metadata_verified"
    assert result["formal_train_allowed"] is False
    assert len(args["client"].keys_read) == 3
    assert not args["dest"].exists()


def test_gate1_wrong_inventory_hash_fails_before_network(tmp_path):
    args = make_case(tmp_path)
    with pytest.raises(gate.Gate1Error, match="inventory SHA"):
        gate.run_gate1(**{**args, "inventory_sha": "b" * 64})
    assert not args["client"].keys_read


def test_gate1_wrong_manifest_hash(tmp_path):
    args = make_case(tmp_path)
    with pytest.raises(gate.Gate1Error, match="manifest SHA"):
        gate.run_gate1(**{**args, "manifest_sha": "b" * 64})
    assert len(args["client"].keys_read) == 1
    assert not args["dest"].exists()


def test_gate1_group_leakage_rejected(tmp_path):
    args = make_case(tmp_path)
    key = f"datasets/{DATASET_ID}/manifest.json"
    manifest = json.loads(args["client"].files[key])
    manifest["rows"][1]["group_id"] = manifest["rows"][0]["group_id"]
    raw = encoded(manifest)
    args["client"].files[key] = raw
    # Mirror an altered, newly signed manifest so the group guard runs.
    inv = json.loads(args["inventory_path"].read_bytes())
    for item in inv["files"]:
        if item["object_path"] == "manifest.json":
            item["sha256"] = gate.sha256(raw)
            item["bytes"] = len(raw)
    inv_data = encoded(inv)
    args["inventory_path"].write_bytes(inv_data)
    args["inventory_sha"] = gate.sha256(inv_data)
    args["manifest_sha"] = gate.sha256(raw)
    with pytest.raises(gate.Gate1Error, match="group_id crosses"):
        gate.run_gate1(**args)


def test_gate1_tampered_remote_image_rejected(tmp_path):
    args = make_case(tmp_path)
    key = f"datasets/{DATASET_ID}/yolo/images/val/sample2.png"
    args["client"].files[key] = b"tampered image"
    with pytest.raises(gate.Gate1Error, match="size/SHA"):
        gate.run_gate1(**args)
    assert not (args["dest"] / "gate1_verified.json").exists()


def test_gate1_path_traversal_inventory_rejected(tmp_path):
    args = make_case(tmp_path)
    inv = json.loads(args["inventory_path"].read_bytes())
    inv["files"][0]["object_path"] = "../escape"
    raw = encoded(inv)
    args["inventory_path"].write_bytes(raw)
    args["inventory_sha"] = gate.sha256(raw)
    with pytest.raises(gate.Gate1Error, match="unsafe"):
        gate.run_gate1(**args)


def test_gate1_rejects_missing_training_crops(tmp_path):
    args = make_case(tmp_path)
    inv = json.loads(args["inventory_path"].read_bytes())
    inv["files"] = [item for item in inv["files"]
                    if item["object_path"] != "ocr/images/train/sample1_crop.png"]
    inv["file_count"] -= 1
    inv["total_bytes"] = sum(item["bytes"] for item in inv["files"])
    raw = encoded(inv)
    args["inventory_path"].write_bytes(raw)
    args["inventory_sha"] = gate.sha256(raw)
    with pytest.raises(gate.Gate1Error, match="OCR crop"):
        gate.run_gate1(**args)


def test_gate1_refuses_unverified_existing_file(tmp_path):
    args = make_case(tmp_path)
    existing = args["dest"] / "yolo/data.yaml"
    existing.parent.mkdir(parents=True)
    existing.write_text("malicious")
    with pytest.raises(gate.Gate1Error, match="existing file"):
        gate.run_gate1(**args)
    assert not (args["dest"] / "gate1_verified.json").exists()


@pytest.mark.parametrize("value", [
    "http://example.com", "http://localhost:9000", "https://u:p@example.org",
    "https://example.org/subpath", "", "ftp://example.com",
])
def test_gateway_must_be_safe_https(value):
    with pytest.raises(gate.Gate1Error):
        gate.normalize_endpoint(value)


def to_flat_ocr_inventory(args):
    """Synthetic approximation of A's actual flat OCR object layout."""
    inv = json.loads(args["inventory_path"].read_bytes())
    key_changes = {}
    for item in inv["files"]:
        path = item["object_path"]
        if path.startswith("ocr/images/"):
            new_path = "ocr/images/" + Path(path).name
            key_changes[path] = new_path
            item["object_path"] = new_path
            item["s3_key"] = f"s3://{gate.BUCKET}/datasets/{DATASET_ID}/{new_path}"
        if path in ("ocr/train.txt", "ocr/val.txt"):
            split = path.split("/")[1].split(".")[0]
            old_key = f"datasets/{DATASET_ID}/{path}"
            original = args["client"].files[old_key]
            updated = original.replace(f"images/{split}/".encode(), b"images/")
            args["client"].files[old_key] = updated
            item["bytes"] = len(updated)
            item["sha256"] = gate.sha256(updated)
    for old_path, new_path in key_changes.items():
        old_key = f"datasets/{DATASET_ID}/{old_path}"
        new_key = f"datasets/{DATASET_ID}/{new_path}"
        args["client"].files[new_key] = args["client"].files.pop(old_key)
    inv["total_bytes"] = sum(item["bytes"] for item in inv["files"])
    encoded_inv = encoded(inv)
    args["inventory_path"].write_bytes(encoded_inv)
    args["inventory_sha"] = gate.sha256(encoded_inv)
    return args


def test_gate1_accepts_frozen_flat_ocr_layout_without_test_reads(tmp_path):
    args = to_flat_ocr_inventory(make_case(tmp_path))
    result = gate.run_gate1(**args)
    assert result["status"] == "passed"
    assert "ocr/images/sample1_crop.png" in {
        k.split(f"datasets/{DATASET_ID}/", 1)[1] for k in args["client"].keys_read
    }
    assert not (args["dest"] / "ocr/images/sample3_crop.png").exists()
    assert (args["dest"] / "ocr/images/sample1_crop.png").is_file()
    assert (args["dest"] / "ocr/images/sample2_crop.png").is_file()


def test_gate1_flat_layout_rejects_val_crop_falsely_labeled_train(tmp_path):
    args = to_flat_ocr_inventory(make_case(tmp_path))
    key = f"datasets/{DATASET_ID}/ocr/train.txt"
    old = args["client"].files[key]
    new = old.replace(b"sample1_crop.png", b"sample2_crop.png")
    args["client"].files[key] = new
    inv = json.loads(args["inventory_path"].read_bytes())
    for item in inv["files"]:
        if item["object_path"] == "ocr/train.txt":
            item["bytes"] = len(new)
            item["sha256"] = gate.sha256(new)
    inv["total_bytes"] = sum(item["bytes"] for item in inv["files"])
    inv_raw = encoded(inv)
    args["inventory_path"].write_bytes(inv_raw)
    args["inventory_sha"] = gate.sha256(inv_raw)
    with pytest.raises(gate.Gate1Error, match="not owned by this frozen split"):
        gate.run_gate1(**{**args, "metadata_only": True})
    assert len(args["client"].keys_read) < 4
