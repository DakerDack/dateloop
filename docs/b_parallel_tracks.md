# B: parallel tracks after the 64-image provisional smoke

Status: **B live handoff/HTTPS smoke passed, formal V0 NOT READY**.

## Track 1 (main): preserve formal V0 training gates

- A must supply a **manually reviewed** and **frozen** dataset_id; group-safe train/val/locked_test split; actual locked_test list and hashes; accepted YOLO/OCR annotations, origin and label config.
- C must run strict locked-test validation and verify **all real published objects** via GET + SHA-256; public CI examples and the small MinIO test object do not count.
- B checks actual official release assets and reads train/val for YOLOv8n and PP-OCRv5_mobile_rec, verifying source code, dictionary, configuration, hashes and GPU environments. Retain the original Cloud Studio worktree `/workspace/dateloop`.
- Existing preflight entry points already exist; **do not duplicate or bypass them**, change draft `status` to frozen, or start real training before A/C handoff:
  ```bash
  cd /workspace/dateloop
  .venv-yolo/bin/python scripts/model_evolution/run_yolo.py --config configs/experiments/yolo_v0_draft.yaml --check
  .venv-ocr/bin/python scripts/model_evolution/run_ocr.py --config configs/experiments/ocr_v0_draft.yaml --check
  ```
  Today **PENDING is expected**, not an environment failure. These checks alone are not sufficient to prove group audit or object integrity. Do not edit the draft to make it appear READY.

## Track 2 (optional diagnostic): provisional OCR preprocessing probe

- Fixed A 64-image smoke ZIP, `manifest.json`, train/val **75 original OCR crops**, never locked_test. 64 images / 75 text regions have already been validated; original official OCR result was 52/75 strict raw-text matches, 23 mismatches (9 punctuation/case-only, 14 content mismatches).
- Deterministic conditions: **original pixels**, **grayscale+autocontrast cutoff=1**, **nearest-neighbor 2x upscale**. One official cached `PP-OCRv5_mobile_rec` predictor, no fine-tuning, no GT rewrite. Record raw text exact match by train/val, plus individual improvements **and regressions**.
- No extra aggressive threshold search and no selection against provisional val; exploratory results are not V0 accuracies or admission metrics.
- On the existing Cloud Studio GPU, after syncing PR #18 (do not overwrite existing local source files):
  ```bash
  cd /workspace/dateloop-b-smoke
  git status --short
  git fetch origin
  git merge --ff-only origin/feat/b-loader-smoke-preflight
  python -m pytest tests/test_check_handoff.py tests/test_check_minio_readonly.py tests/test_ocr_preprocess_probe.py -q
  cd /workspace/dateloop
  .venv-ocr/bin/python /workspace/dateloop-b-smoke/scripts/model_evolution/ocr_preprocess_probe.py \
      --root /workspace/private_dateloop/batch64_extracted/dateloop_batch64_loader_smoke \
      --out /workspace/private_dateloop/ocr_preprocess_probe_20261119
  ```
  With an already occupied output path, choose a **new** directory; never delete old outputs for convenience.
- Return only the `OCR PROVISIONAL PREPROCESS PROBE` terminal summary. JSON and transformed images stay **outside Git** under `/workspace/private_dateloop`.

## Why parallel?

Track 2 consumes provisional data solely for offline diagnosis while Track 1 awaits real A/C frozen inputs. Neither track starts formal training or requests C to deploy fake native model artifacts. PR #18 remains Draft pending actual real-data/implementation review.
