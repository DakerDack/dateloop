"""Read back only a reviewed increment, with exact prefix listings around GETs.

The listings are two complete observations, not an atomic storage snapshot.
Unexpected remote keys are never fetched or included in the report.
"""

import re
from collections.abc import Mapping

if __package__:
    from .verify_published_dataset import verify_object_hashes
else:
    from verify_published_dataset import verify_object_hashes


def _relative_key(value):
    return (isinstance(value, str)
            and re.fullmatch(r"[A-Za-z0-9_./-]+", value) is not None
            and all(part not in ("", ".", "..") for part in value.split("/")))


def _list_exact(client, bucket, prefix, objects, phase):
    """Consume the entire MinIO listing, including any lazy pagination errors."""
    expected = {f"{prefix}/{name}" for name in objects}
    seen = set()
    duplicates = set()
    outside = set()
    invalid_entries = 0
    try:
        for entry in client.list_objects(bucket, prefix=prefix + "/", recursive=True):
            name = getattr(entry, "object_name", None)
            if not isinstance(name, str) or not name or getattr(entry, "is_dir", False):
                invalid_entries += 1
                continue
            if name in seen:
                duplicates.add(name)
            seen.add(name)
            if not name.startswith(prefix + "/"):
                outside.add(name)
    except Exception as exc:
        return 0, [{"phase": phase, "reason": f"listing_failed ({type(exc).__name__})"}]

    errors = []
    for name in sorted(expected - seen):
        errors.append({"phase": phase, "path": name[len(prefix) + 1:], "reason": "missing_object"})
    if seen - expected:
        errors.append({"phase": phase, "reason": "unexpected_objects", "count": len(seen - expected)})
    if duplicates:
        errors.append({"phase": phase, "reason": "duplicate_objects", "count": len(duplicates)})
    if outside:
        errors.append({"phase": phase, "reason": "wrong_prefix_objects", "count": len(outside)})
    if invalid_entries:
        errors.append({"phase": phase, "reason": "invalid_listing_entries", "count": invalid_entries})
    return (0 if errors else len(expected)), errors


def verify_remote_increment(client, bucket, prefix, objects):
    """Require exact membership before and after hashing the reviewed objects.

    ``prefix`` is a canonical bucket-relative directory without a trailing slash;
    ``objects`` maps reviewed relative keys to ``sha256:`` byte digests. The caller
    must first validate the increment's lineage and train-only allowlist. No key
    discovered by listing is ever added to the GET allowlist.
    """
    report = {
        "status": "remote_increment_failed",
        "remote_objects_verified": 0,
        "prefix_objects_expected": 0,
        "prefix_objects_verified": 0,
        "prefix_objects_verified_before": 0,
        "prefix_objects_verified_after": 0,
        "errors": [],
    }
    if (not isinstance(bucket, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", bucket) is None
            or not _relative_key(prefix)
            or not isinstance(objects, Mapping) or not objects):
        report["errors"].append({"phase": "input", "reason": "invalid_increment_scope"})
        return report
    objects = dict(objects)
    report["prefix_objects_expected"] = len(objects)
    if any(not _relative_key(name) or not isinstance(digest, str)
           or re.fullmatch(r"sha256:[0-9a-f]{64}", digest) is None
           for name, digest in objects.items()):
        report["errors"].append({"phase": "input", "reason": "invalid_increment_objects"})
        return report

    before, errors = _list_exact(client, bucket, prefix, objects, "before_get")
    report["prefix_objects_verified_before"] = before
    report["errors"].extend(errors)
    if errors:
        return report

    try:
        counts, errors = verify_object_hashes(client, bucket, prefix, objects)
        report["remote_objects_verified"] = sum(counts.values())
        report["errors"].extend({"phase": "get", **error} for error in errors)
    except Exception as exc:
        report["errors"].append({"phase": "get", "reason": f"verification_failed ({type(exc).__name__})"})
    after, errors = _list_exact(client, bucket, prefix, objects, "after_get")
    report["prefix_objects_verified_after"] = after
    report["errors"].extend(errors)
    if before == after == len(objects):
        report["prefix_objects_verified"] = len(objects)
    if not report["errors"] and report["remote_objects_verified"] == len(objects):
        report["status"] = "remote_increment_pass"
    elif not report["errors"]:
        report["errors"].append({"phase": "get", "reason": "incomplete_verification"})
    return report
