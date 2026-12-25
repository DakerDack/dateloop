#!/usr/bin/env python3
"""Prepare or execute real 10/50-image cold-start YOLO + OCR experiments.

A supplies the private, reviewed train_10 and train_50 train/val views.
Default mode performs preflight and emits immutable configs only. --execute
runs the existing training backends, never reads locked_test, and requires a
clean Git worktree and independently verified training artifacts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

try:
    from .check_handoff import check_package
except ImportError:
    from check_handoff import check_package

DATASET_ID = re.compile(r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")
ROOT = Path(__file__).resolve().parents[2]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def filehash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def filemap(directory, pattern):
    require(directory.is_dir(), f"missing directory: {directory}")
    return {
        p.name: filehash(p)
        for p in sorted(directory.glob(pattern))
        if p.is_file() and not p.is_symlink()
    }


def image_map(view, split):
    folder = view / "yolo" / "images" / split
    require(folder.is_dir(), f"missing YOLO {split} images")
    files = [p for p in folder.iterdir() if p.is_file()
             and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    require(not any(p.is_symlink() for p in files), "symlink image not allowed")
    return {p.name: filehash(p) for p in files}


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
        rows[rel] = (text, filehash(filename))
    return rows


def check_nested(small, large):
    """Confirm the 10-image view is a bytewise subset of 50, VAL identical."""
    a, b = image_map(small, "train"), image_map(large, "train")
    require(len(a) == 10 and len(b) == 50, "expected exactly 10 and 50 train images")
    require(all(b.get(name) == digest for name, digest in a.items()),
            "10-image train set is not contained in 50-image set")
    for split in ("val",):
        require(image_map(small, split) == image_map(large, split),
                "VAL image membership/bytes differ between views")
        require(filemap(small / "yolo" / "labels" / split, "*.txt") ==
                filemap(large / "yolo" / "labels" / split, "*.txt"),
                "VAL YOLO labels differ between views")
        require(ocr_list(small, split) == ocr_list(large, split),
                "VAL OCR references differ between views")
    short_ocr, long_ocr = ocr_list(small, "train"), ocr_list(large, "train")
    require(all(long_ocr.get(key) == value for key, value in short_ocr.items()),
            "10-image OCR train list is not a subset of 50-image OCR train list")
    return {
        "train_10_image_count": len(a), "train_50_image_count": len(b),
        "val_image_count": len(image_map(small, "val")),
        "train_10_image_sha256": hashlib.sha256(
            json.dumps(a, sort_keys=True).encode()).hexdigest(),
        "train_50_image_sha256": hashlib.sha256(
            json.dumps(b, sort_keys=True).encode()).hexdigest(),
    }


def config_for(view, *, dataset_version, manifest, yolo_weights,
               ocr_weights, seed, yolo_epochs, ocr_epochs, size):
    name = f"coldstart-{size}-s{seed}"
    yolo = {
        "experiment_id": name + "-yolo", "status": "frozen",
        "dataset": {
            "version": dataset_version, "manifest": str(manifest),
            "yolo_yaml": str(view / "yolo" / "data.yaml"),
        },
        "model": {"initial_weights": str(yolo_weights)},
        "training": {
            "seed": seed, "epochs": yolo_epochs, "patience": max(1, min(10, yolo_epochs)),
            "imgsz": 640, "batch": 8, "workers": 2,
            "device": "cpu",  # Cloud Studio V100 incompatible with current torch CUDA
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
            "seed": seed, "epochs": ocr_epochs, "batch_size": 8,
            "eval_batch_size": 8, "workers": 2,
        },
        "evaluation": {"split": "val", "metrics": ["exact_match", "cer"]},
        "reproducibility": {"require_clean_git": True,
                            "require_source_commit": True,
                            "require_pretrained_hash": True},
    }
    return yolo, ocr


def prepare(args):
    root = args.private_root.resolve(strict=True)
    require(root.is_dir(), "private root must be a directory")
    source = args.views.resolve(strict=True)
    require(source.is_relative_to(root), "views must be located inside private root")
    views = {}
    for size in (10, 50):
        view = (source / f"train_{size}").resolve(strict=True)
        require(view.is_dir() and view.is_relative_to(root),
                f"private train_{size} view unavailable")
        report = check_package(view)
        require(report["status"] == "passed" and
                report["counts"]["train_images"] == size,
                f"train_{size} package preflight failed: {report['issues']}")
        views[size] = view

    nested = check_nested(views[10], views[50])
    require(isinstance(args.dataset_version, str) and
            DATASET_ID.fullmatch(args.dataset_version) is not None,
            "source dataset ID must be a real ds_... identifier")
    manifest = args.parent_manifest.resolve(strict=True)
    require(manifest.is_file() and manifest.is_relative_to(root),
            "parent manifest must be an existing private file")
    manifest_doc = json.loads(manifest.read_text(encoding="utf-8"))
    require(manifest_doc.get("dataset_id") == args.dataset_version,
            "dataset ID does not match parent manifest")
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
    configs = {}
    for size, view in views.items():
        yolo, ocr = config_for(view, dataset_version=args.dataset_version,
                               manifest=manifest, yolo_weights=weights[0],
                               ocr_weights=weights[1], seed=args.seed,
                               yolo_epochs=args.yolo_epochs,
                               ocr_epochs=args.ocr_epochs, size=size)
        configs[size] = (yolo, ocr)

    # No training is launched unless the caller explicitly passes --execute.
    out.mkdir(parents=True)
    commands = []
    for size, (yolo, ocr) in configs.items():
        for kind, cfg in (("yolo", yolo), ("ocr", ocr)):
            target = out / f"coldstart_{size}_{kind}.yaml"
            with target.open("x", encoding="utf-8") as stream:
                yaml.safe_dump(cfg, stream, allow_unicode=True, sort_keys=False)
            executable = args.yolo_python if kind == "yolo" else args.ocr_python
            script = ROOT / "scripts" / "model_evolution" / f"run_{kind}.py"
            commands.append([str(executable), str(script), "--config", str(target)])
    receipt = {
        "schema_version": "dateloop-coldstart-10-50-plan-v1",
        "status": "prepared_not_trained", "eval_split": "val",
        "locked_test_object_reads": 0,
        "dataset_version": args.dataset_version,
        "parent_manifest_sha256": filehash(manifest),
        "initial_weights_sha256": {
            "yolo": filehash(weights[0]), "ocr": filehash(weights[1])},
        "nested_views": nested,
        "configs_sha256": {p.name: filehash(p) for p in out.glob("*.yaml")},
        "commands": commands,
        "note": "Preparation does not constitute cold-start training/evaluation evidence.",
    }
    (out / "preflight_receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if args.execute:
        require(args.yolo_python.is_file() and args.ocr_python.is_file(),
                "missing two training Python interpreters")
        for command in commands:
            subprocess.run(command, cwd=ROOT, check=True)
        receipt["status"] = "training_commands_completed_verify_run_metadata"
        (out / "preflight_receipt.json").write_text(
            json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    print("COLD START PREPARE:", "EXECUTION COMPLETED" if args.execute else "PASS (NO TRAINING)")
    print("PRIVATE PLAN:", out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-root", type=Path, default=Path("/workspace/private_dateloop"))
    p.add_argument("--views", type=Path, required=True)
    p.add_argument("--parent-manifest", type=Path, required=True)
    p.add_argument("--dataset-version", required=True)
    p.add_argument("--yolo-weights", type=Path, required=True)
    p.add_argument("--ocr-weights", type=Path, required=True)
    p.add_argument("--yolo-python", type=Path,
                   default=ROOT / ".venv-yolo" / "bin" / "python")
    p.add_argument("--ocr-python", type=Path,
                   default=ROOT / ".venv-ocr" / "bin" / "python")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--yolo-epochs", type=int, default=30)
    p.add_argument("--ocr-epochs", type=int, default=30)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--execute", action="store_true",
                   help="explicitly launch REAL YOLO/OCR training; never test")
    prepare(p.parse_args())


if __name__ == "__main__":
    main()
