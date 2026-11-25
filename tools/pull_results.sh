#!/usr/bin/env bash
# Copy result CSVs from S3 into data/results/ (the local API and the repo snapshot read these).
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
mkdir -p data/results
aws s3 cp --only-show-errors --recursive "s3://$DATA_BUCKET/results/" data/results/ \
  --exclude "*" --include "*.csv" --exclude "*/*"
ls -lh data/results
