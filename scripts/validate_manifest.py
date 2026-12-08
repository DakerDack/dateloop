"""Validate a DateLoop dataset manifest or candidate-pool manifest.

Checks performed:
1. JSON Schema (Draft 2020-12) validation against contracts/schemas.
2. Every sample_id is unique.
3. Every group_id is non-empty and, for annotated manifests, never crosses
   train/val/locked_test splits (leakage guard).
4. Optional: every referenced s3:// object exists in MinIO.
5. Optional: annotation JSON files match the manifest's core-field hash.

Usage:
    python scripts/validate_manifest.py path/to/manifest.json
    python scripts/validate_manifest.py path/to/pool.json --kind candidate_pool
    python scripts/validate_manifest.py manifest.json --check-objects
    python scripts/validate_manifest.py manifest.json --annotations-dir publication/annotations

Exit code 0 on success, 1 on any validation failure.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_DIR = ROOT / "contracts" / "schemas"


def load_schemas():
    schemas = {}
    for path in sorted(SCHEMA_DIR.glob("*.schema.json")):
        schemas[path.name.replace(".schema.json", "")] = json.loads(
            path.read_text(encoding="utf-8")
        )
    return schemas


def validator_for(kind, schemas):
    registry = Registry()
    for schema in schemas.values():
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    return Draft202012Validator(
        schemas[kind], registry=registry, format_checker=FormatChecker()
    )


def detect_kind(document):
    rows = document.get("rows") or []
    if rows and "split" not in rows[0]:
        return "candidate_pool"
    return "manifest"


def check_rows(document, kind):
    errors = []
    seen = {}
    group_splits = {}
    rows = document.get("rows")

    if not isinstance(rows, list):
        errors.append("rows must be an array")
        rows = []
    if kind == "manifest":
        if not rows:
            errors.append("manifest rows must be non-empty")
        present_splits = {row.get("split") for row in rows if isinstance(row, dict)}
        for required_split in ("train", "val", "locked_test"):
            if required_split not in present_splits:
                errors.append("manifest is missing non-empty {} split".format(required_split))

    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            errors.append("rows[{}] must be an object".format(index))
            continue
        sample_id = row.get("sample_id")
        if sample_id in seen:
            errors.append(
                "duplicate sample_id {} at rows[{}] and rows[{}]".format(
                    sample_id, seen[sample_id], index
                )
            )
        else:
            seen[sample_id] = index

        group_id = row.get("group_id")
        if not isinstance(group_id, str) or not group_id.strip():
            errors.append("rows[{}]: group_id must be a non-empty string".format(index))
            continue

        if kind == "manifest":
            split = row.get("split")
            group_splits.setdefault(group_id, set()).add(split)

    if kind == "manifest":
        for group_id, splits in sorted(group_splits.items()):
            if len(splits) > 1:
                errors.append(
                    "group_id {} crosses splits {}: leakage risk".format(
                        group_id, sorted(splits)
                    )
                )

    return errors



def load_locked_test_list(path):
    """Load a locked-test snapshot from JSON or CSV.

    JSON may be either a list of rows or an object with a ``rows`` list.
    Each row must contain sample_id; image_sha256 and annotation_sha256 are
    compared when present so a list cannot silently point at changed objects.
    """
    if path.suffix.lower() == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle))
    document = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(document, list):
        return document
    if isinstance(document, dict) and isinstance(document.get("rows"), list):
        return document["rows"]
    raise ValueError("locked-test list must be a JSON array/object rows or CSV")


def check_locked_test_list(document, path, strict=False):
    """Verify locked_test IDs and, in strict mode, frozen content/group fields.

    The default mode is a provisional ID-oriented check. Formal freezing must
    pass ``strict=True`` so every list row carries group_id plus both
    ``sha256:<64-hex>`` hashes and all values match the manifest.
    """
    errors = []
    try:
        listed = load_locked_test_list(path)
    except Exception as exc:
        return ["locked-test list could not be read: {}".format(str(exc))]
    if not listed:
        return ["locked-test list must be non-empty"]
    listed_by_id = {}
    required_strict = ("group_id", "image_sha256", "annotation_sha256")
    for index, row in enumerate(listed):
        if not isinstance(row, dict):
            errors.append("locked-test list row[{}] must be an object".format(index))
            continue
        sample_id = row.get("sample_id")
        if not isinstance(sample_id, str) or not sample_id.strip():
            errors.append("locked-test list row[{}] has no sample_id".format(index))
            continue
        if sample_id in listed_by_id:
            errors.append("duplicate locked-test sample_id {}".format(sample_id))
        listed_by_id[sample_id] = row
        if strict:
            for field in required_strict:
                value = row.get(field)
                if not isinstance(value, str) or not value.strip():
                    errors.append("locked-test {} is required for {} in strict mode".format(field, sample_id))
                elif field.endswith("sha256") and not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
                    errors.append("locked-test {} has invalid format for {}".format(field, sample_id))

    actual = [row for row in document.get("rows") or []
              if isinstance(row, dict) and row.get("split") == "locked_test"]
    actual_by_id = {row.get("sample_id"): row for row in actual}
    listed_ids = set(listed_by_id)
    actual_ids = set(actual_by_id)
    for sample_id in sorted(listed_ids - actual_ids):
        errors.append("locked-test list sample_id {} is absent from manifest locked_test".format(sample_id))
    for sample_id in sorted(actual_ids - listed_ids):
        errors.append("manifest locked_test sample_id {} is absent from locked-test list".format(sample_id))
    for sample_id in sorted(listed_ids & actual_ids):
        listed_row = listed_by_id[sample_id]
        actual_row = actual_by_id[sample_id]
        fields = ("group_id", "image_sha256", "annotation_sha256") if strict else ("image_sha256", "annotation_sha256")
        for field in fields:
            if strict or (field in listed_row and listed_row[field] not in (None, "")):
                if listed_row.get(field) != actual_row.get(field):
                    errors.append("locked-test {} mismatch for {}".format(field, sample_id))
    return errors

def parse_s3_uri(uri):
    if not isinstance(uri, str) or not uri.startswith("s3://"):
        return None
    rest = uri[len("s3://"):]
    bucket, _, key = rest.partition("/")
    if not bucket or not key:
        return None
    return bucket, key


def check_objects(document, kind):
    """Return errors for referenced objects missing from MinIO."""
    from minio import Minio

    endpoint = os.environ.get("MINIO_ENDPOINT", "localhost:9000")
    access_key = os.environ.get("MINIO_ACCESS_KEY", "")
    secret_key = os.environ.get("MINIO_SECRET_KEY", "")
    secure = os.environ.get("MINIO_SECURE", "false").lower() == "true"
    client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)

    fields = ["image_uri"]
    if kind == "manifest":
        fields.append("annotation_uri")
    elif kind == "candidate_pool":
        fields.append("annotation_uri")

    errors = []
    for index, row in enumerate(document.get("rows") or []):
        for field in fields:
            value = row.get(field)
            if value is None:
                continue
            parsed = parse_s3_uri(value)
            if parsed is None:
                errors.append("rows[{}].{}: not an s3:// uri".format(index, field))
                continue
            bucket, key = parsed
            try:
                client.stat_object(bucket, key)
            except Exception as exc:
                errors.append(
                    "rows[{}].{}: missing object {} ({})".format(
                        index, field, value, str(exc)[:120]
                    )
                )
    return errors


ANNOTATION_HASH_FIELDS = ("sample_id", "boxes", "ocr", "label_config_version")


def annotation_core_hash(annotation):
    """Return ``sha256:<hex>`` over the contract's canonical annotation fields.

    The digest covers exactly sample_id, boxes, ocr and label_config_version,
    serialized as UTF-8 JSON with sorted keys and compact separators. This is
    the same rule used by A's publication tooling; annotation_id, timestamps
    and provenance fields are intentionally excluded.
    """
    missing = [field for field in ANNOTATION_HASH_FIELDS if field not in annotation]
    if missing:
        raise ValueError("annotation is missing " + ", ".join(missing))
    payload = {field: annotation[field] for field in ANNOTATION_HASH_FIELDS}
    raw = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def check_annotation_hashes(document, directory):
    """Verify annotation files exist and match the manifest core-field hash."""
    errors = []
    directory = Path(directory)
    if not directory.is_dir():
        return ["annotations directory not found: {}".format(directory)]
    seen = set()
    for index, row in enumerate(document.get("rows") or []):
        if not isinstance(row, dict):
            continue
        annotation_id = row.get("annotation_id")
        expected = row.get("annotation_sha256")
        if not annotation_id or not expected:
            continue
        if annotation_id in seen:
            errors.append("duplicate annotation_id {}".format(annotation_id))
            continue
        seen.add(annotation_id)
        path = directory / (annotation_id + ".json")
        if not path.is_file():
            errors.append(
                "rows[{}]: annotation file not found: {}".format(index, path)
            )
            continue
        try:
            annotation = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            errors.append(
                "rows[{}]: cannot read annotation {} ({})".format(
                    index, annotation_id, str(exc)[:120]
                )
            )
            continue
        if annotation.get("annotation_id") != annotation_id:
            errors.append(
                "rows[{}]: annotation_id mismatch between manifest and file".format(index)
            )
        if annotation.get("sample_id") != row.get("sample_id"):
            errors.append(
                "rows[{}]: sample_id mismatch between manifest and annotation".format(index)
            )
        try:
            actual = annotation_core_hash(annotation)
        except Exception as exc:
            errors.append(
                "rows[{}]: cannot hash annotation {} ({})".format(
                    index, annotation_id, str(exc)[:120]
                )
            )
            continue
        if actual != expected:
            errors.append(
                "rows[{}]: annotation_sha256 mismatch for {} (manifest {}, computed {})".format(
                    index, annotation_id, expected, actual
                )
            )
        declared = annotation.get("annotation_sha256")
        if declared is not None and declared != expected:
            errors.append(
                "rows[{}]: annotation file declares a different annotation_sha256".format(index)
            )
    return errors


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="path to manifest JSON")
    parser.add_argument(
        "--kind",
        choices=["auto", "manifest", "candidate_pool"],
        default="auto",
        help="manifest kind; auto detects by presence of split",
    )
    parser.add_argument(
        "--check-objects",
        action="store_true",
        help="verify every s3:// object exists in MinIO (uses MINIO_* env vars)",
    )
    parser.add_argument(
        "--locked-test-list",
        type=Path,
        help="verify the manifest locked_test sample IDs and optional object hashes against a JSON/CSV snapshot",
    )
    parser.add_argument(
        "--locked-test-strict",
        action="store_true",
        help="formal freeze mode: require group_id and both sha256 hashes in every locked-test list row",
    )
    parser.add_argument(
        "--annotations-dir",
        type=Path,
        help="verify <annotation_id>.json files and their core-field annotation_sha256",
    )
    args = parser.parse_args(argv)

    path = Path(args.manifest)
    if not path.exists():
        print("ERROR: file not found: {}".format(path), file=sys.stderr)
        return 1
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        print("ERROR: invalid JSON: {}".format(exc), file=sys.stderr)
        return 1

    schemas = load_schemas()
    kind = detect_kind(document) if args.kind == "auto" else args.kind
    if kind not in schemas:
        print("ERROR: unknown kind {}".format(kind), file=sys.stderr)
        return 1

    errors = []
    validator = validator_for(kind, schemas)
    for error in sorted(validator.iter_errors(document), key=lambda e: list(e.path)):
        location = "/".join(str(part) for part in error.absolute_path) or "<root>"
        errors.append("schema {}: {}".format(location, error.message))

    errors.extend(check_rows(document, kind))

    if args.locked_test_strict and not args.locked_test_list:
        errors.append("--locked-test-strict requires --locked-test-list")
    if args.locked_test_list:
        if kind != "manifest":
            errors.append("--locked-test-list is only valid for annotated manifests")
        elif not args.locked_test_list.exists():
            errors.append("locked-test list not found: {}".format(args.locked_test_list))
        else:
            errors.extend(check_locked_test_list(document, args.locked_test_list, strict=args.locked_test_strict))

    if args.annotations_dir:
        errors.extend(check_annotation_hashes(document, args.annotations_dir))

    if args.check_objects:
        try:
            errors.extend(check_objects(document, kind))
        except Exception as exc:
            errors.append("object check failed: {}".format(str(exc)[:200]))

    rows = document.get("rows") or []
    if errors:
        print("INVALID {} ({} rows, {} error(s))".format(kind, len(rows), len(errors)))
        for error in errors:
            print("  - " + error)
        return 1

    print("OK {} ({} rows)".format(kind, len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())


