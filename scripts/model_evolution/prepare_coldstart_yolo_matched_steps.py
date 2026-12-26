#!/usr/bin/env python3
"""Prepare an R05 YOLO comparison with an exactly matched optimizer-step budget.

This script reads only the private R04 train/VAL plan and its attached frozen
VAL artifacts. It does not read locked_test and does not start training.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shlex
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as stream:
        value = yaml.safe_load(stream)
    require(isinstance(value, dict), f"YAML must contain an object: {path}")
    return value


def image_files(data_yaml: Path, split: str) -> list[Path]:
    data = read_yaml(data_yaml)
    require(split in data, f"{data_yaml} has no {split!r} split")
    root_value = data.get("path")
    root = Path(root_value) if root_value else data_yaml.parent
    if not root.is_absolute():
        root = (data_yaml.parent / root).resolve()

    specs = data[split] if isinstance(data[split], list) else [data[split]]
    found: dict[str, Path] = {}
    for spec in specs:
        item = Path(str(spec))
        if not item.is_absolute():
            item = root / item

        if item.is_dir():
            candidates = [
                path for path in item.rglob("*")
                if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            ]
        elif item.is_file() and item.suffix.lower() == ".txt":
            candidates = []
            for line in item.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                candidate = Path(line)
                if not candidate.is_absolute():
                    candidate = root / candidate
                require(candidate.is_file(),
                        f"image-list entry does not exist: {candidate}")
                candidates.append(candidate)
        elif item.is_file() and item.suffix.lower() in IMAGE_SUFFIXES:
            candidates = [item]
        else:
            raise ValueError(f"cannot resolve {split} image source: {item}")

        for candidate in candidates:
            resolved = candidate.resolve(strict=True)
            require(resolved.suffix.lower() in IMAGE_SUFFIXES,
                    f"unsupported image file: {resolved}")
            require(resolved.name not in found,
                    f"duplicate image basename in {split}: {resolved.name}")
            found[resolved.name] = resolved

    return [found[name] for name in sorted(found)]


def label_for_image(image: Path) -> Path:
    parts = list(image.parts)
    indices = [index for index, part in enumerate(parts) if part == "images"]
    require(bool(indices), f"cannot derive YOLO label path from {image}")
    parts[indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def file_map(paths: list[Path]) -> dict[str, str]:
    return {path.name: sha256_file(path) for path in paths}


def label_map(images: list[Path]) -> tuple[dict[str, str], int]:
    result = {}
    regions = 0
    for image in images:
        label = label_for_image(image)
        require(label.is_file(), f"missing label for image: {image.name}")
        result[label.name] = sha256_file(label)
        regions += sum(
            1 for line in label.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    return result, regions


def load_config(path: Path) -> dict:
    value = read_yaml(path)
    require(value.get("status") == "frozen", f"protocol is not frozen: {path}")
    require(isinstance(value.get("training"), dict), f"missing training block: {path}")
    return value


def prepare(args: argparse.Namespace) -> None:
    private_root = args.private_root.resolve(strict=True)
    source_plan = args.source_plan.resolve(strict=True)
    out = args.out.resolve()
    require(source_plan.is_dir() and source_plan.is_relative_to(private_root),
            "R04 source plan must be an existing directory under private_root")
    require(not out.exists() and out.is_relative_to(private_root),
            "R05 output must be a new directory under private_root")

    receipt_path = source_plan / "preflight_receipt.json"
    require(receipt_path.is_file(), "R04 preflight_receipt.json is missing")
    source_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    require(source_receipt.get("schema_version") == "dateloop-coldstart-10-50-plan-v2",
            "unexpected R04 plan schema")
    require(source_receipt.get("dataset_version") == "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8",
            "R04 plan does not bind the frozen V0 dataset")
    require(source_receipt.get("locked_test_object_reads") == 0,
            "R04 receipt reports locked_test reads")
    nested = source_receipt.get("nested_views", {})
    require(nested.get("train_10_image_count") == 10 and
            nested.get("train_50_image_count") == 50 and
            nested.get("train_10_group_count") == 10 and
            nested.get("train_50_group_count") == 50,
            "R04 receipt does not prove the expected nested train/group counts")

    source_configs = {
        10: load_config(source_plan / "coldstart_10_yolo.yaml"),
        50: load_config(source_plan / "coldstart_50_yolo.yaml"),
    }
    for key in ("seed", "batch", "imgsz", "workers", "device"):
        require(source_configs[10]["training"].get(key) ==
                source_configs[50]["training"].get(key),
                f"R04 YOLO configs differ in {key}")

    base10, base50 = source_configs[10], source_configs[50]
    require(base10["dataset"]["version"] == base50["dataset"]["version"],
            "R04 YOLO dataset versions differ")
    require(base10["model"]["initial_weights"] == base50["model"]["initial_weights"],
            "R04 initial YOLO weights differ")
    weights_path = Path(base10["model"]["initial_weights"])
    if not weights_path.is_absolute():
        weights_path = ROOT / weights_path
    require(weights_path.is_file(), f"initial YOLO weights are missing: {weights_path}")
    require(sha256_file(weights_path) == source_receipt["initial_weights_sha256"]["yolo"],
            "initial YOLO weights do not match the R04 receipt")

    views = {}
    counts = {}
    maps = {}
    for size, config in source_configs.items():
        data_yaml = Path(config["dataset"]["yolo_yaml"]).resolve(strict=True)
        require(data_yaml.is_relative_to(source_plan),
                f"train_{size} data.yaml escapes the private R04 plan")
        data_doc = read_yaml(data_yaml)
        train = image_files(data_yaml, "train")
        val = image_files(data_yaml, "val")
        for image in train + val:
            require(image.is_relative_to(source_plan),
                    f"train_{size} image escapes the private R04 plan: {image}")
            require(label_for_image(image).is_relative_to(source_plan),
                    f"train_{size} label escapes the private R04 plan: {image}")
        train_map = file_map(train)
        val_map = file_map(val)
        train_labels, train_regions = label_map(train)
        val_labels, val_regions = label_map(val)

        require(len(train) == size,
                f"train_{size} expected {size} images, found {len(train)}")
        require(len(val) == 177,
                f"train_{size} expected the frozen 177-image VAL, found {len(val)}")
        require(train_regions == (12 if size == 10 else 56),
                f"train_{size} expected {12 if size == 10 else 56} boxes, found {train_regions}")
        require(val_regions == 191,
                f"train_{size} expected 191 frozen VAL boxes, found {val_regions}")

        views[size] = {"data_yaml": data_yaml, "train": train, "val": val}
        if size == 10:
            names10 = data_doc.get("names")
        else:
            require(data_doc.get("names") == names10,
                    "10/50 YOLO class-name mappings differ")
        counts[size] = {
            "train_images": len(train),
            "train_regions": train_regions,
            "val_images": len(val),
            "val_regions": val_regions,
        }
        maps[size] = {
            "train_images": train_map,
            "train_labels": train_labels,
            "val_images": val_map,
            "val_labels": val_labels,
        }

    require(all(maps[50]["train_images"].get(name) == digest
                for name, digest in maps[10]["train_images"].items()),
            "10-image training set is not a byte-identical subset of 50-image set")
    require(all(maps[50]["train_labels"].get(name) == digest
                for name, digest in maps[10]["train_labels"].items()),
            "10-image training labels are not a byte-identical subset of 50-image labels")
    require(maps[10]["val_images"] == maps[50]["val_images"],
            "10/50 frozen VAL images differ")
    require(maps[10]["val_labels"] == maps[50]["val_labels"],
            "10/50 frozen VAL labels differ")
    require(names10 is not None and "date_region" in str(names10),
            "YOLO class mapping does not identify date_region")

    require(args.yolo_python.is_file(),
            f"YOLO Python interpreter is missing: {args.yolo_python}")
    batch_size = int(args.batch_size)
    require(batch_size > 0 and 10 % batch_size == 0 and 50 % batch_size == 0,
            "R05 batch size must divide both 10-image and 50-image training sets")
    expected_steps = int(args.optimizer_steps)
    warmup_steps = int(args.warmup_batches)
    close_mosaic_steps = int(args.close_mosaic_batches)
    require(expected_steps > 0 and warmup_steps >= 0 and close_mosaic_steps >= 0,
            "step budgets must be non-negative and optimizer_steps must be positive")
    require(warmup_steps < expected_steps and close_mosaic_steps < expected_steps,
            "warmup and close-mosaic windows must be shorter than total training")

    configs = {}
    command_rows = []
    for size in (10, 50):
        batches_per_epoch = counts[size]["train_images"] // batch_size
        require(expected_steps % batches_per_epoch == 0,
                f"{expected_steps} optimizer steps is not divisible by train_{size} batches/epoch")
        require(warmup_steps % batches_per_epoch == 0,
                f"{warmup_steps} warmup batches is not divisible by train_{size} batches/epoch")
        require(close_mosaic_steps % batches_per_epoch == 0,
                f"{close_mosaic_steps} close-mosaic batches is not divisible by train_{size} batches/epoch")

        epochs = expected_steps // batches_per_epoch
        warmup_epochs = warmup_steps // batches_per_epoch
        close_mosaic_epochs = close_mosaic_steps // batches_per_epoch

        config = json.loads(json.dumps(source_configs[size]))
        config["experiment_id"] = f"coldstart-{size}-s{config['training']['seed']}-yolo-r05-matched210"
        training = config["training"]
        training.update({
            "epochs": epochs,
            "batch": batch_size,
            "patience": 0,
            "nbs": batch_size,
            "warmup_epochs": float(warmup_epochs),
            "close_mosaic": close_mosaic_epochs,
            "val": False,
            "expected_optimizer_steps": expected_steps,
            "expected_batch_end_events": expected_steps,
            "expected_batches_per_epoch": batches_per_epoch,
            "expected_train_images": counts[size]["train_images"],
        })
        configs[size] = config

    out.mkdir(parents=True)
    config_hashes = {}
    for size, config in configs.items():
        target = out / f"coldstart_{size}_yolo.yaml"
        with target.open("x", encoding="utf-8") as stream:
            yaml.safe_dump(config, stream, allow_unicode=True, sort_keys=False)
        config_hashes[target.name] = sha256_file(target)
        command_rows.append([
            str(args.yolo_python),
            str(ROOT / "scripts/model_evolution/run_yolo.py"),
            "--config",
            str(target),
        ])

    receipt = {
        "schema_version": "dateloop-coldstart-yolo-matched-steps-r05-v1",
        "status": "prepared_not_trained",
        "eval_split": "val",
        "locked_test_object_reads": 0,
        "source_plan": str(source_plan),
        "source_plan_receipt_sha256": sha256_file(receipt_path),
        "dataset_version": base10["dataset"]["version"],
        "initial_weights": base10["model"]["initial_weights"],
        "initial_weights_sha256": source_receipt["initial_weights_sha256"]["yolo"],
        "seed": base10["training"]["seed"],
        "batch_size": batch_size,
        "nominal_batch_size": batch_size,
        "processed_training_images_per_run": expected_steps * batch_size,
        "expected_optimizer_steps_per_run": expected_steps,
        "matched_warmup_batch_steps": warmup_steps,
        "matched_close_mosaic_batch_steps": close_mosaic_steps,
        "counts": counts,
        "membership_sha256": {
            str(size): {
                "train_images": hashlib.sha256(
                    json.dumps(maps[size]["train_images"], sort_keys=True).encode()
                ).hexdigest(),
                "train_labels": hashlib.sha256(
                    json.dumps(maps[size]["train_labels"], sort_keys=True).encode()
                ).hexdigest(),
                "val_images": hashlib.sha256(
                    json.dumps(maps[size]["val_images"], sort_keys=True).encode()
                ).hexdigest(),
                "val_labels": hashlib.sha256(
                    json.dumps(maps[size]["val_labels"], sort_keys=True).encode()
                ).hexdigest(),
            }
            for size in (10, 50)
        },
        "training_schedule": {
            str(size): {
                "batches_per_epoch": math.ceil(counts[size]["train_images"] / batch_size),
                "epochs": configs[size]["training"]["epochs"],
                "warmup_epochs": configs[size]["training"]["warmup_epochs"],
                "close_mosaic_epochs": configs[size]["training"]["close_mosaic"],
                "expected_batch_end_events": expected_steps,
                "expected_optimizer_steps": expected_steps,
                "processed_training_images": expected_steps * batch_size,
                "nominal_image_exposures_per_training_image": (
                    expected_steps * batch_size // counts[size]["train_images"]
                ),
                "validation_policy": "final_epoch_only",
            }
            for size in (10, 50)
        },
        "configs_sha256": config_hashes,
        "commands": command_rows,
        "note": (
            "R05 controls optimizer updates, full batch size, total image exposures, "
            "warmup batch count, mosaic-close batch count, seed, image size, initial weights "
            "and frozen VAL. Both datasets are divisible by batch=5, so no partial batches occur. "
            "10-image and 50-image groups intentionally receive different epoch counts. "
            "This is a matched-compute/optimizer-update comparison, not an equal-epoch comparison."
        ),
    }
    receipt_file = out / "preflight_receipt.json"
    receipt_file.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    py = shlex.quote(str(args.yolo_python))
    root = shlex.quote(str(ROOT))
    out_q = shlex.quote(str(out))
    cfg10 = shlex.quote(str(out / "coldstart_10_yolo.yaml"))
    cfg50 = shlex.quote(str(out / "coldstart_50_yolo.yaml"))
    runner = f"""#!/usr/bin/env bash
