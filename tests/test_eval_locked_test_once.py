"""Synthetic-only locked_test gate, runtime, and one-shot audit tests."""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.model_evolution import eval_locked_test_once as once


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixture(tmp_path, monkeypatch):
    private = tmp_path / "private_dateloop"
    monkeypatch.setattr(once, "PRIVATE_ROOT", private)
    monkeypatch.setattr(once, "IMAGE_COUNT", 1)
    monkeypatch.setattr(once, "GROUP_COUNT", 1)
    monkeypatch.setattr(once, "GT_REGION_COUNT", 1)

    snap = private / "final_locked_test" / once.DATASET_ID
    img = snap / "yolo/images/locked_test/test.png"
    img.parent.mkdir(parents=True)
    Image.new("RGB", (60, 60), "white").save(img)
    ann = snap / "annotations/ann_test.json"
    doc = {
        "sample_id": "smp_fake", "annotation_id": "ann_test",
        "review_status": "accepted", "label_config_version": "synthetic-v1",
        "boxes": [{"x1": 9, "y1": 9, "x2": 31, "y2": 31, "label": "date_region"}],
        "ocr": [{"box_index": 0, "raw_text": "2026"}],
    }
    canonical = {k: doc.get(k) for k in ("sample_id", "boxes", "ocr", "label_config_version")}
    ann_sha = hashlib.sha256(json.dumps(canonical, ensure_ascii=False,
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    doc["annotation_sha256"] = "sha256:" + ann_sha
    write_json(ann, doc)
    prefix = f"s3://dateloop-data/datasets/{once.DATASET_ID}/"
    test_row = {
        "sample_id": "smp_fake", "group_id": "g_test", "split": "locked_test",
        "image_uri": prefix + "yolo/images/locked_test/test.png",
        "annotation_uri": prefix + "annotations/ann_test.json",
        "annotation_id": "ann_test", "image_sha256": "sha256:" + sha(img),
        "annotation_sha256": "sha256:" + ann_sha,
    }
    val_row = {"sample_id": "smp_val", "group_id": "g_val", "split": "val"}
    manifest = write_json(snap / "manifest.json", {
        "dataset_id": once.DATASET_ID, "rows": [test_row, val_row]})
    membership = write_json(snap / "locked_test_list.json", {
        "dataset_id": once.DATASET_ID,
        "rows": [{k: test_row[k] for k in (
            "sample_id", "group_id", "image_sha256", "annotation_sha256"
        )}]})
    for frozen in (img, ann, manifest, membership):
        frozen.chmod(0o444)
    # The CI process can run as root, and Windows does not enforce POSIX directory
    # modes. Simulate a read-only mount for the synthetic snapshot directories.
    original_access = once.os.access
    original_lstat = Path.lstat
    def readonly_directory(path):
        return path == snap.parent or path.is_relative_to(snap)
    def fake_access(path, mode):
        if mode == once.os.W_OK and readonly_directory(Path(path)):
            return False
        return original_access(path, mode)
    def fake_lstat(path):
        info = original_lstat(path)
        if readonly_directory(path) and once.stat.S_ISDIR(info.st_mode):
            attrs = list(info)
            attrs[0] &= ~0o222
            return once.os.stat_result(attrs)
        return info
    monkeypatch.setattr(once.os, "access", fake_access)
    monkeypatch.setattr(Path, "lstat", fake_lstat)
    monkeypatch.setattr(once, "MANIFEST_SHA", sha(manifest))
    monkeypatch.setattr(once, "LOCK_LIST_SHA", sha(membership))

    artifact = private / "models"
    artifact.mkdir(parents=True)
    weights_y = artifact / "best.pt"
    weights_o = artifact / "best_accuracy.pdparams"
    config_o = artifact / "resolved_config.yml"
    source = private / "PaddleOCR"
    dictionary = source / "ppocr/utils/ppocr_keys_v1.txt"
    dictionary.parent.mkdir(parents=True)
    dictionary.write_text("synthetic dictionary\n", encoding="utf-8")
    for path, data in [(weights_y, "fake yolo"), (weights_o, "fake paddle")]:
        path.write_text(data)
    config_o.write_text(
        "Global:\n  character_dict_path: " + str(dictionary) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(once, "YOLO_SHA", sha(weights_y))
    monkeypatch.setattr(once, "OCR_SHA", sha(weights_o))
    monkeypatch.setattr(once, "OCR_CFG_SHA", sha(config_o))

    meta_y = write_json(artifact / "yolo.json", {
        "status": "completed", "dataset_version": once.TRAIN_ID,
        "dataset_manifest_sha256": once.TRAIN_SHA,
        "mode": "train", "split": "val", "weights_sha256": sha(weights_y)})
    meta_o = write_json(artifact / "ocr.json", {
        "status": "completed", "dataset_version": once.TRAIN_ID,
        "manifest_sha256": once.TRAIN_SHA,
        "best_weights_sha256": sha(weights_o),
        "resolved_config_sha256": sha(config_o),
        "paddleocr_source_commit": once.SOURCE_COMMIT})
    monkeypatch.setattr(once, "YOLO_META_SHA", sha(meta_y))
    monkeypatch.setattr(once, "OCR_META_SHA", sha(meta_o))

    monkeypatch.setattr(
        once.subprocess, "check_output",
        lambda command, *a, **kw: "" if "status" in command else once.SOURCE_COMMIT,
    )
    code = {"git_commit_sha": "a" * 40, "code_file_sha256": {
        "scripts/model_evolution/eval_locked_test_once.py": "b" * 64,
        "scripts/model_evolution/eval_real_v0_two_venvs.py": "c" * 64,
        "scripts/model_evolution/real_backends.py": "d" * 64,
        "scripts/model_evolution/reference_pipeline.py": "e" * 64,
    }}
    runtime = {
        "schema_version": "dateloop-locked-test-runtime-v1",
        "yolo": {"probe": {"device": "cpu", "matmul_shape": [128, 128]}},
        "ocr": {"probe": {"device": "gpu:0", "matmul_shape": [128, 128]}},
    }
    monkeypatch.setattr(once, "code_identity", lambda: code)
    monkeypatch.setattr(once, "runtime_environment_receipt", lambda *a: runtime)

    approval = write_json(
        private / "final_test_authorizations/a-approval.json",
        once.auth_fields(sha(dictionary), once.digest_json(runtime)),
    )
    args = SimpleNamespace(
        stage="preflight",
        snapshot=snap,
        out=private / "evaluations/locked-test-once",
        approval=approval,
        expected_approval_sha256=sha(approval),
        yolo_weights=weights_y,
        yolo_metadata=meta_y,
        ocr_weights=weights_o,
        ocr_metadata=meta_o,
        ocr_config=config_o,
        paddleocr_source=source,
        yolo_python=private / "venv-yolo/bin/python",
        ocr_python=private / "venv-ocr/bin/python",
    )
    return args, test_row, dictionary


def test_preflight_never_opens_test_objects(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    protected = {args.snapshot / "yolo/images/locked_test/test.png",
                 args.snapshot / "annotations/ann_test.json"}
    original = Path.open
    def guarded_open(path, *a, **kw):
        assert path not in protected, "preflight opened a protected object"
        return original(path, *a, **kw)
    monkeypatch.setattr(Path, "open", guarded_open)
    snap, out, rows, approval = once.preflight(args)
    assert len(rows) == 1 and approval == args.expected_approval_sha256
    assert not (once.PRIVATE_ROOT / "final_test_state/locked_test_once.json").exists()


@pytest.mark.parametrize("stage", ["preflight", "detect"])
@pytest.mark.parametrize("relative", ["yolo/images/locked_test/test.png", "annotations/ann_test.json"])
@pytest.mark.parametrize("problem", ["missing", "writable"])
def test_preclaim_requires_every_object(tmp_path, monkeypatch, stage, relative, problem):
    args, _, _ = fixture(tmp_path, monkeypatch)
    args.stage = stage
    path = args.snapshot / relative
    path.chmod(0o644)
    if problem == "missing":
        path.unlink()
    with pytest.raises(once.E2EError, match="unavailable|read-only"):
        once.preflight(args)
    assert not (once.PRIVATE_ROOT / "final_test_state").exists()
    assert not args.out.exists()


def test_metadata_only_receipt_needs_no_approval_or_claim(tmp_path, monkeypatch, capsys):
    args, _, _ = fixture(tmp_path, monkeypatch)
    args.approval.unlink()
    monkeypatch.setattr(once, "read_object", lambda *a: pytest.fail("object read"))
    once.main(["--stage", "snapshot-check", "--snapshot", str(args.snapshot), "--out", str(args.out)])
    result = json.loads(capsys.readouterr().out)
    assert result["read_only_images"] == result["read_only_annotations"] == 1
    assert result["image_object_reads"] == result["annotation_object_reads"] == 0
    assert not result["claims_present"]
    assert not (once.PRIVATE_ROOT / "final_test_state").exists()
    assert not args.out.exists()


def test_writable_directory_is_rejected_before_claim(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    args.stage = "detect"
    original = once.os.access
    def writable(path, mode):
        if path == args.snapshot / "annotations" and mode == once.os.W_OK:
            return True
        return original(path, mode)
    monkeypatch.setattr(once.os, "access", writable)
    with pytest.raises(once.E2EError, match="write access"):
        once.preflight(args)
    assert not (once.PRIVATE_ROOT / "final_test_state").exists()


def test_current_process_must_match_the_stage_venv(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    identity = {"executable": str(args.yolo_python),
                "prefix": str(args.yolo_python.parent.parent),
                "base_prefix": str(tmp_path / "base-python")}
    monkeypatch.setattr(once, "process_identity", lambda: identity)
    once.check_stage_interpreter(args, "yolo")
    with pytest.raises(once.E2EError, match="declared virtual environment"):
        once.check_stage_interpreter(args, "ocr")
    identity["prefix"] = identity["base_prefix"]
    with pytest.raises(once.E2EError, match="declared virtual environment"):
        once.check_stage_interpreter(args, "yolo")


def test_preflight_rejects_writable_frozen_metadata(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    manifest = args.snapshot / "manifest.json"
    manifest.chmod(0o644)
    with pytest.raises(once.E2EError, match="writable"):
        once.preflight(args)
    assert not (once.PRIVATE_ROOT / "final_test_state/locked_test_once.json").exists()


def test_mutated_authorization_fail_closed(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    content = json.loads(args.approval.read_text())
    content["det_confidence"] = 0.3
    write_json(args.approval, content)
    args.expected_approval_sha256 = sha(args.approval)
    with pytest.raises(once.E2EError, match="authorization scope"):
        once.preflight(args)
    assert not args.out.exists()


def test_dictionary_tampering_rejected_before_test_access(tmp_path, monkeypatch):
    args, _, dictionary = fixture(tmp_path, monkeypatch)
    dictionary.write_text("altered dictionary\n", encoding="utf-8")
    with pytest.raises(once.E2EError, match="authorization scope"):
        once.preflight(args)
    assert not (once.PRIVATE_ROOT / "final_test_state/locked_test_once.json").exists()


def test_runtime_environment_mismatch_fails_before_detect_claim(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(once, "runtime_environment_receipt", lambda *a: {
        "schema_version": "different-runtime",
    })
    with pytest.raises(once.E2EError, match="runtime environment differs"):
        once.preflight(args)
    assert not (once.PRIVATE_ROOT / "final_test_state/locked_test_once.json").exists()


def test_code_identity_records_clean_commit_and_all_imported_sources():
    identity = once.code_identity()
    assert len(identity["git_commit_sha"]) == 40
    assert set(identity["code_file_sha256"]) == set(once.CODE_PATHS)
    assert all(len(value) == 64 for value in identity["code_file_sha256"].values())


def test_code_commit_or_imported_source_change_rejected(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(once, "code_identity", lambda: {
        "git_commit_sha": "f" * 40, "code_file_sha256": {},
    })
    with pytest.raises(once.E2EError, match="authorization scope"):
        once.preflight(args)


def test_cross_split_leakage_rejected(tmp_path, monkeypatch):
    args, _, dictionary = fixture(tmp_path, monkeypatch)
    manifest_path = args.snapshot / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["rows"][1]["group_id"] = "g_test"
    manifest_path.chmod(0o644)
    write_json(manifest_path, manifest)
    manifest_path.chmod(0o444)
    monkeypatch.setattr(once, "MANIFEST_SHA", sha(manifest_path))
    write_json(args.approval, once.auth_fields(
        sha(dictionary), once.digest_json(once.runtime_environment_receipt(
            args.yolo_python, args.ocr_python
        ))
    ))
    args.expected_approval_sha256 = sha(args.approval)
    with pytest.raises(once.E2EError, match="group leakage"):
        once.preflight(args)


def test_one_time_real_flow_with_synthetic_models(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)

    class FakeDetector:
        def __init__(self, *args, **kwargs):
            assert kwargs["device"] == "cpu"
        def detect(self, image):
            return [{"xyxy": [10, 10, 30, 30], "confidence": .95, "class_id": 0}]

    class FakeRecognizer:
        def __init__(self, *args, **kwargs):
            assert kwargs["device"] == "cuda:0"
        def recognize(self, image):
            assert image.size == (20, 20)
            return "2026", .97

    monkeypatch.setattr(once, "UltralyticsDateDetector", FakeDetector)
    monkeypatch.setattr(once, "PaddleOcrCheckpointRecognizer", FakeRecognizer)
    snapshot, out, rows, approval = once.preflight(args)
    once.stage_detect(args, snapshot, out, rows, approval)
    state_path = once.PRIVATE_ROOT / "final_test_state/locked_test_once.json"
    state = once.read_dict(state_path)
    assert state["status"] == "detector_completed"
    assert state["image_object_reads"] == 1
    assert state["annotation_object_reads"] == 1

    args.stage = "recognize"
    once.preflight(args)
    once.stage_recognize(args, out, approval)
    report = once.read_dict(out / "e2e_locked_test_report.json")
    assert report["status"] == "completed"
    assert report["eval_split"] == "locked_test"
    assert report["e2e_raw_text_exact_recall_at_iou50"] == 1
    assert report["fully_correct_image_rate"] == 1
    assert report["ocr_dictionary_sha256"] == args.approval_fields["ocr_dictionary_sha256"]
    with pytest.raises(FileExistsError):
        once.stage_recognize(args, out, approval)


def test_recognize_claim_is_consumed_when_runtime_fails(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)

    class FakeDetector:
        def __init__(self, *a, **kw): pass
        def detect(self, image):
            return [{"xyxy": [10, 10, 30, 30], "confidence": .95, "class_id": 0}]

    monkeypatch.setattr(once, "UltralyticsDateDetector", FakeDetector)
    snapshot, out, rows, approval = once.preflight(args)
    once.stage_detect(args, snapshot, out, rows, approval)
    args.stage = "recognize"
    once.preflight(args)
    def fail_runtime(*a):
        raise once.E2EError("Paddle GPU unavailable")
    monkeypatch.setattr(once, "runtime_environment_receipt", fail_runtime)
    with pytest.raises(once.E2EError, match="Paddle GPU unavailable"):
        once.stage_recognize(args, out, approval)
    state = once.read_dict(once.PRIVATE_ROOT / "final_test_state/locked_test_once.json")
    assert state["status"] == "failed"
    assert (once.PRIVATE_ROOT / "final_test_state/locked_test_recognize_once.claim").is_file()
    with pytest.raises(FileExistsError):
        once.stage_recognize(args, out, approval)


def test_failure_consumes_claim_and_blocks_retry(tmp_path, monkeypatch):
    args, _, _ = fixture(tmp_path, monkeypatch)
    image_path = args.snapshot / "yolo/images/locked_test/test.png"
    image_path.chmod(0o644)
    Image.new("RGB", (60, 60), "black").save(image_path)
    image_path.chmod(0o444)

    class FakeDetector:
        def __init__(self, *a, **kw): pass

    monkeypatch.setattr(once, "UltralyticsDateDetector", FakeDetector)
    snapshot, out, rows, approval = once.preflight(args)
    with pytest.raises(once.E2EError, match="image SHA mismatch"):
        once.stage_detect(args, snapshot, out, rows, approval)
    state = once.read_dict(once.PRIVATE_ROOT / "final_test_state/locked_test_once.json")
    assert state["status"] == "failed"
    assert state["image_object_reads"] == 1
    assert state["annotation_object_reads"] == 0
    with pytest.raises(FileExistsError):
        once.stage_detect(args, snapshot, out, rows, approval)


def test_real_backend_smoke_stays_on_val_and_uses_predicted_crops(tmp_path, monkeypatch):
    args, _, dictionary = fixture(tmp_path, monkeypatch)
    snapshot = once.PRIVATE_ROOT / "v0_gate1" / once.DATASET_ID
    image_path = snapshot / "yolo/images/val/val-smoke.png"
    image_path.parent.mkdir(parents=True)
    Image.new("RGB", (60, 60), "white").save(image_path)
    row = {
        "sample_id": "smp_val_smoke",
        "image_uri": f"s3://dateloop-data/datasets/{once.DATASET_ID}/yolo/images/val/val-smoke.png",
        "image_sha256": "sha256:" + sha(image_path),
    }
    runtime = once.runtime_environment_receipt(args.yolo_python, args.ocr_python)
    args.ocr_dictionary = dictionary
    args.approval_fields = {
        "code_identity": once.code_identity(),
        "ocr_dictionary_sha256": sha(dictionary),
        "runtime_environment_sha256": once.digest_json(runtime),
    }

    class FakeDetector:
        def __init__(self, *a, **kw):
            assert kw["device"] == "cpu"
        def detect(self, image):
            return [{"xyxy": [10, 10, 30, 30], "confidence": .9, "class_id": 0}]

    class FakeRecognizer:
        def __init__(self, *a, **kw):
            assert kw["device"] == "cuda:0"
        def recognize(self, image):
            assert image.size == (20, 20)
            return "2026", .9

    monkeypatch.setattr(once, "frozen_val_rows", lambda p: ({"dataset_id": once.DATASET_ID}, [row]))
    monkeypatch.setattr(once, "UltralyticsDateDetector", FakeDetector)
    monkeypatch.setattr(once, "PaddleOcrCheckpointRecognizer", FakeRecognizer)
    out = once.PRIVATE_ROOT / "evaluations/val-smoke"
    once.stage_val_smoke_detect(args, snapshot, out, [row])
    once.stage_val_smoke_recognize(args, out)
    report = once.read_dict(out / "val_backend_smoke_report.json")
    assert report["status"] == "passed"
    assert report["eval_split"] == "val"
    assert report["locked_test_object_reads"] == 0
    assert report["predicted_crops_recognized"] == 1


def test_atomic_state_update_ignores_stale_fixed_tmp(tmp_path):
    state_path = tmp_path / "private/state.json"
    once.save_state(state_path, {"status": "first"}, create=True)
    stale = state_path.with_suffix(".tmp")
    stale.write_text("stale crash residue", encoding="utf-8")
    once.save_state(state_path, {"status": "second"})
    assert once.read_dict(state_path)["status"] == "second"
    assert stale.read_text(encoding="utf-8") == "stale crash residue"


def test_runtime_probe_preserves_venv_python_symlink(tmp_path, monkeypatch):
    target = tmp_path / "base-python"
    target.write_text("synthetic executable", encoding="utf-8")
    target.chmod(0o755)
    venv_bin = tmp_path / "venv" / "bin"
    venv_bin.mkdir(parents=True)
    launcher = venv_bin / "python"
    launcher.symlink_to(target)
    other = tmp_path / "ocr" / "bin" / "python"
    other.parent.mkdir(parents=True)
    other.symlink_to(target)

    calls = []
    def fake_run(command, **kwargs):
        calls.append(command[0])
        if command[1] == "-c":
            marker = ("DATELOOP_YOLO_RUNTIME=" if "DATELOOP_YOLO_RUNTIME=" in command[2]
                      else "DATELOOP_OCR_RUNTIME=")
            payload = marker + json.dumps({
                "executable": command[0], "prefix": str(Path(command[0]).parent.parent),
                "base_prefix": str(tmp_path / "base"),
                "device": "cpu" if marker.startswith("DATELOOP_YOLO") else "gpu:0",
                "matmul_shape": [128, 128],
            })
            return SimpleNamespace(returncode=0, stdout=payload, stderr="")
        return SimpleNamespace(returncode=0, stdout="synthetic==1\\n", stderr="")

    monkeypatch.setattr(once.subprocess, "run", fake_run)
    receipt = once.runtime_environment_receipt(launcher, other)
    assert calls[0] == str(launcher)
    assert receipt["yolo"]["interpreter"] == str(launcher.absolute())
    assert receipt["ocr"]["interpreter"] == str(other.absolute())
    assert receipt["yolo"]["interpreter_sha256"] == receipt["ocr"]["interpreter_sha256"]
    with pytest.raises(once.E2EError, match="distinct virtual environments"):
        once.runtime_environment_receipt(launcher, launcher)


def test_runtime_receipt_records_both_venvs_and_kernel_smokes(tmp_path, monkeypatch):
    yolo = tmp_path / "yolo" / "bin" / "python"
    ocr = tmp_path / "ocr" / "bin" / "python"
    for path in (yolo, ocr):
        path.parent.mkdir(parents=True)
        path.write_text("synthetic executable", encoding="utf-8")
        path.chmod(0o755)

    def fake_run(command, **kwargs):
        if command[1] == "-c":
            if command[0] == str(yolo.absolute()):
                payload = "DATELOOP_YOLO_RUNTIME=" + json.dumps({
                    "executable": command[0], "prefix": str(yolo.parent.parent),
                    "base_prefix": str(tmp_path / "base"),
                    "torch": "synthetic", "device": "cpu", "matmul_shape": [128, 128]
                })
            else:
                payload = "DATELOOP_OCR_RUNTIME=" + json.dumps({
                    "executable": command[0], "prefix": str(ocr.parent.parent),
                    "base_prefix": str(tmp_path / "base"),
                    "paddle": "synthetic", "cuda_build": True,
                    "device": "gpu:0", "matmul_shape": [128, 128]
                })
            return SimpleNamespace(returncode=0, stdout=payload, stderr="")
        return SimpleNamespace(returncode=0, stdout="synthetic==1\n", stderr="")

    monkeypatch.setattr(once.subprocess, "run", fake_run)
    receipt = once.runtime_environment_receipt(yolo, ocr)
    assert receipt["yolo"]["probe"]["device"] == "cpu"
    assert receipt["ocr"]["probe"]["device"] == "gpu:0"
    assert receipt["yolo"]["probe"]["prefix"] == str(yolo.parent.parent)
    assert receipt["ocr"]["probe"]["executable"] == str(ocr)
    assert len(once.digest_json(receipt)) == 64

