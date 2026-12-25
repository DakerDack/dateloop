# B locked_test final E2E: single-use runner and A approval protocol

**Current status: hardened code submitted for CI/review; synthetic tests are not real-backend evidence. Real locked_test has NOT run, no locked_test objects have been released, and A has NOT issued the final approval SHA.**

The final candidate remains V1 Active, selected using the common frozen VAL. The final test remains the frozen V0 dataset ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8; locked_test contains 177 images / 177 independent groups / 195 expected GT date regions. The runner does not download test objects. A must stage the separately authorized, byte-identical, read-only snapshot.

Fixed inference contract: YOLO CPU (V100 CC 7.0 is unsupported by the installed PyTorch CUDA build), PaddleOCR GPU cuda:0 (the V100 Paddle 3.2.0 GPU matmul smoke previously passed), confidence 0.25, IoU 0.50, imgsz 640, crop padding 0, pipeline b-raw-date-pipeline-v0.1. No threshold/model changes and no test-based tuning.

## 1. Code gates added in this revision

- Approval binds the immutable repository commit and SHA-256 of the locked-test runner, VAL evaluator, real backend adapters, and reference pipeline.
- Approval binds the actual OCR dictionary SHA-256 and the runtime v2 receipt for both venvs. The receipt includes sys.executable, sys.prefix, sys.base_prefix, launcher and interpreter binary SHA, package-inventory SHA, Python/framework versions, CPU Torch matmul, and Paddle CUDA matmul on gpu:0. Each stage checks its own venv before starting. The launcher path is preserved even if both venvs link to the same base executable.
- The OCR dictionary must resolve to a regular file inside the clean, pinned PaddleOCR source checkout (b03f46425e8ff4442b268ce449e3eef758146cd4).
- preflight and detect verify the approved runtime before any locked image/annotation read. recognize first creates its own permanent O_EXCL claim, then rechecks runtime; failure consumes the recognition claim.
- The state guard uses mode 0600 files in a mode 0700 state directory. State updates use unique temporary files, fsync, and atomic replacement.
- The manifest, locked-test list, images, and annotations must be regular read-only files. The snapshot and its directories must be read-only to the runner. The detector and final report bind the same code, dictionary, and runtime identities.
- Final report requires exactly 177 image reads and 177 annotation reads, and exactly 177 evaluated rows. Any failure leaves the permanent guard in place.

## 2. Synthetic CI tests

After checking out the exact PR branch in Cloud Studio, run:

~~~bash
cd /workspace/dateloop
git status --short
python -m pytest tests/test_eval_locked_test_once.py -q
python -m py_compile scripts/model_evolution/eval_locked_test_once.py
~~~

The synthetic tests cover metadata-only preflight, writable-snapshot rejection, approval tampering, dictionary tampering, runtime mismatch, code identity mismatch, group leakage, predicted-crop OCR flow, one-time detect/recognize claims, failure-consumes-claim, atomic state updates, and the VAL-only backend-smoke path. They do not prove real model inference.

## 3. Required real-backend smoke on frozen VAL only

This step is mandatory before A issues final authorization. It exercises the actual V1 YOLO CPU backend, actual predicted-box crop code, and actual V1 PaddleOCR GPU backend using the already-approved V0 Gate1 VAL snapshot. It does not read any locked_test image or annotation.

~~~bash
cd /workspace/dateloop

V0_SNAPSHOT=/workspace/private_dateloop/v0_gate1/ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
SMOKE_OUT=/workspace/private_dateloop/evaluations/locked-test-backend-smoke-v1-r01

YOLO_PY=/workspace/dateloop/.venv-yolo/bin/python
OCR_PY=/workspace/dateloop/.venv-ocr/bin/python
PADDLEOCR_SOURCE=/workspace/dateloop/third_party/PaddleOCR

