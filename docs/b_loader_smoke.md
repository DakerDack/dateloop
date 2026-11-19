# B-side Cloud Studio preparation and HTTPS handoff checks

**Execution environment: Tencent Cloud Studio (Linux), not Windows PowerShell.**
The DateLoop repository should be at /workspace/dateloop. This guidance
supersedes the Windows examples accidentally supplied earlier. Do not
move training or data checks to the user's Windows PC.

## Prepare B code in Cloud Studio

From the existing repo, first check for local modifications:

    cd /workspace/dateloop
    git status --short
    git fetch origin
    git switch feat/b-loader-smoke-preflight

If the local branch is absent, use git switch --track
origin/feat/b-loader-smoke-preflight. If you have uncommitted changes,
use a separate worktree instead of overwriting them.

Use an isolated light preflight environment; this does NOT replace the
existing GPU/PaddleOCR training environment:

    mkdir -p /workspace/.venvs
    python3 -m venv /workspace/.venvs/dateloop-smoke
    source /workspace/.venvs/dateloop-smoke/bin/activate
    python -m pip install pytest PyYAML Pillow minio
    python -m pytest tests/test_check_handoff.py tests/test_check_minio_readonly.py -q

These tests contain synthetic images only. They do not read MinIO or
validate A's private dataset.

## C's HTTPS MinIO test object

C provided a read-only test object:

    s3://dateloop-data/_smoke/readonly-check.txt

Expected SHA-256:

    f915fdf3b2cbe59f976fc8a11e6230fb1975760f4632ea5199af32ebec397f9b

C provided B a private text file with Endpoint, Access key and Secret key.
Upload ONLY the newest HTTPS config to a private Cloud Studio location:
~/.config/dateloop/dateloop_minio_for_B(1).txt (outside the repo).
Never paste credentials into Git, CI, terminal logs, Issues, PRs or screenshots.
Use chmod 700 on the directory and chmod 600 on the text file.

From Cloud Studio inside /workspace/dateloop, execute this Python heredoc.
It reads the private file and passes the credentials to a subprocess
without displaying them or storing them in Git:

    python - <<'PY'
    import os
    import subprocess
    import sys
    from pathlib import Path

    private = Path.home() / ".config/dateloop/dateloop_minio_for_B(1).txt"
    settings = {}
    for line in private.read_text(encoding="utf-8-sig").splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            settings[key.strip()] = value.strip()
    required = ("Endpoint", "Access key", "Secret key")
    if any(not settings.get(key) for key in required):
        raise SystemExit("Private HTTPS config missing required fields")
    env = os.environ.copy()
    env.update({
        "MINIO_ENDPOINT": settings["Endpoint"],
        "MINIO_ACCESS_KEY": settings["Access key"],
        "MINIO_SECRET_KEY": settings["Secret key"],
        "MINIO_SECURE": "true",
    })
    report = str(Path.home() / ".config/dateloop/minio_https_report.json")
    sys.exit(subprocess.call([
        sys.executable, "scripts/model_evolution/check_minio_readonly.py",
        "--json-out", report,
    ], env=env))
    PY

Only status=passed AND matching SHA-256 prove B's live HTTPS GET.
The script verifies TLS and uses GET only; it does not PUT or DELETE.
It always reports formal_v0_ready=false and dataset_frozen=false.
C-side server tests or GitHub CI do NOT count as B-side live acceptance.
Report only nonsecret status, byte count and hash in PR #6.

## A's private 64-image ZIP: loader smoke, NOT V0

Wait until A uploads dateloop_batch64_loader_smoke.zip via the approved
private handoff. Expected ZIP SHA-256:

    5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd

Download to /workspace/private_dateloop OUTSIDE the repo, then run:

    mkdir -p /workspace/private_dateloop
    python scripts/model_evolution/check_handoff.py \
      --zip /workspace/private_dateloop/dateloop_batch64_loader_smoke.zip \
      --expected-sha256 5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd \
      --json-out /workspace/private_dateloop/loader_smoke_report.json

This validates only train/val YOLO image/label pairs, class 0 date_region,
normalized xywh boxes, OCR crops and text, integrity and obvious duplicate
bytes. It never inspects locked_test or runs training. Capture report
screenshots of nonsecret command/status/counts and one authorized
image/box/crop/text pairing. Do not claim synthetic smoke results are metrics.

## Formal V0 remains a separate gate

Only after A/C deliver a reviewed and frozen, B-readable dataset with
dataset_id, manifest, group-safe train/val/locked_test split, locked-test
content hashes, real YOLO and OCR truth and verified object reads should
B freeze the experiment configs and start real training. On Cloud Studio:

    python scripts/model_evolution/run_yolo.py --config configs/experiments/yolo_v0_draft.yaml --check
    python scripts/model_evolution/run_ocr.py --config configs/experiments/ocr_v0_draft.yaml --check

These must report READY. Then train YOLOv8n and PP-OCRv5_mobile_rec,
produce native weights/configuration/dictionary/version hashes, measure
val metrics and choose evidence-based admission thresholds. Locked-test
is reserved for final evaluation. C receives the real native artifacts
later and validates deployment switch and rollback.
