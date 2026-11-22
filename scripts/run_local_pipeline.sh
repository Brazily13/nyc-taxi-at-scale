#!/usr/bin/env bash
# Run the Spark pipeline locally on everything in data/raw, then validate.
#   scripts/run_local_pipeline.sh [years] [services]
# Writes data/curated/ (git-ignored) and data/results/*.csv (committed; small).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
export JAVA_HOME="${JAVA_HOME:-$(ls -d "$ROOT"/.tools/jdk-17*/Contents/Home 2>/dev/null | tail -1)}"
YEARS="${1:-2019-2026}"
SERVICES="${2:-yellow,green,fhvhv}"
export PYSPARK_SUBMIT_ARGS="--driver-memory ${SPARK_DRIVER_MEMORY:-12g} pyspark-shell"
PY=.venv/bin/python
mkdir -p report/logs

S=$(date +%s)
# A failed step stops the script (non-zero exit) instead of carrying on with stale results.
step() {  # step <name> <log> <command...>
  local name=$1 log=$2; shift 2
  if ! "$@" > "$log" 2>&1; then
    echo "!! $name FAILED, see $log:"; grep -E "Error|Exception" "$log" | grep -v "^\s*at " | head -5
    exit 1
  fi
  grep -E "^\[$name\]" "$log" || true
}
step clean report/logs/local_clean.log \
  $PY jobs/clean.py --raw data/raw --out data --years "$YEARS" --services "$SERVICES" --master "local[*]"
M=$(date +%s)
step aggregate report/logs/local_aggregate.log \
  $PY jobs/aggregate.py --curated data/curated/trips --zones data/raw/taxi_zone_lookup.csv --out data --master "local[*]"
E=$(date +%s)
echo "local timings: clean $((M - S))s, aggregate $((E - M))s" | tee report/logs/local_timing.txt

$PY validation/raw_counts.py data/raw > report/raw_counts_local.csv
$PY validation/check_results.py --results data/results --raw-counts report/raw_counts_local.csv \
  | tee report/validation_local.txt
