# B formal V0 OCR CER (frozen GT-crop validation only)

Purpose: Independently measure micro-averaged CER = sum(Levenshtein(reference, raw_prediction)) / sum(len(reference)) over all 191 OCR VAL ground-truth crops in the A-frozen B Gate 1 snapshot. Compare raw Unicode code points without stripping, normalization or date parsing. This is separate from YOLO-predicted-crop E2E recall, PaddleOCR norm_edit_dis, and training-log FPS.

No additional training, no new data download, no locked_test access, no weight overwrite. The script validates the Gate 1 receipt, frozen manifest SHA, val sample count, training metadata, checkpoint/config hashes and pinned PaddleOCR source. Raw labels and per-crop predictions stay inside a new private output directory; do not add the JSON to GitHub.

## Cloud Studio command

Run in the existing B worktree, after checking for uncommitted changes:

    cd /workspace/dateloop-b-smoke
    git status --short
    git fetch origin
    git merge --ff-only origin/feat/b-loader-smoke-preflight

    DATASET=ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8
    EXPERIMENT=v0-formal-20261122-r01
    SNAPSHOT="/workspace/private_dateloop/v0_gate1/$DATASET"
    TRAINING="/workspace/dateloop/outputs/model_evolution/$EXPERIMENT"
    CER_OUT="/workspace/private_dateloop/evaluations/$EXPERIMENT-ocr-val-cer-r01"

    /workspace/dateloop/.venv-ocr/bin/python \
      scripts/model_evolution/eval_formal_ocr_val_cer.py \
      --snapshot "$SNAPSHOT" \
      --out "$CER_OUT" \
      --device cuda:0 \
      --expected-samples 191 \
      --ocr-weights "$TRAINING/ocr/weights/best_accuracy.pdparams" \
      --ocr-config "$TRAINING/ocr/resolved_config.yml" \
      --ocr-metadata "$TRAINING/ocr/run_metadata.json" \
      --paddleocr-source /workspace/dateloop/third_party/PaddleOCR

Expected final marker: FORMAL OCR VAL CER: PASS

The console prints only aggregate metrics and provenance hashes. The complete private report is at $CER_OUT/ocr_val_cer_report.json. Do not publicly paste its rows. For local verification, run:

    sha256sum "$CER_OUT/ocr_val_cer_report.json"

Metric unit: 191 OCR val crops, independent of 177 detection/E2E val images. Report ocr_cer, its numerator total_levenshtein_distance, denominator total_gt_characters, and raw_exact_accuracy, without claiming C admission/deployment.

The reported raw_exact_accuracy may be compared diagnostically with the independent training-log accuracy 0.968586, but is not forced to be identical; different preprocessing or decoders must be investigated rather than overwriting the metric. C keeps admission policy in draft until independent package checks, native load/predict and CPU p95/size are all evidenced. This script must never be applied to locked_test.
