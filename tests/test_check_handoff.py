"""Synthetic tests for B's read-only A handoff preflight. No private data."""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.model_evolution.check_handoff import (  # noqa: E402
    check_package,
    locate_package,
    main,
    safe_extract_zip,
)


def make_package(root):
    yolo = root / "yolo"
    ocr = root / "ocr"
    (yolo / "data.yaml").parent.mkdir(parents=True, exist_ok=True)
    (yolo / "data.yaml").write_text(
        "train: images/train\nval: images/val\ntest: images/locked_test\nnames: [date_region]\n",
        encoding="utf-8",
    )
    for split, color in (("train", (20, 80, 120)), ("val", (90, 40, 170))):
        image_dir = yolo / "images" / split
        label_dir = yolo / "labels" / split
        image_dir.mkdir(parents=True)
        label_dir.mkdir(parents=True)
        Image.new("RGB", (32, 24), color).save(image_dir / (split + "_001.jpg"))
        (label_dir / (split + "_001.txt")).write_text(
            "0 0.5 0.5 0.4 0.4\n", encoding="utf-8"
        )
        crop_dir = ocr / "images"
        crop_dir.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (16, 10), color).save(crop_dir / (split + "_001.png"))
        (ocr / (split + ".txt")).write_text(
            "images/{}_001.png\t2026.11.19\n".format(split), encoding="utf-8"
        )
    return root


def make_zip(package, target, prefix="batch64"):
    with zipfile.ZipFile(target, "w") as zf:
        for item in sorted(package.rglob("*")):
            if item.is_file():
                zf.write(item, arcname="{}/{}".format(prefix, item.relative_to(package).as_posix()))
    return target


def test_valid_synthetic_handoff_is_only_loader_smoke(tmp_path):
    report = check_package(make_package(tmp_path / "data"))
    assert report["status"] == "passed"
    assert report["counts"] == {
        "train_images": 1, "val_images": 1,
        "train_boxes": 1, "val_boxes": 1,
        "train_ocr": 1, "val_ocr": 1,
    }
    assert report["formal_v0_ready"] is False
    assert report["dataset_frozen"] is False


def test_valid_wrapped_zip_hash_and_report(tmp_path, capsys):
    package = make_package(tmp_path / "data")
    archive = make_zip(package, tmp_path / "package.zip")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    report = tmp_path / "out" / "preflight.json"
    code = main(["--zip", str(archive), "--expected-sha256", digest,
                 "--json-out", str(report)])
    assert code == 0
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["zip_sha256"] == digest
    assert data["status"] == "passed"
    assert not data["formal_v0_ready"]


def test_zip_hash_mismatch_fails_closed(tmp_path):
    archive = make_zip(make_package(tmp_path / "data"), tmp_path / "package.zip")
    assert main(["--zip", str(archive), "--expected-sha256", "0" * 64]) == 1


def test_reject_zip_path_traversal(tmp_path):
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../outside.txt", "bad")
    assert main(["--zip", str(archive)]) == 1
    assert not (tmp_path / "outside.txt").exists()


def test_reject_missing_yolo_label(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "yolo/labels/val/val_001.txt").unlink()
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("missing label" in s for s in report["issues"])


def test_reject_out_of_bounds_yolo_box(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "yolo/labels/train/train_001.txt").write_text(
        "0 0.9 0.5 0.5 0.5\n", encoding="utf-8"
    )
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("out-of-range" in s for s in report["issues"])


def test_reject_reused_image_bytes_across_splits(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "yolo/images/val/val_001.jpg").write_bytes(
        (root / "yolo/images/train/train_001.jpg").read_bytes()
    )
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("identical image bytes" in s for s in report["issues"])


def test_reject_duplicate_ocr_image_train_val(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "ocr/val.txt").write_text(
        "images/train_001.png\t2026.11.19\n", encoding="utf-8"
    )
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("duplicate OCR crop" in s for s in report["issues"])


def test_reject_empty_ocr_list(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "ocr/train.txt").write_text("", encoding="utf-8")
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("OCR train list is empty" in s for s in report["issues"])


def test_locked_test_not_touched_by_loader_smoke(tmp_path):
    root = make_package(tmp_path / "data")
    test_dir = root / "yolo/images/locked_test"
    test_dir.mkdir(parents=True)
    (test_dir / "not_even_an_image.jpg").write_bytes(b"bad test image")
    assert check_package(root)["status"] == "passed"


def test_invalid_yolo_mapping_fails(tmp_path):
    root = make_package(tmp_path / "data")
    (root / "yolo/data.yaml").write_text(
        "train: ../private\nval: images/val\nnames: [date_region]\n",
        encoding="utf-8",
    )
    report = check_package(root)
    assert report["status"] == "failed"
    assert any("unsafe relative path" in s for s in report["issues"])


def test_find_single_nested_directory(tmp_path):
    package = make_package(tmp_path / "wrapper" / "batch64")
    assert locate_package(tmp_path / "wrapper") == package.resolve()
