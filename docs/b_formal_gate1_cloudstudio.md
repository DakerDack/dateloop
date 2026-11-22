# B formal V0 Gate 1 on Tencent Cloud Studio

Status: IMPLEMENTED, SYNTHETIC-TESTED; the real A-frozen release has NOT yet
been independently downloaded and accepted by B.

A and C approved Gate 1 / Gate 2 separation. B may train only after its own
Gate 1 read-only data acceptance. C Gate 2 is still required for registration,
traffic switching and deployment.

## 1. Private handoff from A (mandatory)

A must privately deliver the SAME frozen release's:
- Real A-owned dataset_id in ds_ + 26 Crockford format. Never use C's withdrawn candidate.
- Full final formal-upload-inventory.v2 upload_inventory.json as a local file.
- Independent expected SHA-256 of that inventory and of the actual remote manifest.
- Read-only HTTPS MinIO access via existing private B credential file.

A's public GitHub evidence JSON is NOT the final inventory. Do not upload
private handoff, inventory, images, weights or credentials to GitHub.

Put the exact A-provided inventory at
/workspace/private_dateloop/v0_gate1_upload_inventory.json and save a private
/workspace/private_dateloop/v0_gate1_handoff.json with these fields:

  {
    "dataset_id": "THE_REAL_A_FROZEN_DS_ID",
    "inventory_path": "/workspace/private_dateloop/v0_gate1_upload_inventory.json",
    "inventory_sha256": "EXACT_SHA256_FROM_A",
    "manifest_sha256": "EXACT_SHA256_FROM_A"
  }

Values above are placeholders, not approved IDs/hashes. Use chmod 600 for
both private files and the existing private MinIO credential file.

## 2. Sync the existing Cloud Studio smoke worktree

    cd /workspace/dateloop-b-smoke
    git status --short
    git fetch origin
    git merge --ff-only origin/feat/b-loader-smoke-preflight

    /workspace/.venvs/dateloop-smoke/bin/python -m pytest \
      tests/test_check_handoff.py \
      tests/test_check_minio_readonly.py \
      tests/test_ocr_preprocess_probe.py \
      tests/test_prepare_v0_assets.py \
      tests/test_reference_pipeline.py \
      tests/test_real_backends_and_package.py \
      tests/test_gate1_trainval.py -q

    /workspace/.venvs/dateloop-smoke/bin/python -m pip show minio

Install MinIO SDK only into dateloop-smoke venv if it is absent. Do not
change .venv-yolo or .venv-ocr. If status shows local changes, preserve them
rather than forcing a reset or merge.

## 3. Run fingerprint/metadata acceptance only (safe first step)

    /workspace/.venvs/dateloop-smoke/bin/python \
      scripts/model_evolution/run_gate1_cloudstudio.py \
      --handoff /workspace/private_dateloop/v0_gate1_handoff.json \
      --metadata-only

This confirms exact inventory SHA, HTTPS remote manifest SHA, dataset ID,
bucket/prefix, all split membership, group disjointness, and training input
presence. Expected result is metadata_verified and formal_train_allowed=false.
This is NOT yet permission to train.

## 4. Fetch and verify the REAL train/val dataset (only after step 3 passes)

    /workspace/.venvs/dateloop-smoke/bin/python \
      scripts/model_evolution/run_gate1_cloudstudio.py \
      --handoff /workspace/private_dateloop/v0_gate1_handoff.json

The script downloads ONLY train/val images, YOLO labels, OCR crops/lists,
accepted train/val annotations and the canonical manifest (whose locked_test
rows are metadata ONLY). Every downloaded object must match its exact
inventory bytes/SHA-256. No locked_test image, label, crop or annotation
is requested. Immutable receipt and derived YOLO train/val-only config are
created outside Git only if all checks pass.

Output: B FORMAL GATE 1: PASS (train/val only).
Snapshot location: /workspace/private_dateloop/v0_gate1/<real_dataset_id>
Key outputs: gate1_verified.json and training/yolo_trainval.yaml.
Interrupted transfers may resume, reusing only files with correct SHA.

Do NOT run training if the Gate 1 receipt is absent, if any hash/ID differs
from A's private handoff, or if data groups overlap. The old B V0 configs
still have status=draft; create separate immutable, fully pinned frozen
experiment configs only AFTER real Gate 1 acceptance. Use existing
run_yolo.py --check and run_ocr.py --check before training; these need
the frozen private manifest and downloaded train/val paths.

Keep the Git worktrees and original GPU environments unchanged. Never copy
private data into Git or expose passwords/secret keys in screenshots.
Report to the team only PASS/FAIL, train_images, val_images, selected_objects,
and that locked_test object reads remained zero.

## Real formal A inventory compatibility (2026-11-22)

B locally verified A's privately provided *final* inventory has 7,289
objects and includes OCR crops under the **flat** `ocr/images/<name>.png`
namespace, not the earlier synthetic `ocr/images/<split>/` layout.
B's `gate1_trainval.py` now assigns OCR crop ownership by matching each
crop filename to exactly one canonical frozen source-image stem across all
three manifest splits. It prohibits ambiguous mapping and cross-split
references; only train+val crops can be selected for GET. Before any large
transfer, metadata-only mode also reads and size/SHA-checks **only** the
`ocr/train.txt` and `ocr/val.txt` label lists and requires exact ownership
and crop coverage. It NEVER requests locked_test text, crops or annotations.
The actual remote manifest and lists are **not** accepted until B Cloud
Studio reports metadata_verified. The full dataset is **not** admitted until
B returns Gate 1 PASS after byte-by-byte GET/SHA of all selected objects.

CI includes a flat-layout synthetic regression and crossed-split negative
case. Latest synthetic result: 91 passed; this is not remote verification.
