"""Plan train, validation and locked test membership from reviewed image groups."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

if __package__:
    from .check_review_readiness import read_exclusions, retained_images
else:
    from check_review_readiness import read_exclusions, retained_images

SPLITS = ("train", "val", "locked_test")
SCHEMA = "reviewed-group-split-v1"
IDENTITY = ("review_id", "archive_path", "group_id", "image_sha256")


def read_index(path, columns):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        if not {"review_id", *columns} <= set(reader.fieldnames or []):
            raise ValueError(f"{path.name}: missing required columns")
        for row in reader:
            rid = row["review_id"]
            if None in row or None in row.values() or not re.fullmatch(r"[A-Za-z0-9_-]+", rid) or rid in rows:
                raise ValueError(f"{path.name}: invalid or duplicate review_id {rid!r}")
            rows[rid] = row
    if not rows:
        raise ValueError(f"{path.name}: no image records")
    return rows


def reviewed_rows(group_path, studio, exclusions=()):
    groups = read_index(group_path, ("archive_path", "group_id", "group_review_status"))
    images = read_index(studio / "image_index.csv", ("archive_path", "image_file"))
    if groups.keys() != images.keys():
        raise ValueError("group review and image index have different sample coverage")
    for rid in exclusions:
        if rid in groups and groups[rid]["archive_path"] != images[rid]["archive_path"]:
            raise ValueError(f"excluded image source identity changed: {rid}")
    groups = retained_images(groups, exclusions)
    pending = sum(row["group_review_status"] != "accepted" or not row["group_id"].strip()
                  for row in groups.values())
    if pending:
        raise ValueError(f"{pending}/{len(groups)} images lack a confirmed group_id")
    images_by_hash, sources, rows = {}, set(), []
    for rid, group in sorted(groups.items()):
        archive = group["archive_path"]
        filename = images[rid]["image_file"]
        group_id = group["group_id"]
        if (
            not archive or archive in sources or archive != images[rid]["archive_path"]
            or filename != f"{rid}.jpg" or group_id != group_id.strip()
        ):
            raise ValueError(f"invalid group or source identity: {rid}")
        sources.add(archive)
        digest = hashlib.sha256((studio / "images" / filename).read_bytes()).hexdigest()
        if digest in images_by_hash:
            raise ValueError(f"byte-identical images: {images_by_hash[digest]} and {rid}")
        images_by_hash[digest] = rid
        rows.append(dict(zip(IDENTITY, (rid, archive, group_id, digest))))
    return rows


def initial_assignments(rows, weights, train_only_groups):
    if len(weights) != len(SPLITS) or any(weight <= 0 for weight in weights):
        raise ValueError("provide three positive weights for train, val and locked_test")
    sizes = Counter(row["group_id"] for row in rows)
    if len(sizes) < len(SPLITS):
        raise ValueError("at least three reviewed groups are needed for nonempty splits")
    order = sorted(sizes.keys() - train_only_groups,
                   key=lambda group: (-sizes[group], hashlib.sha256(group.encode()).hexdigest()))
    result = dict.fromkeys(train_only_groups, "train")
    counts = Counter(train=sum(sizes[group] for group in train_only_groups))
    if len(order) < sum(counts[split] == 0 for split in SPLITS):
        raise ValueError("too few unrestricted groups to keep all three splits nonempty")
    weight_total = sum(weights)
    targets = dict(zip(SPLITS, (len(rows) * weight for weight in weights)))
    for i, group in enumerate(order):
        empty = [split for split in SPLITS if counts[split] == 0]
        choices = empty if len(order) - i == len(empty) else SPLITS
        split = max(choices, key=lambda name: targets[name] - counts[name] * weight_total)
        result[group] = split
        counts[split] += sizes[group]
    return result


def locked_hash(rows):
    locked = [{field: row[field] for field in IDENTITY} for row in rows if row["split"] == "locked_test"]
    canonical = json.dumps(sorted(locked, key=lambda row: row["review_id"]),
                           ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def load_previous_plan(path, recorded_sha256):
    expected = recorded_sha256.removeprefix("sha256:").lower()
    data = path.read_bytes()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("previous plan SHA-256 does not match the recorded value")
    plan = json.loads(data)
    if not isinstance(plan, dict):
        raise ValueError("previous plan must be a JSON object")
    return plan


def extend_assignments(rows, previous):
    if previous.get("schema_version") != SCHEMA:
        raise ValueError("previous file is not a reviewed group split plan")
    old_rows, old_splits = {}, {}
    for old in previous["rows"]:
        rid, group, split = old["review_id"], old["group_id"], old["split"]
        if rid in old_rows or split not in SPLITS or old_splits.setdefault(group, split) != split:
            raise ValueError("previous plan contains duplicate samples or a group across splits")
        old_rows[rid] = old
    if set(old_splits.values()) != set(SPLITS) or locked_hash(old_rows.values()) != previous["locked_test_membership_sha256"]:
        raise ValueError("previous plan has empty splits or an invalid locked test checksum")
    current = {row["review_id"]: row for row in rows}
    for rid, old in old_rows.items():
        row = current.get(rid)
        if row is None and old["split"] == "locked_test":
            raise ValueError(f"locked test member missing: {rid}")
        if row is not None and any(row[field] != old[field] for field in IDENTITY):
            raise ValueError(f"existing sample identity or group changed: {rid}")
    for row in rows:
        rid, group = row["review_id"], row["group_id"]
        if rid not in old_rows and old_splits.get(group) in ("val", "locked_test"):
            raise ValueError(f"new sample belongs to a reserved group: {rid} ({group})")
    return {row["group_id"]: old_splits.get(row["group_id"], "train") for row in rows}


def make_plan(rows, weights=None, previous=None, train_only_ids=()):
    groups_by_sample = {row["review_id"]: row["group_id"] for row in rows}
    train_only_ids = set(train_only_ids)
    unknown = train_only_ids - groups_by_sample.keys()
    if unknown:
        raise ValueError(f"unknown train-only review_id: {', '.join(sorted(unknown))}")
    train_only_groups = {groups_by_sample[sample] for sample in train_only_ids}
    if previous is None:
        assignments = initial_assignments(rows, weights, train_only_groups)
    else:
        assignments = extend_assignments(rows, previous)
        held_out = sorted(group for group in train_only_groups if assignments[group] != "train")
        if held_out:
            raise ValueError(f"train-only samples belong to an existing held-out group: {', '.join(held_out)}")
    planned = [dict(row, split=assignments[row["group_id"]]) for row in sorted(rows, key=lambda row: row["review_id"])]
    counts = Counter(row["split"] for row in planned)
    if set(counts) != set(SPLITS):
        raise ValueError("all three splits must be nonempty")
    digest = locked_hash(planned)
    if previous is not None and digest != previous["locked_test_membership_sha256"]:
        raise ValueError("locked test membership changed")
    return {
        "schema_version": SCHEMA,
        "initial_weights": previous["initial_weights"] if previous is not None else dict(zip(SPLITS, weights)),
        "counts": {split: counts[split] for split in SPLITS},
        "locked_test_membership_sha256": digest,
        "rows": planned,
    }


def retained_train_only_ids(train_only, exclusions, group_path, retained):
    train_only = set(train_only)
    removed = train_only.intersection(exclusions)
    if not removed:
        return train_only
    registry = read_index(group_path, ("group_id",))
    reserved_groups = {registry[rid]["group_id"] for rid in removed if registry[rid]["group_id"]}
    exposed_relatives = {row["review_id"] for row in retained if row["group_id"] in reserved_groups}
    return (train_only - removed) | exposed_relatives


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--groups", type=Path, required=True)
    parser.add_argument("--label-studio-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--train-only-ids", type=Path, help="One review_id per line, reserves its entire group for train")
    parser.add_argument("--excluded-images", type=Path, help="CSV of images explicitly excluded by a reviewer")
    parser.add_argument("--previous-plan-sha256", help="SHA-256 recorded when the prior split plan was frozen")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--weights", type=int, nargs=3, metavar=("TRAIN", "VAL", "TEST"))
    mode.add_argument("--previous-plan", type=Path)
    args = parser.parse_args()
    if (args.previous_plan is None) != (args.previous_plan_sha256 is None):
        parser.error("--previous-plan and --previous-plan-sha256 must be supplied together")
    try:
        previous = load_previous_plan(args.previous_plan, args.previous_plan_sha256) if args.previous_plan else None
        exclusions = read_exclusions(args.excluded_images)
        rows = reviewed_rows(args.groups, args.label_studio_dir, exclusions)
        train_only = args.train_only_ids.read_text(encoding="utf-8-sig").split() if args.train_only_ids else ()
        if args.train_only_ids and not train_only:
            raise ValueError("train-only ID list is empty")
        train_only = retained_train_only_ids(train_only, exclusions, args.groups, rows)
        plan = make_plan(rows, args.weights, previous, train_only)
        if exclusions:
            plan["excluded_images"] = exclusions
        plan_bytes = (json.dumps(plan, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with args.output.open("xb") as stream:
            stream.write(plan_bytes)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Split planning failed: {exc}\n")
    summary = {key: value for key, value in plan.items() if key not in ("rows", "excluded_images")}
    if exclusions:
        summary["excluded_images"] = len(exclusions)
    summary["plan_sha256"] = hashlib.sha256(plan_bytes).hexdigest()
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
