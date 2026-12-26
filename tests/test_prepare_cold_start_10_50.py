"""Synthetic tests for A-frozen 10/50 membership and annotation provenance."""
import hashlib
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "model_evolution"))
from prepare_cold_start_10_50 import attach_frozen_val, check_nested, config_for


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_image(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return digest(data)


def write_label(path, regions):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join("0 0.5 0.5 0.2 0.2\n" for _ in range(regions)))
    return regions


def build_views(tmp_path):
    views = {}
    train_image_sha = {}
    val_image_sha = {}
    train_groups = {}
    for size in (10, 50):
        root = tmp_path / f"train_{size}"
        views[size] = root
        for split in ("train", "val"):
            (root / "yolo" / "images" / split).mkdir(parents=True)
            (root / "yolo" / "labels" / split).mkdir(parents=True)
        (root / "ocr" / "images").mkdir(parents=True)

        train_regions = []
        for i in range(size):
            name = f"train_{i:03}.png"
            sha = write_image(root / "yolo" / "images" / "train" / name,
                              f"train-image-{i}".encode())
            train_image_sha[name] = sha
            group = f"group-{i:03}"
            train_groups[sha] = group
            regions = (2 if i < 2 else 1) if i < 10 else (2 if i < 14 else 1)
            train_regions.append(regions)
            write_label(root / "yolo" / "labels" / "train" / f"train_{i:03}.txt",
                        regions)
        assert sum(train_regions) == (12 if size == 10 else 56)

        val_ocr_rows = []
        for i in range(177):
            name = f"val_{i:03}.png"
            sha = write_image(root / "yolo" / "images" / "val" / name,
                              f"val-image-{i}".encode())
            val_image_sha[name] = sha
            regions = 2 if i < 14 else 1
            write_label(root / "yolo" / "labels" / "val" / f"val_{i:03}.txt",
                        regions)
            for j in range(regions):
                rel = f"images/val_{i:03}_{j}.png"
                write_image(root / "ocr" / rel, f"val-crop-{i}-{j}".encode())
                val_ocr_rows.append(f"{rel}\tDATE{i}-{j}\n")
        (root / "ocr" / "val.txt").write_text("".join(val_ocr_rows))

        train_ocr_rows = []
        for i in range(sum(train_regions)):
            rel = f"images/train_{i:03}.png"
            write_image(root / "ocr" / rel, f"train-crop-{i}".encode())
            train_ocr_rows.append(f"{rel}\tTEXT{i}\n")
        (root / "ocr" / "train.txt").write_text("".join(train_ocr_rows))

        (root / "yolo" / "data.yaml").write_text(
            "train: images/train\nval: images/val\nnames: [date_region]\n"
        )

    rows = []
    # V0 frozen train contains 1413 images; the selected 50 are a subset.
    for i in range(1413):
        if i < 50:
            name = f"train_{i:03}.png"
            image_sha = train_image_sha[name]
            group_id = train_groups[image_sha]
        else:
            image_sha = digest(f"other-train-{i}".encode())
            group_id = f"other-group-{i:04}"
        rows.append({
            "sample_id": f"train-sample-{i:04}",
            "image_sha256": "sha256:" + image_sha,
            "group_id": group_id, "split": "train",
        })
    for i in range(177):
        name = f"val_{i:03}.png"
        rows.append({
            "sample_id": f"val-sample-{i:04}",
            "image_sha256": "sha256:" + val_image_sha[name],
            "group_id": f"val-group-{i:04}", "split": "val",
        })
    manifest = {"dataset_id": "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8", "rows": rows}
    return views[10], views[50], manifest


def test_true_nested_views_are_bound_to_frozen_v0_train_and_val(tmp_path):
    small, large, manifest = build_views(tmp_path)
    receipt = check_nested(small, large, manifest)
    assert receipt["train_10_image_count"] == 10
    assert receipt["train_10_region_count"] == 12
    assert receipt["train_50_image_count"] == 50
    assert receipt["train_50_region_count"] == 56
    assert receipt["val_image_count"] == 177
    assert receipt["val_region_count"] == 191
    assert receipt["val_ocr_crop_count"] == 191
    assert receipt["train_10_group_count"] == 10
    assert receipt["train_50_group_count"] == 50


def test_reject_changed_shared_training_image(tmp_path):
    small, large, manifest = build_views(tmp_path)
    (large / "yolo/images/train/train_000.png").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="not a bytewise subset"):
        check_nested(small, large, manifest)


