#!/usr/bin/env bash
# Trigger the Hourly AirPatrol decide workflow on main (workflow_dispatch).
# Usage:
#   export GITHUB_TOKEN=github_pat_...   # fine-grained: Actions=Read/Write on this repo
#   ./scripts/trigger-hourly.sh
set -euo pipefail

REPO="${GITHUB_REPO:-jochumsson/airpatrol_remote}"
REF="${GITHUB_REF:-main}"
WORKFLOW="${GITHUB_WORKFLOW:-hourly-decide.yml}"

if [[ -z "${GITHUB_TOKEN:-}" ]]; then
  echo "Set GITHUB_TOKEN (PAT with Actions: Read and write on ${REPO})" >&2
  exit 1
fi

curl -fsS -X POST \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  "https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches" \
  -d "{\"ref\":\"${REF}\"}"

echo "Triggered ${WORKFLOW} on ${REPO}@${REF}"
