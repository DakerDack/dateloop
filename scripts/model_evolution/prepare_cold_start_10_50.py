#!/usr/bin/env python3
"""Prepare or execute A-frozen 10/50-image cold-start YOLO + OCR experiments.

The source ZIP is A's exact train-only 10/50 handoff. The immutable VAL is
attached from the Gate 1 frozen V0 snapshot; train membership, group isolation
and YOLO label bytes are checked before configs are written. Default mode only
preflights and writes configs. --execute explicitly starts real training.
Never reads locked_test objects.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
import re

import yaml

try:
    from .check_handoff import check_package, safe_extract_zip
except ImportError:
    from check_handoff import check_package, safe_extract_zip

DATASET_ID = "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
PARENT_MANIFEST_SHA256 = "0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602"
SOURCE_ARCHIVE_SHA256 = "712430535d83ee9e0f808c0d003ab0fd0467a99ac34fa84e9d6c80d359f37cbb"
ROOT = Path(__file__).resolve().parents[2]
EXPECTED = {
    "train_10_images": 10, "train_10_regions": 12,
    "train_50_images": 50, "train_50_regions": 56,
    "val_images": 177, "val_regions": 191,
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def filehash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def stable_hash(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def filemap(directory, pattern):
    require(directory.is_dir(), f"missing directory: {directory}")
    result = {}
    for p in sorted(directory.glob(pattern)):
        if p.is_symlink():
            raise ValueError(f"symlink not allowed: {p}")
        if p.is_file():
            result[p.name] = filehash(p)
    return result


def image_map(view, split):
    folder = view / "yolo" / "images" / split
    require(folder.is_dir(), f"missing YOLO {split} images")
    files = [p for p in folder.iterdir()
             if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    require(not any(p.is_symlink() for p in files), "symlink image not allowed")
    return {p.name: filehash(p) for p in sorted(files) if p.is_file()}


def ocr_list(view, split):
    path = view / "ocr" / f"{split}.txt"
    rows = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split("\t")
        require(len(fields) == 2 and fields[0] not in rows,
                "OCR list is malformed or has duplicate image paths")
        rel, text = fields
        filename = (view / "ocr" / rel).resolve(strict=True)
        require(filename.is_relative_to((view / "ocr" / "images").resolve())
                and filename.is_file(), "OCR crop escapes the train/val view")
        require(not filename.is_symlink(), "OCR crop symlink is not allowed")
        rows[rel] = (text, filehash(filename))
    return rows


def label_regions(view, split):
    total = 0
    directory = view / "yolo" / "labels" / split
    require(directory.is_dir(), f"missing YOLO labels/{split}")
    for p in sorted(directory.glob("*.txt")):
        require(not p.is_symlink(), "YOLO label symlink is not allowed")
        total += sum(1 for line in p.read_text(encoding="utf-8").splitlines()
                     if line.strip())
    return total


def locate_views(extracted):
    found = {}
    for config in extracted.rglob("yolo/data.yaml"):
        view = config.parent.parent
        if view.name in ("train_10", "train_50"):
            if view.name in found:
                raise ValueError(f"duplicate {view.name} view in source ZIP")
            found[view.name] = view
    require(set(found) == {"train_10", "train_50"},
            "source ZIP must contain exactly one train_10 and one train_50 view")
    require(found["train_10"].parent == found["train_50"].parent,
            "train_10 and train_50 must share the same A-frozen package root")
    return found["train_10"], found["train_50"]


def manifest_index(manifest_doc):
    require(manifest_doc.get("dataset_id") == DATASET_ID,
            "parent manifest is not the A-frozen V0 dataset")
    rows = manifest_doc.get("rows")
    require(isinstance(rows, list), "parent manifest has no rows array")
    by_split = {"train": {}, "val": {}}
    for row in rows:
        if row.get("split") not in by_split:
            continue
        image_sha = row.get("image_sha256", "")
        if isinstance(image_sha, str) and image_sha.startswith("sha256:"):
            image_sha = image_sha[7:]
        require(re.fullmatch(r"[0-9a-f]{64}", image_sha) is not None,
                "parent manifest contains an invalid image SHA")
        require(image_sha not in by_split[row["split"]],
                "duplicate image SHA in parent manifest split")
        require(isinstance(row.get("group_id"), str) and row["group_id"],
                "parent manifest row has no group_id")
        by_split[row["split"]][image_sha] = row
    require(len(by_split["train"]) == 1413,
            "V0 parent manifest must contain exactly 1413 train images")
    require(len(by_split["val"]) == EXPECTED["val_images"],
            "V0 parent manifest must contain exactly 177 VAL images")
    return by_split


def check_nested(small, large, manifest_doc):
    """Bind A's exact package to V0 train groups and the frozen 177/191 VAL."""
    small_images = image_map(small, "train")
    large_images = image_map(large, "train")
    small_val = image_map(small, "val")
    large_val = image_map(large, "val")

    require(len(small_images) == EXPECTED["train_10_images"],
            "A handoff must contain exactly 10 train images")
    require(len(large_images) == EXPECTED["train_50_images"],
            "A handoff must contain exactly 50 train images")
    require(all(large_images.get(name) == digest
                for name, digest in small_images.items()),
            "10-image train set is not a bytewise subset of 50-image train set")

    indices = manifest_index(manifest_doc)
    train_index, val_index = indices["train"], indices["val"]
    small_rows, large_rows = [], []
    for label, images, target in (
        ("train_10", small_images, small_rows),
        ("train_50", large_images, large_rows),
    ):
        for name, digest in images.items():
            row = train_index.get(digest)
            require(row is not None,
                    f"{label} image {name} is not a member of frozen V0 train")
            target.append(row)

    small_groups = [row["group_id"] for row in small_rows]
    large_groups = [row["group_id"] for row in large_rows]
    require(len(set(small_groups)) == len(small_groups),
            "10-image view contains repeated training groups")
    require(len(set(large_groups)) == len(large_groups),
            "50-image view contains repeated training groups")
    require(set(small_groups).issubset(set(large_groups)),
            "10-image training groups are not a subset of 50-image groups")

    # Label files are part of A's archive-pinned source bytes and are also
    # checked across the nested views, so a shared 10-image label cannot drift.
    small_labels = filemap(small / "yolo" / "labels" / "train", "*.txt")
    large_labels = filemap(large / "yolo" / "labels" / "train", "*.txt")
    require(all(large_labels.get(name) == digest
                for name, digest in small_labels.items()),
            "10-image YOLO training labels are not bytewise identical in 50-image view")
    require(set(small_labels) == {Path(n).stem + ".txt" for n in small_images},
            "10-image YOLO training labels do not match image membership")
    require(set(large_labels) == {Path(n).stem + ".txt" for n in large_images},
            "50-image YOLO training labels do not match image membership")

    require(small_val == large_val,
            "VAL image membership/bytes differ between views")
    expected_val = set(val_index)
    require(set(small_val.values()) == expected_val,
            "cold-start VAL is not exactly the frozen V0 VAL membership")
    small_val_labels = filemap(small / "yolo" / "labels" / "val", "*.txt")
    large_val_labels = filemap(large / "yolo" / "labels" / "val", "*.txt")
    require(small_val_labels == large_val_labels,
            "VAL YOLO labels differ between views")

    short_ocr, long_ocr = ocr_list(small, "train"), ocr_list(large, "train")
    require(all(long_ocr.get(key) == value for key, value in short_ocr.items()),
            "10-image OCR train list/crops are not a bytewise subset of 50-image view")
    val_ocr_small, val_ocr_large = ocr_list(small, "val"), ocr_list(large, "val")
    require(val_ocr_small == val_ocr_large,
            "VAL OCR references/crops differ between views")

    counts = {
        "train_10_image_count": len(small_images),
        "train_10_region_count": label_regions(small, "train"),
        "train_50_image_count": len(large_images),
        "train_50_region_count": label_regions(large, "train"),
        "val_image_count": len(small_val),
        "val_region_count": label_regions(small, "val"),
        "val_ocr_crop_count": len(val_ocr_small),
        "train_10_group_count": len(set(small_groups)),
        "train_50_group_count": len(set(large_groups)),
    }
    require(counts["train_10_region_count"] == EXPECTED["train_10_regions"],
            "10-image YOLO train labels must contain exactly 12 regions")
    require(counts["train_50_region_count"] == EXPECTED["train_50_regions"],
            "50-image YOLO train labels must contain exactly 56 regions")
    require(counts["val_image_count"] == EXPECTED["val_images"],
            "fixed VAL must contain exactly 177 images")
    require(counts["val_region_count"] == EXPECTED["val_regions"],
            "fixed VAL YOLO labels must contain exactly 191 regions")
    require(counts["val_ocr_crop_count"] == EXPECTED["val_regions"],
            "fixed VAL OCR must contain exactly 191 crops")
    return {
        **counts,
        "train_10_image_membership_sha256": stable_hash(small_images),
        "train_50_image_membership_sha256": stable_hash(large_images),
        "train_10_group_ids_sha256": stable_hash(sorted(set(small_groups))),
        "train_50_group_ids_sha256": stable_hash(sorted(set(large_groups))),
        "train_10_yolo_labels_sha256": stable_hash(small_labels),
        "train_50_yolo_labels_sha256": stable_hash(large_labels),
        "val_image_membership_sha256": stable_hash(small_val),
        "val_yolo_labels_sha256": stable_hash(small_val_labels),
        "val_ocr_crops_sha256": stable_hash({
            key: {"text_sha256": hashlib.sha256(value[0].encode()).hexdigest(),
                  "crop_sha256": value[1]}
            for key, value in sorted(val_ocr_small.items())
        }),
    }



