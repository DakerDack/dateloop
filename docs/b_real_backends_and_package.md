# B real backends + model package: Cloud Studio handoff

**Scope:** implement the B native component loaders and a candidate-only B→C
package. This does **not** mark formal V0 training, model admission or the C
`NativeAdapter` as complete.

## What changed

- `scripts/model_evolution/real_backends.py`
  - `UltralyticsDateDetector` loads a *trained* one-class `date_region`
    YOLO model and returns its **actual predicted** source-image `xyxy`
    boxes and scores. Generic COCO `yolov8n.pt` is **rejected**.
  - `PaddleOcrCheckpointRecognizer` builds the pinned PaddleOCR architecture
    from the supplied resolved YAML and supplied character dictionary,
    rejects missing/shape-mismatched checkpoint keys, loads the actual
    `.pdparams`, evaluates raw text without date normalization.
  - `load_raw_pipeline` composes the two with B's existing
    `RawDatePipeline`; CPU is the default, `cuda`/ `cuda:N` explicit.
    Backend imports are deferred so synthetic tests do not need Torch/Paddle.
  - **Important:** for the combined pipeline, both Ultralytics and PaddlePaddle
    must be installed in the *same* native runtime. Our two existing Cloud
    Studio venvs (`.venv-yolo` and `.venv-ocr`) remain separate; do **not**
    merge or reinstall them merely for CI. Each backend can be verified
    independently in its respective venv when suitable model weights exist.
    C owns the final combined native runtime and load/deploy integration.
- `scripts/model_evolution/package_native.py` verifies **completed genuine
  training metadata** for both YOLO and OCR, identical frozen `ds_`
  dataset version and manifest hash, actual model/config SHA, valid YOLO
  frozen-val metrics and pinned PaddleOCR source revision. It then copies
  verified artifacts into a **new** immutable candidate directory, creates
  `artifact_manifest.json`, and rechecks file SHA/size. Repeated paths,
  path escape, changed files or forged versions fail. C's expected role,
  runtime, component SHA and pre/post/pipeline fields are present.
  C still needs to associate the emitted package with a real
  `ModelVersion`, verify it at `load()`, and implement runtime inference.
  The package itself is **never** a model admission decision.

## Cloud Studio: sync and run tests (safe now)

```bash
cd /workspace/dateloop-b-smoke
git status --short
git fetch origin
git merge --ff-only origin/feat/b-loader-smoke-preflight

/workspace/.venvs/dateloop-smoke/bin/python -m pytest \
  tests/test_check_handoff.py \
  tests/test_check_minio_readonly.py \
  tests/test_ocr_preprocess_probe.py \
  tests/test_prepare_v0_assets.py \
  tests/test_reference_pipeline.py \
  tests/test_real_backends_and_package.py -q
```

Do not run `git reset --hard` or `git clean` if you have local changes.

## Optional: independently smoke-test the OCR checkpoint loader

This checks B's *new* checkpoint-backed loader against the already downloaded
**official initialization weights**, not a trained V0 model. It is a
standalone OCR smoke, **not an E2E or accuracy result**. Keep all outputs
private. The official config is used just to prove runtime compatibility;
the trained V0 case later uses its *resolved* config and trained checkpoint.

```bash
cd /workspace/dateloop
.venv-ocr/bin/python - <<'PY'
import sys, yaml
from pathlib import Path
from PIL import Image

sys.path.insert(0, "/workspace/dateloop-b-smoke")
from scripts.model_evolution.real_backends import PaddleOcrCheckpointRecognizer

source = Path("/workspace/dateloop/third_party/PaddleOCR")
config = source / "configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml"
cfg = yaml.safe_load(config.read_text())
dictionary = source / cfg["Global"]["character_dict_path"]
weights = Path("/workspace/private_dateloop/model_pretrain/PP-OCRv5_mobile_rec_pretrained.pdparams")
image = Path("/workspace/private_dateloop/batch64_extracted/dateloop_batch64_loader_smoke/ocr/images/train_img_00001_box0001.png")
model = PaddleOcrCheckpointRecognizer(
    weights, config=config, dictionary=dictionary,
    paddleocr_source=source, device="cpu"
)
with Image.open(image) as crop:
    raw_text, confidence = model.recognize(crop)
print("Raw OCR:", raw_text, "confidence:", confidence)
print("OCR REAL BACKEND LOAD: PASS (pretrained only, not V0)")
PY
```

If any source path or package differs in your Cloud Studio, inspect it; do
not overwrite checkpoint files or switch back to a generic YOLO model.

## After formal A/C gates and B V0 training

Use the **actual** `run_yolo.py` and `run_ocr.py` completed metadata,
trained weights, final resolved YAML, dictionary and environment lock. Only
then create a candidate package. In the command below, replace the capitalized
placeholders with real immutable values/paths; **do not run it today**.

```bash
cd /workspace/dateloop-b-smoke
python scripts/model_evolution/package_native.py \
  --model-id "mdl_<ACTUAL_CROCKFORD_ULID>" \
  --dataset-id "ds_<ACTUAL_CROCKFORD_ULID>" \
  --out "/workspace/private_dateloop/models/<MODEL_ID>" \
  --detector-weights "<REAL_YOLO_V0_BEST_PT>" \
  --recognizer-weights "<REAL_OCR_V0_BEST_PDPARAMS>" \
  --recognizer-config "<REAL_OCR_RESOLVED_CONFIG>" \
  --dictionary "<CORRESPONDING_CHARACTER_DICT>" \
  --reference-pipeline "/workspace/dateloop-b-smoke/scripts/model_evolution/reference_pipeline.py" \
  --real-backends "/workspace/dateloop-b-smoke/scripts/model_evolution/real_backends.py" \
  --environment-lock "<ACTUAL_ENVIRONMENT_LOCK>" \
  --yolo-metadata "<REAL_COMPLETED_YOLO_RUN_METADATA>" \
  --ocr-metadata "<REAL_COMPLETED_OCR_RUN_METADATA>"

python scripts/model_evolution/package_native.py \
  --verify "/workspace/private_dateloop/models/<MODEL_ID>"
```

The final bundle's C-facing `artifact_manifest.json` contains
`model_id`, `dataset_id`, `pipeline_version`, detector/recognizer
`role` + `runtime`, `weights_sha256` in the `sha256:<64hex>`
format, pre/post versions and per-file hashes/bytes. No registry status,
deploy permission, accuracy claim, or fake weight is generated.

### Acceptance boundary

1. Synthetic tests succeed in GitHub Actions and Cloud Studio.
2. OCR loader is independently verified against a genuine checkpoint when
   feasible (this does not validate V0 training).
3. **Later**, after A/C formal data gates: trained detector and recognizer
   both load and the combined `RawDatePipeline` runs on real original images,
   using *predicted*, not GT boxes; B reports val mAP/OCR exact/CER/E2E
   independently. The package integrity checker runs on genuine V0 artifacts.
4. C validates the B bundle against ModelVersion, enables the true adapter
   and confirms CPU baseline/optional GPU and rollback without silent Mock.

Keep locked_test sealed until final authorized evaluation, never copy raw
images/checkpoints into Git, and do not call a candidate package deployed.
