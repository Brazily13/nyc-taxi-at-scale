#!/usr/bin/env bash
# Run the full pipeline on an EPHEMERAL Dataproc cluster via a workflow template:
# create cluster -> clean -> aggregate -> delete cluster (deleted even if a job fails).
#
#   infra/run_pipeline.sh [S|M|L] [years]
#     S = single node n2-standard-4  (4 vCPU)
#     M = 1 main + 2 workers n2-standard-2 (6 vCPU)
#     L = 1 main + 3 workers n2-standard-2 (8 vCPU, the free-trial maximum)
#
# Timings and estimated cost are appended to report/benchmarks.csv.
set -euo pipefail
cd "$(dirname "$0")/.."
source config.env

CONFIG="${1:-L}"
YEARS="${2:-2019-2025}"
SERVICES="${SERVICES:-yellow,green,fhvhv}"
RUN_ID="$(echo "$CONFIG" | tr 'A-Z' 'a-z')-$(date +%m%d%H%M%S)"
CLUSTER="tlc-$RUN_ID"
mkdir -p report/runs

case "$CONFIG" in
  S) MASTER_TYPE=n2-standard-4; WORKERS=0; VCPUS=4 ;;
  M) MASTER_TYPE=n2-standard-2; WORKERS=2; VCPUS=6 ;;
  L) MASTER_TYPE=n2-standard-2; WORKERS=3; VCPUS=8 ;;
  *) echo "config must be S, M or L" >&2; exit 1 ;;
esac

if [[ "$WORKERS" == 0 ]]; then
  WORKER_BLOCK="      softwareConfig:
        imageVersion: $IMAGE_VERSION
        properties:
          dataproc:dataproc.allow.zero.workers: 'true'"
else
  WORKER_BLOCK="      workerConfig:
        numInstances: $WORKERS
        machineTypeUri: n2-standard-2
        diskConfig: {bootDiskSizeGb: 50}
      softwareConfig:
        imageVersion: $IMAGE_VERSION"
fi

WF="report/runs/workflow-$RUN_ID.yaml"
cat > "$WF" <<EOF
jobs:
- stepId: clean
  pysparkJob:
    mainPythonFileUri: gs://$BUCKET/code/clean.py
    pythonFileUris: [gs://$BUCKET/code/tlc_common.py]
    args: [--raw, gs://$BUCKET/raw, --out, gs://$BUCKET, --services, "$SERVICES", --years, "$YEARS"]
- stepId: aggregate
  prerequisiteStepIds: [clean]
  pysparkJob:
    mainPythonFileUri: gs://$BUCKET/code/aggregate.py
    pythonFileUris: [gs://$BUCKET/code/tlc_common.py]
    args: [--curated, gs://$BUCKET/curated/trips, --zones, gs://$BUCKET/raw/taxi_zone_lookup.csv, --out, gs://$BUCKET]
placement:
  managedCluster:
    clusterName: $CLUSTER
    config:
      endpointConfig: {enableHttpPortAccess: true}
      gceClusterConfig:
        serviceAccount: $DATAPROC_SA
        serviceAccountScopes: [https://www.googleapis.com/auth/cloud-platform]
        subnetworkUri: $DATAPROC_SUBNET
        internalIpOnly: true
      masterConfig:
        numInstances: 1
        machineTypeUri: $MASTER_TYPE
        diskConfig: {bootDiskSizeGb: 50}
$WORKER_BLOCK
EOF

echo "== uploading latest code"
gcloud storage cp -q jobs/*.py "gs://$BUCKET/code/"

echo "== run $RUN_ID  config=$CONFIG ($VCPUS vCPU)  years=$YEARS  services=$SERVICES"
START=$(date +%s)
gcloud dataproc workflow-templates instantiate-from-file --file="$WF" --region="$REGION"
END=$(date +%s)

gcloud dataproc jobs list --region="$REGION" --filter="placement.clusterName:$CLUSTER" --format=json \
  > "report/runs/jobs-$RUN_ID.json"
python3 infra/record_run.py --run-id "$RUN_ID" --config "$CONFIG" --vcpus "$VCPUS" \
  --master-type "$MASTER_TYPE" --workers "$WORKERS" --years "$YEARS" --services "$SERVICES" \
  --wall-seconds $((END - START)) --jobs-json "report/runs/jobs-$RUN_ID.json" \
  --out report/benchmarks.csv