def test_reject_changed_shared_training_label(tmp_path):
    small, large, manifest = build_views(tmp_path)
    (large / "yolo/labels/train/train_000.txt").write_text("0 0.1 0.1 0.2 0.2\n")
    with pytest.raises(ValueError, match="training labels"):
        check_nested(small, large, manifest)


def test_reject_replaced_val_image_even_if_both_views_match(tmp_path):
    small, large, manifest = build_views(tmp_path)
    for view in (small, large):
        (view / "yolo/images/val/val_000.png").write_bytes(b"replacement")
    with pytest.raises(ValueError, match="exactly the frozen V0 VAL"):
        check_nested(small, large, manifest)


def test_reject_changed_val_labels(tmp_path):
    small, large, manifest = build_views(tmp_path)
    (large / "yolo/labels/val/val_000.txt").write_text("0 0.1 0.1 0.2 0.2\n")
    with pytest.raises(ValueError, match="VAL YOLO labels"):
        check_nested(small, large, manifest)


def test_reject_training_sample_not_in_parent_train(tmp_path):
    small, large, manifest = build_views(tmp_path)
    for row in manifest["rows"]:
        if row["sample_id"] == "train-sample-0000":
            row["image_sha256"] = "sha256:" + digest(b"not-a-parent-train-image")
    with pytest.raises(ValueError, match="not a member of frozen V0 train"):
        check_nested(small, large, manifest)


def test_reject_reused_training_group(tmp_path):
    small, large, manifest = build_views(tmp_path)
    first = next(row for row in manifest["rows"]
                 if row["sample_id"] == "train-sample-0001")
    first["group_id"] = "group-000"
    with pytest.raises(ValueError, match="repeated training groups"):
        check_nested(small, large, manifest)


def test_configs_are_val_only_and_real_train_calls(tmp_path):
    small, large, manifest = build_views(tmp_path)
    yolo, ocr = config_for(
        small, dataset_version="ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8",
        manifest=tmp_path / "manifest.json", yolo_weights=tmp_path / "init.pt",
        ocr_weights=tmp_path / "init.pdparams", seed=42,
        yolo_epochs=10, ocr_epochs=11, yolo_device="0", size=10,
    )
    assert yolo["training"]["device"] == 0
    assert yolo["training"]["epochs"] == 10
    assert yolo["evaluation"]["split"] == ocr["evaluation"]["split"] == "val"
    assert ocr["training"]["epochs"] == 11
    assert yolo["status"] == ocr["status"] == "frozen"
    assert "locked_test" not in str((yolo, ocr))


def build_train_only_views_and_snapshot(tmp_path):
    small, large, manifest = build_views(tmp_path)
    snapshot = tmp_path / "v0_snapshot" / "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
    for relative in (
        "yolo/images/val",
        "yolo/labels/val",
        "ocr/images",
    ):
        shutil.copytree(small / relative, snapshot / relative)
    (snapshot / "ocr").mkdir(parents=True, exist_ok=True)
    shutil.copy2(small / "ocr/val.txt", snapshot / "ocr/val.txt")

    val_rows = (small / "ocr/val.txt").read_text().splitlines()
    for view in (small, large):
        shutil.rmtree(view / "yolo/images/val")
        shutil.rmtree(view / "yolo/labels/val")
        (view / "ocr/val.txt").unlink()
        for line in val_rows:
            relative = line.split("\t", 1)[0]
            (view / "ocr" / relative).unlink()
    return small, large, manifest, snapshot


def test_train_only_archive_views_receive_exact_frozen_v0_val(tmp_path):
    small, large, manifest, snapshot = build_train_only_views_and_snapshot(tmp_path)
    attached_small = attach_frozen_val(small, snapshot)
    attached_large = attach_frozen_val(large, snapshot)
    receipt = check_nested(small, large, manifest)

    assert attached_small["val_images"] == 177
    assert attached_small["val_regions"] == 191
    assert attached_small["val_ocr_crops"] == 191
    assert attached_large == attached_small
    assert receipt["val_image_count"] == 177
    assert receipt["val_region_count"] == 191
    assert receipt["val_ocr_crop_count"] == 191


def test_train_only_archive_refuses_to_overwrite_existing_val(tmp_path):
    small, _, _, snapshot = build_train_only_views_and_snapshot(tmp_path)
    target = small / "yolo/images/val"
    target.mkdir(parents=True)
    (target / "unexpected.png").write_bytes(b"must not be overwritten")

    with pytest.raises(ValueError, match="already contains YOLO VAL images"):
        attach_frozen_val(small, snapshot)
