#!/usr/bin/env bash
# Pre-demo check: run it ~30 minutes before the demo (after `aws login`). Read-only: changes nothing.
#   scripts/demo_preflight.sh
set -uo pipefail
cd "$(dirname "$0")/.."
REGION=eu-north-1
SITE=https://nyc-taxi-app.vercel.app
API=https://2erexmbpld.execute-api.eu-north-1.amazonaws.com
ok=0; bad=0
pass() { echo "  ✅ $*"; ok=$((ok + 1)); }
fail() { echo "  ❌ $*"; bad=$((bad + 1)); }

echo "== Live app"
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$SITE/")" == 200 ]] && pass "site $SITE returns 200" || fail "site $SITE is not returning 200"
code=$(curl -s -o /dev/null -w '%{http_code}' "$SITE/api/meta")
[[ "$code" == 401 ]] && pass "/api/meta without a token returns 401 (login required)" || fail "/api/meta without a token returned $code (expected 401)"
code=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer forged.token.value" "$SITE/api/meta")
[[ "$code" == 401 ]] && pass "/api/meta with a forged token returns 401" || fail "forged token returned $code (expected 401)"
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$API/")" == 200 ]] && pass "AWS address $API returns 200" || fail "AWS address not returning 200"

echo "== AWS session"
if aws sts get-caller-identity --region "$REGION" >/dev/null 2>&1; then
  pass "aws credentials valid ($(aws sts get-caller-identity --query Arn --output text))"
else
  fail "no AWS session: run 'aws login' first"; echo "$ok passed, $bad failed"; exit 1
fi

echo "== Monitoring"
aws cloudwatch get-dashboard --region "$REGION" --dashboard-name nyc-taxi-operations >/dev/null 2>&1 \
  && pass "dashboard nyc-taxi-operations exists" || fail "dashboard nyc-taxi-operations missing"
aws cloudwatch describe-alarms --region "$REGION" --alarm-name-prefix nyc-taxi \
  --query 'MetricAlarms[].[AlarmName,StateValue]' --output text | while read -r name state; do
  echo "     $name: $state"
done
n_alarm=$(aws cloudwatch describe-alarms --region "$REGION" --alarm-name-prefix nyc-taxi --state-value ALARM --query 'length(MetricAlarms)' --output text)
[[ "$n_alarm" == 0 ]] && pass "no alarm is firing (the traffic alarm can fire fresh in the demo)" || fail "$n_alarm alarm(s) already in ALARM"
subs=$(aws sns list-subscriptions-by-topic --region "$REGION" \
  --topic-arn "arn:aws:sns:$REGION:$(aws sts get-caller-identity --query Account --output text):nyc-taxi-alerts" \
  --query 'length(Subscriptions[?SubscriptionArn!=`PendingConfirmation`])' --output text 2>/dev/null)
[[ "${subs:-0}" -ge 1 ]] && pass "alert email subscription confirmed ($subs)" || fail "no confirmed email subscription on nyc-taxi-alerts"

echo "== Data"
B=nyc-taxi-data-$(aws sts get-caller-identity --query Account --output text)
svc=$(aws s3 cp "s3://$B/results/monthly_trips.csv" - 2>/dev/null | tail -n +2 | cut -d, -f1 | sort -u | tr '\n' ' ')
[[ "$svc" == "fhvhv green yellow " ]] && pass "results/ holds the full run (services: $svc)" || fail "results/ services are '$svc' (expected fhvhv green yellow)"

echo "== CI/CD"
gh run list --limit 6 --json workflowName,conclusion,createdAt \
  --jq '.[] | "     \(.workflowName): \(.conclusion // "running") (\(.createdAt[0:16]))"'
last=$(gh run list --workflow deploy.yml --limit 1 --json conclusion --jq '.[0].conclusion')
[[ "$last" == success ]] && pass "latest Deploy run is green" || fail "latest Deploy run: $last"

echo "== Infrastructure as code"
if [[ -x .tools/bin/terraform ]]; then
  eval "$(aws configure export-credentials --format env)"
  out=$(cd infra/terraform && ../../.tools/bin/terraform plan -var-file=prod.tfvars -detailed-exitcode -input=false -no-color 2>&1); rc=$?
  case $rc in
    0) pass "terraform plan: no changes (the live setup matches the code)";;
    2) fail "terraform plan shows changes:"; echo "$out" | grep -E '^\s+[#~+-]' | head -20;;
    *) fail "terraform plan failed:"; echo "$out" | tail -5;;
  esac
else
  fail ".tools/bin/terraform not found"
fi

echo; echo "$ok passed, $bad failed"
[[ $bad == 0 ]]
