import hashlib
import math
import unicodedata
import uuid
from datetime import datetime, timezone


def new_id(prefix):
    """Return a contract-valid prefixed ID (26 Crockford-safe chars)."""
    return prefix + uuid.uuid4().hex[:26].upper()


def utcnow():
    return datetime.now(timezone.utc)


def sha256_bytes(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def sha256_text(text):
    return sha256_bytes(text.encode("utf-8"))


def normalize_corrected_text(text):
    if text is None:
        return ""
    normalized = unicodedata.normalize("NFKC", text).strip()
    return " ".join(normalized.split())


def make_dedup_key(image_sha256, deployment_id, model_id, error_types, corrected_text):
    normalized = normalize_corrected_text(corrected_text)
    payload = "|".join(
        [
            "v1",
            image_sha256,
            deployment_id,
            model_id,
            ",".join(sorted(set(error_types))),
            normalized,
        ]
    )
    return sha256_text(payload)


SEVERITY = {
    "missed_date_region": 3,
    "wrong_character": 3,
    "missing_character": 3,
    "false_positive_region": 2,
    "box_offset": 2,
    "extra_character": 2,
    "format_parse_error": 2,
    "blur": 1,
    "glare": 1,
    "tilt": 1,
    "occlusion": 1,
    "low_resolution": 1,
    "other": 0,
}


def priority_for(error_types, report_count):
    base = max([SEVERITY.get(item, 0) for item in error_types] or [0])
    return float(base) + math.log2(1 + max(report_count, 1))
