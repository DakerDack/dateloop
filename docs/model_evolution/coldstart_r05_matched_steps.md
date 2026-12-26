# Cold-start R05: matched-compute YOLO comparison

## Purpose

R04 compares 10-image and 50-image cold-start training with the same epoch count. That is a valid fixed-epoch comparison, but it does not hold the number of optimizer updates constant.

The R04 plans use batch=8 while Ultralytics 8.4.198 defaults to nominal batch size (nbs)=64. Its trainer therefore accumulates gradients toward 8 batches per optimizer update. The 10-image loader has 2 batches/epoch and the 50-image loader has 7 batches/epoch. With 30 epochs and the 3-epoch warmup, the trainer's accumulation warmup implies approximately 8 optimizer-step calls for the 10-image run and 30 for the 50-image run. R04 did not record this counter, so these are source-derived expected counts, not measured R04 metadata.

R05 adds an explicit runtime audit and matches the actual optimizer update count.

## Frozen protocol

Both runs use the R04 train-only views and the exact same frozen V0 VAL (177 images / 191 boxes). The R05 plan re-hashes the train/VAL images and labels, checks that the 10-image set is a byte-identical subset of the 50-image set, verifies the initial YOLO checkpoint hash, and rejects any path outside the private R04 plan.

| Setting | 10-image run | 50-image run |
|---|---:|---:|
| Training images | 10 | 50 |
| Training boxes | 12 | 56 |
| Batch size | 5 | 5 |
| Nominal batch size (nbs) | 5 | 5 |
| Batches per epoch | 2 | 10 |
| Epochs | 105 | 21 |
| Optimizer updates | 210 | 210 |
| Images processed | 1,050 | 1,050 |
| Warmup updates | 20 | 20 |
| Final Mosaic-disabled updates | 70 | 70 |
| Validation during training | final epoch only | final epoch only |
| Early stopping | disabled | disabled |

Batch size 5 divides both datasets exactly, so there are no partial batches. Setting nbs=batch keeps gradient accumulation at one and makes each batch one optimizer update. The two runs also have the same seed, initial weights, image size, device, and frozen validation data.

The 10-image set is therefore revisited more often per image (about 105 passes per image versus 21 for the 50-image set). This is intentional: R05 is a fixed-compute / fixed-total-image-exposure comparison, not an equal-epochs comparison.

## Why warmup and Mosaic are scaled

Ultralytics expresses warmup and Mosaic closure in epochs. R05 converts them to the same number of batch updates in both runs:

- 20 warmup batches: 10 epochs for the 10-image run; 2 epochs for the 50-image run.
- 70 final Mosaic-disabled batches: 35 epochs for the 10-image run; 7 epochs for the 50-image run.

val=False suppresses per-epoch validation; Ultralytics still validates the final epoch. The runner then performs the normal post-training VAL evaluation. This avoids giving the 105-epoch run many more validation checkpoints than the 21-epoch run. patience=0 disables early stopping so both runs reach the full 210 updates.

## Runtime verification

run_yolo.py records and checks:

- actual trainer.optimizer_step() calls;
- actual underlying optimizer.step() calls (so AMP-skipped updates are detected);
- batch-end and epoch-end callback counts;
- batches per epoch, configured epochs, batch size, nominal batch size;
- gradient accumulation minimum and maximum.

A run is marked failed if any of these differ from the frozen R05 receipt. The expected values are 210 optimizer updates and 210 batch-end events for each run, with accumulation fixed at one.

## Cloud Studio procedure

Run from a clean checkout. Do not merge the branch until the Cloud Studio syntax check and R05 preparation preflight pass.

\`\`\`bash
cd /workspace/dateloop

git status --short
git fetch origin
git switch --track -c feat/coldstart-yolo-matched-steps-r05 origin/feat/coldstart-yolo-matched-steps-r05

python -m py_compile \\
  scripts/model_evolution/run_yolo.py \\
  scripts/model_evolution/prepare_coldstart_yolo_matched_steps.py

OUT=/workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05
if [ -e "$OUT" ]; then
  echo "STOP: output already exists: $OUT"
  exit 1
fi

.venv-yolo/bin/python scripts/model_evolution/prepare_coldstart_yolo_matched_steps.py \\
  --source-plan /workspace/private_dateloop/evaluations/coldstart-plan-r04 \\
  --out "$OUT"

cat "$OUT/preflight_receipt.json"
\`\`\`

Preparation is preflight-only; it does not train and does not read locked_test. Confirm the receipt reports 210 updates for both runs and locked_test_object_reads: 0.

Only after the preflight passes, launch the two runs in the background:

\`\`\`bash
OUT=/workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05

nohup bash "$OUT/run_r05.sh" \\
  > "$OUT/launcher.log" 2>&1 < /dev/null &

echo $! > "$OUT/runner.pid"
echo "R05 PID: $(cat "$OUT/runner.pid")"
\`\`\`

Monitor without occupying the terminal:

\`\`\`bash
OUT=/workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05

cat "$OUT/status.txt"
tail -50 "$OUT/runner.log"
\`\`\`

Expected model output directories:

- outputs/model_evolution/coldstart-10-s42-yolo-r05-matched210/train
- outputs/model_evolution/coldstart-50-s42-yolo-r05-matched210/train

Do not read or evaluate locked_test during R05. The final comparison remains VAL-only.

## Interpretation boundary

R05 isolates the effect of training-set size under a matched optimizer-update and total-image-exposure budget. It does not replace R04: R04 remains the fixed-epoch comparison. Report both protocols distinctly. If R05 still shows a large 10-vs-50 gap, sample coverage / diversity becomes a stronger explanation; if the gap narrows materially, R04's unequal update budget was a substantial confound.

OCR is deliberately not retrained in this R05 round. First establish the detector result, then decide whether a matched-step OCR run is necessary for the end-to-end claim.
