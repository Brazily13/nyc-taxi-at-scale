#!/usr/bin/env bash
# Load every result CSV from gs://$BUCKET/results/ (and local benchmark files) into BigQuery.
# The dashboard API reads these tables, so the live app updates as soon as this finishes.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
DATASET="${BQ_DATASET:-$PROJECT_ID.tlc}"
DS="${DATASET/./:}"     # project:dataset form for the bq CLI

for uri in $(gcloud storage ls "gs://$BUCKET/results/*.csv"); do
  table="$(basename "$uri" .csv)"
  echo "== $table"
  bq --project_id="$PROJECT_ID" load --replace --source_format=CSV --autodetect \
     --skip_leading_rows=1 "$DS.$table" "$uri"
done

for f in report/benchmarks.csv report/mr_benchmarks.csv; do
  [[ -f "$f" ]] || continue
  table="$(basename "$f" .csv)"
  echo "== $table (local)"
  bq --project_id="$PROJECT_ID" load --replace --source_format=CSV --autodetect \
     --skip_leading_rows=1 "$DS.$table" "$f"
done
echo "BigQuery dataset $DATASET is up to date."
