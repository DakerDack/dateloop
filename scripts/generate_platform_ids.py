"""Generate deterministic platform IDs for a reviewed DateLoop release."""

from __future__ import annotations

import argparse
import csv
import hashlib
import re
from pathlib import Path


CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
DATASET_ID_RE = re.compile(r"ds_[0-9A-HJKMNP-TV-Z]{26}")


def ulid_suffix(dataset_id: str, review_id: str, kind: str) -> str:
    digest = hashlib.sha256(f"{dataset_id}\0{kind}\0{review_id}".encode("utf-8")).digest()
    value = int.from_bytes(digest[:16], "big")
    chars = ["0"] * 26
    for index in range(25, -1, -1):
        chars[index] = CROCKFORD[value & 31]
        value >>= 5
    return "".join(chars)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-csv", type=Path, required=True)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--annotator-id", default="anon_ryeyen")
    args = parser.parse_args()
    if not DATASET_ID_RE.fullmatch(args.dataset_id):
        raise SystemExit("dataset_id must match ds_ plus 26 Crockford ULID characters")

    with args.review_csv.open(encoding="utf-8-sig", newline="") as handle:
        review_ids = sorted({row["review_id"] for row in csv.DictReader(handle)})
    if not review_ids:
        raise SystemExit("review CSV contains no review_id rows")

    rows = []
    seen = set()
    for review_id in review_ids:
        sample_id = "smp_" + ulid_suffix(args.dataset_id, review_id, "sample")
        annotation_id = "ann_" + ulid_suffix(args.dataset_id, review_id, "annotation")
        if sample_id in seen or annotation_id in seen:
            raise SystemExit(f"generated ID collision for {review_id}")
        seen.update((sample_id, annotation_id))
        rows.append({
            "review_id": review_id,
            "sample_id": sample_id,
            "annotation_id": annotation_id,
            "annotator_id": args.annotator_id,
            "source": "public_dataset",
        })

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"generated {len(rows)} platform ID rows for {args.dataset_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
