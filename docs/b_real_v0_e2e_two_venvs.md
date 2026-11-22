# B real V0 E2E: two Cloud Studio venvs without merging packages

Scope: real YOLO original VAL images -> YOLO-predicted original-coordinate
boxes -> B crop geometry -> trained PP-OCRv5 raw text. Frozen VAL reviewed
boxes/text are for one-to-one IoU matching and scoring ONLY. No GT box is
passed into OCR. No locked_test object is accessed, no C semantic parsing, no
training, no MinIO requests, no registration, no deployment.

Prerequisites:
- B private Gate 1 receipt is passed, with identical dataset_id/manifest SHA.
- Both trainers completed; weight SHA matches run_metadata.json; OCR resolved
  YAML SHA matches training metadata; pinned PaddleOCR source commit.
- Keep original /workspace/dateloop/.venv-yolo and .venv-ocr separate.
- Fixed settings: detector confidence 0.25, imgsz 640, matching IoU 0.50,
  crop padding 0. Do not tune thresholds using val or locked_test.
- Private output must not already exist. Failed runs may leave a partial
  private directory; preserve evidence, do not overwrite/guess success.

Cloud Studio shell, first stage uses the YOLO venv and CUDA T4:

    cd /workspace/dateloop-b-smoke
    git status --short
    git fetch origin
    git merge --ff-only origin/feat/b-loader-smoke-preflight

    DATASET=ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
    EXPERIMENT=v0-formal-20261122-r01
    SNAPSHOT="/workspace/private_dateloop/v0_gate1/$DATASET"
    TRAINING="/workspace/dateloop/outputs/model_evolution/$EXPERIMENT"
    E2E="/workspace/private_dateloop/evaluations/$EXPERIMENT-val-e2e-r01"

    /workspace/dateloop/.venv-yolo/bin/python \
      scripts/model_evolution/eval_real_v0_two_venvs.py \
      --stage detect --snapshot "$SNAPSHOT" --out "$E2E" --device cuda:0 \
      --yolo-weights "$TRAINING/train/weights/best.pt" \
      --yolo-metadata "$TRAINING/train/run_metadata.json"

Second stage uses the OCR venv and the ACTUAL trained checkpoint:

    /workspace/dateloop/.venv-ocr/bin/python \
      scripts/model_evolution/eval_real_v0_two_venvs.py \
      --stage recognize --snapshot "$SNAPSHOT" --out "$E2E" --device cuda:0 \
      --ocr-weights "$TRAINING/ocr/weights/best_accuracy.pdparams" \
      --ocr-config "$TRAINING/ocr/resolved_config.yml" \
      --ocr-metadata "$TRAINING/ocr/run_metadata.json" \
      --paddleocr-source /workspace/dateloop/third_party/PaddleOCR

The OCR character dictionary is read automatically from the SHA-verified
resolved training configuration. Run sequentially, not concurrently.

Output: private E2E/e2e_val_report.json. Main metrics:
- detection_box_recall_at_iou50 = matched GT regions / all VAL GT regions;
  each predicted box can match at most one GT region.
- e2e_raw_text_exact_recall_at_iou50 = correctly recognized, detector-matched
  GT regions / all VAL GT regions; missed detections count as failures.
- raw_text_accuracy_on_matched_regions = correctly recognized matched
  regions / matched regions.
- fully_correct_image_rate = images whose all GT date regions are
  detected+recognized correctly with no extra unmatched predictions /
  original validation images.
- locked_test_object_reads = 0 (the parser and paths are VAL-only).

These values are not the independent OCR ground-truth-crop accuracy, not
separate detector mAP, and not a test-set or admitted/deployed result.
Never post per-image crops, private annotations or raw dates to GitHub.
Aggregate metrics may be recorded after actual Cloud Studio E2E PASS.

After E2E: verify artifacts and build a candidate-only B->C package.
C Gate 2 and admission/registration/deployment remain separate blockers.