YOLO_WEIGHTS=/workspace/dateloop/outputs/model_evolution/v1-offline-r01-active-yolo/train/weights/best.pt
YOLO_META=/workspace/dateloop/outputs/model_evolution/v1-offline-r01-active-yolo/train/run_metadata.json
OCR_WEIGHTS=/workspace/dateloop/outputs/model_evolution/v1-offline-r01-active-ocr/ocr/weights/best_accuracy.pdparams
OCR_META=/workspace/dateloop/outputs/model_evolution/v1-offline-r01-active-ocr/ocr/run_metadata.json
OCR_CONFIG=/workspace/dateloop/outputs/model_evolution/v1-offline-r01-active-ocr/ocr/resolved_config.yml

COMMON_ARGS=(
  --snapshot "$V0_SNAPSHOT"
  --out "$SMOKE_OUT"
  --yolo-weights "$YOLO_WEIGHTS"
  --yolo-metadata "$YOLO_META"
  --ocr-weights "$OCR_WEIGHTS"
  --ocr-metadata "$OCR_META"
  --ocr-config "$OCR_CONFIG"
  --paddleocr-source "$PADDLEOCR_SOURCE"
  --yolo-python "$YOLO_PY"
  --ocr-python "$OCR_PY"
)

"$YOLO_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage val-smoke-detect "\${COMMON_ARGS[@]}"

"$OCR_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage val-smoke-recognize "\${COMMON_ARGS[@]}"

cat "$SMOKE_OUT/val_backend_smoke_report.json"
~~~

Expected evidence: status=passed, eval_split=val, at least one real predicted crop recognized by PaddleOCR, and locked_test_object_reads=0. Preserve the private smoke output and send the redacted report plus its SHA to A/C. This is a backend integration smoke, not a VAL accuracy report and not a final-test result.

## 4. Build the exact A approval template

Run only after the VAL backend smoke passes and the repository/PaddleOCR source trees are clean. The template command checks the V1 candidate artifacts, OCR dictionary, exact code commit, both runtime environments, and package inventories. It does not require or inspect locked_test data.

~~~bash
cd /workspace/dateloop
mkdir -p /workspace/private_dateloop/final_test_authorizations

"$YOLO_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage approval-template \
  --yolo-weights "$YOLO_WEIGHTS" --yolo-metadata "$YOLO_META" \
  --ocr-weights "$OCR_WEIGHTS" --ocr-metadata "$OCR_META" \
  --ocr-config "$OCR_CONFIG" --paddleocr-source "$PADDLEOCR_SOURCE" \
  --yolo-python "$YOLO_PY" --ocr-python "$OCR_PY" \
  > /workspace/private_dateloop/final_test_authorizations/approval-template.json

"$YOLO_PY" - <<'PY'
import json
from pathlib import Path
root = Path("/workspace/private_dateloop/final_test_authorizations")
template = json.loads((root / "approval-template.json").read_text())
(root / "approval.json").write_text(
    json.dumps(template["approval"], ensure_ascii=False, indent=2) + "\n"
)
print("Runtime receipt SHA256:", template["runtime_receipt_sha256"])
print("Approval fields:", sorted(template["approval"]))
PY

sha256sum /workspace/private_dateloop/final_test_authorizations/approval.json
~~~

Send A the complete approval-template.json (or its runtime_receipt and exact approval object), VAL smoke receipt, new PR head, and the independently computed approval.json SHA-256 through the private channel. Include an independent audit of the initial access count and persistent guard location. A verifies the commit, all source/dependency/dictionary hashes, runtime receipt and access policy. A communicates the approval SHA independently. Earlier conditional authorization does not grant access.

## 5. A-controlled release and metadata-only preflight

Only after A issues the final approval SHA may A stage the byte-identical frozen snapshot under:

~~~
/workspace/private_dateloop/final_locked_test/ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8/
~~~

