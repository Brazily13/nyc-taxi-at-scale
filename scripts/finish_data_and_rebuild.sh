#!/usr/bin/env bash
# Finish the raw-data download and rebuild everything, retrying anything that failed.
#   scripts/finish_data_and_rebuild.sh            (safe to re-run at any time)
#
# 1. waits for any running download_tlc.sh to finish
# 2. re-runs the downloads (finished files are skipped -> only missing/failed months are fetched)
# 3. checks every Parquet file is complete (footer magic 'PAR1'); re-downloads any that aren't
# 4. reruns the full Spark pipeline + validation
set -euo pipefail
cd "$(dirname "$0")/.."
LOG=report/logs; mkdir -p "$LOG"

echo "== $(date +%H:%M) waiting for running downloads"
while pgrep -f "[d]ownload_tlc.sh data/raw" >/dev/null; do sleep 30; done

echo "== $(date +%H:%M) retrying any missing/failed months"
ingest/download_tlc.sh data/raw yellow "2019 2020 2021 2022 2023 2024 2025 2026" >> "$LOG/dl_retry.log" 2>&1
ingest/download_tlc.sh data/raw green  "2019 2020 2021 2022 2023 2024 2025 2026" >> "$LOG/dl_retry.log" 2>&1
ingest/download_tlc.sh data/raw fhvhv  "2019 2020 2021 2022 2023 2024 2025 2026" >> "$LOG/dl_retry.log" 2>&1
grep -E "^(ok|FAILED)" "$LOG/dl_retry.log" | tail -5 || true

echo "== $(date +%H:%M) checking every file is complete"
for pass in 1 2 3; do
  BAD=$(.venv/bin/python -I - <<'EOF'
import pathlib
for p in sorted(pathlib.Path("data/raw").rglob("*_tripdata_*.parquet")):
    with open(p, "rb") as f:
        f.seek(-4, 2)
        if f.read(4) != b"PAR1":
            print(p)
EOF
)
  [[ -z "$BAD" ]] && { echo "all files complete"; break; }
  echo "incomplete (pass $pass): $BAD"
  for f in $BAD; do
    rm -f "$f"
    name=$(basename "$f"); svc=${name%%_*}; ym=${name#*_tripdata_}; ym=${ym%.parquet}
    ingest/download_tlc.sh data/raw "$svc" "${ym%-*}" "$((10#${ym#*-}))-$((10#${ym#*-}))" >> "$LOG/dl_retry.log" 2>&1
  done
done
for s in yellow green fhvhv; do echo "$s: $(ls data/raw/$s | wc -l | tr -d ' ') files"; done

echo "== $(date +%H:%M) full pipeline"
rm -rf data/curated
scripts/run_local_pipeline.sh 2019-2026 yellow,green,fhvhv
rm -f data/results/.*.crc
echo "== $(date +%H:%M) done"
