"""Measure annotation time and missed dates from G2 Label Studio exports."""

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from datetime import datetime
from pathlib import Path
from statistics import median


MODES = ("manual", "assisted")
REVIEWERS = ("r1", "r2")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream, strict=True))


def timestamp(annotation):
    date = datetime.fromisoformat(annotation["created_at"].replace("Z", "+00:00"))
    if date.utcoffset() is None:
        raise ValueError("annotation timestamp requires a time zone")
    return date


def boxes(annotation):
    result = []
    for region in annotation["result"]:
        value = region["value"]
        if (region["type"] != "rectanglelabels" or value["rectanglelabels"] != ["date_region"]
                or value.get("rotation", 0) != 0 or region.get("image_rotation", 0) != 0):
            raise ValueError("expected unrotated date_region rectangles")
        x, y, w, h = (value[key] for key in ("x", "y", "width", "height"))
        if (
            not all(type(n) in (int, float) and math.isfinite(n) for n in (x, y, w, h))
            or not (0 <= x < x + w <= 100.0000001 and 0 <= y < y + h <= 100.0000001)
        ):
            raise ValueError("date rectangle has invalid coordinates")
        result.append((x, y, x + w, y + h))
    return result


def intersection_over_union(a, b):
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return intersection / (area_a + area_b - intersection)


