# Cloud Studio: B raw date pipeline integration, without formal training

This step uses the existing **Tencent Cloud Studio** workspace. It does not
migrate away from Cloud Studio, install new YOLO/OCR environments, or start V0.

## Paths (do not overwrite existing artifacts)

- `/workspace/dateloop`: existing original B model workspace and two
  GPU-specific virtual environments `.venv-yolo`, `.venv-ocr`. Keep branch
  `feat/model-evolution` and all current training code/assets intact.
- `/workspace/dateloop-b-smoke`: B's separate smoke/preflight worktree;
  PR #18 remote branch `feat/b-loader-smoke-preflight`; may be a detached
  HEAD locally and can still be fast-forwarded without changing the original
  model workspace.
- `/workspace/.venvs/dateloop-smoke`: existing loader/test venv.
- `/workspace/private_dateloop`: strictly private data, official initialized
  OCR weights and previous experiment artifacts.

## Do now: synchronize PR #18 and run synthetic integration tests

In the Cloud Studio terminal:

```bash
cd /workspace/dateloop-b-smoke
git status --short
git fetch origin
git merge --ff-only origin/feat/b-loader-smoke-preflight

/workspace/.venvs/dateloop-smoke/bin/python -m pytest \
  tests/test_check_handoff.py \
  tests/test_check_minio_readonly.py \
  tests/test_ocr_preprocess_probe.py \
  tests/test_prepare_v0_assets.py \
  tests/test_reference_pipeline.py -q
```

If `git status --short` reports local modifications, do **not** run
`git reset --hard` or `git clean` to force the update; retain them and
resolve separately. If the test venv path has changed, inspect it before
installing anything.

The new `reference_pipeline.py` is a strict B-side **wiring contract**:
- The detector must produce source-image-coordinate `xyxy` date boxes and
  confidence; optional helper reverses *explicit* letterbox scale/pad, never
  guesses it.
- B's crop geometry uses floor/ceil, integer padding, source bounds clamping,
  and fails closed on invalid/nonintersecting boxes.
- OCR output includes all unmodified `raw_text` entries with `confidence`
  and deterministic `box_index` association.
- No date parsing, normalized dates or production/expiry meaning is produced;
  that belongs to C under the accepted native interface.
- It requires injected concrete detector and recognizer implementations;
  the tests use **clearly synthetic** stubs and **are not genuine model
  inference or formal V0 metrics**.

The next B-only work is to connect genuine trained YOLO/PaddleOCR adapters
when such weights exist, and use the exact same geometry/version convention in
B's model artifact manifest. At present the formal train configs remain draft,
and formal V0 must NOT start before the existing data/C GET+SHA gate, unless a
later explicitly approved Gate 1 policy changes that gate.

Do not run this on Windows, do not push private data or weights to GitHub,
do not modify `locked_test` or use it to select thresholds.
