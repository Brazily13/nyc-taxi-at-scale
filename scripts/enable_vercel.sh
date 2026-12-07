#!/usr/bin/env bash
# Plan C: switch on the Vercel front end (README §2, "Plan C"). Run after the one-time steps there:
# a Vercel account, and its token stored in GitHub with `gh secret set VERCEL_TOKEN --env production`.
#
#   scripts/enable_vercel.sh [project-name]      # default: nyc-taxi-at-scale
#
# Sets the VERCEL_PROJECT variable, runs the Deploy workflow (which creates the Vercel project on its
# first run, deploys build/vercel and smoke-tests the address) and waits for it.
# Switch off again: gh variable delete VERCEL_PROJECT   (and delete the project in Vercel).
set -euo pipefail
cd "$(dirname "$0")/.."
PROJECT="${1:-nyc-taxi-at-scale}"
REPO="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"

if ! gh secret list --env production -R "$REPO" | grep -q '^VERCEL_TOKEN'; then
  echo "No VERCEL_TOKEN secret in the production environment yet. Add it first (paste the token when asked):" >&2
  echo "  gh secret set VERCEL_TOKEN --env production -R $REPO" >&2
  exit 1
fi

gh variable set VERCEL_PROJECT --body "$PROJECT" -R "$REPO"
START="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
gh workflow run deploy.yml --ref main -R "$REPO"
RUN=""
for _ in $(seq 1 20); do   # the run this script started, not an earlier one
  RUN="$(gh run list --workflow deploy.yml --event workflow_dispatch --limit 1 -R "$REPO" \
    --json databaseId,createdAt --jq ".[] | select(.createdAt >= \"$START\") | .databaseId")"
  [[ -n "$RUN" ]] && break; sleep 3
done
[[ -n "$RUN" ]] || { echo "Deploy run did not start; see https://github.com/$REPO/actions" >&2; exit 1; }
echo "== Deploy run $RUN (https://github.com/$REPO/actions/runs/$RUN)"
if gh run watch "$RUN" --exit-status --interval 15 -R "$REPO" >/dev/null; then
  echo "Plan C live at ${VERCEL_URL:-https://$PROJECT.vercel.app} (the AWS address keeps working too)"
else
  echo "Deploy failed: gh run view $RUN --log-failed -R $REPO" >&2
  echo "If Vercel gave the project another address (name taken), set it and re-run Deploy:" >&2
  echo "  gh variable set VERCEL_URL --body https://<address>.vercel.app -R $REPO" >&2
  exit 1
fi
