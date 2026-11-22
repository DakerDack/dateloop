# Formal V0 VAL error attribution (B)

Scope: **read-only** frozen VAL report analysis. No model inference, retraining,
MinIO, locked_test access, C date normalization or feedback data. The inputs are
the *existing* B E2E `detector_stage.json` and `e2e_val_report.json`, with an
optional independent GT-crop OCR CER report. All row-level text and sample IDs
remain in the private Cloud Studio directory; do not commit/upload them.

## Cloud Studio command

```bash
cd /workspace/dateloop-b-smoke
git status --short
git fetch origin
git merge --ff-only origin/feat/b-loader-smoke-preflight

PRIVATE=/workspace/private_dateloop
EXP=v0-formal-20261122-r01
E2E="$PRIVATE/evaluations/$EXP-val-e2e-r01/e2e_val_report.json"
CER="$PRIVATE/evaluations/$EXP-ocr-val-cer-r01/ocr_val_cer_report.json"
OUT="$PRIVATE/evaluations/$EXP-val-error-analysis-r01"

/workspace/.venvs/dateloop-smoke/bin/python \
  scripts/model_evolution/analyze_formal_v0_errors.py \
  --private-root "$PRIVATE" --e2e "$E2E" --cer "$CER" --out "$OUT"
```

No YOLO/Paddle dependencies are required. The output directory must be new and
under private_dateloop. Successful execution prints
`FORMAL V0 VAL ERROR ANALYSIS: PASS` and aggregate counts only.

## Artifacts

- `error_analysis_summary.json`: aggregate-only and provenance metadata. Suitable
  for citing totals after verification; does *not* contain raw dates or sample IDs.
- `error_counts.csv`: plot-ready aggregate GT-region/prediction/image counts.
- `gt_region_error_breakdown.svg`: report-ready vector graph (aggregates only).
- `error_cases_PRIVATE.json`: **PRIVATE** failure samples and raw date strings,
  optionally including matched GT/pred text and crop coordinates for human review.
  Never commit this file, publish it, or paste its rows to PR/Issue.

Interpretation: `unmatched_gt_at_iou_threshold` means no predicted box matched
that GT at IoU >= 0.50 under the frozen matching rule, *not* necessarily no box
was proposed. `matched_gt_but_text_mismatch` is the discrepancy between B's
YOLO-predicted-crop raw OCR and GT; **do not assign sole blame to OCR** without
checking crop quality/geometry. `extra_unmatched_predictions` uses the predicted
box denominator, not the GT denominator. Image-level failure categories can
co-occur, and the script additionally reports overlapping combinations.

The predicted-crop CER in this diagnostic report is a different statistic from
the independently measured **GT-crop CER** (`8/1842=0.0043431053`); keep both
labeled by their evaluation units. No active/deployed conclusion is inferred.

All CLI output is aggregate-only. For charts / write-up, use these counts with
correct denominators: GT regions 191, predicted boxes 203, original VAL images
177. Summaries must reflect the exact observed run; the code checks the SHA of
the detector stage, report provenance, exact labels and consistency of counts.