def _copy_flat_directory(source, destination, suffixes, label):
    require(source.is_dir() and not source.is_symlink(),
            f"frozen V0 {label} directory is missing or unsafe")
    if destination.exists():
        require(destination.is_dir() and not destination.is_symlink(),
                f"train-only package {label} destination is not a directory")
        require(not any(destination.iterdir()),
                f"train-only package already contains {label}; refusing to overwrite")
    else:
        destination.mkdir(parents=True)
    files = sorted(source.iterdir())
    require(files, f"frozen V0 {label} directory is empty")
    copied = {}
    for item in files:
        require(item.is_file() and not item.is_symlink(),
                f"frozen V0 {label} contains a non-regular file")
        require(item.suffix.lower() in suffixes,
                f"frozen V0 {label} contains an unsupported file")
        shutil.copy2(item, destination / item.name)
        copied[item.name] = filehash(item)
    return copied


def attach_frozen_val(view, snapshot):
    """Attach only the immutable V0 VAL artifacts to one A train-only view."""
    source_images = snapshot / "yolo" / "images" / "val"
    source_labels = snapshot / "yolo" / "labels" / "val"
    source_ocr_list = snapshot / "ocr" / "val.txt"

    val_images = image_map(snapshot, "val")
    val_labels = filemap(source_labels, "*.txt")
    require(len(val_images) == EXPECTED["val_images"],
            "frozen V0 snapshot must contain exactly 177 VAL images")
    require(set(val_labels) == {Path(name).stem + ".txt" for name in val_images},
            "frozen V0 VAL YOLO labels do not match image membership")
    require(label_regions(snapshot, "val") == EXPECTED["val_regions"],
            "frozen V0 VAL YOLO labels must contain exactly 191 regions")
    val_ocr = ocr_list(snapshot, "val")
    require(len(val_ocr) == EXPECTED["val_regions"],
            "frozen V0 OCR VAL must contain exactly 191 crops")

    target_images = view / "yolo" / "images" / "val"
    target_labels = view / "yolo" / "labels" / "val"
    copied_images = _copy_flat_directory(
        source_images, target_images,
        {".jpg", ".jpeg", ".png", ".webp"}, "YOLO VAL images"
    )
    copied_labels = _copy_flat_directory(
        source_labels, target_labels, {".txt"}, "YOLO VAL labels"
    )
    require(copied_images == val_images,
            "copied YOLO VAL images differ from frozen V0 snapshot")
    require(copied_labels == val_labels,
            "copied YOLO VAL labels differ from frozen V0 snapshot")

    target_ocr_root = view / "ocr"
    require(target_ocr_root.is_dir() and not target_ocr_root.is_symlink(),
            "train-only package OCR directory is missing or unsafe")
    target_ocr_images = target_ocr_root / "images"
    require(target_ocr_images.is_dir() and not target_ocr_images.is_symlink(),
            "train-only package OCR images directory is missing or unsafe")
    for relative_name, (_, expected_sha) in sorted(val_ocr.items()):
        relative = Path(relative_name)
        require(not relative.is_absolute() and ".." not in relative.parts
                and len(relative.parts) >= 2 and relative.parts[0] == "images",
                "frozen V0 OCR VAL contains an unsafe crop path")
        source_candidate = snapshot / "ocr" / relative
        require(not source_candidate.is_symlink(),
                "frozen V0 OCR VAL crop symlink is not allowed")
        source_crop = source_candidate.resolve(strict=True)
        require(source_crop.is_file()
                and source_crop.is_relative_to((snapshot / "ocr" / "images").resolve()),
                "frozen V0 OCR VAL crop is missing or outside OCR images")
        require(filehash(source_crop) == expected_sha,
                "frozen V0 OCR VAL crop hash changed")
        target_crop = target_ocr_root / relative
        require(not target_crop.exists(),
                "OCR VAL crop path collides with A training crop; refusing to overwrite")
        target_crop.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_crop, target_crop)

    target_list = target_ocr_root / "val.txt"
    if target_list.exists():
        require(target_list.is_file() and not target_list.is_symlink()
                and target_list.stat().st_size == 0,
                "train-only package already contains OCR VAL labels; refusing to overwrite")
    shutil.copy2(source_ocr_list, target_list)

    return {
        "val_images": len(copied_images),
        "val_yolo_labels": len(copied_labels),
        "val_regions": EXPECTED["val_regions"],
        "val_ocr_crops": len(val_ocr),
        "val_images_sha256": stable_hash(copied_images),
        "val_yolo_labels_sha256": stable_hash(copied_labels),
        "val_ocr_list_sha256": filehash(target_list),
        "val_ocr_crops_sha256": stable_hash({
            name: {"text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                   "crop_sha256": crop_sha}
            for name, (text, crop_sha) in sorted(val_ocr.items())
        }),
    }


def verify_v0_snapshot(snapshot, manifest, manifest_doc):
    """Verify Gate 1 and the exact frozen VAL source before copying any files."""
    require(snapshot.is_dir() and snapshot.name == DATASET_ID,
            "V0 snapshot directory must be the frozen dataset ID")
    snapshot_manifest = snapshot / "manifest.json"
    gate_path = snapshot / "gate1_verified.json"
    require(snapshot_manifest.is_file() and gate_path.is_file(),
            "V0 snapshot manifest or Gate 1 receipt is missing")
    require(filehash(snapshot_manifest) == PARENT_MANIFEST_SHA256
            and filehash(manifest) == PARENT_MANIFEST_SHA256,
            "V0 snapshot/parent manifest SHA-256 mismatch")
    require(snapshot_manifest.read_bytes() == manifest.read_bytes(),
            "V0 snapshot manifest differs from supplied parent manifest")
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    require(gate.get("schema_version") == "b-gate1-readonly-v1"
            and gate.get("status") == "passed"
            and gate.get("formal_train_allowed") is True,
            "V0 Gate 1 receipt is not a passing formal-train snapshot")
    require(gate.get("dataset_id") == DATASET_ID
            and gate.get("manifest_sha256") == "sha256:" + PARENT_MANIFEST_SHA256,
            "V0 Gate 1 receipt does not bind the frozen manifest")
    require(gate.get("locked_test_image_reads") == 0
            and gate.get("locked_test_annotation_reads") == 0,
            "V0 Gate 1 receipt reports locked_test access")
    # Validate the snapshot VAL itself against frozen membership and the
    # expected cardinalities. Only VAL objects are opened; locked_test remains
    # metadata-only in the manifest.
    indices = manifest_index(manifest_doc)
    actual_images = image_map(snapshot, "val")
    require(set(actual_images.values()) == set(indices["val"]),
            "V0 snapshot VAL images differ from frozen manifest membership")
    actual_labels = filemap(snapshot / "yolo" / "labels" / "val", "*.txt")
    require(set(actual_labels) == {Path(name).stem + ".txt" for name in actual_images},
            "V0 snapshot VAL labels do not match frozen image membership")
    require(label_regions(snapshot, "val") == EXPECTED["val_regions"],
            "V0 snapshot VAL region count is not 191")
    require(len(ocr_list(snapshot, "val")) == EXPECTED["val_regions"],
            "V0 snapshot OCR VAL crop count is not 191")
    return {
        "gate1_receipt_sha256": filehash(gate_path),
        "manifest_sha256": filehash(snapshot_manifest),
        "val_images": len(actual_images),
        "val_regions": EXPECTED["val_regions"],
        "val_ocr_crops": EXPECTED["val_regions"],
    }

def config_for(view, *, dataset_version, manifest, yolo_weights,
               ocr_weights, seed, yolo_epochs, ocr_epochs, yolo_device, size):
    name = f"coldstart-{size}-s{seed}"
    yolo = {
        "experiment_id": name + "-yolo", "status": "frozen",
        "dataset": {
            "version": dataset_version, "manifest": str(manifest),
            "yolo_yaml": str(view / "yolo" / "data.yaml"),
        },
        "model": {"initial_weights": str(yolo_weights)},
        "training": {
            "seed": seed, "epochs": yolo_epochs,
            "patience": max(1, min(10, yolo_epochs)),
            "imgsz": 640, "batch": 8, "workers": 2,
            "device": (int(str(yolo_device)) if str(yolo_device).isdigit()
                       else str(yolo_device)),
        },
        "evaluation": {"split": "val"},
    }
    ocr = {
        "experiment_id": name + "-ocr", "status": "frozen",
        "dataset": {
            "version": dataset_version, "manifest": str(manifest),
            "data_dir": str(view / "ocr"),
            "train_list": str(view / "ocr" / "train.txt"),
            "val_list": str(view / "ocr" / "val.txt"),
        },
        "model": {
            "source_config": "configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml",
            "pretrained_weights": str(ocr_weights),
        },
        "training": {
            "seed": seed, "epochs": ocr_epochs,
            "batch_size": 8, "eval_batch_size": 8, "workers": 2,
        },
        "evaluation": {"split": "val", "metrics": ["exact_match", "cer"]},
        "reproducibility": {
            "require_clean_git": True, "require_source_commit": True,
            "require_pretrained_hash": True,
        },
    }
    return yolo, ocr


def prepare(args):
    root = args.private_root.resolve(strict=True)
    require(root.is_dir(), "private root must be a directory")
    archive = args.source_archive.resolve(strict=True)
    require(archive.is_file() and archive.is_relative_to(root),
            "A source archive must be an existing file inside private root")
    actual_archive_sha = filehash(archive)
    require(actual_archive_sha == SOURCE_ARCHIVE_SHA256,
            "A cold-start source archive SHA-256 mismatch")

    manifest = args.parent_manifest.resolve(strict=True)
    require(manifest.is_file() and manifest.is_relative_to(root),
            "parent manifest must be an existing private file")
    actual_manifest_sha = filehash(manifest)
    require(actual_manifest_sha == PARENT_MANIFEST_SHA256,
            "V0 parent manifest SHA-256 mismatch")
    manifest_doc = json.loads(manifest.read_text(encoding="utf-8"))
    require(manifest_doc.get("dataset_id") == DATASET_ID,
            "parent manifest is not the A-frozen V0 dataset")
    snapshot = args.v0_snapshot.resolve(strict=True)
    require(snapshot.is_dir() and snapshot.is_relative_to(root),
            "V0 snapshot must be an existing directory inside private root")
    snapshot_receipt = verify_v0_snapshot(snapshot, manifest, manifest_doc)

    require(args.yolo_epochs > 0 and args.ocr_epochs > 0 and args.seed >= 0,
            "invalid training seed/epochs")
    weights = []
    for p in (args.yolo_weights, args.ocr_weights):
        obj = p.resolve(strict=True)
        require(obj.is_file(), "missing initial weights")
        weights.append(obj)

    out = args.out.resolve()
    require(out.is_relative_to(root) and not out.exists(),
            "output must be a NEW directory under private root")
    out.mkdir(parents=True)
    try:
        extracted = out / "source_views"
        extracted.mkdir()
        safe_extract_zip(archive, extracted)
        view10, view50 = locate_views(extracted)
        views = {10: view10, 50: view50}
        attached_val = {}
        for size, view in views.items():
            attached_val[size] = attach_frozen_val(view, snapshot)
            report = check_package(view)
            require(report["status"] == "passed" and
                    report["counts"]["train_images"] == size,
                    f"train_{size} package preflight failed after frozen VAL attachment: {report['issues']}")

        nested = check_nested(views[10], views[50], manifest_doc)
        configs = {}
        commands = []
        for size, view in views.items():
            yolo, ocr = config_for(
                view, dataset_version=DATASET_ID, manifest=manifest,
                yolo_weights=weights[0], ocr_weights=weights[1], seed=args.seed,
                yolo_epochs=args.yolo_epochs, ocr_epochs=args.ocr_epochs,
                yolo_device=args.yolo_device, size=size,
            )
            configs[size] = (yolo, ocr)
            for kind, cfg in (("yolo", yolo), ("ocr", ocr)):
                target = out / f"coldstart_{size}_{kind}.yaml"
                with target.open("x", encoding="utf-8") as stream:
                    yaml.safe_dump(cfg, stream, allow_unicode=True, sort_keys=False)
                executable = args.yolo_python if kind == "yolo" else args.ocr_python
                script = ROOT / "scripts" / "model_evolution" / f"run_{kind}.py"
                commands.append([str(executable), str(script), "--config", str(target)])

        receipt = {
            "schema_version": "dateloop-coldstart-10-50-plan-v2",
            "status": "prepared_not_trained", "eval_split": "val",
            "locked_test_object_reads": 0,
            "dataset_version": DATASET_ID,
            "source_archive_sha256": actual_archive_sha,
            "parent_manifest_sha256": actual_manifest_sha,
            "v0_snapshot": str(snapshot),
            "v0_snapshot_receipt": snapshot_receipt,
            "attached_frozen_val": attached_val,
            "initial_weights_sha256": {
                "yolo": filehash(weights[0]), "ocr": filehash(weights[1]),
            },
            "nested_views": nested,
            "configs_sha256": {
                p.name: filehash(p) for p in sorted(out.glob("coldstart_*.yaml"))
            },
            "commands": commands,
            "note": "A-frozen source archive and V0 train/VAL membership verified. Preparation does not constitute cold-start training evidence.",
        }
        receipt_path = out / "preflight_receipt.json"
        with receipt_path.open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2, ensure_ascii=False)
            stream.write("\n")

        if args.execute:
            require(args.yolo_python.is_file() and args.ocr_python.is_file(),
                    "missing two training Python interpreters")
            for command in commands:
                subprocess.run(command, cwd=ROOT, check=True)
            receipt["status"] = "training_commands_completed_verify_run_metadata"
            with receipt_path.open("w", encoding="utf-8") as stream:
                json.dump(receipt, stream, indent=2, ensure_ascii=False)
                stream.write("\n")
        print("COLD START PREPARE:",
              "EXECUTION COMPLETED" if args.execute else "PASS (NO TRAINING)")
        print("PRIVATE PLAN:", out)
    except Exception:
        shutil.rmtree(out, ignore_errors=True)
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-root", type=Path, default=Path("/workspace/private_dateloop"))
    p.add_argument("--source-archive", type=Path, required=True,
                   help="A's exact private 10/50 train-only ZIP")
    p.add_argument("--parent-manifest", type=Path, required=True,
                   help="exact frozen V0 parent manifest")
    p.add_argument("--v0-snapshot", type=Path, required=True,
                   help="Gate 1 frozen V0 snapshot containing the immutable VAL artifacts")
    p.add_argument("--yolo-weights", type=Path, required=True)
    p.add_argument("--ocr-weights", type=Path, required=True)
    p.add_argument("--yolo-python", type=Path,
                   default=ROOT / ".venv-yolo" / "bin" / "python")
    p.add_argument("--ocr-python", type=Path,
                   default=ROOT / ".venv-ocr" / "bin" / "python")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--yolo-device", default="0",
                   help="Ultralytics device, e.g. 0 for CUDA GPU 0 or cpu")
    p.add_argument("--yolo-epochs", type=int, default=30)
    p.add_argument("--ocr-epochs", type=int, default=30)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--execute", action="store_true",
                   help="explicitly launch REAL YOLO/OCR training; never test")
    prepare(p.parse_args())


if __name__ == "__main__":
    main()
