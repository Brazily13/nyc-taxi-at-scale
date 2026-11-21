#!/usr/bin/env bash
# Headless load test with an HTML report (charts of users, requests/s and latency over time).
#   scripts/loadtest.sh [host] [users] [minutes]
#   local : scripts/loadtest.sh                                  (needs scripts/dev.sh running)
#   cloud : FIREBASE_API_KEY=<web api key> scripts/loadtest.sh https://<site>.web.app 200 4
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-http://127.0.0.1:8000}"
USERS="${2:-100}"
MINUTES="${3:-2}"
if [[ "$HOST" == http://127.0.0.1* || "$HOST" == http://localhost* ]]; then
  export FIREBASE_AUTH_URL="${FIREBASE_AUTH_URL:-http://127.0.0.1:9099/identitytoolkit.googleapis.com}"
  export FIREBASE_API_KEY="${FIREBASE_API_KEY:-demo-key}"
fi
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p report/loadtest
.venv/bin/locust -f loadtest/locustfile.py --headless --host "$HOST" \
  -u "$USERS" -r "$(( USERS / 30 + 1 ))" -t "${MINUTES}m" --only-summary \
  --html "report/loadtest/loadtest-$STAMP.html" --csv "report/loadtest/loadtest-$STAMP"
echo "Report: report/loadtest/loadtest-$STAMP.html"
