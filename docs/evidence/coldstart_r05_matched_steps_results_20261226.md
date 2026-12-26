# Cold-start R05 matched-step YOLO results (2026-12-26)

## Status

**R05 training and runtime audit: PASS.** Both runs completed on Cloud Studio and were evaluated only on the frozen validation split. No locked-test objects were read.

This is a one-seed (seed 42) experiment. Treat the results as a controlled pilot comparison, not as a multi-seed statistical conclusion.

## Protocol and evidence

- Dataset version: `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`
- Dataset manifest SHA-256: `0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602`
- Frozen validation set: 177 images, 191 regions; shared by both groups.
- Training subsets: 10 images / 12 regions and 50 images / 56 regions.
- Initial YOLO weights SHA-256: `f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36`
- Seed: 42; image size: 640; batch and nominal batch size: 5; gradient accumulation: 1.
- Each run processes 1,050 training-image instances and performs exactly 210 optimizer updates.
- 10-image schedule: 105 epochs × 2 batches/epoch = 210 updates.
- 50-image schedule: 21 epochs × 10 batches/epoch = 210 updates.
- Both schedules use 20 warmup updates and 70 final Mosaic-disabled updates.
- R05 code commit recorded in both run metadata files: `6a136575e8375a35a801b75a01e1b9548f0b8b3d`.

### Runtime audit

| Audit field | 10-image | 50-image |
|---|---:|---:|
| Status | completed | completed |
| optimizer_step_count | 210 | 210 |
| optimizer_step_call_count | 210 | 210 |
| batch_end_events | 210 | 210 |
| epoch_end_events | 105 | 21 |
| batches_per_epoch | 2 | 10 |
| configured_epochs | 105 | 21 |
| configured_batch_size | 5 | 5 |
| nominal_batch_size | 5 | 5 |
| accumulate_min / max | 1 / 1 | 1 / 1 |
| Expected optimizer updates | 210 | 210 |
| Locked-test reads | 0 | 0 |

Both runs passed the runner's matched-step assertions. The underlying optimizer-step counter equals the trainer optimizer-step call counter in both runs, so no skipped optimizer updates were detected by this audit.

## Validation results

All metrics below are from the frozen VAL split, not the locked test set.

| Protocol | Training images | Precision | Recall | mAP50 | mAP50-95 |
|---|---:|---:|---:|---:|---:|
| R04 fixed-epoch | 10 | 0.000113 | 0.031414 | 0.000007 | 0.000002 |
| R04 fixed-epoch | 50 | 0.557006 | 0.492147 | 0.530501 | 0.292912 |
| **R05 matched-step** | **10** | **0.695188** | **0.439791** | **0.521220** | **0.281493** |
| **R05 matched-step** | **50** | **0.720405** | **0.539605** | **0.634153** | **0.404922** |

### R05 50-image minus 10-image

| Metric | Difference |
|---|---:|
| Precision | +2.52 percentage points |
| Recall | +9.98 percentage points |
| mAP50 | +11.29 percentage points |
| mAP50-95 | +12.34 percentage points |

Under the matched 210-update / 1,050-image-instance budget, the 50-image subset performs better on all four validation metrics. The largest gaps are recall and mAP50-95. This is consistent with the larger subset providing more image and region diversity; it is not, by itself, proof of a statistically stable effect.

### R04 versus R05 interpretation

R04 trained both groups for 30 epochs with batch=8 and the default nominal batch size. Its run metadata has no optimizer-step audit. The 10-image and 50-image loaders have different numbers of batches per epoch, so R04's fixed-epoch comparison was confounded by unequal optimizer-update budgets.

R05 explicitly matches the update count, batch size, total processed training-image instances, warmup-update count, and Mosaic-close update count. Therefore, the R05 10-versus-50 comparison is the relevant controlled comparison. R04 is retained as historical context, not as an equal-compute baseline.

## Model artifact hashes

| Run | Best weights SHA-256 |
|---|---|
| R04 10-image | `327ad3a1f3ee42e5037fc901bd569e7005bd0ed38809827a8efde2bf46970c1c` |
| R04 50-image | `4d70dbb1fe001e796cbffda8d1439f0ed31486627d9aac2bb7c43e58c2022b34` |
| R05 10-image | `9a51014d6392ad62704daddd01897220e0e0ac3743775004bd0812a3bdc31913` |
| R05 50-image | `c155b7005ae862cab9482c2e728e3ab3e7b14315b4fec0736fc0239543d775c8` |

## Limitations and next gate

1. This is one seed only. A multi-seed repeat is needed before making a robust generalization claim.
2. All reported metrics are VAL metrics. Do not describe them as test performance.
3. Keep the locked test sealed until the final candidate and final-test authorization are explicitly frozen.
4. The raw run metadata, training logs, plots, and model weights remain in the Cloud Studio workspace under `outputs/model_evolution/`; this document records the values transcribed from the completed run metadata shown during the audit. The hashes above allow the workspace artifacts to be checked against this record.

## Source run identifiers

- R04: `coldstart-10-s42-yolo`, `coldstart-50-s42-yolo`
- R05: `coldstart-10-s42-yolo-r05-matched210`, `coldstart-50-s42-yolo-r05-matched210`
