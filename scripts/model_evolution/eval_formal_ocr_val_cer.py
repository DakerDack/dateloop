"""Independent raw-text CER on the frozen GT-crop OCR validation split.

Runs in the existing Cloud Studio PaddleOCR environment with the actual trained
PP-OCRv5 checkpoint. This does NOT use detector predictions, test data, model
selection, date normalization, or the PaddleOCR training-log norm_edit_dis.
All per-crop raw text remains in a new private output directory.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path, PurePosixPath

from PIL import Image

try:
    from .eval_real_v0_two_venvs import (
        E2EError, SOURCE_COMMIT, completed_metadata, frozen_val_rows,
        sha_file,
    )
    from .real_backends import PaddleOcrCheckpointRecognizer
except ImportError:
    from eval_real_v0_two_venvs import (
        E2EError, SOURCE_COMMIT, completed_metadata, frozen_val_rows,
        sha_file,
    )
    from real_backends import PaddleOcrCheckpointRecognizer


def character_distance(reference: str, prediction: str) -> int:
    """Levenshtein distance over Unicode code points; no normalization."""
    if not isinstance(reference, str) or not isinstance(prediction, str):
        raise TypeError("CER requires two strings")
    if len(reference) < len(prediction):
        reference, prediction = prediction, reference
    previous = list(range(len(prediction) + 1))
    for i, a in enumerate(reference, 1):
        current = [i]
        for j, b in enumerate(prediction, 1):
            current.append(min(
                current[j - 1] + 1, previous[j] + 1,
                previous[j - 1] + (a != b),
            ))
        previous = current
    return previous[-1]


def read_val_labels(snapshot: Path, expected_samples: int):
    """Read only the verified snapshot's OCR val list and corresponding crops."""
    root = (snapshot / "ocr").resolve()
    list_path = root / "val.txt"
    if not list_path.is_file():
        raise E2EError("formal OCR val list missing")
    lines = list_path.read_text(encoding="utf-8").splitlines()
    if len(lines) != expected_samples:
        raise E2EError("formal OCR val crop count mismatch")
    samples = []
    seen = set()
    for line in lines:
        fields = line.split("\t")
        if len(fields) != 2 or not fields[1].strip():
            raise E2EError("invalid OCR val label row")
        name, reference = fields  # Preserve literal raw transcription.
        relative = PurePosixPath(name)
        if (
            "\\" in name or relative.is_absolute()
            or len(relative.parts) < 2 or relative.parts[0] != "images"
            or any(part in ("", ".", "..") for part in relative.parts)
            or name in seen
        ):
            raise E2EError("unsafe or duplicate OCR val crop path")
        seen.add(name)
        path = (root / name).resolve()
        if not path.is_relative_to(root / "images") or not path.is_file():
            raise E2EError("OCR val crop missing or outside verified snapshot")
        samples.append((name, path, reference))
    return samples, sha_file(list_path)


def evaluate(args):
    snapshot = args.snapshot.resolve()
    gate, val_images = frozen_val_rows(snapshot)
    if not val_images:
        raise E2EError("no formal val images")
    samples, label_sha = read_val_labels(snapshot, args.expected_samples)
    meta = completed_metadata(
        args.ocr_metadata, gate["dataset_id"],
        gate["manifest_sha256"].removeprefix("sha256:"),
    )
    if meta.get("paddleocr_source_commit") != SOURCE_COMMIT:
        raise E2EError("OCR source pin differs from training metadata")
    if sha_file(args.ocr_weights) != meta.get("best_weights_sha256"):
        raise E2EError("actual trained OCR weight SHA mismatch")
    if sha_file(args.ocr_config) != meta.get("resolved_config_sha256"):
        raise E2EError("OCR resolved config SHA mismatch")
    source = args.paddleocr_source.resolve()
    if subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True,
    ).strip() != SOURCE_COMMIT:
        raise E2EError("pinned PaddleOCR checkout changed")

    import yaml
    config = yaml.safe_load(args.ocr_config.read_text(encoding="utf-8"))
    dictionary_name = config["Global"]["character_dict_path"]
    dictionary = Path(dictionary_name)
    if not dictionary.is_file():
        raise E2EError("OCR dictionary from resolved config is unavailable")

    output = args.out.resolve()
    if not output.is_relative_to(snapshot.parent.parent):
        raise E2EError("CER output must remain under private_dateloop")
    if output.exists():
        raise FileExistsError("CER output already exists; do not overwrite")

    model = PaddleOcrCheckpointRecognizer(
        args.ocr_weights, config=args.ocr_config,
        dictionary=dictionary, paddleocr_source=source, device=args.device,
    )
    results = []
    edit_sum = char_sum = exact_sum = 0
    for name, path, gt in samples:
        with Image.open(path) as image:
            prediction, confidence = model.recognize(image.convert("RGB"))
        distance = character_distance(gt, prediction)
        char_sum += len(gt)
        edit_sum += distance
        exact_sum += (gt == prediction)
        results.append({
            "crop": name, "crop_sha256": sha_file(path),
            "gt_text": gt, "raw_text": prediction,
            "ocr_confidence": confidence, "edit_distance": distance,
        })
    if char_sum <= 0:
        raise E2EError("zero reference characters")

    report = {
        "schema_version": "b-formal-ocr-val-cer-v1",
        "status": "completed",
        "eval_split": "val",
        "eval_unit": "GT OCR crops (not YOLO-predicted crops)",
        "dataset_id": gate["dataset_id"],
        "manifest_sha256": gate["manifest_sha256"],
        "ocr_val_list_sha256": "sha256:" + label_sha,
        "ocr_weights_sha256": "sha256:" + sha_file(args.ocr_weights),
        "ocr_config_sha256": "sha256:" + sha_file(args.ocr_config),
        "ocr_training_metadata_sha256": "sha256:" + sha_file(args.ocr_metadata),
        "val_images": len(val_images),
        "ocr_val_crops": len(samples),
        "exact_matched_crops": exact_sum,
        "raw_exact_accuracy": exact_sum / len(samples),
        "total_gt_characters": char_sum,
        "total_levenshtein_distance": edit_sum,
        "ocr_cer": edit_sum / char_sum,
        "cer_definition": "sum(Levenshtein(pred,gt)) / sum(len(gt)); Unicode codepoints; no normalization",
        "locked_test_object_reads": 0,
        "rows": results,  # PRIVATE: never publish or commit this JSON.
    }
    output.mkdir(parents=True)
    with (output / "ocr_val_cer_report.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps(
        {k: v for k, v in report.items() if k != "rows"},
        ensure_ascii=False, indent=2,
    ))
    print("FORMAL OCR VAL CER: PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--ocr-weights", required=True, type=Path)
    parser.add_argument("--ocr-config", required=True, type=Path)
    parser.add_argument("--ocr-metadata", required=True, type=Path)
    parser.add_argument("--paddleocr-source", required=True, type=Path)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--expected-samples", type=int, default=191)
    args = parser.parse_args()
    if args.expected_samples <= 0:
        parser.error("--expected-samples must be positive")
    evaluate(args)


if __name__ == "__main__":
    main()
