#!/usr/bin/env bash
# Keep AGENTS.md in lockstep with CLAUDE.md for deterministic agent guidance.
#
# Default mode copies CLAUDE.md over AGENTS.md (and stages it inside a work
# tree). `--check` verifies the two files match without writing anything and
# exits non-zero when they drift — this is what CI runs so a stale AGENTS.md
# fails the build instead of relying on the opt-in local hook.
set -euo pipefail

PROJECT_ROOT="$(git rev-parse --show-toplevel)"
CLAUDE_FILE="$PROJECT_ROOT/CLAUDE.md"
AGENTS_FILE="$PROJECT_ROOT/AGENTS.md"

CHECK_ONLY=0
case "${1:-}" in
    --check)
        CHECK_ONLY=1
        ;;
    "")
        ;;
    *)
        echo "Usage: $0 [--check]" >&2
        exit 2
        ;;
esac

if [ ! -f "$CLAUDE_FILE" ]; then
    echo "CLAUDE.md not found at repo root."
    exit 1
fi

if [ "$CHECK_ONLY" -eq 1 ]; then
    if [ -f "$AGENTS_FILE" ] && cmp -s "$CLAUDE_FILE" "$AGENTS_FILE"; then
        exit 0
    fi
    echo "AGENTS.md is out of sync with CLAUDE.md." >&2
    echo "Run 'scripts/sync_agents.sh' (or 'make ...' / the repo hook) and commit the result." >&2
    exit 1
fi

if [ -f "$AGENTS_FILE" ] && cmp -s "$CLAUDE_FILE" "$AGENTS_FILE"; then
    exit 0
fi

cp "$CLAUDE_FILE" "$AGENTS_FILE"

if git rev-parse --is-inside-work-tree > /dev/null 2>&1; then
    if ! git add "$AGENTS_FILE" > /dev/null 2>&1; then
        echo "Warning: Failed to stage AGENTS.md" >&2
    fi
fi
