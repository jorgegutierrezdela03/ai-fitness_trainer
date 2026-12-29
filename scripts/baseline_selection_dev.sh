#!/usr/bin/env bash
# Generates the development runs used to choose the Phase 1 baseline (docs/BASELINE_SELECTION.md).
# Runs are resumable: if the script stops, run it again and it continues where it left off.
# Run it under `caffeinate -i` on macOS: if the machine sleeps, latencies are not comparable.
#
# Historical: these runs were generated with Ollama before the migration to OpenRouter. Running
# the script now resumes those folders, and the runner refuses because the model differs. To
# repeat the round on OpenRouter, use new run ids (docs/BASELINE_SELECTION.md, section 10).
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=src
PY=.venv/bin/python
RUNS=data/evaluation/runs

generate() {  # generate RUN_ID CONFIG
  local resume=""
  if [[ -d "$RUNS/$1" ]]; then resume="--resume"; fi
  echo "$(date '+%H:%M:%S') generating $1 ($2)"
  # shellcheck disable=SC2086  # $resume is empty or a single flag.
  "$PY" -m evaluation.runner generate --config "$2" --split dev --run-id "$1" $resume
}

# Round 1: defined before running any case.
generate baseline-dev_C0 C0
generate baseline-dev_C0-rep2 C0   # Repetition: measures whether T=0 + seed is deterministic.
generate baseline-dev_C1 C1
generate baseline-dev_C2 C2
generate baseline-dev_C3 C3
# Round 2: defined after round 1, from development failures only.
generate baseline-dev_C5 C5
generate baseline-dev_C6 C6
generate baseline-dev_C4 C4
echo "$(date '+%H:%M:%S') done"
