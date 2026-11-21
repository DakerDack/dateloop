# Formal dataset ID handoff

The A-side reviewed freeze keeps the human-readable alias `dateloop-v0-formal-20261121` as an audit label. C confirmed the immutable contract ID below for the first formal publication.

- `dataset_id`: `ds_C4E550DD3ED74A0299B303D98E`
- `dataset_alias`: `dateloop-v0-formal-20261121`
- object prefix: `s3://dateloop-data/datasets/ds_C4E550DD3ED74A0299B303D98E/`
- reviewed rows: 1,767
- split counts: train 1,413, val 177, locked_test 177
- OCR crops: 1,977
- group collisions: 0

A generated deterministic `smp_` and `ann_` platform IDs from the reviewed `review_id` registry. The local publication package contains the contract manifest, annotation objects, locked-test list, platform ID registry, YOLO files and OCR files. The old package is retained unchanged as the pre-contract audit record.

The upload workflow is smoke first, followed by the bounded `put_object` upload and a strict per-object GET/SHA verification. No credentials or original images belong in Git history.
