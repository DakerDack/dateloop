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


def read_csv(path: Path, required_columns: set[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, strict=True)
        fields = reader.fieldnames or []
        if not required_columns <= set(fields) or len(fields) != len(set(fields)):
            raise ValueError(f"{path.name}: missing or duplicate CSV columns (required: {', '.join(sorted(required_columns))})")
        return list(reader)


def index_rows(rows, key, source):
    result = {}
    for row in rows:
        value = row.get(key)
        if not isinstance(value, str) or not value or value != value.strip():
            raise ValueError(f"{source}: blank or invalid {key}")
        if value in result:
            raise ValueError(f"{source}: duplicate {key} {value!r}")
        result[value] = row
    return result


def review_ids_for_samples(handoff_rows, platform_ids):
    if platform_ids is None:
        for sample_id, row in handoff_rows.items():
            if row.get("review_id", sample_id) != sample_id or re.fullmatch(r"smp_[0-9A-HJKMNP-TV-Z]{26}", sample_id):
                raise ValueError(f"--platform-ids is required to match platform sample_id {sample_id!r} to a review_id")
        return {sample_id: sample_id for sample_id in handoff_rows}

    registry = read_csv(platform_ids, {"review_id", "sample_id"})
    index_rows(registry, "review_id", platform_ids.name)
    by_sample = index_rows(registry, "sample_id", platform_ids.name)
    if by_sample.keys() != handoff_rows.keys():
        missing = len(handoff_rows.keys() - by_sample.keys())
        extra = len(by_sample.keys() - handoff_rows.keys())
        raise ValueError(f"{platform_ids.name}: sample_id coverage differs from handoff ({missing} missing, {extra} extra)")
    for sample_id, row in handoff_rows.items():
        registered = by_sample[sample_id]
        for field in ("review_id", "annotation_id"):
            if field in row and field in registered and row[field] != registered[field]:
                raise ValueError(f"{platform_ids.name}: {field} mismatch for sample_id {sample_id!r}")
    return {sample_id: row["review_id"] for sample_id, row in by_sample.items()}


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-id", required=True, help="platform ID: ds_ followed by 26 Crockford ULID characters")
    parser.add_argument("--dataset-alias", help="optional human-readable dataset name")
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--handoff", type=Path, required=True)
    parser.add_argument("--platform-ids", type=Path, help="platform registry CSV mapping review_id to sample_id")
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

    handoff = json.loads(args.handoff.read_text(encoding="utf-8"))
    rows = index_rows(handoff["rows"], "sample_id", args.handoff.name)
    if not rows:
        raise ValueError("handoff manifest has no samples")
    groups = index_rows(read_csv(args.groups, {"review_id", "group_id"}), "review_id", args.groups.name)
    review_ids = review_ids_for_samples(rows, args.platform_ids)
    group_ids = {sample_id: (groups.get(review_id, {}).get("group_id") or "").strip()
                 for sample_id, review_id in review_ids.items()}
    missing_groups = sorted(sample_id for sample_id, group_id in group_ids.items() if not group_id)
    if missing_groups:
        examples = ", ".join(missing_groups[:10])
        raise SystemExit(f"blank or missing group_id for {len(missing_groups)} handoff samples (examples: {examples})")
    plan_rows = None
    if args.plan:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        plan_rows = index_rows(plan["rows"], "review_id", args.plan.name)
        if plan_rows.keys() != set(review_ids.values()):
            raise ValueError("split plan review_id coverage differs from handoff")
    formal_rows = []
    for sample_id, row in rows.items():
        review_id = review_ids[sample_id]
        group_id = group_ids[sample_id]
        planned = plan_rows[review_id] if plan_rows is not None else row
        handoff_group = row.get("group_id", group_id)
        legacy_placeholder = args.platform_ids is None and handoff_group == f"unreviewed:{review_id}"
        if handoff_group != group_id and not legacy_placeholder:
            raise ValueError(f"handoff group_id does not match group review for sample_id {sample_id!r}")
        if planned is not row:
            if planned.get("group_id", group_id) != group_id:
                raise ValueError(f"split plan group_id does not match group review for review_id {review_id!r}")
            if "image_sha256" in planned and planned["image_sha256"].removeprefix("sha256:") != row["image_sha256"].removeprefix("sha256:"):
                raise ValueError(f"split plan image_sha256 does not match handoff for review_id {review_id!r}")
        formal_rows.append({
            **row,
            "split": planned["split"],
            "group_id": group_id,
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
            {"review_id": review_ids[row["sample_id"]], "archive_path": row.get("source_image", ""), "group_id": row["group_id"], "image_sha256": row["image_sha256"], "split": row["split"]}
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
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        raise SystemExit(f"Formal freeze failed: {exc}") from exc
