#!/usr/bin/env bash
# One-time GCP setup: APIs, bucket, code upload. Safe to re-run (also re-uploads code).
#   cp config.env.example config.env   # fill in PROJECT_ID / BUCKET first
#   infra/setup_gcp.sh
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud config set dataproc/region "$REGION" >/dev/null

echo "== enabling APIs (takes a minute the first time)"
gcloud services enable dataproc.googleapis.com compute.googleapis.com \
  storage.googleapis.com bigquery.googleapis.com

if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  echo "== creating bucket gs://$BUCKET"
  gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access
fi

echo "== uploading code"
gcloud storage cp -q jobs/*.py "gs://$BUCKET/code/"
gcloud storage cp -q jobs/mapreduce/*.py "gs://$BUCKET/code/mapreduce/"

echo "== done. Next: run ingestion in Cloud Shell (see README), then infra/run_pipeline.sh"
