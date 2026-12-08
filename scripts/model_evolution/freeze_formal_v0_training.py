"""Freeze real V0 YOLO/OCR configs from a B Gate 1 PASS receipt.

No dataset access beyond existing private train/val artifacts. No training.
No credential handling. Never copies/opens locked_test samples or truth.
The two configs/receipt are written outside both Git worktrees, immutably.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

import yaml


EXPECTED_YOLO_SHA256 = "f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36"
EXPECTED_OCR_SHA256 = "04745475b97a1faf029c7442a4c4421b156249b9395814e509bf4a9804e37750"
PINNED_OCR_COMMIT = "b03f46425e8ff4442b268ce449e3eef758146cd4"
DATASET_RE = re.compile(r"^ds_[0-9A-HJKMNP-TV-Z]{26}$")
EXPERIMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class FreezeError(ValueError):
    pass


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for buf in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(buf)
    return digest.hexdigest()


def load_yaml(path: Path) -> dict:
    value = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise FreezeError("experiment template is not a YAML mapping")
    return value


def load_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise FreezeError("expected JSON object")
    return value


def is_private_path(path: Path, repo: Path, script_repo: Path):
    # Avoid any raw dataset copies or config files in either repo.
    if path.is_relative_to(repo.resolve()) or path.is_relative_to(script_repo.resolve()):
        raise FreezeError("training output must be outside Git repositories")


def prepare(
    *, repo: Path, snapshot: Path, experiment_id: str,
    ocr_weights: Path, yolo_weights: Path,
    output_dir: Path, script_repo: Path | None = None,
) -> dict:
    repo = repo.resolve()
    snapshot = snapshot.resolve()
    output_dir = output_dir.resolve()
    script_repo = (script_repo or Path(__file__).resolve().parents[2]).resolve()
    if not EXPERIMENT_RE.fullmatch(experiment_id):
        raise FreezeError("experiment_id must contain only [A-Za-z0-9_.-]")
    is_private_path(output_dir, repo, script_repo)
    if not snapshot.is_relative_to(output_dir.parent.parent):
        # The validated release is intended to stay in the same private root,
        # not /workspace/dateloop or the smoke checkout.
        raise FreezeError("frozen dataset must be in the private training root")
    is_private_path(snapshot, repo, script_repo)
    if output_dir.exists():
        # Never silently change a frozen experiment.
        raise FileExistsError("training config output already exists")
    if not repo.is_dir() or not (repo / "scripts/model_evolution/run_yolo.py").is_file():
        raise FreezeError("original model training repository unavailable")
    if not (repo / "scripts/model_evolution/run_ocr.py").is_file():
        raise FreezeError("OCR training entrypoint unavailable")
    source = repo / "third_party/PaddleOCR"
    if not source.is_dir():
        raise FreezeError("pinned PaddleOCR source checkout missing")
    try:
        source_commit = subprocess.check_output(
            ["git", "-C", str(source), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise FreezeError("pinned PaddleOCR source cannot be validated") from e
    if source_commit != PINNED_OCR_COMMIT:
        raise FreezeError("PaddleOCR source SHA differs from V0 pin")

    gate = load_json(snapshot / "gate1_verified.json")
    dataset_id = gate.get("dataset_id")
    if not isinstance(dataset_id, str) or not DATASET_RE.fullmatch(dataset_id):
        raise FreezeError("invalid frozen dataset ID")
    if snapshot.name != dataset_id:
        raise FreezeError("snapshot root differs from Gate 1 dataset ID")
    if gate.get("schema_version") != "b-gate1-readonly-v1":
        raise FreezeError("receipt schema unsupported")
    if gate.get("status") != "passed" or gate.get("formal_train_allowed") is not True:
        raise FreezeError("B Gate 1 has not authorized training")
    if gate.get("locked_test_image_reads") != 0 or gate.get("locked_test_annotation_reads") != 0:
        raise FreezeError("locked_test was accessed")
    if not isinstance(gate.get("train_images"), int) or gate["train_images"] <= 0:
        raise FreezeError("Gate 1 train count invalid")
    if not isinstance(gate.get("val_images"), int) or gate["val_images"] <= 0:
        raise FreezeError("Gate 1 validation count invalid")
    if gate.get("downloaded", 0) + gate.get("reused_verified", 0) != gate.get("selected_objects"):
        raise FreezeError("Gate 1 selected object count differs from verified objects")

    handoff = load_json(snapshot.parent.parent / "v0_gate1_handoff.json")
    if handoff.get("dataset_id") != dataset_id:
        raise FreezeError("private handoff dataset ID differs")
    for name, receipt_key, path in (
        ("manifest_sha256", "manifest_sha256", snapshot / "manifest.json"),
        ("inventory_sha256", "inventory_sha256", Path(handoff["inventory_path"])),
    ):
        expected = handoff.get(name, "").removeprefix("sha256:")
        if len(expected) != 64 or sha_file(path) != expected:
            raise FreezeError("A handoff SHA differs from private files")
        if gate.get(receipt_key) != "sha256:" + expected:
            raise FreezeError("B Gate 1 SHA differs from A handoff")
    manifest = load_json(snapshot / "manifest.json")
    if manifest.get("dataset_id") != dataset_id:
        raise FreezeError("verified manifest dataset ID differs")
    splits = {name: sum(r.get("split") == name for r in manifest.get("rows", []))
              for name in ("train", "val", "locked_test")}
    if splits["train"] != gate["train_images"] or splits["val"] != gate["val_images"]:
        raise FreezeError("manifest train/val count changed")
    if splits["locked_test"] != gate.get("locked_test_membership_count"):
        raise FreezeError("locked_test membership changed")

    yolo_yaml = snapshot / "training/yolo_trainval.yaml"
    yolo_label = load_yaml(yolo_yaml)
    if (yolo_label.get("train") != "images/train"
            or yolo_label.get("val") != "images/val"
            or yolo_label.get("names") != ["date_region"]
            or "test" in yolo_label):
        raise FreezeError("YOLO trainval YAML could include test or different class")
    for p in (snapshot / "ocr/train.txt", snapshot / "ocr/val.txt"):
        if not p.is_file():
            raise FreezeError("OCR train/val list missing")
    for path, expected, label in (
        (yolo_weights, EXPECTED_YOLO_SHA256, "YOLO"),
        (ocr_weights, EXPECTED_OCR_SHA256, "OCR"),
    ):
        if not path.is_file() or sha_file(path) != expected:
            raise FreezeError(label + " initialization weights absent or SHA mismatched")
    yolo_template = load_yaml(repo / "configs/experiments/yolo_v0_draft.yaml")
    ocr_template = load_yaml(repo / "configs/experiments/ocr_v0_draft.yaml")
    if yolo_template.get("status") != "draft" or ocr_template.get("status") != "draft":
        raise FreezeError("upstream draft configuration was unexpectedly modified")
    official_config = source / ocr_template["model"]["source_config"]
    if not official_config.is_file():
        raise FreezeError("pinned official OCR training YAML missing")

    yolo_template.update({"experiment_id": experiment_id, "status": "frozen"})
    yolo_template["dataset"] = {
        "version": dataset_id,
        "manifest": str(snapshot / "manifest.json"),
        "yolo_yaml": str(yolo_yaml),
    }
    yolo_template["model"]["initial_weights"] = str(yolo_weights.resolve())
    ocr_template.update({"experiment_id": experiment_id, "status": "frozen"})
    ocr_template["dataset"] = {
        "version": dataset_id,
        "manifest": str(snapshot / "manifest.json"),
        "data_dir": str(snapshot / "ocr"),
        "train_list": str(snapshot / "ocr/train.txt"),
        "val_list": str(snapshot / "ocr/val.txt"),
    }
    ocr_template["model"]["pretrained_weights"] = str(ocr_weights.resolve())

    # Write only AFTER all validation has passed. Do not touch the original
    # drafts, Git, existing training outputs or source dataset.
    output_dir.mkdir(parents=True, exist_ok=False)
    yolo_config = output_dir / "yolo_v0_frozen.yaml"
    ocr_config = output_dir / "ocr_v0_frozen.yaml"
    for path, cfg in ((yolo_config, yolo_template), (ocr_config, ocr_template)):
        with path.open("x", encoding="utf-8") as out:
            yaml.safe_dump(cfg, out, allow_unicode=True, sort_keys=False)
    record = {
        "schema_version": "b-formal-v0-training-freeze-v1",
        "experiment_id": experiment_id,
        "dataset_id": dataset_id,
        "manifest_sha256": gate["manifest_sha256"],
        "inventory_sha256": gate["inventory_sha256"],
        "gate1_receipt_sha256": "sha256:" + sha_file(snapshot / "gate1_verified.json"),
        "source_commit": source_commit,
        "yolo_initial_sha256": EXPECTED_YOLO_SHA256,
        "ocr_initial_sha256": EXPECTED_OCR_SHA256,
        "yolo_config_sha256": sha_file(yolo_config),
        "ocr_config_sha256": sha_file(ocr_config),
        "yolo_config": str(yolo_config),
        "ocr_config": str(ocr_config),
        "status": "prepared_not_trained",
        "c_gate2_approval": False,
    }
    with (output_dir / "freeze_record.json").open("x", encoding="utf-8") as out:
        json.dump(record, out, indent=2, ensure_ascii=False)
        out.write("\n")
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path("/workspace/dateloop"))
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--yolo-weights", type=Path,
                        default=Path("/workspace/dateloop/yolov8n.pt"))
    parser.add_argument("--ocr-weights", type=Path,
                        default=Path("/workspace/private_dateloop/model_pretrain/PP-OCRv5_mobile_rec_pretrained.pdparams"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        record = prepare(
            repo=args.repo, snapshot=args.snapshot,
            experiment_id=args.experiment_id,
            yolo_weights=args.yolo_weights, ocr_weights=args.ocr_weights,
            output_dir=args.out,
        )
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as e:
        print("B FORMAL TRAIN CONFIG: FAILED", type(e).__name__, str(e))
        return 1
    print(json.dumps(record, ensure_ascii=False, indent=2))
    print("B FORMAL TRAIN CONFIG: FROZEN (training not yet started)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
