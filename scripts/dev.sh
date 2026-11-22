#!/usr/bin/env bash
# Run the whole app locally: Firebase Auth emulator + API + web front end.
#   scripts/dev.sh            -> open http://localhost:8000
# Results come from data/results/*.csv (made by scripts/run_local_pipeline.sh).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
export JAVA_HOME="${JAVA_HOME:-$(ls -d "$ROOT"/.tools/jdk-17*/Contents/Home 2>/dev/null | tail -1)}"
export PATH="$JAVA_HOME/bin:$PATH"

[[ -d web/node_modules ]] || (cd web && npm install --no-audit --no-fund)

echo "== starting Firebase Auth emulator on :9099 (UI on :4000)"
(cd web && npx firebase emulators:start --only auth --project demo-nyc-taxi > "$ROOT/report/logs/emulator.log" 2>&1) &
EMU=$!
trap 'kill $EMU 2>/dev/null; pkill -f "firebase emulators:start" 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -s 127.0.0.1:9099 >/dev/null && break; sleep 1; done

echo "== API + web on http://localhost:8000"
export DATA_BACKEND=csv DATA_DIR="$ROOT/data/results" SERVE_WEB=1 \
       FIREBASE_AUTH_EMULATOR_HOST=127.0.0.1:9099 FIREBASE_PROJECT_ID=demo-nyc-taxi
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port "${PORT:-8000}" --workers "${WORKERS:-1}" --no-server-header