It must contain the exact manifest.json, locked_test_list.json, 177 yolo/images/locked_test/... files and 177 annotations/... files. Files must be regular and read-only (no write permission bits). A separately records the private transfer/staging audit and confirms the initial test-object access count is zero. Do not upload test data to GitHub.

Define a separate final-test argument array. Do not reuse the VAL smoke snapshot or output path:

~~~bash
FINAL_SNAPSHOT=/workspace/private_dateloop/final_locked_test/ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
APPROVAL=/workspace/private_dateloop/final_test_authorizations/approval.json
APPROVAL_SHA256='<A independently communicated 64-character SHA-256>'
FINAL_OUT=/workspace/private_dateloop/evaluations/locked-test-v1-active-once-r01

FINAL_COMMON_ARGS=(
  --snapshot "$FINAL_SNAPSHOT"
  --out "$FINAL_OUT"
  --yolo-weights "$YOLO_WEIGHTS"
  --yolo-metadata "$YOLO_META"
  --ocr-weights "$OCR_WEIGHTS"
  --ocr-metadata "$OCR_META"
  --ocr-config "$OCR_CONFIG"
  --paddleocr-source "$PADDLEOCR_SOURCE"
  --yolo-python "$YOLO_PY"
  --ocr-python "$OCR_PY"
)
~~~

For an already authorized, staged snapshot, the operator can collect a separate metadata receipt without providing the approval hash. This stage reads only the two metadata files and checks all 354 object paths with stat/lstat and an effective permission check. It neither claims a run nor opens a sample. Keep this receipt with the independent transfer audit.

~~~bash
"$YOLO_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage snapshot-check --snapshot "$FINAL_SNAPSHOT" --out "$FINAL_OUT"
~~~

Expect 177 read-only images, 177 read-only annotations, zero object reads and no existing claim. The receipt counts this check only. The separate storage/transfer audit must establish prior access history. If the snapshot is absent or the permission checks fail, stop before the claim.

Then run the authorized preflight in the YOLO venv:

~~~bash
"$YOLO_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage preflight "\${FINAL_COMMON_ARGS[@]}" \
  --approval "$APPROVAL" --expected-approval-sha256 "$APPROVAL_SHA256"
~~~

Expected output is LOCKED TEST METADATA/PERMISSION PREFLIGHT: PASS (0 test objects read). This verifies approval, full source identity, V1 artifacts, dictionary, both runtime environments, frozen manifest/list membership, 177 groups, and all read-only object paths. Detect repeats the checks before claiming the single run.

## 6. Exactly one formal detect → recognize run

Only after preflight PASS and A's private transfer audit is accepted:

~~~bash
# YOLO venv: this permanently claims the single run before the first test-object read.
"$YOLO_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage detect "\${FINAL_COMMON_ARGS[@]}" \
  --approval "$APPROVAL" --expected-approval-sha256 "$APPROVAL_SHA256"

# OCR venv: this first creates its own permanent, non-reentrant recognition claim.
"$OCR_PY" scripts/model_evolution/eval_locked_test_once.py \
  --stage recognize "\${FINAL_COMMON_ARGS[@]}" \
  --approval "$APPROVAL" --expected-approval-sha256 "$APPROVAL_SHA256"
~~~

The locked_test_once.json and locked_test_recognize_once.claim guards are permanent. Any error leaves a failed/claimed state; do not delete guards, reuse outputs, or rerun. No automatic retry. The final report must show 177 image-object reads, 177 annotation-object reads, 177 test images, 195 GT regions, the exact approval SHA, full code identity, dictionary SHA, and runtime receipt SHA.

All crops, row-level text, original images, annotations, state files, and detailed reports stay under /workspace/private_dateloop and never enter Git. Publish only redacted aggregate metrics, report SHA-256, commit, approval SHA, and independently reconciled transfer/read counters.

**Current gate:** code review + CI + synthetic tests + real VAL backend smoke + runtime/dictionary/source identity + A's independent final approval + private read-only release must all pass. Until then, final locked_test remains NOT RUN.

