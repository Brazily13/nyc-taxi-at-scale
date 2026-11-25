#!/usr/bin/env bash
# Run the whole app locally: Cognito stand-in (moto) + API + web front end.
#   scripts/dev.sh            -> open http://localhost:8000
# Results come from data/results/*.csv (made by scripts/run_local_pipeline.sh).
# Local logins: put "email password" lines in .dev-users (git-ignored); they are added on every start.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
COGNITO_PORT="${COGNITO_PORT:-9229}"
mkdir -p report/logs

echo "== starting local Cognito stand-in on :$COGNITO_PORT"
.venv/bin/moto_server -H 127.0.0.1 -p "$COGNITO_PORT" > "$ROOT/report/logs/cognito-local.log" 2>&1 &
COG=$!
trap 'kill $COG 2>/dev/null || true' EXIT
for _ in $(seq 1 30); do curl -s "127.0.0.1:$COGNITO_PORT/moto-api/" >/dev/null && break; sleep 0.5; done

eval "$(.venv/bin/python scripts/local_cognito.py "http://127.0.0.1:$COGNITO_PORT")"

echo "== API + web on http://localhost:${PORT:-8000}"
export DATA_BACKEND=csv DATA_DIR="$ROOT/data/results" SERVE_WEB=1
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port "${PORT:-8000}" --workers "${WORKERS:-1}" --no-server-header
