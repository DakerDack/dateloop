"""Materialize a verified train/VAL view from an existing view and a private increment."""

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path


IMAGE = r"[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(?i:png|jpe?g|webp)"
YOLO_IMAGE = re.compile(r"yolo/images/(train|val)/(" + IMAGE + r")")
YOLO_LABEL = re.compile(r"yolo/labels/(train|val)/([A-Za-z0-9_-][A-Za-z0-9_.-]*\.txt)")
OCR_IMAGE = re.compile(r"ocr/images/" + IMAGE)
OCR_LISTS = {"ocr/train.txt": "delta", "ocr/val.txt": "parent"}


def source_file(root, name):
    path = root / name
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected a regular file inside its source directory: {name}")
    return path


def read_index(package):
    entries = json.loads(source_file(package, "training_files.json").read_bytes())["files"]
    if not isinstance(entries, list):
        raise ValueError("Expected a list of training files.")
    files, seen, images, labels = {}, set(), {}, {}
    for row in entries:
        name, source = row["path"], row["source"]
        if name.casefold() in seen or source not in ("parent", "delta"):
            raise ValueError(f"Duplicate path or invalid source: {name}")
        seen.add(name.casefold())
        if type(row["bytes"]) is not int or row["bytes"] <= 0 or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
            raise ValueError(f"Invalid file size or SHA-256: {name}")
        if name in OCR_LISTS:
            if source != OCR_LISTS[name]:
                raise ValueError(f"Wrong OCR list source: {name}")
        elif not OCR_IMAGE.fullmatch(name):
            match = YOLO_IMAGE.fullmatch(name) or YOLO_LABEL.fullmatch(name)
            if not match:
                raise ValueError(f"Path outside the train/VAL allowlist: {name}")
            split, filename = match.groups()
            pairs = images if name.startswith("yolo/images/") else labels
            key = (split, Path(filename).stem)
            if key in pairs or (split == "val" and source != "parent"):
                raise ValueError(f"Duplicate YOLO stem or changed VAL file: {name}")
            pairs[key] = source
        files[name] = row
    if images != labels or {split for split, _ in images} != {"train", "val"}:
        raise ValueError("YOLO images and labels must pair by split, stem and source.")
    if not OCR_LISTS.keys() <= files.keys():
        raise ValueError("Both OCR lists are required.")
    return files


def copy_verified(source, target, row):
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    with source.open("rb") as src, target.open("xb") as dst:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
            dst.write(chunk)
        if dst.tell() != row["bytes"] or digest.hexdigest() != row["sha256"]:
            raise ValueError(f"Incorrect size or SHA-256: {row['path']}")


def check_ocr(stage, files):
    referenced = set()
    for split in ("train", "val"):
        lines = (stage / f"ocr/{split}.txt").read_text(encoding="utf-8-sig").splitlines()
        if not lines:
            raise ValueError(f"Empty OCR {split} list.")
        for line in lines:
            relative, label = line.split("\t")
            name = f"ocr/{relative}"
            if (not OCR_IMAGE.fullmatch(name) or not label.strip() or name in referenced
                    or name not in files or (split == "val" and files[name]["source"] != "parent")):
                raise ValueError(f"Invalid or duplicate OCR entry in {split}.")
            referenced.add(name)
    if referenced != {name for name in files if OCR_IMAGE.fullmatch(name)}:
        raise ValueError("OCR lists do not cover the exact indexed crops.")


def assemble(parent_root, package, output):
    parent_root, package = parent_root.resolve(strict=True), package.resolve(strict=True)
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output directory.")
    output = output.resolve()
    manifest = source_file(package, "manifest.json").read_bytes()
    version_bytes = source_file(package, "dataset_version.json").read_bytes()
    version = json.loads(version_bytes)
    if (version["frozen"] is not True
            or version["manifest_sha256"].removeprefix("sha256:") != hashlib.sha256(manifest).hexdigest()):
        raise ValueError("Expected a frozen DatasetVersion matching the exact manifest bytes.")
    files = read_index(package)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent, prefix=".trainval-") as tmp:
        stage = Path(tmp) / "dataset"
        for name in OCR_LISTS:
            src = source_file(package, "ocr_train_full.txt") if name == "ocr/train.txt" else source_file(parent_root, name)
            copy_verified(src, stage / name, files[name])
        check_ocr(stage, files)
        for name, row in files.items():
            if name in OCR_LISTS:
                continue
            root = parent_root if row["source"] == "parent" else package / "objects/train-additions"
            copy_verified(source_file(root, name), stage / name, row)
        (stage / "manifest.json").write_bytes(manifest)
        (stage / "dataset_version.json").write_bytes(version_bytes)
        yolo_path = json.dumps((output / "yolo").as_posix(), ensure_ascii=False)
        (stage / "yolo/data.yaml").write_text(
            f"path: {yolo_path}\ntrain: images/train\nval: images/val\nnames: [date_region]\n",
            encoding="utf-8", newline="\n",
        )
        if output.exists() or output.is_symlink():
            raise ValueError("Output directory appeared during assembly.")
        stage.rename(output)
    return len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("parent-root", "package", "output"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    args = parser.parse_args()
    try:
        count = assemble(args.parent_root, args.package, args.output)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError) as exc:
        parser.exit(2, f"Assembly failed: {exc}\n")
    print(f"Verified and copied {count} train/VAL files to {args.output}")


if __name__ == "__main__":
    main()
