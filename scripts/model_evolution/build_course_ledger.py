#!/usr/bin/env python3
"""Build an evidence-backed V0/V1/V2/V3 experiment ledger (private, VAL only).

Never substitutes VAL results for locked_test. No data, weights or private OCR
strings are included in the ledger; all source files and hashes are checked.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

ROUNDS = ("V0", "V1", "V2", "V3")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
GIT_RE = re.compile(r"^[0-9a-f]{40}$")


def need(valid, why):
    if not valid:
        raise ValueError(why)


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as reader:
        for chunk in iter(lambda: reader.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def source(path, root):
    p = Path(path).resolve(strict=True)
    need(p.is_file() and p.is_relative_to(root),
         "ledger inputs must be private regular files: " + str(path))
    return p


def read(path):
    obj = json.loads(path.read_text(encoding="utf-8"))
    need(isinstance(obj, dict), "expected JSON object")
    return obj


def positive_int(value):
    return type(value) is int and value >= 0


def sha_equal(stored, actual, key):
    need(isinstance(stored, str) and
         stored.lower().removeprefix("sha256:") == actual.lower() and
         SHA_RE.fullmatch(actual.lower()) is not None,
         key + " SHA256 mismatch")


def ratio(value, name, allow_high=False):
    need(type(value) in (int, float) and math.isfinite(value) and
         value >= 0 and (allow_high or value <= 1),
         "invalid metric: " + name)
    return float(value)


def build(index, root):
    need(index.get("schema_version") == "dateloop-course-ledger-input-v1",
         "wrong ledger input schema")
    items = index.get("rounds")
    need(isinstance(items, list) and len(items) == 4,
         "ledger requires V0, V1, V2, V3 exactly once")
    result = {}
    for round_id, item in zip(ROUNDS, items):
        need(isinstance(item, dict) and item.get("round") == round_id,
             "invalid ordered round entry")
        manifest = source(item["train_manifest"], root)
        ypath = source(item["yolo_metadata"], root)
        opath = source(item["ocr_metadata"], root)
        epath = source(item["e2e_val_report"], root)
        yolo, ocr, e2e = read(ypath), read(opath), read(epath)
        ds = item.get("dataset_id")
        parent = item.get("parent_dataset_id")
        need(isinstance(ds, str) and ds.startswith("ds_"),
             "dataset_id missing")
        if round_id == "V0":
            need(parent is None, "V0 must have no parent")
        else:
            need(parent == result[ROUNDS[ROUNDS.index(round_id)-1]]["dataset_id"],
                 "broken dataset ancestry")
        manifest_sha = digest(manifest)
        for label, meta, key in (
            ("YOLO", yolo, "dataset_manifest_sha256"),
            ("OCR", ocr, "manifest_sha256"),
        ):
            need(meta.get("status") == "completed"
                 and meta.get("dataset_version") == ds,
                 label + " training status/dataset mismatch")
            sha_equal(meta.get(key), manifest_sha, label + " manifest")
            need(GIT_RE.fullmatch(str(meta.get("git_commit", "")).lower()) is not None,
                 label + " missing full git commit")
        need(yolo.get("mode") == "train" and yolo.get("split") == "val",
             "YOLO was not formal train/VAL")
        need(e2e.get("schema_version") == "b-real-e2e-val-report-v1"
             and e2e.get("status") == "completed"
             and e2e.get("eval_split") == "val"
             and e2e.get("locked_test_object_reads") == 0,
             "not an eligible VAL-only E2E report")
        sha_equal(e2e.get("yolo_weights_sha256"),
                  str(yolo.get("weights_sha256", "")), "YOLO weight")
        sha_equal(e2e.get("ocr_weights_sha256"),
                  str(ocr.get("best_weights_sha256", "")), "OCR weight")
        need(positive_int(e2e.get("val_images")) and e2e["val_images"] > 0
             and positive_int(e2e.get("gt_regions")) and e2e["gt_regions"] > 0,
             "invalid VAL denominators")
        for key in ("matched_regions", "raw_exact_matched_regions",
                    "fully_correct_images", "predicted_regions"):
            need(positive_int(e2e.get(key)), "invalid E2E count " + key)
        need(0 <= e2e["raw_exact_matched_regions"] <=
             e2e["matched_regions"] <= e2e["gt_regions"] and
             e2e["matched_regions"] <= e2e["predicted_regions"] and
             e2e["fully_correct_images"] <= e2e["val_images"],
             "inconsistent E2E aggregate counts")
        raw_rate = e2e["raw_exact_matched_regions"] / e2e["gt_regions"]
        need(abs(ratio(e2e.get("e2e_raw_text_exact_recall_at_iou50"), "e2e")
                 - raw_rate) < 1e-10,
             "E2E accuracy disagrees with raw numerator/denominator")
        map50 = ratio(yolo.get("metrics", {}).get("map50"), "map50")
        map50_95 = ratio(yolo.get("metrics", {}).get("map50_95"), "map50_95")
        need(e2e.get("iou_threshold") == 0.5
             and e2e.get("det_confidence") == 0.25,
             "inconsistent fixed VAL protocol")
        extra = {
            "ocr_gt_crop_exact": None, "ocr_gt_crop_cer": None,
            "ocr_gt_crop_report_sha256": None,
        }
        if item.get("ocr_gt_crop_report"):
            cpath = source(item["ocr_gt_crop_report"], root)
            c = read(cpath)
            need(c.get("schema_version") == "b-formal-ocr-val-cer-v1"
                 and c.get("status") == "completed" and c.get("eval_split") == "val"
                 and c.get("locked_test_object_reads") == 0
                 and c.get("ocr_weights_sha256") == e2e["ocr_weights_sha256"]
                 and c.get("dataset_id") == e2e.get("dataset_id")
                 and c.get("manifest_sha256") == e2e.get("manifest_sha256"),
                 "OCR GT-crop report provenance mismatch")
            extra = {
                "ocr_gt_crop_exact": ratio(c.get("raw_exact_accuracy"), "OCR exact"),
                "ocr_gt_crop_cer": ratio(c.get("ocr_cer"), "OCR CER", allow_high=True),
                "ocr_gt_crop_report_sha256": digest(cpath),
            }
        for key in ("new_images", "new_regions"):
            need(positive_int(item.get(key)), "missing/non-integer " + key)
        result[round_id] = {
            "dataset_id": ds, "parent_dataset_id": parent,
            "train_manifest_sha256": manifest_sha,
            "new_images_operator_claim": item["new_images"],
            "new_regions_operator_claim": item["new_regions"],
            "operator_claim_warning": "Confirm increments against A's frozen manifest; these two counts are not independently inferred.",
            "yolo_metadata_sha256": digest(ypath),
            "ocr_metadata_sha256": digest(opath),
            "e2e_val_report_sha256": digest(epath),
            "yolo_git_commit": yolo["git_commit"],
            "ocr_git_commit": ocr["git_commit"],
            "yolo_config_sha256": yolo.get("config_sha256"),
            "ocr_config_sha256": ocr.get("config_sha256"),
            "yolo_weights_sha256": yolo["weights_sha256"],
            "ocr_weights_sha256": ocr["best_weights_sha256"],
            "map50": map50, "map50_95": map50_95,
            "val_images": e2e["val_images"], "gt_regions": e2e["gt_regions"],
            "e2e_exact_regions": e2e["raw_exact_matched_regions"],
            "e2e_raw_exact_rate": raw_rate,
            "fully_correct_images": e2e["fully_correct_images"],
            "locked_test_object_reads": 0,
            **extra,
        }

    first = read(source(items[0]["e2e_val_report"], root))
    for round_id, item in zip(ROUNDS[1:], items[1:]):
        other = read(source(item["e2e_val_report"], root))
        for field in ("dataset_id", "manifest_sha256", "pipeline_version",
                      "iou_threshold", "det_confidence", "val_images", "gt_regions"):
            need(first.get(field) == other.get(field),
                 "cross-round VAL protocol/provenance mismatch: " + field)
    champion = max(ROUNDS, key=lambda v: (
        result[v]["e2e_exact_regions"], result[v]["fully_correct_images"]))
    return {
        "schema_version": "dateloop-evidence-verified-course-ledger-v1",
        "status": "completed_with_operator_increment_counts",
        "eval_split": "val", "locked_test_object_reads": 0,
        "selected_val_best": champion, "rounds": result,
        "limitations": ["Not a formal locked_test report",
                        "Increment counts require A's independent manifest audit",
                        "VAL selection does not prove deployment or production readiness"],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--private-root", type=Path,
                   default=Path("/workspace/private_dateloop"))
    p.add_argument("--index", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    root = args.private_root.resolve(strict=True)
    source_path = source(args.index, root)
    dest = args.out.resolve()
    need(dest.is_relative_to(root) and not dest.exists(),
         "output must be a fresh private directory")
    result = build(read(source_path), root)
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "course_evolution_ledger.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    with (dest / "course_evolution_ledger.csv").open("x", newline="", encoding="utf-8") as f:
        fields = ["round", "new_images_operator_claim", "new_regions_operator_claim",
                  "map50", "map50_95", "ocr_gt_crop_exact", "ocr_gt_crop_cer",
                  "val_images", "gt_regions", "e2e_exact_regions",
                  "e2e_raw_exact_rate", "fully_correct_images"]
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for version, data in result["rounds"].items():
            writer.writerow({k: version if k == "round" else data.get(k)
                             for k in fields})
    print("COURSE EVOLUTION LEDGER: PASS (VAL ONLY)")
    print("VAL BEST:", result["selected_val_best"])
    print("PRIVATE OUTPUT:", dest)


if __name__ == "__main__":
    main()
