"""Read-only loader-smoke preflight for A -> B YOLO + PaddleOCR handoffs.

This tool does NOT freeze a dataset, train a model, or authorize use of
locked_test. It accepts a local directory or the privately delivered ZIP.
Only train/val are opened; the formal V0 release remains a separate gate.
"""

import argparse
import hashlib
import json
import math
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

import yaml
from PIL import Image

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_FILE_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024 * 1024


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_extract_zip(archive, destination):
    """Extract a trusted-size subset, rejecting traversal, links and duplicates."""
    total_size = 0
    seen = set()
    with zipfile.ZipFile(archive) as zf:
        for item in zf.infolist():
            name = item.filename
            pure = PurePosixPath(name)
            mode = item.external_attr >> 16
            if (
                not name
                or name.startswith("/")
                or "\\" in name
                or ":" in name
                or ".." in pure.parts
                or stat.S_ISLNK(mode)
            ):
                raise ValueError("unsafe ZIP entry: {!r}".format(name))
            if str(pure) in seen:
                raise ValueError("duplicate ZIP entry: {!r}".format(name))
            seen.add(str(pure))
            if item.is_dir():
                continue
            total_size += item.file_size
            if item.file_size > MAX_FILE_BYTES or total_size > MAX_ARCHIVE_BYTES:
                raise ValueError("ZIP exceeds loader-smoke size limit")
            target = destination.joinpath(*pure.parts)
            if not target.resolve().is_relative_to(destination.resolve()):
                raise ValueError("ZIP entry escapes destination")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(item) as source, target.open("xb") as output:
                copied = shutil.copyfileobj(source, output, length=1024 * 1024)
    return total_size


def locate_package(root):
    candidates = [root / "yolo" / "data.yaml"]
    candidates.extend(root.glob("*/yolo/data.yaml"))
    matches = [p.parent.parent for p in candidates if p.is_file()]
    matches = list(dict.fromkeys(p.resolve() for p in matches))
    if len(matches) != 1:
        raise ValueError("expected exactly one yolo/data.yaml at ZIP root or one enclosing directory")
    if not (matches[0] / "ocr" / "train.txt").is_file():
        raise ValueError("missing ocr/train.txt")
    if not (matches[0] / "ocr" / "val.txt").is_file():
        raise ValueError("missing ocr/val.txt")
    return matches[0]


def _under(root, relative):
    relative = Path(relative)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("unsafe relative path: {}".format(relative))
    resolved = (root / relative).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValueError("path escapes package: {}".format(relative))
    return resolved


def _readable_image(path):
    with Image.open(path) as img:
        img.verify()
    with Image.open(path) as img:
        if min(img.size) <= 0:
            raise ValueError("image has an invalid size")


def _check_yolo(root, issues, counts):
    config_path = root / "yolo" / "data.yaml"
    try:
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        issues.append("invalid yolo/data.yaml: {}".format(exc))
        return
    if not isinstance(config, dict):
        issues.append("yolo/data.yaml must be an object")
        return
    names = config.get("names")
    if names not in (["date_region"], {0: "date_region"}, {"0": "date_region"}):
        issues.append("YOLO classes must contain exactly class 0: date_region")

    seen_hashes = {}
    seen_ids = {}
    for split in ("train", "val"):
        location = config.get(split)
        if not isinstance(location, str):
            issues.append("yolo/data.yaml {} must be a relative directory".format(split))
            continue
        try:
            directory = _under(root / "yolo", location)
        except ValueError as exc:
            issues.append(str(exc))
            continue
        if directory != (root / "yolo" / "images" / split).resolve():
            issues.append("YOLO {} must refer to images/{}".format(split, split))
            continue
        images = sorted(p for p in directory.glob("*") if p.suffix.lower() in IMAGE_EXTENSIONS)
        counts[split + "_images"] = len(images)
        if not images:
            issues.append("YOLO {} images are empty".format(split))
        label_dir = root / "yolo" / "labels" / split
        for image_path in images:
            sample_id = image_path.stem
            if sample_id in seen_ids:
                issues.append("YOLO sample ID appears in both splits: {}".format(sample_id))
            seen_ids[sample_id] = split
            label_path = label_dir / (sample_id + ".txt")
            if not label_path.is_file():
                issues.append("missing label for {}/{}".format(split, image_path.name))
                continue
            try:
                _readable_image(image_path)
                digest = sha256_file(image_path)
                if digest in seen_hashes and seen_hashes[digest] != split:
                    issues.append("identical image bytes cross train/val splits: {}".format(image_path.name))
                seen_hashes[digest] = split
                for line_no, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
                    if not line.strip():
                        continue
                    parts = line.split()
                    if len(parts) != 5 or parts[0] != "0":
                        raise ValueError("expected 0 cx cy w h at line {}".format(line_no))
                    x, y, w, h = map(float, parts[1:])
                    if not all(math.isfinite(v) for v in (x, y, w, h)):
                        raise ValueError("non-finite box at line {}".format(line_no))
                    eps = 1e-6
                    if (w <= 0 or h <= 0 or x - w / 2 < -eps
                        or y - h / 2 < -eps or x + w / 2 > 1 + eps
                        or y + h / 2 > 1 + eps):
                        raise ValueError("out-of-range normalized box at line {}".format(line_no))
                    counts[split + "_boxes"] += 1
            except (OSError, ValueError, SyntaxError) as exc:
                issues.append("invalid YOLO {}/{}: {}".format(split, image_path.name, exc))
        if label_dir.is_dir():
            stems = {p.stem for p in images}
            for p in sorted(label_dir.glob("*.txt")):
                if p.stem not in stems:
                    issues.append("orphan YOLO label: {}/{}".format(split, p.name))
        else:
            issues.append("missing YOLO labels/{} directory".format(split))
        if counts[split + "_boxes"] == 0:
            issues.append("YOLO {} has no valid boxes".format(split))


