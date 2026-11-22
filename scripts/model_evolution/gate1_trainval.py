"""B Gate 1: independently retrieve and verify A's immutable train/val snapshot.

Requires A's privately delivered dataset_id, inventory, and *independently*
communicated inventory/manifest SHA-256. HTTPS MinIO read-only GET only.
DOES NOT download locked_test images, labels, crops or annotations.
Does not train, approve C Gate 2, or edit any training config.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from PIL import Image

DATASET_RE = re.compile(r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")
SHA_RE = re.compile(r"^(?:sha256:)?([0-9a-f]{64})$")
BUCKET = "dateloop-data"
MAX_METADATA = 32 * 1024 * 1024
MAX_OBJECT = 512 * 1024 * 1024
MAX_TOTAL = 4 * 1024 * 1024 * 1024
SPLITS = ("train", "val", "locked_test")


class Gate1Error(ValueError):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_hash(value: str) -> str:
    match = SHA_RE.fullmatch(value or "")
    if match is None:
        raise Gate1Error("expected SHA-256 must be a 64-character lowercase hex digest")
    return match.group(1)


def relative(path: str) -> str:
    if not isinstance(path, str) or not path or "\\" in path or ":" in path:
        raise Gate1Error("invalid object path")
    p = PurePosixPath(path)
    if (p.is_absolute() or p.as_posix() != path
            or any(part in (".", "..", "") for part in path.split("/"))):
        raise Gate1Error("unsafe object path")
    return path


def dataset_prefix(value: str, dataset_id: str) -> str:
    value = (value or "").rstrip("/")
    if value.startswith("s3://"):
        uri = urlsplit(value)
        if uri.scheme != "s3" or uri.netloc != BUCKET or uri.query or uri.fragment:
            raise Gate1Error("inventory object_prefix bucket mismatch")
        value = uri.path.lstrip("/")
    wanted = f"datasets/{dataset_id}"
    if value != wanted:
        raise Gate1Error("inventory object_prefix or dataset_id mismatch")
    return wanted


def parse_inventory(raw: bytes, dataset_id: str, expected_sha: str) -> dict:
    if sha256(raw) != require_hash(expected_sha):
        raise Gate1Error("inventory SHA-256 differs from A's private handoff")
    if len(raw) > MAX_METADATA:
        raise Gate1Error("inventory exceeds metadata size limit")
    inv = json.loads(raw)
    if not isinstance(inv, dict) or inv.get("schema_version") != "formal-upload-inventory.v2":
        raise Gate1Error("expected A's formal-upload-inventory.v2")
    if not DATASET_RE.fullmatch(dataset_id) or inv.get("dataset_id") != dataset_id:
        raise Gate1Error("formal dataset_id mismatch")
    if inv.get("formal_freeze") is not True:
        raise Gate1Error("inventory is not formally frozen")
    prefix = dataset_prefix(inv.get("object_prefix"), dataset_id)
    rows = inv.get("files")
    if not isinstance(rows, list) or len(rows) < 1 or inv.get("file_count") != len(rows):
        raise Gate1Error("inventory file_count does not match files")
    by_object = {}
    total = 0
    for item in rows:
        if not isinstance(item, dict):
            raise Gate1Error("inventory file entry must be an object")
        obj = relative(item.get("object_path"))
        relative(item.get("path"))
        size = item.get("bytes")
        if type(size) is not int or not 0 <= size <= MAX_OBJECT:
            raise Gate1Error("invalid or oversized object")
        expected = require_hash(item.get("sha256"))
        if item.get("s3_key") != f"{prefix}/{obj}":
            # A's inventory may represent an S3 URI, but must retain the
            # exact bucket and frozen prefix.
            if item.get("s3_key") != f"s3://{BUCKET}/{prefix}/{obj}":
                raise Gate1Error("s3_key differs from the frozen dataset prefix")
        if obj in by_object:
            raise Gate1Error("duplicate inventory object path")
        total += size
        if total > MAX_TOTAL:
            raise Gate1Error("dataset inventory exceeds hard size limit")
        by_object[obj] = {"sha256": expected, "bytes": size}
    if inv.get("total_bytes") != total:
        raise Gate1Error("inventory total byte count mismatch")
    if "manifest.json" not in by_object:
        raise Gate1Error("inventory lacks manifest.json")
    return by_object


def s3_relative(uri: str, dataset_id: str) -> str:
    if not isinstance(uri, str):
        raise Gate1Error("manifest URI must be a string")
    prefix = f"s3://{BUCKET}/datasets/{dataset_id}/"
    if not uri.startswith(prefix):
        raise Gate1Error("manifest references a different bucket or dataset version")
    return relative(uri[len(prefix):])


def parse_manifest(raw: bytes, dataset_id: str, expected_sha: str) -> tuple[dict, dict]:
    if len(raw) > MAX_METADATA or sha256(raw) != require_hash(expected_sha):
        raise Gate1Error("manifest SHA-256 differs from A's private handoff")
    document = json.loads(raw)
    if not isinstance(document, dict):
        raise Gate1Error("manifest must be a JSON object")
    required = {
        "schema_version", "dataset_id", "parent_dataset_id", "created_at",
        "split_policy_version", "label_config_version", "rows",
    }
    if set(document) != required or document["schema_version"] != "v1":
        raise Gate1Error("manifest violates required contract fields")
    if document["dataset_id"] != dataset_id:
        raise Gate1Error("manifest dataset_id differs from frozen inventory")
    rows = document.get("rows")
    if not isinstance(rows, list) or not rows:
        raise Gate1Error("manifest has no rows")
    by_split = {split: [] for split in SPLITS}
    sample_ids, group_splits = set(), {}
    row_fields = {
        "sample_id", "group_id", "split", "image_uri",
        "image_sha256", "annotation_id", "annotation_sha256", "annotation_uri",
    }
    for item in rows:
        if not isinstance(item, dict) or set(item) != row_fields:
            raise Gate1Error("manifest row violates C's required fields")
        split = item["split"]
        if split not in by_split:
            raise Gate1Error("unsupported dataset split")
        sample_id, group_id = item["sample_id"], item["group_id"]
        if (not isinstance(sample_id, str) or not sample_id.startswith("smp_")
                or not isinstance(group_id, str) or not group_id.strip()
                or not isinstance(item["annotation_id"], str)
                or not item["annotation_id"].startswith("ann_")):
            raise Gate1Error("invalid sample, group or annotation ID")
        if sample_id in sample_ids:
            raise Gate1Error("duplicate sample_id")
        sample_ids.add(sample_id)
        group_splits.setdefault(group_id, set()).add(split)
        require_hash(item["image_sha256"])
        require_hash(item["annotation_sha256"])
        image_obj = s3_relative(item["image_uri"], dataset_id)
        ann_obj = s3_relative(item["annotation_uri"], dataset_id)
        if (not image_obj.startswith(f"yolo/images/{split}/")
                or not ann_obj.startswith("annotations/")
                or not ann_obj.endswith(f"/{item['annotation_id']}.json")):
            raise Gate1Error("manifest row object paths are inconsistent")
        by_split[split].append((item, image_obj, ann_obj))
    if sorted(sample_ids) != [x["sample_id"] for x in rows]:
        raise Gate1Error("manifest rows must be sorted by sample_id")
    if any(len(group) != 1 for group in group_splits.values()):
        raise Gate1Error("group_id crosses train/val/locked_test")
    if any(not by_split[split] for split in SPLITS):
        raise Gate1Error("one or more formal splits are empty")
    if not isinstance(document["label_config_version"], str) or not document["label_config_version"]:
        raise Gate1Error("missing label config version")
    return document, by_split


def assign_ocr_crops(by_split: dict, by_object: dict) -> dict[str, set[str]]:
    """Assign every OCR crop, including locked_test, using FROZEN image stems.

    A's real formal release uses a flat ocr/images/ namespace, whereas earlier
    synthetic fixtures used ocr/images/<split>/. Never infer a crop's split from
    a misleading directory name or name prefix alone: require one unambiguous
    source-image stem in the canonical manifest and prohibit cross-split crops.
    """
    owners = {}
    for split in SPLITS:
        for _, image_obj, _ in by_split[split]:
            stem = PurePosixPath(image_obj).stem
            if stem in owners:
                raise Gate1Error("duplicate source-image stem across frozen splits")
            owners[stem] = split
    result = {split: set() for split in SPLITS}
    for obj in by_object:
        if not obj.startswith("ocr/images/"):
            continue
        crop_name = PurePosixPath(obj).name
        stems = [stem for stem in owners if crop_name.startswith(stem + "_")]
        if len(stems) != 1:
            raise Gate1Error("OCR crop does not map to exactly one frozen source image")
        split = owners[stems[0]]
        subpath = obj[len("ocr/images/"):]
        if "/" in subpath and not subpath.startswith(split + "/"):
            raise Gate1Error("OCR crop directory contradicts frozen split membership")
        result[split].add(obj)
    if not result["train"] or not result["val"]:
        raise Gate1Error("formal inventory contains no train/val OCR crops")
    return result


def parse_ocr_list(raw: bytes, split: str, expected: set[str]) -> set[str]:
    if split not in ("train", "val"):
        raise Gate1Error("OCR list may only be validated for train/val")
    if len(raw) > MAX_METADATA:
        raise Gate1Error("OCR label list is too large")
    entries = set()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Gate1Error("OCR list is not UTF-8") from None
    for line in content.splitlines():
        fields = line.split("\t")
        if len(fields) != 2 or not fields[1].strip():
            raise Gate1Error("OCR label list has invalid path/text columns")
        crop = relative(fields[0])
        if not crop.startswith("images/"):
            raise Gate1Error("OCR label list image path must be images/")
        key = "ocr/" + crop
        if key not in expected:
            raise Gate1Error("OCR crop not owned by this frozen split")
        if key in entries:
            raise Gate1Error("duplicate crop in OCR label list")
        entries.add(key)
    if entries != expected:
        raise Gate1Error("OCR list does not match frozen train/val crop inventory")
    return entries


def selected_keys(by_split: dict, by_object: dict) -> set[str]:
    selected = {"manifest.json", "yolo/data.yaml", "ocr/train.txt", "ocr/val.txt"}
    crops = assign_ocr_crops(by_split, by_object)
    selected.update(crops["train"])
    selected.update(crops["val"])
    image_keys = set()
    label_keys = set()
    annotation_keys = set()
    for split in ("train", "val"):
        for _, image_obj, ann_obj in by_split[split]:
            image_keys.add(image_obj)
            annotation_keys.add(ann_obj)
            image = PurePosixPath(image_obj)
            label_keys.add(f"yolo/labels/{split}/{image.stem}.txt")
    selected |= image_keys | annotation_keys | label_keys
    if len(image_keys) != len(by_split["train"]) + len(by_split["val"]):
        raise Gate1Error("duplicate train/val image object")
    if len(annotation_keys) != len(image_keys) or len(label_keys) != len(image_keys):
        raise Gate1Error("duplicate annotation/YOLO label object")
    missing = selected - set(by_object)
    if missing:
        raise Gate1Error("inventory lacks required train/val files")
    for split in ("train", "val"):
        for kind, wanted in (("images", image_keys), ("labels", label_keys)):
            prefix = f"yolo/{kind}/{split}/"
            actual = {x for x in by_object if x.startswith(prefix)}
            if actual != {x for x in wanted if x.startswith(prefix)}:
                raise Gate1Error("inventory has unreviewed train/val " + kind)
    if selected & crops["locked_test"]:
        raise Gate1Error("locked_test OCR crop must never be downloaded")
    if any("locked_test" in key.split("/") or key.startswith("ocr/test")
           for key in selected):
        raise Gate1Error("locked_test data must never be downloaded for Gate 1")
    return selected


def normalize_endpoint(value: str) -> str:
    parsed = urlsplit(value if "://" in value else "https://" + value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment):
        raise Gate1Error("HTTPS-only MinIO endpoint required")
    return parsed.netloc


def minio_from_env():
    from minio import Minio
    if os.environ.get("MINIO_SECURE", "").lower() != "true":
        raise Gate1Error("MINIO_SECURE=true is mandatory")
    endpoint = normalize_endpoint(os.environ.get("MINIO_ENDPOINT", ""))
    access = os.environ.get("MINIO_ACCESS_KEY")
    secret = os.environ.get("MINIO_SECRET_KEY")
    if not access or not secret:
        raise Gate1Error("private read-only credentials are missing")
    return Minio(endpoint, access_key=access, secret_key=secret, secure=True)


def get_bytes(client, key: str, maximum: int = MAX_METADATA) -> bytes:
    response = client.get_object(BUCKET, key)
    buffer = io.BytesIO()
    size = 0
    try:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > maximum:
                raise Gate1Error("remote metadata too large")
            buffer.write(chunk)
    finally:
        response.close()
        release = getattr(response, "release_conn", None)
        if callable(release):
            release()
    return buffer.getvalue()


def fetch_file(client, key: str, dest: Path, expected: dict) -> str:
    if dest.is_symlink():
        raise Gate1Error("refuse symlink destination")
    if dest.exists():
        if (dest.is_file() and dest.stat().st_size == expected["bytes"]
                and sha_file(dest) == expected["sha256"]):
            return "reused_verified"
        raise Gate1Error("existing file does not match A's frozen inventory")
    dest.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    fd, name = tempfile.mkstemp(prefix=".b-gate1-", dir=str(dest.parent))
    temp = Path(name)
    response = None
    try:
        response = client.get_object(BUCKET, key)
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "wb") as output:
            fd = -1
            while True:
                part = response.read(1024 * 1024)
                if not part:
                    break
                total += len(part)
                if total > expected["bytes"]:
                    raise Gate1Error("remote object larger than frozen inventory")
                output.write(part)
                digest.update(part)
        if total != expected["bytes"] or digest.hexdigest() != expected["sha256"]:
            raise Gate1Error("remote object size/SHA-256 mismatch")
        # link() makes the destination without overwriting concurrently
        # existing files. The temp is always removed.
        os.link(temp, dest)
    finally:
        if fd >= 0:
            os.close(fd)
        if response is not None:
            response.close()
            release = getattr(response, "release_conn", None)
            if callable(release):
                release()
        temp.unlink(missing_ok=True)
    return "downloaded_verified"


def verify_training_files(dest: Path, by_split: dict, manifest: dict, by_object: dict):
    import yaml
    yolo = yaml.safe_load((dest / "yolo/data.yaml").read_text(encoding="utf-8"))
    if (not isinstance(yolo, dict) or yolo.get("names") != ["date_region"]
            or yolo.get("train") != "images/train"
            or yolo.get("val") != "images/val"):
        raise Gate1Error("training YOLO YAML has unexpected class/splits")
    for split in ("train", "val"):
        seen = set()
        for item, image_obj, annotation_obj in by_split[split]:
            path = dest / image_obj
            with Image.open(path) as img:
                img.verify()
            label = dest / f"yolo/labels/{split}/{PurePosixPath(image_obj).stem}.txt"
            lines = label.read_text(encoding="utf-8").splitlines()
            if not lines:
                raise Gate1Error("YOLO label contains no detection regions")
            for line in lines:
                parts = line.split()
                if len(parts) != 5 or parts[0] != "0":
                    raise Gate1Error("YOLO label format/class differs from contract")
                try:
                    vals = [float(x) for x in parts[1:]]
                except ValueError:
                    raise Gate1Error("invalid YOLO coordinate") from None
                import math
                if not all(math.isfinite(x) for x in vals):
                    raise Gate1Error("nonfinite YOLO coordinates")
                x, y, w, h = vals
                if (w <= 0 or h <= 0 or x - w / 2 < -1e-6
                        or y - h / 2 < -1e-6
                        or x + w / 2 > 1 + 1e-6
                        or y + h / 2 > 1 + 1e-6):
                    raise Gate1Error("YOLO boxes fall outside image")
            ann = json.loads((dest / annotation_obj).read_text(encoding="utf-8"))
            if (ann.get("sample_id") != item["sample_id"]
                    or ann.get("annotation_id") != item["annotation_id"]
                    or ann.get("annotation_sha256") != item["annotation_sha256"]
                    or ann.get("review_status") != "accepted"):
                raise Gate1Error("reviewed annotation differs from manifest")
            canonical_content = {k: ann.get(k) for k in (
                "sample_id", "boxes", "ocr", "label_config_version"
            )}
            canonical = json.dumps(canonical_content, ensure_ascii=False,
                                   sort_keys=True, separators=(",", ":"),
                                   allow_nan=False).encode("utf-8")
            if "sha256:" + sha256(canonical) != item["annotation_sha256"]:
                raise Gate1Error("annotation canonical SHA does not match reviewed record")
        expected_crops = assign_ocr_crops(by_split, by_object)[split]
        listed = parse_ocr_list(
            (dest / f"ocr/{split}.txt").read_bytes(), split, expected_crops
        )
        for name in listed:
            if not (dest / name).is_file():
                raise Gate1Error("OCR crop is not downloaded")
            with Image.open(dest / name) as img:
                img.verify()


def run_gate1(
    *, client, inventory_path: Path, inventory_sha: str, manifest_sha: str,
    dataset_id: str, dest: Path, metadata_only: bool = False,
) -> dict:
    if not DATASET_RE.fullmatch(dataset_id):
        raise Gate1Error("dataset ID must be A's frozen ds_ + 26 Crockford ID")
    inv_raw = inventory_path.read_bytes()
    objects = parse_inventory(inv_raw, dataset_id, inventory_sha)
    prefix = f"datasets/{dataset_id}/"
    raw = get_bytes(client, prefix + "manifest.json")
    if sha256(raw) != objects["manifest.json"]["sha256"]:
        raise Gate1Error("published manifest differs from frozen inventory")
    manifest, by_split = parse_manifest(raw, dataset_id, manifest_sha)
    selected = selected_keys(by_split, objects)
    # Prefetch ONLY reviewed train/val OCR label lists before downloading
    # hundreds of MB. These are not locked_test labels or annotations.
    crop_owners = assign_ocr_crops(by_split, objects)
    for split in ("train", "val"):
        list_key = f"ocr/{split}.txt"
        content = get_bytes(client, prefix + list_key)
        expected = objects[list_key]
        if len(content) != expected["bytes"] or sha256(content) != expected["sha256"]:
            raise Gate1Error("remote OCR list fails formal inventory size/SHA")
        parse_ocr_list(content, split, crop_owners[split])
    report = {
        "schema_version": "b-gate1-readonly-v1",
        "status": "metadata_verified" if metadata_only else "pending",
        "formal_train_allowed": False,
        "dataset_id": dataset_id,
        "manifest_sha256": "sha256:" + require_hash(manifest_sha),
        "inventory_sha256": "sha256:" + require_hash(inventory_sha),
        "train_images": len(by_split["train"]),
        "val_images": len(by_split["val"]),
        "locked_test_membership_count": len(by_split["locked_test"]),
        "locked_test_image_reads": 0,
        "locked_test_annotation_reads": 0,
        "selected_objects": len(selected),
    }
    if metadata_only:
        return report
    dest = Path(dest).expanduser().resolve()
    if dest.exists() and (dest / "gate1_verified.json").is_file():
        raise Gate1Error("already accepted a dataset at destination; do not overwrite")
    dest.mkdir(parents=True, exist_ok=True)
    reused = 0
    downloaded = 0
    # Always download train/val and metadata only, never a locked_test object.
    # Save manifest raw bytes only after GET hash validation.
    for name in sorted(selected):
        destination = (dest / name).resolve()
        if not destination.is_relative_to(dest):
            raise Gate1Error("object path escapes private dataset root")
        status = fetch_file(client, prefix + name, destination, objects[name])
        if status == "reused_verified":
            reused += 1
        else:
            downloaded += 1
    verify_training_files(dest, by_split, manifest, objects)
    # Train config is derivative of verified A bytes. It omits locked_test
    # entirely and never changes A's original yolo/data.yaml.
    training_dir = dest / "training"
    training_dir.mkdir(exist_ok=True)
    safe_yaml = training_dir / "yolo_trainval.yaml"
    safe_yaml_content = (
        f"path: {str((dest / 'yolo').resolve())}\n"
        "train: images/train\nval: images/val\n"
        "nc: 1\nnames: [date_region]\n"
    )
    if safe_yaml.exists():
        if safe_yaml.read_text(encoding="utf-8") != safe_yaml_content:
            raise Gate1Error("existing derived YOLO config differs")
    else:
        with safe_yaml.open("x", encoding="utf-8") as f:
            f.write(safe_yaml_content)
    report.update({
        "status": "passed",
        "formal_train_allowed": True,
        "downloaded": downloaded,
        "reused_verified": reused,
        "yolo_trainval_config": str(safe_yaml),
        "ocr_train_list": str(dest / "ocr/train.txt"),
        "ocr_val_list": str(dest / "ocr/val.txt"),
        "ocr_data_dir": str(dest / "ocr"),
    })
    receipt = dest / "gate1_verified.json"
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset-id", required=True)
    p.add_argument("--inventory", type=Path, required=True,
                   help="A's private frozen upload_inventory.json (not GitHub example)")
    p.add_argument("--inventory-sha256", required=True,
                   help="independent SHA-256 from A's private handoff")
    p.add_argument("--manifest-sha256", required=True,
                   help="independent SHA-256 from A's private handoff")
    p.add_argument("--dest", type=Path, required=True,
                   help="private target, outside any Git repository")
    p.add_argument("--metadata-only", action="store_true",
                   help="verify inventory, remote manifest and splits only")
    args = p.parse_args(argv)
    try:
        dest = args.dest.expanduser().resolve()
        repo = Path(__file__).resolve().parents[2]
        if dest.is_relative_to(repo):
            raise Gate1Error("private dataset destination must be outside Git")
        result = run_gate1(
            client=minio_from_env(), inventory_path=args.inventory,
            inventory_sha=args.inventory_sha256,
            manifest_sha=args.manifest_sha256, dataset_id=args.dataset_id,
            dest=dest, metadata_only=args.metadata_only,
        )
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        # Never echo credentials, endpoint or internal object URLs.
        print("B GATE 1: FAILED", type(exc).__name__)
        return 1
    # The status report contains only identifiers/hashes, not secrets or data.
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print("B GATE 1:", result["status"].upper())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
