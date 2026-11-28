#!/usr/bin/env python3
"""Audit A's review coverage and identify downstream delivery blockers.

This report is intentionally read-only.  It never promotes predictions or
provisional suggestions to human truth and never edits review CSV files.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Iterable


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def count(rows: Iterable[dict[str, str]], field: str, value: str) -> int:
    return sum(row.get(field, "").strip().lower() == value for row in rows)


def audit(review_dir: Path) -> dict:
    detection = read_csv(review_dir / "detection_review.csv")
    groups = read_csv(review_dir / "image_groups.csv")
    ocr = read_csv(review_dir / "ocr_from_ls_20261111" / "ocr_review.csv")
    pool_path = review_dir / "dateloop_v1_candidate_intake" / "pool" / "pool.jsonl"
    if not pool_path.exists():
        pool_path = review_dir / "dateloop_v0_auto_candidate" / "pool" / "pool.jsonl"
    pool_rows = [line for line in pool_path.read_text(encoding="utf-8").splitlines() if line.strip()] if pool_path.exists() else []

    detection_accepted = count(detection, "review_status", "accepted")
    group_confirmed = sum(
        row.get("group_review_status", "").strip().lower() in {"confirmed", "accepted"}
        for row in groups
    )
    ocr_accepted = count(ocr, "review_status", "accepted")
    provisional = count(groups, "group_review_status", "provisional")

    blockers = []
    if detection_accepted < len(detection):
        blockers.append({
            "id": "detection_review",
            "owner": "A",
            "affected": ["B formal V0 training", "A formal dataset freeze"],
            "evidence": f"{detection_accepted}/{len(detection)} detection images accepted",
            "next_action": "Human review each image's date_region boxes, then export and merge the reviewed log.",
        })
    if group_confirmed < len(groups):
        blockers.append({
            "id": "group_freeze",
            "owner": "A",
            "affected": ["B formal V0 training", "C dataset contract freeze", "locked_test integrity"],
            "evidence": f"{group_confirmed}/{len(groups)} images have confirmed group_id membership; {provisional} are provisional",
            "next_action": "Human-confirm group_id membership and freeze the split plan with an independent SHA-256 record.",
        })
    if ocr_accepted < len(ocr):
        blockers.append({
            "id": "ocr_review",
            "owner": "A",
            "affected": ["B formal V0 OCR training"],
            "evidence": f"{ocr_accepted}/{len(ocr)} OCR crops have accepted human text",
            "next_action": "Review the crop against the original package text and keep the exact printed transcription.",
        })
    if not pool_rows:
        blockers.append({
            "id": "candidate_pool_source",
            "owner": "B/C shared input",
            "affected": ["V1 active-learning candidate pool"],
            "evidence": "pool.jsonl has no authorized real unlabeled images",
            "next_action": "Provide an authorized real-image source after V0 starts; do not fill the pool with predictions or synthetic data.",
        })

    review_blocked = any(item["id"] in {"detection_review", "group_freeze", "ocr_review"} for item in blockers)
    return {
        "schema_version": "a-downstream-blocker-audit.v1",
        "read_only": True,
        "source_predictions_are_not_human_truth": True,
        "counts": {
            "detection_images": len(detection),
            "detection_accepted": detection_accepted,
            "groups": len(groups),
            "groups_confirmed": group_confirmed,
            "groups_provisional": provisional,
            "ocr_crops": len(ocr),
            "ocr_accepted": ocr_accepted,
            "candidate_pool_rows": len(pool_rows),
        },
        "milestones": {
            "local_review_readiness": "blocked" if review_blocked else "ready",
            "formal_v0_training": "blocked" if review_blocked else "external_confirmation_required",
            "v1_candidate_pool": "awaiting_validation" if pool_rows else "blocked",
            "real_shared_storage": "external_confirmation_required",
            "real_model_result": "B-owned_external_confirmation_required",
        },
        "blockers": blockers,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-dir", type=Path, default=Path("data/review"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = audit(args.review_dir)
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
