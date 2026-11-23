"""Prepare paired Label Studio tasks for the G2 annotation efficiency experiment."""

import argparse
import csv
import hashlib
import json
import tempfile
from pathlib import Path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def rank(seed, review_id):
    return hashlib.sha256(f"{seed}:{review_id}".encode()).hexdigest()


def select(tasks, working_rows, groups, exclude_ids, seed, per_stratum):
    split = {row["sample_id"]: row["split"] for row in working_rows}
    group_for = {row["review_id"]: row["group_id"] for row in groups if row["group_id"]}
    excluded_groups = {group_for[rid] for rid in exclude_ids if rid in group_for}
    excluded_groups.update(group_for[rid] for rid, name in split.items() if name != "train" and rid in group_for)
    strata = {"single": [], "multiple": []}
    seen = set()
    for task in tasks:
        rid = task["data"]["review_id"]
        if rid in seen:
            raise ValueError(f"duplicate task review_id: {rid}")
        seen.add(rid)
        if (split.get(rid) != "train" or rid in exclude_ids or group_for.get(rid) in excluded_groups
                or not task["data"]["source_image"].startswith("Products-Real/train/images/")):
            continue
        predictions = task.get("predictions", [])
        if len(predictions) != 1 or not predictions[0].get("result"):
            continue
        stratum = "single" if len(predictions[0]["result"]) == 1 else "multiple"
        strata[stratum].append(task)
    picked, used_groups = [], set()
    for stratum, candidates in strata.items():
        count = 0
        for task in sorted(candidates, key=lambda item: rank(seed, item["data"]["review_id"])):
            rid = task["data"]["review_id"]
            group = group_for.get(rid)
            if group and group in used_groups:
                continue
            if group:
                used_groups.add(group)
            picked.append((stratum, task))
            count += 1
            if count == per_stratum:
                break
        if count != per_stratum:
            raise ValueError(f"only {count} eligible {stratum} tasks; need {per_stratum}")
    return picked


def prepare(args):
    if args.output.exists():
        raise FileExistsError(f"output already exists: {args.output}")
    with args.groups.open(encoding="utf-8-sig", newline="") as stream:
        groups = list(csv.DictReader(stream))
    excluded = {line.strip() for line in args.exclude_ids.read_text(encoding="utf-8-sig").splitlines() if line.strip()}
    if not excluded:
        raise ValueError("exclude-ids must identify the already reviewed or seen images")
    tasks = read_json(args.tasks)
    working_rows = read_json(args.working_manifest)["rows"]
    picked = select(tasks, working_rows, groups, excluded, args.seed, args.per_stratum)

    packets = {(reviewer, mode): [] for reviewer in ("r1", "r2") for mode in ("manual", "assisted")}
    reference, assignments = [], []
    for i, (stratum, task) in enumerate(picked):
        trial_id = f"g2-{i + 1:03}"
        data = {"trial_id": trial_id, "image": task["data"]["image"]}
        reference.append({"data": data})
        for j, reviewer in enumerate(("r1", "r2")):
            mode = "manual" if (i + j) % 2 == 0 else "assisted"
            packet = {"data": data}
            if mode == "assisted":
                packet["predictions"] = task["predictions"]
            packets[reviewer, mode].append(packet)
            assignments.append((trial_id, task["data"]["review_id"], reviewer, mode, stratum))

    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix=".g2-trial-") as temp:
        stage = Path(temp) / "trial"
        stage.mkdir()
        for (reviewer, mode), packet in packets.items():
            packet.sort(key=lambda item: rank(f"{args.seed}:{reviewer}:{mode}", item["data"]["trial_id"]))
            write_json(stage / f"{reviewer}_{mode}.json", packet)
        write_json(stage / "reference_without_predictions.json", reference)
        with (stage / "assignments_private.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("trial_id", "review_id", "reviewer", "mode", "source_box_count_stratum"))
            writer.writerows(assignments)
        (stage / "exclude_from_final_locked_test.txt").write_text(
            "\n".join(sorted(task["data"]["review_id"] for _, task in picked)) + "\n", encoding="ascii",
        )
        write_json(stage / "trial.json", {
            "status": "prepared_pending_human_sessions",
            "seed": args.seed,
            "distinct_images": len(picked),
            "per_stratum": args.per_stratum,
            "reviewer_order": {"r1": ["manual", "assisted"], "r2": ["assisted", "manual"]},
            "assisted_prediction_scope": "source preannotations",
            "input_sha256": {name: hashlib.sha256(getattr(args, name).read_bytes()).hexdigest()
                             for name in ("tasks", "working_manifest", "groups", "exclude_ids")},
        })
        stage.rename(args.output)
    return len(picked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("tasks", "working-manifest", "groups", "exclude-ids", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--seed", default="dateloop-g2-pilot-v1")
    parser.add_argument("--per-stratum", type=int, default=12, help="positive even count per stratum")
    args = parser.parse_args()
    if args.per_stratum < 2 or args.per_stratum % 2:
        parser.error("--per-stratum must be a positive even count")
    try:
        count = prepare(args)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Trial preparation failed: {exc}\n")
    print(f"Prepared {count} paired images and {2 * count} annotation assignments.")


if __name__ == "__main__":
    main()