def match_count(submitted, reference):
    edges = [[j for j, b in enumerate(reference) if intersection_over_union(a, b) >= 0.5]
             for a in submitted]
    matched = {}

    def assign(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in matched or assign(matched[j], seen):
                matched[j] = i
                return True
        return False

    return sum(assign(i, set()) for i in range(len(submitted)))


def task_index(tasks):
    result = {}
    for task in tasks:
        trial_id = task["data"]["trial_id"]
        if not trial_id or trial_id in result:
            raise ValueError(f"blank or duplicate trial ID: {trial_id}")
        result[trial_id] = task
    return result


def selections(path, packet, *, blank=False):
    tasks = task_index(json.loads(path.read_bytes()))
    if tasks.keys() != packet.keys():
        raise ValueError(f"{path.name}: export coverage differs from its assigned packet")
    selected = {}
    task_ids, annotation_ids = set(), set()
    for trial_id, task in tasks.items():
        if task["data"]["image"] != packet[trial_id]["data"]["image"]:
            raise ValueError(f"{path.name}/{trial_id}: image differs from assigned packet")
        if blank and (task.get("predictions") or packet[trial_id].get("predictions")):
            raise ValueError(f"{path.name}/{trial_id}: a blank task has predictions")
        active = [a for a in task["annotations"] if a.get("was_cancelled") is False]
        if not active:
            raise ValueError(f"{path.name}/{trial_id}: missing valid submission")
        times = sorted(((timestamp(a), a["id"], a) for a in active), key=lambda entry: entry[:2])
        if len(times) > 1 and times[0][:2] == times[1][:2]:
            raise ValueError(f"{path.name}/{trial_id}: ambiguous first submission")
        _, annotation_id, annotation = times[0]
        reviewer = annotation["completed_by"]
        if isinstance(reviewer, dict):
            reviewer = reviewer.get("id")
        task_id = task["id"]
        if any(type(value) is not int or value <= 0 for value in (task_id, reviewer, annotation_id)):
            raise ValueError(f"{path.name}/{trial_id}: missing annotator or annotation ID")
        if task_id in task_ids or annotation_id in annotation_ids:
            raise ValueError(f"{path.name}/{trial_id}: duplicate task or annotation ID")
        task_ids.add(task_id)
        annotation_ids.add(annotation_id)
        selected[trial_id] = {
            "boxes": boxes(annotation), "seconds": annotation.get("lead_time"),
            "reviewer": reviewer, "annotation_id": annotation_id, "task_id": task_id,
        }
    users = {item["reviewer"] for item in selected.values()}
    if len(users) != 1:
        raise ValueError(f"{path.name}: expected one Label Studio account per packet")
    return selected, users.pop()


def summarize(rows):
    stats = {}
    for mode in MODES:
        entries = [row[mode] for row in rows]
        valid_times = [entry["seconds"] for entry in entries if entry["seconds"] is not None]
        total = sum(row["reference_count"] for row in rows)
        missed = sum(entry["missed"] for entry in entries)
        stats[mode] = {
            "timed_images": len(valid_times),
            "timing_exclusions": dict(Counter(e["timing_exclusion"] for e in entries if e["timing_exclusion"])),
            "median_seconds": median(valid_times) if valid_times else None,
            "reference_boxes": total, "matched": total - missed, "missed": missed,
            "missed_rate": missed / total if total else None,
            "unmatched_submitted": sum(entry["unmatched_submitted"] for entry in entries),
        }
    differences = [row["assisted"]["seconds"] - row["manual"]["seconds"] for row in rows
                   if all(row[mode]["seconds"] is not None for mode in MODES)]
    return {
        "images": len(rows), "arms": stats, "valid_time_pairs": len(differences),
        "median_paired_assisted_minus_manual_seconds": median(differences) if differences else None,
    }


def score(trial, exports, exclusions_path=None):
    inputs = []

    def track(path):
        inputs.append(path)
        return path

    reference_packet = task_index(json.loads(track(trial / "reference_without_predictions.json").read_bytes()))
    reference, reference_user = selections(track(exports / "reference.json"), reference_packet, blank=True)
    assignments = {}
    for row in read_csv(track(trial / "assignments_private.csv")):
        key = (row["trial_id"], row["mode"])
        if key in assignments or row["mode"] not in MODES or row["reviewer"] not in REVIEWERS:
            raise ValueError("invalid or duplicate trial assignment")
        assignments[key] = row
    if assignments.keys() != {(trial_id, mode) for trial_id in reference for mode in MODES}:
        raise ValueError("trial assignments do not cover both modes for every reference image")
    for trial_id in reference:
        first, second = (assignments[trial_id, mode] for mode in MODES)
        if (first["reviewer"] == second["reviewer"] or first["review_id"] != second["review_id"]
                or first["source_box_count_stratum"] != second["source_box_count_stratum"]
                or first["source_box_count_stratum"] not in ("single", "multiple")):
            raise ValueError(f"{trial_id}: inconsistent paired assignment")
    exclusions = {}
    if exclusions_path:
        for row in read_csv(track(exclusions_path)):
            key = (row["trial_id"], row["mode"])
            if key not in assignments or key in exclusions or not row["reason"].strip():
                raise ValueError("timing exclusions require a unique assigned trial/mode and reason")
            exclusions[key] = row["reason"].strip()

    rows = {trial_id: {"trial_id": trial_id, "reference_count": len(item["boxes"]),
                       "reference_task_id": item["task_id"], "reference_annotation_id": item["annotation_id"],
                       "stratum": assignments[trial_id, "manual"]["source_box_count_stratum"]}
            for trial_id, item in reference.items()}
    account_by_reviewer = {}
    for reviewer in REVIEWERS:
        for mode in MODES:
            name = f"{reviewer}_{mode}.json"
            packet = task_index(json.loads(track(trial / name).read_bytes()))
            expected = {trial_id for (trial_id, arm), row in assignments.items()
                        if arm == mode and row["reviewer"] == reviewer}
            if packet.keys() != expected or any(
                task["data"]["image"] != reference_packet[trial_id]["data"]["image"] for trial_id, task in packet.items()
            ):
                raise ValueError(f"{name}: packet differs from trial assignment")
            results, account = selections(track(exports / name), packet, blank=mode == "manual")
            if account == reference_user or account_by_reviewer.setdefault(reviewer, account) != account:
                raise ValueError(f"{name}: inconsistent or non-independent annotator account")
            for trial_id, entry in results.items():
                matched = match_count(entry["boxes"], reference[trial_id]["boxes"])
                seconds = entry["seconds"]
                excluded = exclusions.get((trial_id, mode))
                if not excluded and (type(seconds) not in (float, int) or not math.isfinite(seconds) or seconds <= 0):
                    excluded = "missing_or_invalid_lead_time"
                rows[trial_id][mode] = {
                    "task_id": entry["task_id"], "annotation_id": entry["annotation_id"],
                    "seconds": None if excluded else seconds, "timing_exclusion": excluded,
                    "matched": matched, "missed": len(reference[trial_id]["boxes"]) - matched,
                    "unmatched_submitted": len(entry["boxes"]) - matched,
                }
    if len(set(account_by_reviewer.values())) != len(REVIEWERS):
        raise ValueError("the two annotators must use distinct Label Studio accounts")
    measurements = list(rows.values())
    return {
        "status": "computed_from_supplied_trial_exports", "iou_threshold": 0.5,
        "overall": summarize(measurements),
        "strata": {s: summarize([row for row in measurements if row["stratum"] == s])
                   for s in ("single", "multiple")},
        "per_image": measurements,
        "inputs": [{"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in inputs],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial", type=Path, required=True)
    parser.add_argument("--exports", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timing-exclusions", type=Path)
    args = parser.parse_args()
    try:
        report = score(args.trial, args.exports, args.timing_exclusions)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Trial scoring failed: {exc}\n")
    print(json.dumps(report["overall"], indent=2))


if __name__ == "__main__":
    main()