set -Eeuo pipefail
ROOT={root}
OUT={out_q}
PY={py}
STATUS="$OUT/status.txt"
LOG="$OUT/runner.log"
cd "$ROOT"
: > "$STATUS"
: > "$LOG"

check_one() {{
  local label="$1"
  local config="$2"
  local output
  output="$("$PY" scripts/model_evolution/run_yolo.py --config "$config" --check)"
  echo "$output" | tee -a "$LOG"
  echo "$output" | grep -q "PREFLIGHT: READY" || {{
    echo "FAIL: preflight $label" | tee -a "$STATUS"
    exit 1
  }}
}}

run_one() {{
  local label="$1"
  local config="$2"
  echo "===== START: $label =====" | tee -a "$LOG"
  echo "RUNNING: $label" | tee -a "$STATUS"
  date -Is | tee -a "$LOG"
  if ! "$PY" scripts/model_evolution/run_yolo.py --config "$config" >> "$LOG" 2>&1; then
    echo "FAIL: $label" | tee -a "$STATUS"
    return 1
  fi
  echo "PASS: $label" | tee -a "$STATUS"
}}

check_one yolo10 {cfg10}
check_one yolo50 {cfg50}
run_one yolo10 {cfg10}
run_one yolo50 {cfg50}
echo "ALL TWO MATCHED-STEP YOLO RUNS COMPLETED" | tee -a "$STATUS"
date -Is | tee -a "$LOG"
"""
    runner_path = out / "run_r05.sh"
    runner_path.write_text(runner, encoding="utf-8")
    runner_path.chmod(0o755)

    print("COLD START YOLO R05 PREPARE: PASS (NO TRAINING)")
    print("PRIVATE PLAN:", out)
    print("OPTIMIZER STEPS PER RUN:", expected_steps)
    print("TRAINING SCHEDULE:")
    for size in (10, 50):
        item = receipt["training_schedule"][str(size)]
        print(
            f"  train_{size}: {item['epochs']} epochs x "
            f"{item['batches_per_epoch']} batches = {expected_steps} updates"
        )
    print("RUNNER:", runner_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private-root", type=Path, default=Path("/workspace/private_dateloop"))
    parser.add_argument("--source-plan", type=Path,
                        default=Path("/workspace/private_dateloop/evaluations/coldstart-plan-r04"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--yolo-python", type=Path,
                        default=ROOT / ".venv-yolo" / "bin" / "python")
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--optimizer-steps", type=int, default=210)
    parser.add_argument("--warmup-batches", type=int, default=20)
    parser.add_argument("--close-mosaic-batches", type=int, default=70)
    prepare(parser.parse_args())


if __name__ == "__main__":
    main()
