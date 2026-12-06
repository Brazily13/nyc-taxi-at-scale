#!/usr/bin/env bash
# Run the full pipeline on AWS Glue (serverless Spark; plan A): clean (raw -> curated) then aggregate
# (curated -> results). Nothing to create or delete: Glue starts workers for the run and stops
# billing when it ends.
#
#   infra/run_pipeline.sh [S|M|L] [years]
#     S =  2 workers ( 8 vCPU)     G.1X workers: 4 vCPU + 16 GB each (1 DPU)
#     M =  5 workers (20 vCPU)
#     L = 10 workers (40 vCPU)
#
# With SPARK_ENGINE=ec2 in config.env (plan B) it runs infra/run_pipeline_ec2.sh instead.
# Timings and estimated cost are appended to report/benchmarks.csv.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
export AWS_REGION
# Plan B (no Glue on this account yet): one EC2 instance runs the same jobs.
if [[ "${SPARK_ENGINE:-glue}" == ec2 ]]; then exec infra/run_pipeline_ec2.sh "$@"; fi

CONFIG="${1:-L}"
YEARS="${2:-2019-2026}"
SERVICES="${SERVICES:-yellow,green,fhvhv}"
case "$CONFIG" in
  S) WORKERS=2 ;;
  M) WORKERS=5 ;;
  L) WORKERS=10 ;;
  *) echo "config must be S, M or L" >&2; exit 1 ;;
esac
case "$GLUE_WORKER_TYPE" in G.1X) VCPU_PER_WORKER=4 ;; G.2X) VCPU_PER_WORKER=8 ;; *) VCPU_PER_WORKER=4 ;; esac
VCPUS=$((WORKERS * VCPU_PER_WORKER))
RUN_ID="$(echo "$CONFIG" | tr 'A-Z' 'a-z')-$(date +%m%d%H%M%S)"
mkdir -p report/runs

echo "== uploading latest code to s3://$DATA_BUCKET/code/"
for f in jobs/*.py; do aws s3 cp --only-show-errors "$f" "s3://$DATA_BUCKET/code/"; done

# run_job <job> <arguments-json>: start a run, wait for it, save its details. Fails if the run fails.
run_job() {
  local job="$1" args="$2" id state
  id=$(aws glue start-job-run --job-name "$job" --worker-type "$GLUE_WORKER_TYPE" \
         --number-of-workers "$WORKERS" --arguments "$args" --query JobRunId --output text)
  echo "== $job: run $id ($WORKERS x $GLUE_WORKER_TYPE)"
  while true; do
    state=$(aws glue get-job-run --job-name "$job" --run-id "$id" --query JobRun.JobRunState --output text)
    case "$state" in
      SUCCEEDED) break ;;
      FAILED|ERROR|TIMEOUT|STOPPED|EXPIRED)
        aws glue get-job-run --job-name "$job" --run-id "$id" --output json > "report/runs/$job-$RUN_ID.json"
        echo "!! $job ended $state: $(aws glue get-job-run --job-name "$job" --run-id "$id" --query JobRun.ErrorMessage --output text)" >&2
        return 1 ;;
    esac
    sleep 30
  done
  aws glue get-job-run --job-name "$job" --run-id "$id" --output json > "report/runs/$job-$RUN_ID.json"
  echo "   $job done"
}

echo "== run $RUN_ID  config=$CONFIG ($VCPUS vCPU)  years=$YEARS  services=$SERVICES"
START=$(date +%s)
OK=1
run_job "$GLUE_CLEAN_JOB" "{\"--years\":\"$YEARS\",\"--services\":\"$SERVICES\"}" \
  && run_job "$GLUE_AGGREGATE_JOB" "{}" || OK=0
END=$(date +%s)

python3 infra/record_run.py --run-id "$RUN_ID" --config "$CONFIG" --vcpus "$VCPUS" --workers "$WORKERS" \
  --worker-type "$GLUE_WORKER_TYPE" --years "$YEARS" --services "$SERVICES" \
  --wall-seconds $((END - START)) --out report/benchmarks.csv \
  --runs report/runs/*-"$RUN_ID".json
[[ "$OK" == 1 ]] || { echo "pipeline failed (details in report/runs/)" >&2; exit 1; }
