# B → C native V0 model handoff (draft, no trained model yet)

Status: **PREPARATION ONLY**; not an admission decision, training completion,
model version registration, or native deployment. Do not replace MockAdapter.

## Evidence reviewed

- B Cloud Studio V0 asset snapshot (2026-11-19):
  `/workspace/private_dateloop/v0_asset_inventory_20261119.json`.
  The snapshot ran with **ASSET INVENTORY: PASS** and
  **PREFLIGHT: PENDING (formal dataset not frozen)**.
- B actual Cloud Studio tests: **40 passed in 0.41s** at
  `feat/b-loader-smoke-preflight` commit `9d11841`.
- Source side for the C contract:
  `feat/system-integration/services/inference/adapters/native.py`,
  `services/inference/adapters/base.py`,
  `contracts/schemas/model_version.schema.json` and
  `contracts/schemas/common.schema.json` as inspected 2026-11-19.
  Verify their CURRENT target-branch versions again before final packaging.
- A 64-image smoke: 75 **annotation boxes**, not detector predictions.
  The official OCR checkpoint used for exploratory diagnosis is not
  the trained DateLoop V0 recognizer; 52/75 raw-text exact matches do
  NOT become val metrics, admission evidence, or formal e2e results.

## Boundary between B and C

B owns the **reference inference package**: trained detector and recognizer,
the exact input decode / resize / padding / normalization / crop / OCR decoding
logic, output schema examples, dependency pins and validation results.

C owns integration with `NativeAdapter`, model-version registration,
admission gates, traffic switch and rollback. Do not implement a second,
semantically different preprocess/postprocess pipeline on C's side.

Current `NativeAdapter.load()` explicitly raises `AdapterUnavailable`;
it is a fail-closed skeleton, **not deployed real inference**. It requires
two roles with the exact runtime values:
- `detector`: `ultralytics`, with a genuine YOLOv8n date detector.
- `recognizer`: `paddleocr`, with a genuinely trained
  `PP-OCRv5_mobile_rec` checkpoint.

Component paths must be real local files and the component contract includes
`weights_uri` and `weights_sha256`; C's `ModelVersion` schema requires
**exactly one detector and exactly one recognizer**.

## Future native V0 artifact manifest: do not populate prematurely

Only after training and validation is completed, package and record:

| B-delivered item | Source and validation requirement |
| --- | --- |
| `detector/best.pt` | actual V0 date detector, not generic `yolov8n.pt`; SHA-256 |
| `recognizer/best_accuracy.pdparams` | actual V0 trained recognizer; SHA-256 |
| `recognizer/resolved_config.yml` | full official PaddleOCR training/inference configuration, SHA-256 |
| `recognizer/dictionary.txt` | exact compatible character dictionary, SHA-256 |
| `pipeline/` | B reference detector→box mapping→crop padding→recognizer→decode implementation, fixed version and tests |
| `environment.lock` | both B runtime versions, source commits and runtime dependencies |
| `run_metadata.json` + `evaluation/` | real training metadata, frozen dataset/manifest hash, val detection mAP and OCR exact/CER + true end-to-end evaluation when implemented |
| `artifact_manifest.json` | actual paths/hashes/bytes, component roles and pipeline version, written after real artifact verification |
| admission/registration | C validates official ModelVersion/Admission schema and enforces deployment criteria; B does not fabricate registration IDs |

ModelVersion fields include `dataset_id`, `config_uri`,
`config_hash`, `git_commit`, two `components`,
`val_metrics`, `eval_script_commit`, `environment_lock_uri`,
`status`, `created_by`, `created_at`. For a `registered`
model the schema additionally requires a passed admission decision.
**All** fields must be built from real future outputs; do not reuse the
numbers/IDs from `contracts/examples/model_version.json` as evidence.

B should not assert e2e accuracy until the detector has actually predicted
boxes on frozen validation images, the predicted boxes have been mapped back
to original-image coordinates, and those boxes—not annotations—have been
passed to OCR. The previous 64-image ground-truth-box→OCR smoke is only
a wiring/provisional OCR check.

## Candidate reference inference expectations (finalize with C)

A real reference pipeline should, for each source image:
1. Load raw image and record color input convention.
2. Use trained YOLO detector to generate predicted `date_region`
   boxes, thresholds and NMS settings from fixed versioned config.
3. Map predicted YOLO/letterbox coordinates to the original image.
4. Apply B's explicit box rounding, padding and crop logic.
5. Pass actual crops to the recognizer with exact training-consistent
   resize, normalization and character dictionary.
