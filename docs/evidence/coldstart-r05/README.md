# Cold-start YOLO R05 Evidence Archive

Experiment date: 2026-12-26

Protocol: matched 210 optimizer updates.

Dataset: ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8

Frozen VAL: 177 images, 191 regions.

Seed: 42
Image size: 640
Batch size: 5
Gradient accumulation: 1

Both runs processed 1050 training-image instances.

10-image group:
105 epochs × 2 batches = 210 updates.

50-image group:
21 epochs × 10 batches = 210 updates.

Both runs passed their runtime optimizer-step audits.
Locked-test reads: 0.

Each group retains:
- Run metadata and configuration
- Training CSV and plots
- Training sample visualizations
- Trainer validation visualizations
- Separate post-training VAL artifacts
- Best model weights

The metrics in run_metadata.json are the canonical
reported metrics. Validation artifacts from separate
evaluation passes are retained independently.

This is a one-seed VAL-only experiment.
It is not a locked-test result.
