"""Read-only inventory for B's V0 training assets; not a V0 release gate.

This script records existing weights, model configs and installed environment
versions. It does not train, modify configs, read MinIO credentials, or inspect
locked_test. Its report is not evidence that A/C have frozen the dataset.
"""
import argparse
import hashlib
import importlib.metadata
import json
import re
import subprocess
from pathlib import Path

import yaml

PINNED_OCR_SOURCE = "b03f46425e8ff4442b268ce449e3eef758146cd4"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DEPENDENCIES = {
    "yolo": ("torch", "ultralytics", "PyYAML"),
    "ocr": ("paddlepaddle-gpu", "paddleocr", "PyYAML"),
}


def digest(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def required_file(path):
    path = Path(path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def read_yaml(path):
    record = yaml.safe_load(required_file(path).read_text(encoding="utf-8"))
    if not isinstance(record, dict):
        raise ValueError("YAML must be a mapping")
    return record


def git_output(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def inventory_config(config):
    dataset = config.get("dataset", {})
    if dataset is None:
        dataset = {}
    if not isinstance(dataset, dict):
        raise ValueError("dataset config must be a mapping")
    missing = []
    if config.get("status") != "frozen":
        missing.append("experiment_protocol_not_frozen")
    if not dataset.get("version"):
        missing.append("dataset_version_not_assigned")
    for field in ("manifest",):
        if not dataset.get(field):
            missing.append("dataset_" + field + "_not_assigned")
    return missing


def env_versions(interpreter, deps):
    # Preserve the virtualenv path: resolving a bin/python symlink escapes the
    # venv and reports global package versions rather than installed venv ones.
    interpreter = Path(interpreter).expanduser().absolute()
    if not interpreter.is_file():
        raise FileNotFoundError(interpreter)
    source = ("import importlib.metadata, json; "
              "names=" + repr(list(deps)) + "; "
              "result={}; "
              "\nfor n in names:\n"
              " try: result[n]=importlib.metadata.version(n)\n"
              " except importlib.metadata.PackageNotFoundError: result[n]=None\n"
              "print(json.dumps(result))")
    result = subprocess.run([str(interpreter), "-c", source], capture_output=True,
                            text=True, check=True)
    return json.loads(result.stdout)


def build_report(repo, ocr_weights, expected_ocr_sha):
    repo = Path(repo).resolve()
    if not SHA256_RE.fullmatch(expected_ocr_sha):
        raise ValueError("expected OCR SHA-256 must be a lowercase 64-hex digest")
    yolo_config_path = required_file(repo / "configs/experiments/yolo_v0_draft.yaml")
    ocr_config_path = required_file(repo / "configs/experiments/ocr_v0_draft.yaml")
    yolo_cfg = read_yaml(yolo_config_path)
    ocr_cfg = read_yaml(ocr_config_path)
    init_weight_name = (yolo_cfg.get("model") or {}).get("initial_weights")
    if not isinstance(init_weight_name, str) or not init_weight_name:
        raise ValueError("missing YOLO initial weights in config")
    yolo_weights = required_file(repo / init_weight_name)
    ocr_weights = required_file(ocr_weights)
    actual_ocr_sha = digest(ocr_weights)
    if actual_ocr_sha != expected_ocr_sha:
        raise ValueError("OCR weights digest does not match previously recorded value")

    source = repo / "third_party/PaddleOCR"
    source_commit = git_output(source, "rev-parse", "HEAD")
    if source_commit != PINNED_OCR_SOURCE:
        raise ValueError("PaddleOCR source commit differs from pinned revision")
    official_cfg_relative = (ocr_cfg.get("model") or {}).get("source_config")
    if not isinstance(official_cfg_relative, str) or not official_cfg_relative:
        raise ValueError("missing OCR source training config")
    official_config_path = required_file(source / official_cfg_relative)
    official_cfg = read_yaml(official_config_path)
    char_dict_name = (official_cfg.get("Global") or {}).get("character_dict_path")
    if not isinstance(char_dict_name, str) or not char_dict_name:
        raise ValueError("official OCR config has no character dictionary")
    dictionary = required_file(source / char_dict_name)
    code_paths = {
        "yolo_runner": repo / "scripts/model_evolution/run_yolo.py",
        "ocr_runner": repo / "scripts/model_evolution/run_ocr.py",
        "ocr_inference": repo / "scripts/model_evolution/predict_ocr.py",
    }
    for path in code_paths.values():
        required_file(path)
    version_record = {
        task: env_versions(repo / f".venv-{task}/bin/python", dependencies)
        for task, dependencies in DEPENDENCIES.items()
    }

    yolo_pending = inventory_config(yolo_cfg)
    ocr_pending = inventory_config(ocr_cfg)
    for key in ("yolo_yaml",):
        if not (yolo_cfg.get("dataset") or {}).get(key):
            yolo_pending.append("dataset_" + key + "_not_assigned")
    for key in ("train_list", "val_list", "data_dir"):
        if not (ocr_cfg.get("dataset") or {}).get(key):
            ocr_pending.append("dataset_" + key + "_not_assigned")
    if not (ocr_cfg.get("model") or {}).get("pretrained_weights"):
        ocr_pending.append("formal_config_pretrained_weights_not_assigned")

    return {
        "schema_version": "b-v0-asset-inventory-v1",
        "report_kind": "read_only_asset_snapshot",
        "formal_v0_ready": False,
        "dataset_frozen": False,
        "training_started": False,
        "note": "Asset inventory only; real A/C release validation and locked_test freeze remain external gates.",
        "model_source": {
            "b_code_commit": git_output(repo, "rev-parse", "HEAD"),
            "b_checkout_dirty": bool(git_output(repo, "status", "--porcelain")),
            "paddleocr_source_commit": source_commit,
        },
        "assets": {
            "yolo_initial_weights": {"path": str(yolo_weights), "sha256": digest(yolo_weights),
                                     "bytes": yolo_weights.stat().st_size},
            "ocr_initial_weights": {"path": str(ocr_weights), "sha256": actual_ocr_sha,
                                    "bytes": ocr_weights.stat().st_size},
            "ocr_official_training_config": {"path": str(official_config_path), "sha256": digest(official_config_path)},
            "ocr_character_dictionary": {"path": str(dictionary), "sha256": digest(dictionary)},
            "yolo_v0_draft": {"path": str(yolo_config_path), "sha256": digest(yolo_config_path)},
            "ocr_v0_draft": {"path": str(ocr_config_path), "sha256": digest(ocr_config_path)},
            **{name: {"path": str(p), "sha256": digest(p)} for name, p in code_paths.items()},
        },
        "environment_versions": version_record,
        "remaining_gates": {
            "yolo_config": yolo_pending,
            "ocr_config": ocr_pending,
            "external": ["A_manual_ground_truth_acceptance", "A_group_safe_split_and_locked_test_freeze",
                         "A_frozen_dataset_id_and_manifest",
                         "C_actual_published_object_strict_GET_SHA"],
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--ocr-weights", type=Path, required=True)
    p.add_argument("--expected-ocr-sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    out = args.out.expanduser().resolve()
    repo = args.repo.resolve()
    if out.is_relative_to(repo):
        raise ValueError("inventory must be stored OUTSIDE the Git repository")
    if out.exists():
        raise FileExistsError("refusing to overwrite an existing report")
    report = build_report(repo, args.ocr_weights, args.expected_ocr_sha256)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print("===== B V0 ASSET INVENTORY =====")
    for label, item in report["assets"].items():
        print(f"{label}: {item['sha256']}")
    for label, pending in report["remaining_gates"].items():
        print(f"{label} pending: {len(pending)}")
    print("PREFLIGHT: PENDING (formal dataset not frozen)")
    print("Report:", out)
    print("ASSET INVENTORY: PASS")


if __name__ == "__main__":
    main()
