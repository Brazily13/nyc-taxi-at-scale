#!/usr/bin/env bash
# Spark vs Hadoop MapReduce on the same input and the same question
# ("trips per month per pickup zone", one service-year). Needs curated/ to exist.
#
#   infra/run_mapreduce.sh [service] [year]
#
# Creates a cluster (8 vCPU, auto-deletes after 10 idle min), runs:
#   1. Spark export -> CSV input   2. MapReduce count   3. Spark count
# then deletes the cluster and checks that both outputs are identical.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
SERVICE="${1:-yellow}"; YEAR="${2:-2023}"
CLUSTER="tlc-mr-$(date +%m%d%H%M%S)"
IN="gs://$BUCKET/mr/input/${SERVICE}_${YEAR}"
OUT_MR="gs://$BUCKET/mr/output_mapreduce/${SERVICE}_${YEAR}"
OUT_SPARK="gs://$BUCKET/mr/output_spark/${SERVICE}_${YEAR}"
# Location of the streaming jar on Dataproc 2.x images. If the job says "jar not found",
# SSH to the master and run: ls /usr/lib/hadoop-mapreduce/ | grep streaming
STREAMING_JAR="file:///usr/lib/hadoop-mapreduce/hadoop-streaming.jar"

gcloud storage cp -q jobs/*.py "gs://$BUCKET/code/"
gcloud storage cp -q jobs/mapreduce/*.py "gs://$BUCKET/code/mapreduce/"

gcloud dataproc clusters create "$CLUSTER" --region="$REGION" \
  --master-machine-type=n2-standard-2 --master-boot-disk-size=50 \
  --num-workers=3 --worker-machine-type=n2-standard-2 --worker-boot-disk-size=50 \
  --image-version="$IMAGE_VERSION" --max-idle=10m --enable-component-gateway \
  --service-account="$DATAPROC_SA" --subnet="$DATAPROC_SUBNET" --no-address
trap 'gcloud dataproc clusters delete "$CLUSTER" --region="$REGION" --quiet || true' EXIT

submit_spark() {
  gcloud dataproc jobs submit pyspark "gs://$BUCKET/code/mr_compare.py" --cluster="$CLUSTER" \
    --region="$REGION" --py-files="gs://$BUCKET/code/tlc_common.py" -- "$@"
}

echo "== 1/3 export input"
submit_spark export --src "gs://$BUCKET/curated/trips" --dest "$IN" --service "$SERVICE" --year "$YEAR"

gcloud storage rm -r -q "$OUT_MR" "$OUT_SPARK" 2>/dev/null || true

echo "== 2/3 MapReduce (Hadoop Streaming)"
T0=$(date +%s)
gcloud dataproc jobs submit hadoop --cluster="$CLUSTER" --region="$REGION" --jar="$STREAMING_JAR" -- \
  -files "gs://$BUCKET/code/mapreduce/mapper.py,gs://$BUCKET/code/mapreduce/reducer.py" \
  -mapper "python3 mapper.py" -reducer "python3 reducer.py" \
  -input "$IN" -output "$OUT_MR"
T1=$(date +%s)

echo "== 3/3 Spark"
submit_spark count --src "$IN" --dest "$OUT_SPARK"
T2=$(date +%s)

echo "== comparing outputs"
mkdir -p report/mr
gcloud storage cat "$OUT_MR/part-*" | sort > "report/mr/mapreduce_${SERVICE}_${YEAR}.tsv"
gcloud storage cat "$OUT_SPARK/part-*" | sort > "report/mr/spark_${SERVICE}_${YEAR}.tsv"
if cmp -s "report/mr/mapreduce_${SERVICE}_${YEAR}.tsv" "report/mr/spark_${SERVICE}_${YEAR}.tsv"; then
  MATCH=yes; echo "MATCH: outputs identical ($(wc -l < "report/mr/spark_${SERVICE}_${YEAR}.tsv") keys)"
else
  MATCH=no; echo "MISMATCH: see report/mr/" >&2
fi

[[ -f report/mr_benchmarks.csv ]] || echo "service,year,mapreduce_s_incl_submit,spark_s_incl_submit,outputs_match" > report/mr_benchmarks.csv
echo "$SERVICE,$YEAR,$((T1 - T0)),$((T2 - T1)),$MATCH" >> report/mr_benchmarks.csv
echo "Job-only runtimes (without submit overhead) are on the Dataproc console Jobs page."
