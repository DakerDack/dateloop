# B-side loader smoke (before formal V0)

This is a read-only preparation check for the 64-image provisional A-side
handoff. Passing it is NOT evidence of dataset freezing, model training,
OCR accuracy, detection mAP or readiness for V1.

## Input and known hash

A prepared a private package called dateloop_batch64_loader_smoke.zip.
The expected SHA-256 from Issue #5 is:

    5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd

The layout is aligned with A's build_reviewed_dataset.py:
- yolo/data.yaml, yolo/images/train and val, yolo/labels/train and val
- ocr/images, ocr/train.txt, ocr/val.txt
- optional handoff traceability metadata

Only download from an authorized private handoff. Never commit raw images,
passwords, ZIPs or trained weights to Git.

## Windows PowerShell

Use the existing B Python environment in the repository root:

    python -m pip install PyYAML Pillow pytest
    python -m pytest tests/test_check_handoff.py -q

After A actually uploads the ZIP and B downloads it:

    python scripts/model_evolution/check_handoff.py --zip "D:\DateLoopPrivate\dateloop_batch64_loader_smoke.zip" --expected-sha256 5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd --json-out "D:\DateLoopPrivate\loader_smoke_report.json"

For an already extracted trusted package:

    python scripts/model_evolution/check_handoff.py --root "D:\DateLoopPrivate\extracted_dataset" --json-out "D:\DateLoopPrivate\loader_smoke_extracted_report.json"

A successful report must say status=passed and include nonzero train/val
image, YOLO box, and OCR crop counts. It always reports formal_v0_ready=false
and dataset_frozen=false.

The script checks the expected ZIP digest before extraction, rejects
unsafe archive entries, validates YOLO date_region labels and normalized
coordinates, opens images and OCR crops to check readability, and detects
obvious train/val duplication. It deliberately never reads locked_test or
runs model training. Every JSON report uses exclusive file creation: use
a fresh report filename instead of overwriting historical evidence.

## Evidence screenshots

After the real files arrive and tests run, save:
1. Terminal showing the exact command, check status and counts.
2. The resulting JSON report and file digest (no credentials on screen).
3. One authorized original image, matching YOLO label, OCR crop and text,
   making the sample linkage visible.

Synthetic unit tests and provisional samples must not appear in the report
as formal training results or measured metrics.

## Formal V0 remains gated

Wait for A to release a reviewed, frozen, B-readable dataset with stable
dataset_id, manifest, group-safe train/val/locked_test, locked-test hashes,
reviewed detection and OCR truth, and published object verification by C/A.
Run formal strict manifest and actual object verification as described in
PR #6 and PR #14. Then apply this loader smoke to train/val.

Only once formal checks pass, fill the existing configs/experiments
YOLO and OCR draft files with verified dataset paths and pretrained weights,
freeze the experiment protocol, and run:

    python scripts/model_evolution/run_yolo.py --config configs/experiments/yolo_v0_draft.yaml --check
    python scripts/model_evolution/run_ocr.py --config configs/experiments/ocr_v0_draft.yaml --check

The official check must report READY before training. Locked_test is
reserved for a separately authorized final evaluation; do not train or
tune on it.


## B-only HTTPS test-object acceptance (new)

C's PR #6 provides a read-only test object at
\`s3://dateloop-data/_smoke/readonly-check.txt\`, with expected SHA-256:

    f915fdf3b2cbe59f976fc8a11e6230fb1975760f4632ea5199af32ebec397f9b

C privately delivered B a text file containing the new HTTPS Endpoint,
Access key and Secret key. **Never commit, paste or screenshot its contents.**
The public repo intentionally does not record the actual hostname or secret.

From PowerShell in the repo root, run the following on **B's computer**.
Change the path to the location of C's private credentials file. These
commands do not echo credentials and never modify MinIO objects:

    python -m pip install minio
    $cfg = @{}
    Get-Content "D:\DateLoopPrivate\dateloop_minio_for_B.txt" | ForEach-Object {
        if ($_ -match '^([^:]+):\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2] }
    }
    $env:MINIO_ENDPOINT = $cfg["Endpoint"]
    $env:MINIO_ACCESS_KEY = $cfg["Access key"]
    $env:MINIO_SECRET_KEY = $cfg["Secret key"]
    $env:MINIO_SECURE = "true"
    python scripts/model_evolution/check_minio_readonly.py --json-out "D:\DateLoopPrivate\minio_https_readonly_report.json"
    Remove-Item Env:\MINIO_ENDPOINT,Env:\MINIO_ACCESS_KEY,Env:\MINIO_SECRET_KEY,Env:\MINIO_SECURE

The checker uses secure=True and the default validating TLS client. It
performs **only a GET** of C's fixed test object and computes a streaming
SHA-256. It does not PUT or DELETE and does not print the endpoint or
credentials. Do not disable TLS verification. If a check fails, do not
say B accepted it. A valid report has status=passed and matching
actual_sha256/expected_sha256, but always formal_v0_ready=false and
dataset_frozen=false. Store the report privately. Only share non-secret
status, byte count and SHA-256 in PR #6.

**The GitHub CI synthetic checks are not live MinIO acceptance**: only a
successful B-side actual HTTPS GET plus hash match proves the read check.
C has separately reported the account's PUT/DELETE denial; B's read-only
checker does not attempt mutation against the production bucket.

When A's 64-image asset is truly uploaded and accessible, perform the
separate loader check described above. Formal V0 requires reviewed/frozen
data, strict locked-test evidence, real object verification and training
preflight READY. Weight artifacts and admission thresholds come **after**
formal val experiments; C only then integrates the native adapter and
tests real deployment switch and rollback.
