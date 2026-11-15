#!/usr/bin/env bash
# Runs a CPU-heavy CI command. On a runner host that has `ci-slot`, the command waits
# for one of the host's heavy-job slots, which caps how many such commands run at once
# across every repository's runners there. Anywhere else it runs at once.
set -euo pipefail

if command -v ci-slot > /dev/null 2>&1; then
  exec ci-slot vocal -- "$@"
fi
exec "$@"
