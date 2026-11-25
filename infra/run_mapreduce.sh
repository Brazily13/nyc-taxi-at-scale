#!/usr/bin/env bash
# Spark vs MapReduce on the same input and the same question ("trips per month per pickup zone",
# one service-year), run LOCALLY on data/curated/ (made by scripts/run_local_pipeline.sh).
#
# The MapReduce side runs the Hadoop Streaming mapper and reducer (jobs/mapreduce/) through
# map | sort | reduce, which is exactly the contract Hadoop Streaming gives them: the reducer
# sees its keys in sorted order. (Hadoop MapReduce on AWS needs Amazon EMR, which AWS's free
# plan doesn't allow, so this comparison runs on the laptop.)
#
#   infra/run_mapreduce.sh [service] [year]
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
SERVICE="${1:-yellow}"; YEAR="${2:-2023}"
export JAVA_HOME="${JAVA_HOME:-$(ls -d "$ROOT"/.tools/jdk-17*/Contents/Home 2>/dev/null | tail -1)}"
PY=.venv/bin/python
IN="data/mr/input/${SERVICE}_${YEAR}"
OUT_SPARK="data/mr/output_spark/${SERVICE}_${YEAR}"
mkdir -p report/mr

echo "== 1/3 export input (Spark)"
$PY jobs/mr_compare.py export --src data/curated/trips --dest "$IN" --service "$SERVICE" --year "$YEAR" --master "local[*]"

echo "== 2/3 MapReduce (streaming mapper | sort | reducer)"
T0=$(date +%s)
cat "$IN"/part-* | $PY jobs/mapreduce/mapper.py | LC_ALL=C sort | $PY jobs/mapreduce/reducer.py \
  | LC_ALL=C sort > "report/mr/mapreduce_${SERVICE}_${YEAR}.tsv"
T1=$(date +%s)

echo "== 3/3 Spark"
$PY jobs/mr_compare.py count --src "$IN" --dest "$OUT_SPARK" --master "local[*]"
T2=$(date +%s)
cat "$OUT_SPARK"/part-* | LC_ALL=C sort > "report/mr/spark_${SERVICE}_${YEAR}.tsv"

if cmp -s "report/mr/mapreduce_${SERVICE}_${YEAR}.tsv" "report/mr/spark_${SERVICE}_${YEAR}.tsv"; then
  MATCH=yes; echo "MATCH: outputs identical ($(wc -l < "report/mr/spark_${SERVICE}_${YEAR}.tsv" | tr -d ' ') keys)"
else
  MATCH=no; echo "MISMATCH: see report/mr/" >&2
fi

[[ -f report/mr_benchmarks.csv ]] || echo "service,year,mapreduce_s,spark_s_incl_startup,outputs_match" > report/mr_benchmarks.csv
echo "$SERVICE,$YEAR,$((T1 - T0)),$((T2 - T1)),$MATCH" >> report/mr_benchmarks.csv
