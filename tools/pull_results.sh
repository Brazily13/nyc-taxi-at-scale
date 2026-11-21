#!/usr/bin/env bash
# Copy result CSVs from GCS into data/results/ (the local API and the repo snapshot read these).
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
mkdir -p data/results
gcloud storage cp -q "gs://$BUCKET/results/*.csv" data/results/
ls -lh data/results