6. Decode text and confidence without silently rewriting the raw OCR text.
7. B outputs all `detections` with coordinates/indices and all `ocr`
   entries with **unmodified raw text, confidence and box association**;
   B also records `preprocess_version` and `postprocess_version`.
   C's versioned parser—not B—fills `normalized_date`,
   `date_format`, `parse_status` and parse-related `warnings`
   in the adapter/snapshot output. Failure must be explicit, not Mock fallback.

**Ownership is resolved by C's 2026-11-21 PR #6 decision: B does not
implement production/expiry date semantics, date normalization, or primary
date tie-breaking.** C owns `normalize_rule_version`, primary-date
selection and multi-date ambiguity handling.

## Training controls and external release gate

Existing B draft hyperparameters (not yet frozen):
- YOLOv8n: seed=42, epochs=50, patience=15, imgsz=640,
  batch=8, workers=2, device=0.
- PP-OCRv5_mobile_rec: seed=42, epochs=30, batch=8,
  eval_batch=8, workers=2.
- YOLO formal initial file exists and is hashed
  `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`.
- OCR init file SHA-256
  `04745475b97a1faf029c7442a4c4421b156249b9395814e509bf4a9804e37750`;
  pinned PaddleOCR network had 968/968 shape/name matches in B's
  Cloud Studio check; this **does not prove formal training success**.

These config fields remain `status: draft`. No formal V0 training before:
1. A finalizes *human reviewed* boxes/OCR, group-safe
   train/val/locked_test split and frozen dataset_id + manifest.
2. C provides strict locked-test acceptance and real published-object
   GET/SHA verification (not just a smoke object).
3. B checks dataset provenance, actual data paths and reproducibility;
   all train-entry preflight checks pass **without bypassing** A/C gate.
4. Only then set a uniquely versioned frozen experiment configuration,
   preserving the original draft and prior artifacts.

## Agreed B/C native interface (C decision in PR #6, 2026-11-21)

1. **Device / local files:** CPU is the V0 default. GPU may be enabled only
   via explicit `DATALOOP_NATIVE_DEVICE=cuda`, and unavailable devices
   fail closed. C reads local artifacts only:
   `DATALOOP_NATIVE_DETECTOR_PATH`,
   `DATALOOP_NATIVE_RECOGNIZER_PATH`, and
   `DATALOOP_NATIVE_PIPELINE_PATH`. It does not download at prediction
   time. B packages artifacts under `models/<model_id>/...`. C verifies
   `ModelVersion.components[].weights_sha256` before loading.
2. **Recognition vs date semantics:** B implements image decode → actual
   YOLO detection → original-coordinate boxes → padded crops → OCR,
   returning *all* raw text entries, confidences and box associations.
   C owns `normalize_rule_version`, date parsing, the principal
   `normalized_date`, production/expiry classifications, and
   multi-date/ambiguity warnings. C will add optional backward-compatible
   `dates[]` objects with `kind=production|expiry|unknown`, `raw_text`,
   `normalized_date`, `date_format`, and `box_index`; V0's existing
   `parsed_output` remains compatible.
3. **Manifest and immutable versions:** B includes
   `artifact_manifest.json` and `environment.lock`, with per-component
   `preprocess.version`, `postprocess.version`, the
   `pipeline_version`, and SHA-256 evidence for corresponding assets.
   C checks roles, runtimes, actual weights hashes, pre/post/pipeline
   identifiers against `ModelVersion` at `NativeAdapter.load()`.
   Any missing file, mismatch, or unsupported runtime must fail closed.
   **This is an agreed future contract, not evidence that load() is
   already implemented.**

## Still open before real deployment

- Exact original-image coordinate frame, box rounding and crop padding
  numerical contract; B and C must verify consistency with a shared
  fixture when trained detector weights exist.
- OCR decoder head and per-item raw text/confidence representation,
  including association with `box_index`.
- The specific URI and content-hash scheme used for versioning
  `artifact_manifest.json`, `environment.lock` and pipeline code,
  plus actual local relative paths under `models/<model_id>/...`.
- Performance/latency budget, runtime compatibility and **real frozen-val**
  thresholds for admission. Do not invent metrics or model IDs.
- C's real adapter implementation, test evidence and final independent
  artifact GET/SHA must still be completed.

Until validated, NativeAdapter correctly remains unavailable, and no
registered/deployed status should be asserted.
