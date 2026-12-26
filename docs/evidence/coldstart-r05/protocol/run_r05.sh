#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/workspace/dateloop
OUT=/workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05
PY=/workspace/dateloop/.venv-yolo/bin/python
STATUS="$OUT/status.txt"
LOG="$OUT/runner.log"
cd "$ROOT"
: > "$STATUS"
: > "$LOG"

check_one() {
  local label="$1"
  local config="$2"
  local output
  output="$("$PY" scripts/model_evolution/run_yolo.py --config "$config" --check)"
  echo "$output" | tee -a "$LOG"
  echo "$output" | grep -q "PREFLIGHT: READY" || {
    echo "FAIL: preflight $label" | tee -a "$STATUS"
    exit 1
  }
}

run_one() {
  local label="$1"
  local config="$2"
  echo "===== START: $label =====" | tee -a "$LOG"
  echo "RUNNING: $label" | tee -a "$STATUS"
  date -Is | tee -a "$LOG"
  if ! "$PY" scripts/model_evolution/run_yolo.py --config "$config" >> "$LOG" 2>&1; then
    echo "FAIL: $label" | tee -a "$STATUS"
    return 1
  fi
  echo "PASS: $label" | tee -a "$STATUS"
}

check_one yolo10 /workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05/coldstart_10_yolo.yaml
check_one yolo50 /workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05/coldstart_50_yolo.yaml
run_one yolo10 /workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05/coldstart_10_yolo.yaml
run_one yolo50 /workspace/private_dateloop/evaluations/coldstart-yolo-matched-steps-plan-r05/coldstart_50_yolo.yaml
echo "ALL TWO MATCHED-STEP YOLO RUNS COMPLETED" | tee -a "$STATUS"
date -Is | tee -a "$LOG"
