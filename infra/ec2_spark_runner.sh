#!/usr/bin/env bash
# Plan B Spark engine (spark_engine = "ec2"): runs ON a short-lived EC2 instance started by
# infra/run_pipeline.sh. Same jobs and the same Spark local mode as the laptop run, only bigger:
#   S3 raw/ -> local disk -> clean.py + aggregate.py (local[*]) -> S3 curated/ + results/
# It always uploads a status file and its log to s3://$BUCKET/tmp/ec2-runs/$RUN_ID/, then shuts
# the instance down, which terminates it (launch template setting), so nothing keeps running.
#
# Environment (set by the user data that run_pipeline.sh passes): BUCKET RUN_ID YEARS SERVICES
#   ALERT_TOPIC_ARN (optional: failure email)
set -uo pipefail
export AWS_REGION="${AWS_REGION:-$(TOKEN=$(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60'); curl -s -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/placement/region)}"
OUT="s3://$BUCKET/tmp/ec2-runs/$RUN_ID"
LOG=/var/log/spark-run.log
STATE=FAILED; STEP=setup; T_DL=0; T_CLEAN=0; T_AGG=0; T_UP=0
exec > >(tee -a "$LOG") 2>&1

meta() {
  local token; token=$(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')
  curl -s -H "X-aws-ec2-metadata-token: $token" "http://169.254.169.254/latest/meta-data/$1"
}
INSTANCE_TYPE="$(meta instance-type)"
VCPUS="$(nproc)"

finish() {
  cat > /tmp/status.json <<JSON
{"run_id": "$RUN_ID", "state": "$STATE", "failed_step": "$([[ $STATE == SUCCEEDED ]] && echo "" || echo "$STEP")",
 "instance_type": "$INSTANCE_TYPE", "vcpus": $VCPUS, "years": "$YEARS", "services": "$SERVICES",
 "download_s": $T_DL, "clean_s": $T_CLEAN, "aggregate_s": $T_AGG, "upload_s": $T_UP}
JSON
  aws s3 cp --only-show-errors "$LOG" "$OUT/log.txt"
  aws s3 cp --only-show-errors /tmp/status.json "$OUT/status.json"
  if [[ "$STATE" != SUCCEEDED && -n "${ALERT_TOPIC_ARN:-}" ]]; then
    aws sns publish --topic-arn "$ALERT_TOPIC_ARN" --subject "NYC taxi pipeline failed" \
      --message "Spark run $RUN_ID on $INSTANCE_TYPE failed in step '$STEP'. Log: $OUT/log.txt" >/dev/null || true
  fi
  shutdown -h now   # instance-initiated shutdown = terminate
}
trap finish EXIT

timed() {  # timed <var> <command...>: run, store seconds in <var>, fail the run on error
  local var=$1; shift; local s; s=$(date +%s)
  "$@" || exit 1
  printf -v "$var" '%d' $(( $(date +%s) - s ))
}

echo "== run $RUN_ID on $INSTANCE_TYPE ($VCPUS vCPU), years=$YEARS services=$SERVICES"
STEP=install
dnf install -y -q java-17-amazon-corretto-headless python3.11 python3.11-pip || exit 1
python3.11 -m pip install -q "pyspark==3.5.8" "pyarrow>=15" "pandas>=2.1" || exit 1

STEP=download
mkdir -p /data /opt/jobs
aws s3 cp --only-show-errors --recursive "s3://$BUCKET/code/" /opt/jobs/ --exclude "*" --include "*.py" --exclude "lambda/*" || exit 1
# Only the services and years this run processes (plus the zone lookup), not the whole raw/ folder.
download_raw() {
  local svc y
  aws s3 cp --only-show-errors "s3://$BUCKET/raw/taxi_zone_lookup.csv" /data/raw/taxi_zone_lookup.csv || return 1
  for svc in ${SERVICES//,/ }; do
    for y in $(python3 -c "import sys; print(' '.join(str(y) for p in sys.argv[1].split(',') for y in (range(int(p.split('-')[0]), int(p.split('-')[-1]) + 1))))" "$YEARS"); do
      aws s3 sync --only-show-errors "s3://$BUCKET/raw/$svc/" "/data/raw/$svc/" --exclude "*" --include "${svc}_tripdata_${y}-*" || return 1
    done
  done
}
timed T_DL download_raw

# Leave ~4 GB for the OS and Python; Spark local mode runs everything in the driver JVM.
MEM_GB=$(( $(awk '/MemTotal/ {print int($2/1048576)}' /proc/meminfo) - 4 ))
export PYSPARK_SUBMIT_ARGS="--driver-memory ${MEM_GB}g pyspark-shell"
export PYSPARK_PYTHON=python3.11
cd /opt/jobs
STEP=clean
timed T_CLEAN python3.11 clean.py --raw /data/raw --out /data --years "$YEARS" --services "$SERVICES" --master "local[*]"
STEP=aggregate
timed T_AGG python3.11 aggregate.py --curated /data/curated/trips --zones /data/raw/taxi_zone_lookup.csv --out /data --master "local[*]"

STEP=upload
upload() {
  # Replace each service/year partition this run wrote (sync --delete), so files left there by an
  # earlier run with a different Spark job id are removed instead of being counted twice (QA issue 69).
  local part
  for part in /data/curated/trips/service=*/year=*; do
    [[ -d "$part" ]] || continue
    aws s3 sync --only-show-errors --delete "$part/" "s3://$BUCKET/curated/trips/${part#/data/curated/trips/}/" \
      --exclude "*.crc" --exclude "*_SUCCESS" || return 1
  done
  aws s3 sync --only-show-errors /data/curated/ "s3://$BUCKET/curated/" --exclude "*.crc" --exclude "*_SUCCESS" &&
  aws s3 cp --only-show-errors --recursive /data/results/ "s3://$BUCKET/results/" --exclude "*" --include "*.csv"
}
timed T_UP upload
STATE=SUCCEEDED
echo "== done: download ${T_DL}s, clean ${T_CLEAN}s, aggregate ${T_AGG}s, upload ${T_UP}s"
