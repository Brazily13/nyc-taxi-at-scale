#!/usr/bin/env bash
# Plan B (spark_engine = "ec2"): run the full pipeline on ONE short-lived EC2 instance.
# The instance runs infra/ec2_spark_runner.sh (same jobs, Spark local mode), uploads curated/ and
# results/, reports its status to S3 and terminates itself. Called by infra/run_pipeline.sh.
#
#   infra/run_pipeline_ec2.sh [S|M|L] [years]
#     S = m7i.large   (2 vCPU,  8 GB)  $0.1071/h     (eu-north-1 on-demand, AWS Price List API, Dec 2026)
#     M = m7i.xlarge  (4 vCPU, 16 GB)  $0.2142/h
#     L = m7i.2xlarge (8 vCPU, 32 GB)  $0.4284/h     (the account's on-demand quota is 8 vCPU)
#
# Timings and cost are appended to report/benchmarks.csv.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env
export AWS_REGION

CONFIG="${1:-L}"
YEARS="${2:-2019-2026}"
SERVICES="${SERVICES:-yellow,green,fhvhv}"
case "$CONFIG" in
  S) TYPE=m7i.large ;;
  M) TYPE=m7i.xlarge ;;
  L) TYPE=m7i.2xlarge ;;
  *) echo "config must be S, M or L" >&2; exit 1 ;;
esac
RUN_ID="ec2-$(echo "$CONFIG" | tr 'A-Z' 'a-z')-$(date +%m%d%H%M%S)"
STATUS="s3://$DATA_BUCKET/tmp/ec2-runs/$RUN_ID/status.json"
mkdir -p report/runs

echo "== uploading latest code to s3://$DATA_BUCKET/code/"
for f in jobs/*.py infra/ec2_spark_runner.sh; do aws s3 cp --only-show-errors "$f" "s3://$DATA_BUCKET/code/"; done

USERDATA="$(mktemp)"
cat > "$USERDATA" <<EOF
#!/bin/bash
export BUCKET="$DATA_BUCKET" RUN_ID="$RUN_ID" YEARS="$YEARS" SERVICES="$SERVICES" AWS_REGION="$AWS_REGION" ALERT_TOPIC_ARN="${ALERT_TOPIC_ARN:-}"
aws s3 cp "s3://$DATA_BUCKET/code/ec2_spark_runner.sh" /opt/runner.sh && bash /opt/runner.sh || shutdown -h now
EOF

START=$(date +%s)
INSTANCE=$(aws ec2 run-instances --launch-template "LaunchTemplateName=$SPARK_LAUNCH_TEMPLATE" \
  --instance-type "$TYPE" --user-data "file://$USERDATA" \
  --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=nyc-taxi-spark-run},{Key=role,Value=spark-run},{Key=run_id,Value=$RUN_ID}]" \
  --query 'Instances[0].InstanceId' --output text)
rm -f "$USERDATA"
echo "== run $RUN_ID on $INSTANCE ($TYPE)  years=$YEARS  services=$SERVICES"

# Wait for the status file. Stop the instance if it runs past 4 hours (cost guard).
DEADLINE=$((START + 4 * 3600))
while ! aws s3 cp --only-show-errors "$STATUS" report/runs/"$RUN_ID".json 2>/dev/null; do
  STATE=$(aws ec2 describe-instances --instance-ids "$INSTANCE" --query 'Reservations[0].Instances[0].State.Name' --output text)
  if [[ "$STATE" == terminated || "$STATE" == shutting-down ]] && ! aws s3 ls "$STATUS" >/dev/null 2>&1; then
    sleep 20; aws s3 cp --only-show-errors "$STATUS" report/runs/"$RUN_ID".json 2>/dev/null && break
    echo "!! instance $INSTANCE ended without a status file" >&2; exit 1
  fi
  if (( $(date +%s) > DEADLINE )); then
    aws ec2 terminate-instances --instance-ids "$INSTANCE" >/dev/null
    echo "!! run took longer than 4 hours: instance terminated" >&2; exit 1
  fi
  echo "   $(date +%H:%M) instance $STATE, $(( ($(date +%s) - START) / 60 )) min"
  sleep 60
done
END=$(date +%s)
aws s3 cp --only-show-errors "s3://$DATA_BUCKET/tmp/ec2-runs/$RUN_ID/log.txt" "report/runs/$RUN_ID.log" || true

python3 infra/record_run.py --engine ec2 --run-id "$RUN_ID" --config "$CONFIG" --wall-seconds $((END - START)) \
  --ec2-status "report/runs/$RUN_ID.json" --out report/benchmarks.csv
python3 -c "import json,sys; s=json.load(open(sys.argv[1])); sys.exit(0 if s['state']=='SUCCEEDED' else 1)" \
  "report/runs/$RUN_ID.json" || { echo "pipeline failed (log: report/runs/$RUN_ID.log)" >&2; exit 1; }
