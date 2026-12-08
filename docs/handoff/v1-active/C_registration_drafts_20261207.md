# C 注册前草稿（未注册）

- Date: 2026-12-07
- Frozen V1 dataset: `ds_01M85SK7S187B6B4PNNRJG722S`
- Parent: `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`
- Proposed formal model_id: `mdl_08DDEGSSG1AW2J9WHCX443VFAJ` (not registered)
- Staging source model_id: `mdl_01M85K6BEZJ4TS2983CA67J31T` (`dataset_id=null`; history preserved)
- Training/export git commit: `eb5785f7192fcc9f9841524903a40032ae2f4113` (from B training metadata)
- Pipeline: `b-raw-date-pipeline-v0.1`

## Files

- `C_model_version_draft_20261207.json` — `status=candidate`, validate with ModelVersion schema.
- `C_admission_draft_20261207.json` — `decision=pending`, not passed.
- `C_model_config_draft_20261207.json` — C-derived config document; `config_hash` matches this file.

## Provenance / derivation

- Weights: B staging detector `d2251653d5b1…`, recognizer `7b84aecb0065…`.
- Manifest: `sha256:856f96824d7703fbdf54bacd51805bfffe78e20262dd4d8eb2a170718be254ec`.
- The formal model_id/artifact IDs are new; the staging `dataset_id=null` artifact is not rewritten.
- `config.json` is C-derived from B config/run metadata and staging manifest; it is not a B original artifact.
- Preprocess/postprocess parameters are derived from B's `b-raw-date-pipeline-v0.1` versions and reference pipeline; no metric was invented.

## Metrics scope

- ModelVersion `val_metrics` only contains the region-level E2E raw exact `169/191` (177 images / 191 GT regions), explicitly labeled.
- Admission draft contains B-reported mAP50/mAP50:95 and GT-crop OCR exact/CER with source report SHAs; C has not re-measured these in this draft.
- `decision=pending`; thresholds/p95/size remain PENDING. Default `configs/admission_policy.json` stays draft.

## Not done

- No ModelVersion registration.
- No admission activation.
- No deployment/switch/rollback.
- No locked_test sample object reads.
