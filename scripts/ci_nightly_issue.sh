#!/usr/bin/env bash
set -euo pipefail

title="Nightly CI failed on main"
run_url="$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID"
number=$(gh issue list -R "$GITHUB_REPOSITORY" --state open \
  --search "\"$title\" in:title" --json number,title \
  --jq "first(.[] | select(.title == \"$title\")) | .number")

case "$1" in
  failed)
    body="Failed run: $run_url (commit $GITHUB_SHA)."
    if [ -n "$number" ]; then
      gh issue comment "$number" -R "$GITHUB_REPOSITORY" --body "$body"
    else
      gh issue create -R "$GITHUB_REPOSITORY" --title "$title" --label ci --body "$body"
    fi
    ;;
  passed)
    if [ -n "$number" ]; then
      gh issue close "$number" -R "$GITHUB_REPOSITORY" --comment "Nightly CI passed: $run_url"
    fi
    ;;
  *)
    echo "Usage: $0 failed|passed" >&2
    exit 2
    ;;
esac
