"""One-shot, authorization-gated locked_test YOLO -> predicted crop -> PaddleOCR E2E.

No locked_test object is opened during preflight. No download or test-object
access is implemented here: A must stage a separately authorized private snapshot.
Run detect in the YOLO venv, then recognize in the PaddleOCR venv. Failure consumes
the one-time claim; never automatically retry or reuse locked_test for tuning.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

try:
    from .eval_real_v0_two_venvs import (
        sha_file, match_boxes, reviewed_targets, frozen_val_rows, E2EError,
        IOU_THRESHOLD, DETECT_CONFIDENCE, DETECT_IMGSZ, SOURCE_COMMIT,
    )
    from .real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from .reference_pipeline import (crop_xyxy, PIPELINE_VERSION,
        CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)
except ImportError:
    from eval_real_v0_two_venvs import (
        sha_file, match_boxes, reviewed_targets, frozen_val_rows, E2EError,
        IOU_THRESHOLD, DETECT_CONFIDENCE, DETECT_IMGSZ, SOURCE_COMMIT,
    )
    from real_backends import UltralyticsDateDetector, PaddleOcrCheckpointRecognizer
    from reference_pipeline import (crop_xyxy, PIPELINE_VERSION,
        CROP_PREPROCESS_VERSION, RAW_OCR_POSTPROCESS_VERSION)

# Values independently verified from A's frozen V0 handoff and B's V1 metadata.
DATASET_ID = "ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
MANIFEST_SHA = "0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602"
LOCK_LIST_SHA = "0d1eb050b299376e565fe8a93140dbe8ade01453708119fe001e598778168189"
TRAIN_ID = "v1-offline-r01-active-from-ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8"
TRAIN_SHA = "2176dd69249a43150e753008b4a1ec00a23fabffd41e504e533e6f5ef24ffa2e"
YOLO_SHA = "d2251653d5b1350e708c6316af3166045b16ca7d4dc5978f0b2c5145c060a9f9"
OCR_SHA = "7b84aecb00654070ef1f072d24f1434b10ed83d1e20e036b3db004efab70badc"
OCR_CFG_SHA = "9364b3f300b64368631009ce848e839089125ca6aa3430fbb716672e34ed507f"
YOLO_META_SHA = "eeeb6012bb03e4afed9b73cc44e897193a2765da5d661989fd6371f73b262833"
OCR_META_SHA = "4111410215524af2fed4e352215f41735dc8ba9c739d31949dfd1224ea6aef19"
IMAGE_COUNT = GROUP_COUNT = 177
GT_REGION_COUNT = 195
PRIVATE_ROOT = Path("/workspace/private_dateloop")
AUTH_SCHEMA = "dateloop-final-test-once-approval-v2"
STATE_SCHEMA = "dateloop-final-test-once-audit-v2"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_dict(path: Path) -> dict:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise E2EError("expected JSON object")
    return obj


def private_path(path: Path, prefix: Path) -> Path:
    path, prefix = path.resolve(), prefix.resolve()
    if not path.is_relative_to(prefix) or path == prefix:
        raise E2EError("private final-test path outside controlled area")
    return path


CODE_PATHS = (
    "scripts/model_evolution/eval_locked_test_once.py",
    "scripts/model_evolution/eval_real_v0_two_venvs.py",
    "scripts/model_evolution/real_backends.py",
    "scripts/model_evolution/reference_pipeline.py",
)


def digest_json(value: dict) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return digest(payload)


def code_identity() -> dict:
    """Bind evaluator/backend/pipeline source to one clean immutable commit."""
    root = Path(__file__).resolve().parents[2]
    commit = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
    ).strip()
    dirty = subprocess.check_output(
        ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
        text=True,
    ).strip()
    if dirty:
        raise E2EError("tracked working tree is dirty; use the exact reviewed commit")
    hashes = {}
    for relative in CODE_PATHS:
        source = root / relative
        if not source.is_file():
            raise E2EError("required evaluator source missing: " + relative)
        hashes[relative] = sha_file(source)
    return {"git_commit_sha": commit, "code_file_sha256": hashes}


def auth_fields(ocr_dictionary_sha256: str, runtime_environment_sha256: str) -> dict:
    for label, value in (
        ("OCR dictionary", ocr_dictionary_sha256),
        ("runtime environment", runtime_environment_sha256),
    ):
        if (not isinstance(value, str) or len(value) != 64
                or not all(c in "0123456789abcdef" for c in value)):
            raise E2EError(label + " SHA-256 must be independently frozen")
    return {
        "schema_version": AUTH_SCHEMA,
        "status": "approved",
        "authorized_by": "RyeYen",
        "scope": "one_locked_test_e2e_run",
        "dataset_id": DATASET_ID,
        "manifest_sha256": MANIFEST_SHA,
        "locked_test_list_sha256": LOCK_LIST_SHA,
        "yolo_weights_sha256": YOLO_SHA,
        "ocr_weights_sha256": OCR_SHA,
        "ocr_config_sha256": OCR_CFG_SHA,
        "yolo_metadata_sha256": YOLO_META_SHA,
        "ocr_metadata_sha256": OCR_META_SHA,
        "runner_sha256": sha_file(Path(__file__)),
        "code_identity": code_identity(),
        "ocr_dictionary_sha256": ocr_dictionary_sha256,
        "runtime_environment_sha256": runtime_environment_sha256,
        "expected_images": IMAGE_COUNT,
        "expected_groups": GROUP_COUNT,
        "expected_regions": GT_REGION_COUNT,
        "iou_threshold": IOU_THRESHOLD,
        "det_confidence": DETECT_CONFIDENCE,
        "imgsz": DETECT_IMGSZ,
        "crop_padding": 0,
        "pipeline_version": PIPELINE_VERSION,
    }


def validated_approval(path: Path, independent_hash: str,
                       dictionary_sha256: str, runtime_sha256: str) -> dict:
    if len(independent_hash) != 64 or not all(c in "0123456789abcdef" for c in independent_hash):
        raise E2EError("an independently supplied approval SHA-256 is mandatory")
    if sha_file(path) != independent_hash:
        raise E2EError("A approval SHA-256 mismatch")
    obj = read_dict(path)
    expected = auth_fields(dictionary_sha256, runtime_sha256)
    if obj != expected:
        raise E2EError("A authorization scope/code/dependency/runtime/candidate mismatch")
    return obj



def require_read_only(path: Path, role: str) -> None:
    if path.is_symlink() or not path.is_file():
        raise E2EError(role + " must be a regular non-symlink file")
    if path.stat().st_mode & 0o222:
        raise E2EError(role + " is writable; controlled snapshot must be read-only")


def frozen_test_rows(snapshot: Path) -> list[dict]:
    manifest_path = snapshot / "manifest.json"
    locked_list_path = snapshot / "locked_test_list.json"
    require_read_only(manifest_path, "frozen manifest")
    require_read_only(locked_list_path, "frozen locked_test list")
    if sha_file(manifest_path) != MANIFEST_SHA:
        raise E2EError("frozen dataset manifest SHA mismatch")
    if sha_file(locked_list_path) != LOCK_LIST_SHA:
        raise E2EError("frozen locked_test membership SHA mismatch")
    manifest = read_dict(snapshot / "manifest.json")
    membership = read_dict(snapshot / "locked_test_list.json")
    if manifest.get("dataset_id") != DATASET_ID or membership.get("dataset_id") != DATASET_ID:
        raise E2EError("frozen dataset identity mismatch")
    all_rows = manifest.get("rows")
    listed = membership.get("rows")
    if not isinstance(all_rows, list) or not isinstance(listed, list):
        raise E2EError("frozen membership list missing")
    test_rows = [r for r in all_rows if r.get("split") == "locked_test"]
    groups = {r.get("group_id") for r in test_rows}
    if (len(test_rows) != IMAGE_COUNT or len(listed) != IMAGE_COUNT
            or len(groups) != GROUP_COUNT or None in groups):
        raise E2EError("frozen image/group count mismatch")
    fields = ("sample_id", "group_id", "image_sha256", "annotation_sha256")
    expected = {r.get("sample_id"): tuple(r.get(k) for k in fields) for r in test_rows}
    actual = {r.get("sample_id"): tuple(r.get(k) for k in fields) for r in listed}
    if (len(expected) != IMAGE_COUNT or len(actual) != IMAGE_COUNT
            or any(None in value for value in expected.values()) or expected != actual):
        raise E2EError("frozen membership differs from manifest")
    other_groups = {r.get("group_id") for r in all_rows if r.get("split") != "locked_test"}
    if groups & other_groups:
        raise E2EError("cross-split group leakage")
    return test_rows


def check_file(path: Path, sha: str, role: str) -> None:
    if not path.is_file() or sha_file(path) != sha:
        raise E2EError(role + " SHA-256 mismatch")


def resolve_ocr_dictionary(config_path: Path, paddleocr_source: Path) -> Path:
    import yaml
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    dictionary_value = (config.get("Global", {}).get("character_dict_path")
                        if isinstance(config, dict) else None)
    if not isinstance(dictionary_value, str) or not dictionary_value:
        raise E2EError("resolved OCR config has no character dictionary")
    raw = Path(dictionary_value).expanduser()
    if not raw.is_absolute():
        raw = paddleocr_source / raw
    if raw.is_symlink():
        raise E2EError("OCR dictionary must not be a symlink")
    dictionary = raw.resolve()
    source = paddleocr_source.resolve()
    if not dictionary.is_relative_to(source) or not dictionary.is_file():
        raise E2EError("OCR dictionary must be a file inside the pinned PaddleOCR source")
    return dictionary


def process_identity() -> dict:
    return {
        "executable": os.path.abspath(sys.executable),
        "prefix": os.path.abspath(sys.prefix),
        "base_prefix": os.path.abspath(sys.base_prefix),
    }


def check_stage_interpreter(args, role: str) -> None:
    launcher = os.path.abspath(os.fspath(getattr(args, role + "_python").expanduser()))
    current = process_identity()
    if (current["executable"] != launcher
            or current["prefix"] != str(Path(launcher).parent.parent)
            or current["prefix"] == current["base_prefix"]):
        raise E2EError(role + " stage must run under its declared virtual environment")


def runtime_environment_receipt(yolo_python: Path, ocr_python: Path) -> dict:
    """Exercise CPU Torch/Ultralytics and the actual Paddle CUDA kernel before test access."""
    yolo_script = "\n".join([
        "import json,sys,torch,ultralytics",
        "x=torch.randn([128,128],device='cpu'); y=torch.matmul(x,x); shape=list(y.numpy().shape)",
        "assert shape == [128,128]",
        "print('DATELOOP_YOLO_RUNTIME='+json.dumps({'python':sys.version.split()[0],"
        "'executable':sys.executable,'prefix':sys.prefix,'base_prefix':sys.base_prefix,"
        "'torch':torch.__version__,'ultralytics':ultralytics.__version__,"
        "'device':'cpu','matmul_shape':shape},sort_keys=True))",
    ])
    ocr_script = "\n".join([
        "import json,sys,paddle",
        "assert paddle.is_compiled_with_cuda(), 'Paddle is not CUDA-enabled'",
        "paddle.set_device('gpu:0')",
        "x=paddle.randn([128,128]); y=paddle.matmul(x,x); shape=list(y.numpy().shape)",
        "assert shape == [128,128] and paddle.get_device() == 'gpu:0'",
        "print('DATELOOP_OCR_RUNTIME='+json.dumps({'python':sys.version.split()[0],"
        "'executable':sys.executable,'prefix':sys.prefix,'base_prefix':sys.base_prefix,"
        "'paddle':paddle.__version__,'cuda_build':True,'device':paddle.get_device(),"
        "'matmul_shape':shape},sort_keys=True))",
    ])

    def probe(interpreter_path: Path, script: str, marker: str, label: str) -> dict:
        # Preserve the venv launcher path: resolving a symlink to the base
        # interpreter bypasses pyvenv.cfg and hides packages installed in the venv.
        interpreter = Path(os.path.abspath(os.fspath(interpreter_path.expanduser())))
        if not interpreter.is_file() or not os.access(interpreter, os.X_OK):
            raise E2EError(label + " Python interpreter is unavailable")
        result = subprocess.run(
            [str(interpreter), "-c", script], capture_output=True, text=True,
            timeout=120, check=False,
        )
        if result.returncode != 0:
            raise E2EError(label + " runtime preflight failed: " + result.stderr[-1200:])
        lines = [line[len(marker):] for line in result.stdout.splitlines()
                 if line.startswith(marker)]
        if len(lines) != 1:
            raise E2EError(label + " runtime preflight returned no unique receipt")
        info = json.loads(lines[0])
        if (info.get("executable") != str(interpreter)
                or info.get("prefix") != str(interpreter.parent.parent)
                or not info.get("base_prefix") or info["base_prefix"] == info["prefix"]):
            raise E2EError(label + " probe did not run in its declared virtual environment")
        if str(interpreter) == os.path.abspath(sys.executable):
            if any(info[k] != v for k, v in process_identity().items()):
                raise E2EError(label + " probe identity differs from the running process")
        packages = subprocess.run(
            [str(interpreter), "-m", "pip", "freeze", "--all"],
            capture_output=True, text=True, timeout=120, check=False,
        )
        if packages.returncode != 0:
            raise E2EError(label + " package inventory failed: " + packages.stderr[-1200:])
        return {
            "interpreter": str(interpreter),
            "interpreter_sha256": sha_file(interpreter),
            "package_inventory_sha256": digest(packages.stdout.encode("utf-8")),
            "probe": info,
        }

    receipt = {
        "schema_version": "dateloop-locked-test-runtime-v2",
        "yolo": probe(yolo_python, yolo_script, "DATELOOP_YOLO_RUNTIME=", "YOLO"),
        "ocr": probe(ocr_python, ocr_script, "DATELOOP_OCR_RUNTIME=", "OCR"),
    }
    if receipt["yolo"]["probe"]["prefix"] == receipt["ocr"]["probe"]["prefix"]:
        raise E2EError("YOLO and OCR must use distinct virtual environments")
    return receipt


def candidate_inputs(args) -> Path:
    for path, expected, role in (
        (args.yolo_weights, YOLO_SHA, "V1 YOLO weights"),
        (args.yolo_metadata, YOLO_META_SHA, "V1 YOLO metadata"),
        (args.ocr_weights, OCR_SHA, "V1 OCR weights"),
        (args.ocr_metadata, OCR_META_SHA, "V1 OCR metadata"),
        (args.ocr_config, OCR_CFG_SHA, "V1 OCR config"),
    ):
        check_file(path, expected, role)
    yolo_meta = read_dict(args.yolo_metadata)
    ocr_meta = read_dict(args.ocr_metadata)
    if (yolo_meta.get("status") != "completed" or ocr_meta.get("status") != "completed"
            or yolo_meta.get("dataset_version") != TRAIN_ID
            or ocr_meta.get("dataset_version") != TRAIN_ID
            or yolo_meta.get("dataset_manifest_sha256") != TRAIN_SHA
            or ocr_meta.get("manifest_sha256") != TRAIN_SHA
            or yolo_meta.get("weights_sha256") != YOLO_SHA
            or ocr_meta.get("best_weights_sha256") != OCR_SHA
            or ocr_meta.get("resolved_config_sha256") != OCR_CFG_SHA
            or ocr_meta.get("paddleocr_source_commit") != SOURCE_COMMIT):
        raise E2EError("V1 Active training provenance mismatch")
    source = args.paddleocr_source.resolve()
    if not source.is_dir():
        raise E2EError("PaddleOCR source missing")
    commit = subprocess.check_output(
        ["git", "-C", str(source), "rev-parse", "HEAD"], text=True
    ).strip()
    if commit != SOURCE_COMMIT:
        raise E2EError("PaddleOCR source commit mismatch")
    dirty = subprocess.check_output(
        ["git", "-C", str(source), "status", "--porcelain", "--untracked-files=all"],
        text=True,
    ).strip()
    if dirty:
        raise E2EError("PaddleOCR source tree is dirty; use the pinned clean checkout")
    return resolve_ocr_dictionary(args.ocr_config, source)


def approval_template(args) -> tuple[dict, dict]:
    dictionary = candidate_inputs(args)
    runtime = runtime_environment_receipt(args.yolo_python, args.ocr_python)
    return auth_fields(sha_file(dictionary), digest_json(runtime)), runtime


def val_image_path(snapshot: Path, row: dict) -> Path:
    base = f"s3://dateloop-data/datasets/{DATASET_ID}/"
    uri = row.get("image_uri")
    prefix = "yolo/images/val/"
    if not isinstance(uri, str) or not uri.startswith(base + prefix):
        raise E2EError("backend smoke may read only frozen VAL image objects")
    relative = uri[len(base):]
    if "\\" in relative or any(part in ("", ".", "..") for part in relative.split("/")):
        raise E2EError("unsafe VAL image object path")
    path = (snapshot / relative).resolve()
    if not path.is_relative_to(snapshot) or not path.is_file():
        raise E2EError("frozen VAL image unavailable")
    if sha_file(path) != row["image_sha256"].removeprefix("sha256:"):
        raise E2EError("frozen VAL image SHA mismatch")
    return path


def stage_val_smoke_detect(args, snapshot: Path, out: Path, rows: list[dict]) -> None:
    if out.exists():
        raise FileExistsError("VAL backend smoke output exists; use a new private run directory")
    out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(out.parent, 0o700)
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    (out / "predicted_crops").mkdir(mode=0o700)
    check_file(args.yolo_weights, YOLO_SHA, "V1 YOLO weights")
    detector = UltralyticsDateDetector(
        args.yolo_weights, device="cpu",
        confidence=DETECT_CONFIDENCE, imgsz=DETECT_IMGSZ,
    )
    selected = None
    scanned = 0
    for row in rows:
        scanned += 1
        image_path = val_image_path(snapshot, row)
        with Image.open(image_path) as image:
            rgb = image.convert("RGB")
        predictions = detector.detect(rgb)
        if predictions:
            entries = []
            for index, prediction in enumerate(predictions):
                crop, rect = crop_xyxy(rgb, prediction["xyxy"], padding=0)
                relative = f"predicted_crops/crop_{index:03d}.png"
                crop.save(out / relative)
                entries.append({
                    "crop": relative,
                    "crop_sha256": sha_file(out / relative),
                    "xyxy": prediction["xyxy"],
                    "crop_xyxy": rect,
                    "confidence": prediction["confidence"],
                })
            selected = {"sample_id": row["sample_id"], "predictions": entries}
            break
    if selected is None:
        raise E2EError("real YOLO backend produced no predicted VAL crop for OCR smoke")
    report = {
        "schema_version": "dateloop-real-backend-val-smoke-v1",
        "status": "detector_completed",
        "eval_split": "val",
        "dataset_id": DATASET_ID,
        "manifest_sha256": MANIFEST_SHA,
        "code_identity": args.approval_fields["code_identity"],
        "runtime_environment_sha256": args.approval_fields["runtime_environment_sha256"],
        "ocr_dictionary_sha256": args.approval_fields["ocr_dictionary_sha256"],
        "paddleocr_source_commit": SOURCE_COMMIT,
        "yolo_weights_sha256": YOLO_SHA,
        "pipeline_version": PIPELINE_VERSION,
        "iou_threshold": IOU_THRESHOLD,
        "det_confidence": DETECT_CONFIDENCE,
        "imgsz": DETECT_IMGSZ,
        "crop_padding": 0,
        "val_images_scanned": scanned,
        "predicted_regions": len(selected["predictions"]),
        "row": selected,
        "locked_test_object_reads": 0,
    }
    with (out / "val_smoke_detector.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k != "row"}, ensure_ascii=False, indent=2))
    print("REAL YOLO VAL BACKEND SMOKE: PASS")


def stage_val_smoke_recognize(args, out: Path) -> None:
    detector_path = out / "val_smoke_detector.json"
    detector_sha = sha_file(detector_path)
    detector = read_dict(detector_path)
    if (detector.get("status") != "detector_completed"
            or detector.get("eval_split") != "val"
            or detector.get("dataset_id") != DATASET_ID
            or detector.get("manifest_sha256") != MANIFEST_SHA
            or detector.get("locked_test_object_reads") != 0
            or detector.get("yolo_weights_sha256") != YOLO_SHA
            or detector.get("ocr_dictionary_sha256") != args.approval_fields["ocr_dictionary_sha256"]
            or detector.get("paddleocr_source_commit") != SOURCE_COMMIT
            or detector.get("code_identity") != args.approval_fields["code_identity"]
            or detector.get("runtime_environment_sha256") != args.approval_fields["runtime_environment_sha256"]):
        raise E2EError("VAL backend smoke detector receipt invalid")
    check_file(args.ocr_weights, OCR_SHA, "V1 OCR weights")
    check_file(args.ocr_config, OCR_CFG_SHA, "V1 OCR config")
    check_file(args.ocr_dictionary, args.approval_fields["ocr_dictionary_sha256"], "OCR dictionary")
    ocr = PaddleOcrCheckpointRecognizer(
        args.ocr_weights, config=args.ocr_config,
        dictionary=args.ocr_dictionary, paddleocr_source=args.paddleocr_source,
        device="cuda:0",
    )
    results = []
    for prediction in detector["row"]["predictions"]:
        relative = Path(prediction["crop"])
        crop_path = (out / relative).resolve()
        if (relative.is_absolute() or not crop_path.is_relative_to(out / "predicted_crops")
                or not crop_path.is_file()
                or sha_file(crop_path) != prediction["crop_sha256"]):
            raise E2EError("VAL smoke predicted crop is missing or mutated")
        with Image.open(crop_path) as crop:
            text, confidence = ocr.recognize(crop.convert("RGB"))
        results.append({
            "crop_sha256": prediction["crop_sha256"],
            "raw_text": text,
            "ocr_confidence": confidence,
        })
    if len(results) != detector.get("predicted_regions"):
        raise E2EError("VAL smoke detector/OCR crop counts differ")
    if not results:
        raise E2EError("VAL smoke did not exercise the real OCR backend")
    report = {
        "schema_version": "dateloop-real-backend-val-smoke-report-v1",
        "status": "passed",
        "eval_split": "val",
        "dataset_id": DATASET_ID,
        "manifest_sha256": MANIFEST_SHA,
        "detector_stage_sha256": detector_sha,
        "code_identity": args.approval_fields["code_identity"],
        "runtime_environment_sha256": args.approval_fields["runtime_environment_sha256"],
        "yolo_weights_sha256": YOLO_SHA,
        "ocr_weights_sha256": OCR_SHA,
        "ocr_dictionary_sha256": args.approval_fields["ocr_dictionary_sha256"],
        "predicted_crops_recognized": len(results),
        "results": results,
        "locked_test_object_reads": 0,
        "note": "Real YOLO CPU predictions were cropped and passed to real PaddleOCR GPU. VAL smoke only; no locked_test access or accuracy claim.",
    }
    with (out / "val_backend_smoke_report.json").open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, ensure_ascii=False, indent=2))
    print("REAL YOLO -> PREDICTED CROP -> PADDLE OCR VAL SMOKE: PASS")


def preflight(args) -> tuple[Path, Path, list[dict], str]:
    private = PRIVATE_ROOT.resolve()
    snapshot = private_path(args.snapshot, private / "final_locked_test")
    output = private_path(args.out, private / "evaluations")
    private_path(args.approval, private / "final_test_authorizations")
    dictionary = candidate_inputs(args)
    approval_doc = read_dict(args.approval)
    runtime_sha = approval_doc.get("runtime_environment_sha256")
    approval = validated_approval(
        args.approval, args.expected_approval_sha256,
        sha_file(dictionary), runtime_sha,
    )
    # Runtime is checked before any locked object read. Recognition claims first,
    # then rechecks so a late GPU failure permanently consumes the recognition stage.
    if args.stage != "recognize":
        runtime = runtime_environment_receipt(args.yolo_python, args.ocr_python)
        if digest_json(runtime) != approval["runtime_environment_sha256"]:
            raise E2EError("YOLO/OCR runtime environment differs from A-approved receipt")
    rows = frozen_test_rows(snapshot)  # METADATA ONLY, no image/GT object reads
    if args.stage in ("preflight", "detect"):
        check_snapshot_metadata(snapshot, rows, output)
    args.ocr_dictionary = dictionary
    args.approval_fields = approval
    return snapshot, output, rows, args.expected_approval_sha256



def save_state(path: Path, state: dict, *, create: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    payload = json.dumps(state, indent=2, sort_keys=True) + "\n"
    if create:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
    else:
        fd, temporary = tempfile.mkstemp(
            prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporary, path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
    directory_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)



def stage_claim(args, output: Path, approval_sha: str) -> tuple[Path, dict]:
    path = PRIVATE_ROOT.resolve() / "final_test_state/locked_test_once.json"
    state = {
        "schema_version": STATE_SCHEMA, "status": "detect_running",
        "dataset_id": DATASET_ID, "approval_sha256": approval_sha,
        "runner_sha256": sha_file(Path(__file__)),
        "code_identity": args.approval_fields["code_identity"],
        "ocr_dictionary_sha256": args.approval_fields["ocr_dictionary_sha256"],
        "runtime_environment_sha256": args.approval_fields["runtime_environment_sha256"],
        "out": str(output), "image_object_reads": 0, "annotation_object_reads": 0,
    }
    save_state(path, state, create=True)  # permanent, unique claim before any test-object read
    return path, state


def count_read(state_path: Path, state: dict, kind: str) -> None:
    name = kind + "_object_reads"
    state[name] += 1  # counts attempted reads, even if an open/read fails
    save_state(state_path, state)


def object_path(snapshot: Path, uri: str, required_prefix: str) -> Path:
    base = f"s3://dateloop-data/datasets/{DATASET_ID}/"
    if not isinstance(uri, str) or not uri.startswith(base + required_prefix):
        raise E2EError("frozen test object URI/prefix mismatch")
    relative = uri[len(base):]
    if "\\" in relative or any(p in ("", ".", "..") for p in relative.split("/")):
        raise E2EError("unsafe locked_test object path")
    path = snapshot
    for part in relative.split("/"):
        path = path / part
        try:
            info = path.lstat()
        except OSError as exc:
            raise E2EError("required locked_test path unavailable") from exc
        if stat.S_ISLNK(info.st_mode):
            raise E2EError("locked_test path must not contain symlinks")
    if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o222:
        raise E2EError("locked_test object must be a read-only regular file")
    if not os.access(path, os.R_OK):
        raise E2EError("locked_test object is not readable by the runner")
    return path


def check_snapshot_metadata(snapshot: Path, rows: list, output: Path) -> dict:
    """Check all paths before a claim. Never open or hash an image or annotation."""
    state = PRIVATE_ROOT.resolve() / "final_test_state"
    for path in (state / "locked_test_once.json", state / "locked_test_recognize_once.claim", output):
        if path.exists() or path.is_symlink():
            raise E2EError("one-time claim or output already exists")
    seen = set()
    parents = {snapshot, snapshot.parent}
    counts = {"image": 0, "annotation": 0}
    for row in rows:
        for kind, prefix, limit in (
            ("image", "yolo/images/locked_test/", 50_000_000),
            ("annotation", "annotations/", 10_000_000),
        ):
            path = object_path(snapshot, row[kind + "_uri"], prefix)
            info = path.lstat()
            if path in seen or not 0 < info.st_size <= limit:
                raise E2EError("duplicate or invalid locked_test object metadata")
            seen.add(path)
            parents.update(p for p in path.parents if p.is_relative_to(snapshot))
            counts[kind] += 1
    for directory in parents:
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o222:
            raise E2EError("locked_test directory must be a non-symlink read-only directory")
        if os.access(directory, os.W_OK):
            raise E2EError("runner has write access to the locked_test directory")
    if counts != {"image": IMAGE_COUNT, "annotation": IMAGE_COUNT}:
        raise E2EError("locked_test object count mismatch")
    return {
        "status": "passed", "dataset_id": DATASET_ID,
        "manifest_sha256": MANIFEST_SHA, "locked_test_list_sha256": LOCK_LIST_SHA,
        "read_only_images": counts["image"], "read_only_annotations": counts["annotation"],
        "read_only_directories": len(parents),
        "image_object_reads": 0, "annotation_object_reads": 0, "claims_present": False,
    }


def read_object(path: Path, state_path: Path, state: dict, kind: str, limit: int) -> bytes:
    count_read(state_path, state, kind)
    if path.stat().st_size > limit:
        raise E2EError("locked_test object exceeds limit")
    return path.read_bytes()


def stage_detect(args, snapshot: Path, out: Path, rows: list, approval_sha: str) -> None:
    if out.exists():
        raise FileExistsError("final test output exists")
    state_path, state = stage_claim(args, out, approval_sha)
    try:
        out.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(out.parent, 0o700)
        out.mkdir(parents=True, exist_ok=False, mode=0o700)
        (out / "predicted_crops").mkdir(mode=0o700)
        check_file(args.yolo_weights, YOLO_SHA, "V1 YOLO weights")
        detector = UltralyticsDateDetector(args.yolo_weights, device="cpu",
            confidence=DETECT_CONFIDENCE, imgsz=DETECT_IMGSZ)
        records = []
        regions = predicted = matched = 0
        for index, row in enumerate(rows):
            image_path = object_path(snapshot, row["image_uri"], "yolo/images/locked_test/")
            annot_path = object_path(snapshot, row["annotation_uri"], "annotations/")
            image_bytes = read_object(image_path, state_path, state, "image", 50_000_000)
            if digest(image_bytes) != row["image_sha256"].removeprefix("sha256:"):
                raise E2EError("locked_test image SHA mismatch")
            ann_bytes = read_object(annot_path, state_path, state, "annotation", 10_000_000)
            ann = json.loads(ann_bytes)
            canonical = {k: ann.get(k) for k in ("sample_id", "boxes", "ocr", "label_config_version")}
            canonical_bytes = json.dumps(canonical, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False).encode("utf-8")
            if (ann.get("annotation_id") != row.get("annotation_id")
                    or ann.get("annotation_sha256") != row["annotation_sha256"]
                    or digest(canonical_bytes) != row["annotation_sha256"].removeprefix("sha256:")):
                raise E2EError("locked_test canonical annotation SHA mismatch")
            gt_boxes, gt_text = reviewed_targets(ann, row["sample_id"])
            with Image.open(io.BytesIO(image_bytes)) as src:
                rgb = src.convert("RGB")
            detections = detector.detect(rgb)
            assignments = match_boxes(detections, gt_boxes, IOU_THRESHOLD)
            entries = []
            for j, (prediction, assignment) in enumerate(zip(detections, assignments)):
                crop, box = crop_xyxy(rgb, prediction["xyxy"], padding=0)
                rel = f"predicted_crops/crop_{index:04d}_{j:03d}.png"
                crop.save(out / rel)
                entries.append({
                    "crop": rel, "crop_sha256": sha_file(out / rel),
                    "box_index": j, "xyxy": prediction["xyxy"],
                    "crop_xyxy": box, "det_confidence": prediction["confidence"],
                    "gt_box_index": assignment["gt_box_index"] if assignment else None,
                    "iou": assignment["iou"] if assignment else None,
                    "gt_text": gt_text[assignment["gt_box_index"]] if assignment else None,
                })
            regions += len(gt_boxes)
            predicted += len(detections)
            matched += sum(x is not None for x in assignments)
            records.append({"sample_id": row["sample_id"], "gt_count": len(gt_boxes),
                "predictions": entries})
        if (regions != GT_REGION_COUNT
                or state["image_object_reads"] != IMAGE_COUNT
                or state["annotation_object_reads"] != IMAGE_COUNT):
            raise E2EError("locked_test image/annotation/GT read counts differ from frozen contract")
        report = {
            "schema_version": "dateloop-locked-test-detector-v1", "status": "detector_completed",
            "eval_split": "locked_test", "dataset_id": DATASET_ID,
            "manifest_sha256": MANIFEST_SHA,
            "locked_test_list_sha256": LOCK_LIST_SHA,
            "approval_sha256": approval_sha,
            "yolo_weights_sha256": YOLO_SHA,
            "yolo_metadata_sha256": YOLO_META_SHA,
            "ocr_weights_sha256": OCR_SHA,
            "ocr_metadata_sha256": OCR_META_SHA,
            "ocr_config_sha256": OCR_CFG_SHA,
            "paddleocr_source_commit": SOURCE_COMMIT,
            "runner_sha256": state["runner_sha256"],
            "code_identity": args.approval_fields["code_identity"],
            "ocr_dictionary_sha256": args.approval_fields["ocr_dictionary_sha256"],
            "runtime_environment_sha256": args.approval_fields["runtime_environment_sha256"],
            "test_images": len(rows), "gt_regions": regions,
            "predicted_regions": predicted, "matched_regions": matched,
            "iou_threshold": IOU_THRESHOLD, "det_confidence": DETECT_CONFIDENCE,
            "imgsz": DETECT_IMGSZ, "crop_padding": 0,
            "pipeline_version": PIPELINE_VERSION,
            "preprocess_version": CROP_PREPROCESS_VERSION,
            "postprocess_version": RAW_OCR_POSTPROCESS_VERSION,
            "rows": records,
        }
        with (out / "detector_stage.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
        state["detector_stage_sha256"] = sha_file(out / "detector_stage.json")
        state["status"] = "detector_completed"
        save_state(state_path, state)
        print("LOCKED TEST DETECTOR: PASS (authorized one-time run)")
    except BaseException:
        state["status"] = "failed"
        save_state(state_path, state)
        raise


def stage_recognize(args, out: Path, approval_sha: str) -> None:
    state_path = PRIVATE_ROOT.resolve() / "final_test_state/locked_test_once.json"
    claim_path = PRIVATE_ROOT.resolve() / "final_test_state/locked_test_recognize_once.claim"
    claim = {
        "schema_version": STATE_SCHEMA,
        "status": "recognize_claimed",
        "approval_sha256": approval_sha,
        "runner_sha256": sha_file(Path(__file__)),
    }
    # O_EXCL is the non-reentrant claim; it remains after success or failure.
    save_state(claim_path, claim, create=True)
    state = None
    try:
        state = read_dict(state_path)
        if (state.get("status") != "detector_completed"
                or state.get("out") != str(out)
                or state.get("approval_sha256") != approval_sha
                or state.get("runner_sha256") != sha_file(Path(__file__))
                or state.get("code_identity") != args.approval_fields["code_identity"]
                or state.get("ocr_dictionary_sha256") != args.approval_fields["ocr_dictionary_sha256"]
                or state.get("runtime_environment_sha256") != args.approval_fields["runtime_environment_sha256"]):
            raise E2EError("no valid one-time detector claim; resume/retry forbidden")

        runtime = runtime_environment_receipt(args.yolo_python, args.ocr_python)
        if digest_json(runtime) != args.approval_fields["runtime_environment_sha256"]:
            raise E2EError("YOLO/OCR runtime environment differs from A-approved receipt")

        detector_file = out / "detector_stage.json"
        if sha_file(detector_file) != state.get("detector_stage_sha256"):
            raise E2EError("detector stage mutated")
        doc = read_dict(detector_file)
        if (doc.get("status") != "detector_completed"
                or doc.get("eval_split") != "locked_test"
                or doc.get("test_images") != IMAGE_COUNT
                or doc.get("gt_regions") != GT_REGION_COUNT
                or doc.get("iou_threshold") != IOU_THRESHOLD
                or doc.get("det_confidence") != DETECT_CONFIDENCE
                or doc.get("imgsz") != DETECT_IMGSZ
                or doc.get("crop_padding") != 0
                or doc.get("pipeline_version") != PIPELINE_VERSION
                or doc.get("locked_test_list_sha256") != LOCK_LIST_SHA
                or doc.get("yolo_weights_sha256") != YOLO_SHA
                or doc.get("yolo_metadata_sha256") != YOLO_META_SHA
                or doc.get("ocr_weights_sha256") != OCR_SHA
                or doc.get("ocr_metadata_sha256") != OCR_META_SHA
                or doc.get("ocr_config_sha256") != OCR_CFG_SHA
                or doc.get("paddleocr_source_commit") != SOURCE_COMMIT
                or doc.get("code_identity") != args.approval_fields["code_identity"]
                or doc.get("ocr_dictionary_sha256") != args.approval_fields["ocr_dictionary_sha256"]
                or doc.get("runtime_environment_sha256") != args.approval_fields["runtime_environment_sha256"]):
            raise E2EError("detector stage protocol mismatch")
        if (out / "e2e_locked_test_report.json").exists():
            raise FileExistsError("final test report exists; never overwrite")

        state["status"] = "recognize_running"
        save_state(state_path, state)
        dictionary = args.ocr_dictionary
        check_file(args.ocr_weights, OCR_SHA, "V1 OCR weights")
        check_file(args.ocr_config, OCR_CFG_SHA, "V1 OCR config")
        check_file(dictionary, args.approval_fields["ocr_dictionary_sha256"], "OCR dictionary")
        ocr = PaddleOcrCheckpointRecognizer(
            args.ocr_weights, config=args.ocr_config,
            dictionary=dictionary, paddleocr_source=args.paddleocr_source, device="cuda:0"
        )
        matched = correct = predictions = correct_images = 0
        results = []
        for sample in doc["rows"]:
            image_correct = True
            entries = []
            for pred in sample["predictions"]:
                rel = Path(pred["crop"])
                path = (out / rel).resolve()
                if (rel.is_absolute() or not path.is_relative_to(out / "predicted_crops")
                        or not path.is_file() or sha_file(path) != pred["crop_sha256"]):
                    raise E2EError("predicted crop altered/missing")
                with Image.open(path) as crop:
                    text, confidence = ocr.recognize(crop.convert("RGB"))
                gt = pred["gt_text"]
                exact = gt is not None and text == gt
                matched += gt is not None
                correct += exact
                predictions += 1
                image_correct = image_correct and exact
                entries.append({
                    "box_index": pred["box_index"],
                    "gt_box_index": pred["gt_box_index"],
                    "raw_text": text,
                    "ocr_confidence": confidence,
                    "gt_text": gt,
                    "exact": exact,
                })
            # An image is correct only if every GT region was detected and every
            # predicted crop was read exactly; unmatched extra predictions are wrong.
            image_correct = image_correct and sum(
                pred["gt_box_index"] is not None for pred in sample["predictions"]
            ) == sample["gt_count"]
            correct_images += bool(image_correct)
            results.append({
                "sample_id": sample["sample_id"],
                "exact": bool(image_correct),
                "predictions": entries,
            })
        if (matched != doc["matched_regions"] or predictions != doc["predicted_regions"]
                or len(results) != IMAGE_COUNT
                or state["image_object_reads"] != IMAGE_COUNT
                or state["annotation_object_reads"] != IMAGE_COUNT):
            raise E2EError("detector/recognizer/object-read count mismatch")
        report = {
            "schema_version": "dateloop-locked-test-e2e-v1",
            "status": "completed",
            "eval_split": "locked_test",
            "dataset_id": DATASET_ID,
            "manifest_sha256": MANIFEST_SHA,
            "locked_test_list_sha256": LOCK_LIST_SHA,
            "approval_sha256": approval_sha,
            "runner_sha256": state["runner_sha256"],
            "code_identity": args.approval_fields["code_identity"],
            "ocr_dictionary_sha256": args.approval_fields["ocr_dictionary_sha256"],
            "runtime_environment_sha256": args.approval_fields["runtime_environment_sha256"],
            "yolo_weights_sha256": YOLO_SHA,
            "yolo_metadata_sha256": YOLO_META_SHA,
            "ocr_weights_sha256": OCR_SHA,
            "ocr_metadata_sha256": OCR_META_SHA,
            "ocr_config_sha256": OCR_CFG_SHA,
            "paddleocr_source_commit": SOURCE_COMMIT,
            "detector_stage_sha256": state["detector_stage_sha256"],
            "pipeline_version": PIPELINE_VERSION,
            "test_images": len(results),
            "gt_regions": GT_REGION_COUNT,
            "matched_regions": matched,
            "predicted_regions": predictions,
            "raw_exact_matched_regions": correct,
            "detection_box_recall_at_iou50": matched / GT_REGION_COUNT,
            "iou_threshold": IOU_THRESHOLD,
            "det_confidence": DETECT_CONFIDENCE,
            "imgsz": DETECT_IMGSZ,
            "crop_padding": 0,
            "e2e_raw_text_exact_recall_at_iou50": correct / GT_REGION_COUNT,
            "fully_correct_images": correct_images,
            "fully_correct_image_rate": correct_images / len(results),
            "image_object_reads": state["image_object_reads"],
            "annotation_object_reads": state["annotation_object_reads"],
            "note": "GT only scores predicted-box crops; unmatched GT or extra predictions make the image incorrect. No date-parsing score.",
            "rows": results,
        }
        with (out / "e2e_locked_test_report.json").open("x", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
            f.write("\n")
        state["status"] = "completed"
        state["report_sha256"] = sha_file(out / "e2e_locked_test_report.json")
        save_state(state_path, state)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
        print("LOCKED TEST E2E: PASS")
    except BaseException:
        try:
            if state is None:
                state = read_dict(state_path)
            state["status"] = "failed"
            save_state(state_path, state)
        except BaseException:
            pass
        raise




def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("runtime-smoke", "approval-template",
        "val-smoke-detect", "val-smoke-recognize", "snapshot-check", "preflight", "detect", "recognize"),
        required=True)
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--approval", type=Path)
    parser.add_argument("--expected-approval-sha256")
    parser.add_argument("--yolo-weights", type=Path)
    parser.add_argument("--yolo-metadata", type=Path)
    parser.add_argument("--ocr-weights", type=Path)
    parser.add_argument("--ocr-metadata", type=Path)
    parser.add_argument("--ocr-config", type=Path)
    parser.add_argument("--paddleocr-source", type=Path)
    parser.add_argument("--yolo-python", type=Path)
    parser.add_argument("--ocr-python", type=Path)
    args = parser.parse_args(argv)

    if args.stage == "runtime-smoke":
        if args.yolo_python is None or args.ocr_python is None:
            parser.error("runtime-smoke requires --yolo-python and --ocr-python")
        receipt = runtime_environment_receipt(args.yolo_python, args.ocr_python)
        print(json.dumps({"receipt": receipt, "receipt_sha256": digest_json(receipt)},
                         ensure_ascii=False, indent=2))
        return

    if args.stage == "snapshot-check":
        if args.snapshot is None or args.out is None:
            parser.error("snapshot-check requires --snapshot and --out")
        private = PRIVATE_ROOT.resolve()
        snapshot = private_path(args.snapshot, private / "final_locked_test")
        output = private_path(args.out, private / "evaluations")
        receipt = check_snapshot_metadata(snapshot, frozen_test_rows(snapshot), output)
        receipt["code_identity"] = code_identity()
        print(json.dumps(receipt, ensure_ascii=False, indent=2))
        return

    candidate_required = (
        "yolo_weights", "yolo_metadata", "ocr_weights", "ocr_metadata",
        "ocr_config", "paddleocr_source", "yolo_python", "ocr_python",
    )
    missing = [name for name in candidate_required if getattr(args, name) is None]
    if missing:
        parser.error("missing required candidate/runtime arguments: " + ", ".join(missing))

    role = "ocr" if args.stage in ("recognize", "val-smoke-recognize") else "yolo"
    check_stage_interpreter(args, role)

    if args.stage == "approval-template":
        template, runtime = approval_template(args)
        print(json.dumps({
            "approval": template,
            "runtime_receipt": runtime,
            "runtime_receipt_sha256": digest_json(runtime),
        }, ensure_ascii=False, indent=2))
        return

    if args.stage in ("val-smoke-detect", "val-smoke-recognize"):
        if args.snapshot is None or args.out is None:
            parser.error("VAL smoke requires --snapshot and --out")
        snapshot = private_path(args.snapshot, PRIVATE_ROOT.resolve() / "v0_gate1")
        out = private_path(args.out, PRIVATE_ROOT.resolve() / "evaluations")
        dictionary = candidate_inputs(args)
        runtime = runtime_environment_receipt(args.yolo_python, args.ocr_python)
        args.ocr_dictionary = dictionary
        args.approval_fields = {
            "code_identity": code_identity(),
            "ocr_dictionary_sha256": sha_file(dictionary),
            "runtime_environment_sha256": digest_json(runtime),
        }
        if args.stage == "val-smoke-detect":
            _, rows = frozen_val_rows(snapshot)
            stage_val_smoke_detect(args, snapshot, out, rows)
        else:
            stage_val_smoke_recognize(args, out)
        return

    for name in ("snapshot", "out", "approval", "expected_approval_sha256"):
        if getattr(args, name) is None:
            parser.error("--" + name.replace("_", "-") + " is required for this stage")
    snapshot, out, rows, approval_hash = preflight(args)
    if args.stage == "preflight":
        print("LOCKED TEST METADATA/PERMISSION PREFLIGHT: PASS (0 test objects read)")
    elif args.stage == "detect":
        stage_detect(args, snapshot, out, rows, approval_hash)
    else:
        stage_recognize(args, out, approval_hash)




if __name__ == "__main__":
    main()
