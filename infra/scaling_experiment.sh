#!/usr/bin/env bash
# Scaling experiment on AWS Glue: same data, three worker counts (2, 5, 10), REPEATS runs each.
#   infra/scaling_experiment.sh [years] [repeats]
# Results accumulate in report/benchmarks.csv (median per config goes in the report).
set -euo pipefail
cd "$(dirname "$0")/.."
YEARS="${1:-2023-2024}"
REPEATS="${2:-2}"
for CFG in S M L; do
  for i in $(seq 1 "$REPEATS"); do
    echo "######## config $CFG, run $i/$REPEATS"
    infra/run_pipeline.sh "$CFG" "$YEARS"
  done
done