def _check_ocr(root, issues, counts):
    ocr_root = root / "ocr"
    seen = {}
    for split in ("train", "val"):
        labels = ocr_root / (split + ".txt")
        try:
            rows = labels.read_text(encoding="utf-8-sig").splitlines()
        except OSError as exc:
            issues.append("missing OCR {} list: {}".format(split, exc))
            continue
        if not rows:
            issues.append("OCR {} list is empty".format(split))
        for line_no, line in enumerate(rows, 1):
            parts = line.split("\t")
            if len(parts) != 2 or not parts[0] or not parts[1].strip():
                issues.append("invalid OCR {} line {} (expect relative_path<TAB>raw_text)".format(split, line_no))
                continue
            relative_name, text = parts
            try:
                image_path = _under(ocr_root, relative_name)
                if not image_path.is_relative_to((ocr_root / "images").resolve()):
                    raise ValueError("OCR image outside ocr/images")
                if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                    raise ValueError("OCR crop missing or unsupported")
                if relative_name in seen:
                    raise ValueError("duplicate OCR crop in {} and {}".format(seen[relative_name], split))
                _readable_image(image_path)
                seen[relative_name] = split
                counts[split + "_ocr"] += 1
            except (OSError, ValueError) as exc:
                issues.append("invalid OCR {} line {}: {}".format(split, line_no, exc))
        if counts[split + "_ocr"] == 0:
            issues.append("OCR {} has no valid crops".format(split))


def check_package(root):
    counts = {split + "_" + kind: 0 for split in ("train", "val")
              for kind in ("images", "boxes", "ocr")}
    issues = []
    _check_yolo(root, issues, counts)
    _check_ocr(root, issues, counts)
    return {
        "schema_version": "loader-smoke-v1",
        "check": "read_only_train_val",
        "status": "passed" if not issues else "failed",
        "formal_v0_ready": False,
        "dataset_frozen": False,
        "counts": counts,
        "issues": issues,
        "note": "Loader smoke only. Does not inspect locked_test, train, score or approve a formal dataset.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--zip", type=Path, help="private A-side loader-smoke ZIP")
    source.add_argument("--root", type=Path, help="extracted data package directory")
    parser.add_argument("--expected-sha256", help="expected raw ZIP SHA-256, 64 lowercase hex")
    parser.add_argument("--json-out", type=Path, help="new report path (refuses overwrite)")
    args = parser.parse_args(argv)

    report = None
    try:
        if args.expected_sha256 and not args.zip:
            raise ValueError("--expected-sha256 requires --zip")
        if args.zip:
            actual = sha256_file(args.zip)
            if args.expected_sha256 and actual != args.expected_sha256.lower():
                raise ValueError("ZIP SHA-256 mismatch; actual={}".format(actual))
            with tempfile.TemporaryDirectory(prefix="dateloop-loader-") as directory:
                safe_extract_zip(args.zip, Path(directory))
                package = locate_package(Path(directory))
                report = check_package(package)
            report["zip_sha256"] = actual
        else:
            package = locate_package(args.root.resolve())
            report = check_package(package)
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
        report = {
            "schema_version": "loader-smoke-v1",
            "check": "read_only_train_val",
            "status": "failed",
            "formal_v0_ready": False,
            "dataset_frozen": False,
            "counts": {},
            "issues": [str(exc)],
        }

    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        with args.json_out.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
