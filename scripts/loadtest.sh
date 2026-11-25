#!/usr/bin/env bash
# Headless load test with an HTML report (charts of users, requests/s and latency over time).
#   scripts/loadtest.sh [host] [users] [minutes]
#   local : scripts/loadtest.sh                                  (needs scripts/dev.sh running)
#   cloud : scripts/loadtest.sh https://<id>.cloudfront.net 200 4
#           (needs AWS credentials: it creates a temporary load-test account in Cognito and deletes it after)
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-http://127.0.0.1:8000}"
USERS="${2:-100}"
MINUTES="${3:-2}"
export LOADTEST_EMAIL="${LOADTEST_EMAIL:-loadtest@example.com}"
if [[ "$HOST" == https://* ]]; then
  # Cloud: a confirmed test account with a RANDOM password for this run only (the repo is public,
  # so a fixed password would let anyone in). The account is deleted when the test ends.
  export LOADTEST_PASSWORD="${LOADTEST_PASSWORD:-$(openssl rand -base64 24)}"
  POOL="$(curl -s "$HOST/config.json" | python3 -c 'import json,sys; print(json.load(sys.stdin)["userPoolId"])')"
  REGION="${POOL%%_*}"
  if ! aws cognito-idp admin-get-user --region "$REGION" --user-pool-id "$POOL" --username "$LOADTEST_EMAIL" >/dev/null 2>&1; then
    aws cognito-idp admin-create-user --region "$REGION" --user-pool-id "$POOL" --username "$LOADTEST_EMAIL" \
      --message-action SUPPRESS --user-attributes Name=email,Value="$LOADTEST_EMAIL" Name=email_verified,Value=true >/dev/null
  fi
  aws cognito-idp admin-set-user-password --region "$REGION" --user-pool-id "$POOL" --username "$LOADTEST_EMAIL" \
    --password "$LOADTEST_PASSWORD" --permanent
  trap 'aws cognito-idp admin-delete-user --region "$REGION" --user-pool-id "$POOL" --username "$LOADTEST_EMAIL" && echo "load-test account deleted"' EXIT
else
  export LOADTEST_PASSWORD="${LOADTEST_PASSWORD:-loadtest-password-123}"   # local stand-in only
fi
STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p report/loadtest
.venv/bin/locust -f loadtest/locustfile.py --headless --host "$HOST" \
  -u "$USERS" -r "$(( USERS / 30 + 1 ))" -t "${MINUTES}m" --only-summary \
  --html "report/loadtest/loadtest-$STAMP.html" --csv "report/loadtest/loadtest-$STAMP"
echo "Report: report/loadtest/loadtest-$STAMP.html"
