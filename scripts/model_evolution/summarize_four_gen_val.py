#!/usr/bin/env python3
"""Aggregate four *real* frozen VAL runs and compare observable error outcomes.

Inputs stay in the private workspace. No inference, locked_test access, row IDs,
OCR strings, images, or private case studies are emitted by this script.
Run using the SAME detector_stage.json / e2e_val_report.json pair per version.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

try:
    from .analyze_formal_v0_errors import analyze, AnalysisError
except ImportError:
    from analyze_formal_v0_errors import analyze, AnalysisError

VERSIONS = ("V0", "V1", "V2", "V3")
METRICS = (
    "matched_gt_and_text_correct",
    "matched_gt_but_text_mismatch",
    "unmatched_gt_at_iou_threshold",
    "extra_unmatched_predictions",
    "fully_correct_images",
)
CONTRACT = (
    "dataset_id", "manifest_sha256", "pipeline_version",
    "preprocess_version", "postprocess_version", "iou_threshold",
    "det_confidence", "imgsz", "crop_padding", "val_images", "gt_regions",
)


def require(ok, message):
    if not ok:
        raise AnalysisError(message)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    require(isinstance(obj, dict), f"expected JSON object: {path}")
    return obj


def secure_file(path, root):
    found = Path(path).resolve(strict=True)
    require(found.is_file() and found.is_relative_to(root),
            f"input must be an existing file inside private root: {path}")
    return found


def gt_outcomes(stage, report):
    """Label each GT slot by observed VAL outcome; keep keys private in RAM."""
    slots = {}
    stage_rows, eval_rows = stage["rows"], report["rows"]
    for sr, er in zip(stage_rows, eval_rows):
        sample_id, count = sr["sample_id"], sr["gt_count"]
        for index in range(count):
            key = (sample_id, index)
            require(key not in slots, "duplicate GT key")
            slots[key] = "unmatched_gt"
        for prediction in er["predictions"]:
            index = prediction["gt_box_index"]
            if index is not None:
                slots[(sample_id, index)] = (
                    "matched_exact" if prediction["exact"] else "text_mismatch"
                )
    return slots


def load_run(version, report_path, private_root):
    report_path = secure_file(report_path, private_root)
    stage_path = secure_file(report_path.with_name("detector_stage.json"), private_root)
    report, stage = read_json(report_path), read_json(stage_path)
    require(report.get("eval_split") == "val" and
            report.get("locked_test_object_reads") == 0 and
            stage.get("locked_test_object_reads") == 0,
            f"{version}: refusing non-VAL or locked_test access")
    summary, _private_cases = analyze(
        stage, report, stage_sha256=sha256(stage_path)
    )
    slots = gt_outcomes(stage, report)
    require(len(slots) == summary["gt_regions"],
            f"{version}: GT slot count mismatch")
    return {
        "contract": {key: stage.get(key) for key in CONTRACT},
        "metrics": {key: summary[key] for key in METRICS},
        "val_images": summary["val_images"],
        "gt_regions": summary["gt_regions"],
        "predicted_regions": summary["predicted_regions"],
        "matched_regions": summary["matched_gt_and_text_correct"] +
                           summary["matched_gt_but_text_mismatch"],
        "images_with_each_failure_type": summary["images_with_each_failure_type"],
        "image_error_type_overlaps": summary["image_error_type_overlaps"],
        "ocr_mismatch_iou_bands": summary["mismatch_iou_bands"],
        "source_e2e_sha256": sha256(report_path),
        "source_detector_sha256": sha256(stage_path),
        "yolo_weights_sha256": report["yolo_weights_sha256"],
        "ocr_weights_sha256": report["ocr_weights_sha256"],
    }, slots


def compare(slots_before, slots_after):
    require(slots_before.keys() == slots_after.keys(),
            "GT membership differs across generations; cannot make paired comparisons")
    transitions = {}
    for key in slots_before:
        label = slots_before[key] + " -> " + slots_after[key]
        transitions[label] = transitions.get(label, 0) + 1
    corrected = sum(
        slots_before[k] != "matched_exact" and slots_after[k] == "matched_exact"
        for k in slots_before
    )
    regressed = sum(
        slots_before[k] == "matched_exact" and slots_after[k] != "matched_exact"
        for k in slots_before
    )
    return {
        "improved_gt_regions": corrected,
        "regressed_gt_regions": regressed,
        "net_exact_region_change": corrected - regressed,
        "observable_transitions": dict(sorted(transitions.items())),
        "interpretation": "Paired GT outcomes are associations, NOT causal error attribution.",
    }


def build(reports, private_root):
    all_runs, slots = {}, {}
    for version in VERSIONS:
        all_runs[version], slots[version] = load_run(
            version, reports[version], private_root
        )
    contract = all_runs["V0"]["contract"]
    require(all(value is not None for value in contract.values()),
            "incomplete shared evaluation contract")
    for version in VERSIONS[1:]:
        require(all_runs[version]["contract"] == contract,
                f"{version}: evaluation data/protocol differs from V0")
        require(slots[version].keys() == slots["V0"].keys(),
                f"{version}: per-image GT membership differs from V0")

    deltas = {}
    for previous, current in zip(VERSIONS, VERSIONS[1:]):
        changes = compare(slots[previous], slots[current])
        changes["delta_metrics"] = {
            metric: all_runs[current]["metrics"][metric] -
                    all_runs[previous]["metrics"][metric]
            for metric in METRICS
        }
        deltas[f"{previous}_to_{current}"] = changes

    return {
        "schema_version": "dateloop-four-generation-val-attribution-v1",
        "status": "completed",
        "eval_split": "val",
        "locked_test_object_reads": 0,
        "common_eval_contract": contract,
        "runs": all_runs,
        "consecutive_deltas": deltas,
        "limitations": [
            "VAL-only observations, NOT locked_test performance.",
            "Missing boxes, OCR mismatches and extra boxes are observable categories, not proven root causes.",
            "OCR and detection errors may co-occur; no claim that new training data caused an improvement.",
            "No per-image text/IDs/crops are released in these aggregate outputs.",
        ],
    }


def write_outputs(result, destination):
    require(not destination.exists(), "output already exists; no overwrite")
    destination.mkdir(parents=True, exist_ok=False)
    with (destination / "four_generation_error_summary.json").open("x", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")
    with (destination / "four_generation_error_counts.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(("version", "gt_regions", "matched_exact", "text_mismatch",
                         "unmatched_gt", "predicted_regions", "extra_predictions",
                         "val_images", "fully_correct_images"))
        for version in VERSIONS:
            run = result["runs"][version]
            m = run["metrics"]
            writer.writerow((version, run["gt_regions"],
                             m["matched_gt_and_text_correct"],
                             m["matched_gt_but_text_mismatch"],
                             m["unmatched_gt_at_iou_threshold"],
                             run["predicted_regions"],
                             m["extra_unmatched_predictions"],
                             run["val_images"], m["fully_correct_images"]))
    print("FOUR GENERATION VAL ERROR ATTRIBUTION: PASS")
    print("OUTPUT:", destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, default=Path("/workspace/private_dateloop"))
    for name in VERSIONS:
        parser.add_argument("--" + name.lower(), type=Path, required=True,
                            help=f"{name} e2e_val_report.json in a private run directory")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = args.private_root.resolve(strict=True)
    require(root.is_dir(), "private root must be a directory")
    out = args.out.resolve()
    require(out.is_relative_to(root), "output must stay inside private root")
    result = build({v: getattr(args, v.lower()) for v in VERSIONS}, root)
    write_outputs(result, out)


if __name__ == "__main__":
    main()
