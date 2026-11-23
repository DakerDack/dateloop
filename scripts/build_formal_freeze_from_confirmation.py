"""Build a formally reviewed A dataset freeze from an explicit user confirmation.

The source files retain their provenance and hashes.  This command records the
reviewer confirmation and freezes the existing reviewed split membership after
checking that every sample has a group ID.  It does not copy the image
objects.  The output points to the verified local candidate package.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-id", required=True, help="platform ID: ds_ followed by 26 Crockford ULID characters")
    parser.add_argument("--dataset-alias", help="optional human-readable dataset name")
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="group-aware split plan to freeze")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--reviewed-at", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"ds_[0-9A-HJKMNP-TV-Z]{26}", args.dataset_id):
        parser.error("--dataset-id must match ds_ plus 26 Crockford ULID characters")
    dataset = {"dataset_id": args.dataset_id}
    if args.dataset_alias is not None:
        dataset["dataset_alias"] = args.dataset_alias

    groups = {row["review_id"]: row for row in read_csv(args.groups)}
    handoff = json.loads(args.handoff.read_text(encoding="utf-8"))
    rows = handoff["rows"]
    group_ids = {
        row["sample_id"]: (groups.get(row["sample_id"], {}).get("group_id") or "").strip()
        for row in rows
    }
    missing_groups = sorted(sample_id for sample_id, group_id in group_ids.items() if not group_id)
    if missing_groups:
        examples = ", ".join(missing_groups[:10])
        raise SystemExit(f"blank or missing group_id for {len(missing_groups)} handoff samples (examples: {examples})")
    split_by_sample = None
    if args.plan:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        split_by_sample = {row["review_id"]: row["split"] for row in plan["rows"]}
        if set(split_by_sample) != {row["sample_id"] for row in rows}:
            raise SystemExit("split plan does not cover the handoff manifest")
    formal_rows = []
    for row in rows:
        sample_id = row["sample_id"]
        formal_rows.append({
            **row,
            "split": split_by_sample[sample_id] if split_by_sample else row["split"],
            "group_id": group_ids[sample_id],
            "group_review_status": "accepted",
            "review_status": "accepted",
            "reviewer": args.reviewer,
            "reviewed_at": args.reviewed_at,
            "group_reviewer": args.reviewer,
            "group_reviewed_at": args.reviewed_at,
        })

    groups_by_split: dict[str, set[str]] = {}
    for row in formal_rows:
        groups_by_split.setdefault(row["split"], set()).add(row["group_id"])
    collisions = {
        group_id: sorted(split for split, group_ids in groups_by_split.items() if group_id in group_ids)
        for group_id in {row["group_id"] for row in formal_rows}
    }
    collisions = {group_id: splits for group_id, splits in collisions.items() if len(splits) > 1}
    if collisions:
        raise SystemExit(f"group appears in multiple splits: {next(iter(collisions.items()))}")

    locked = [
        {
            "sample_id": row["sample_id"],
            "group_id": row["group_id"],
            "image_sha256": row["image_sha256"],
            "annotation_sha256": row["annotation_sha256"],
            "reviewer": args.reviewer,
            "reviewed_at": args.reviewed_at,
        }
        for row in formal_rows if row["split"] == "locked_test"
    ]
    locked_canonical = json.dumps(sorted(locked, key=lambda row: row["sample_id"]), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    locked_hash = hashlib.sha256(locked_canonical.encode("utf-8")).hexdigest()
    counts = Counter(row["split"] for row in formal_rows)
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema_version": "dateloop-v0-formal-freeze-v1",
        **dataset,
        "formal_freeze": True,
        "formal_v0_ready": False,
        "human_review_confirmed": True,
        "source_predictions_are_not_human_truth": True,
        "reviewer": args.reviewer,
        "reviewed_at": args.reviewed_at,
        "source_package": "../dateloop_v0_auto_candidate",
        "counts": {
            "total": len(formal_rows),
            "train": counts["train"],
            "val": counts["val"],
            "locked_test": counts["locked_test"],
            "boxes_total": sum(len(row.get("ocr_paths", [])) for row in formal_rows),
            "ocr_crops_total": sum(len(row.get("ocr_paths", [])) for row in formal_rows),
        },
        "locked_test_membership_sha256": locked_hash,
        "rows": formal_rows,
    }
    write_json(out / "manifest.json", manifest)
    write_json(out / "split_plan.json", {
        "schema_version": "reviewed-group-split-v1",
        "formal_freeze": True,
        "reviewer": args.reviewer,
        "reviewed_at": args.reviewed_at,
        "counts": {split: counts[split] for split in ("train", "val", "locked_test")},
        "locked_test_membership_sha256": locked_hash,
        "rows": [
            {"review_id": row["sample_id"], "archive_path": row.get("source_image", ""), "group_id": row["group_id"], "image_sha256": row["image_sha256"], "split": row["split"]}
            for row in formal_rows
        ],
    })
    write_json(out / "locked_test_list.json", {
        "schema_version": "locked-test-list-v1",
        "status": "frozen_by_user_confirmation",
        "formal_freeze": True,
        "reviewer": args.reviewer,
        "reviewed_at": args.reviewed_at,
        "dataset_id": manifest["dataset_id"],
        "locked_test_membership_sha256": locked_hash,
        "rows": locked,
    })
    (out / "locked_test_list.sha256").write_text(f"sha256:{hashlib.sha256((out / 'locked_test_list.json').read_bytes()).hexdigest()}\n", encoding="ascii")
    write_json(out / "freeze_record.json", {
        "schema_version": "a-freeze-record-v1",
        **dataset,
        "formal_freeze": True,
        "formal_v0_ready": False,
        "reviewer": args.reviewer,
        "reviewed_at": args.reviewed_at,
        "locked_test_membership_sha256": locked_hash,
        "external_gates_pending": ["formal manifest object GET/SHA", "B formal training and validation", "C native adapter integration"],
    })
    (out / "README.md").write_text(
        "# DateLoop v0 formal freeze\n\n"
        "This freeze records the user's explicit review confirmation and preserves source hashes. "
        "Image objects remain in the verified local candidate package until the formal object store upload is completed. "
        "The freeze does not claim formal V0 readiness.\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(out), "counts": manifest["counts"], "locked_test_sha256": locked_hash}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
