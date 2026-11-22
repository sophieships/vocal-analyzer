#!/usr/bin/env bash
# Deploy a commit to the personal-server service with two slot checkouts
# (slot-a, slot-b) side by side: build the idle slot, snapshot the data, switch
# the service to the idle slot, verify it, and roll back data and slot when the
# check fails. Layout, bootstrap and rollback: docs/deploy/personal-server.md.
#
# Usage:  make service-deploy [REV=<rev>]   (default origin/main)
#         scripts/deploy_service.sh [REV]
#
# Exit codes: 0 deployed or already deployed, 1 nothing changed or rolled back,
# 2 rollback failed (the snapshot and moved-aside paths are printed).
#
# No heredocs: see install_service.sh (#981). Everything runs inside main(),
# which bash parses whole before running, because this file may sit in the
# slot that the deploy checks out a new commit into.
set -euo pipefail

UNIT_NAME="vocal-analyzer.service"
LABEL="com.vocal-analyzer.serve"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PORT="${VOCAL_PORT:-8642}"
BASE_URL="http://127.0.0.1:$PORT/api/v1"
DOC="docs/deploy/personal-server.md"
OS="$(uname -s)"

log_attempt() {
    printf '%s %s -> %s %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$OLD_SHA" "$NEW_SHA" "$1" \
        >> "$ROOT/deploys.log"
}

service_dir() {
    case "$OS" in
        Linux) systemctl --user show "$UNIT_NAME" -p WorkingDirectory --value 2> /dev/null || true ;;
        Darwin) /usr/libexec/PlistBuddy -c 'Print :WorkingDirectory' "$PLIST" 2> /dev/null || true ;;
        *)
            echo "Unsupported OS '$OS'." >&2
            exit 1
            ;;
    esac
}

stop_service() {
    case "$OS" in
        Linux) systemctl --user stop "$UNIT_NAME" ;;
        Darwin)
            launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
            for _ in $(seq 1 20); do
                launchctl print "gui/$(id -u)/$LABEL" > /dev/null 2>&1 || break
                sleep 0.5
            done
            ;;
    esac
}

healthy() {
    curl -sf --max-time 2 -o /dev/null "$BASE_URL/health" \
        && curl -sf --max-time 5 -o /dev/null "$BASE_URL/sessions?limit=1"
}

# ~30 s: the new build has to start and open the database.
verify() {
    for _ in $(seq 1 60); do
        healthy && return 0
        sleep 0.5
    done
    return 1
}

install_slot() {
    (cd "$1" && scripts/install_service.sh)
}

build_failed() {
    echo "$1" >&2
    log_attempt build-failed
    echo "Build failed; the service on $LIVE_NAME was not touched." >&2
    exit 1
}

prepare_idle() {
    if [ ! -d "$IDLE/.git" ]; then
        git clone --quiet "$(git -C "$LIVE" remote get-url origin)" "$IDLE" \
            || build_failed "Could not clone $IDLE."
    fi
    if [ -n "$(git -C "$IDLE" status --porcelain)" ]; then
        build_failed "$IDLE has uncommitted changes; commit or discard them first."
    fi
    git -C "$IDLE" fetch --quiet origin || build_failed "git fetch failed in $IDLE."
    git -C "$IDLE" checkout --quiet --detach "$NEW_SHA" \
        || build_failed "Could not check out $NEW_SHA in $IDLE."
    local node_major
    node_major="$(node --version 2> /dev/null | sed -n 's/^v\([0-9][0-9]*\).*/\1/p')"
    if [ -z "$node_major" ] || [ "$node_major" -lt 24 ]; then
        build_failed "Node.js 24+ is not on PATH (found '${node_major:-none}'); a non-interactive ssh shell may need PATH set to include it."
    fi
    make -C "$IDLE" sync web-install web-build || build_failed "make sync web-install web-build failed in $IDLE."
}

# Copy each existing root into the snapshot; the copy lands under a dot name
# and is renamed when complete, so a crash never leaves a partial snapshot
# that retention would count. Returns non-zero at the first failed step.
take_snapshot() {
    local pre="$BACKUPS/pre-deploy" partial stale
    SNAPSHOT="$pre/$STAMP-${OLD_SHA:0:7}"
    partial="$pre/.partial-$STAMP-${OLD_SHA:0:7}"
    mkdir -p "$pre" || return 1
    for stale in "$pre"/.partial-*; do
        if [ -e "$stale" ]; then rm -rf "$stale" || return 1; fi
    done
    mkdir "$partial" || return 1
    if [ -e "$DATA_ROOT" ]; then cp -a "$DATA_ROOT" "$partial/data" || return 1; fi
    if [ "$CONFIG_ROOT" != "$DATA_ROOT" ] && [ -e "$CONFIG_ROOT" ]; then
        cp -a "$CONFIG_ROOT" "$partial/config" || return 1
    fi
    mv "$partial" "$SNAPSHOT" || return 1
    local snaps=("$pre"/[0-9]*)
    local drop=$((${#snaps[@]} - 2)) i
    for ((i = 0; i < drop; i++)); do
        rm -rf "${snaps[$i]}" || return 1
    done
    echo "Snapshot: $SNAPSHOT"
}

restore_root() {
    local root="$1" saved="$2"
    if [ -e "$root" ]; then
        mv "$root" "$root.failed-$STAMP"
        MOVED+=("$root.failed-$STAMP")
    fi
    if [ -e "$saved" ]; then cp -a "$saved" "$root"; fi
}

rollback() {
    echo "The new build did not answer on $BASE_URL; rolling back to $LIVE_NAME." >&2
    MOVED=()
    stop_service || true
    restore_root "$DATA_ROOT" "$SNAPSHOT/data"
    if [ "$CONFIG_ROOT" != "$DATA_ROOT" ]; then
        restore_root "$CONFIG_ROOT" "$SNAPSHOT/config"
    fi
    if install_slot "$LIVE" && verify; then
        log_attempt rolled-back
        echo "Rolled back to $LIVE_NAME at ${OLD_SHA:0:12}; the failed data is in: ${MOVED[*]:-nothing}" >&2
        exit 1
    fi
    log_attempt rollback-failed
    echo "Rollback failed. Snapshot: $SNAPSHOT" >&2
    echo "Moved aside: ${MOVED[*]:-nothing}" >&2
    exit 2
}

main() {
    local rev="${1:-origin/main}" self slot
    self="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
    slot="$(basename "$self")"
    if [ "$slot" != slot-a ] && [ "$slot" != slot-b ]; then
        echo "Run this from a checkout named slot-a or slot-b (see $DOC)." >&2
        exit 1
    fi
    ROOT="$(dirname "$self")"

    if ! mkdir "$ROOT/.deploy.lock" 2> /dev/null; then
        echo "Another deploy holds $ROOT/.deploy.lock; remove it if no deploy is running." >&2
        exit 1
    fi
    trap 'rmdir "$ROOT/.deploy.lock"' EXIT

    local wd
    wd="$(service_dir)"
    if [ -n "$wd" ] && [ -d "$wd" ]; then wd="$(cd "$wd" && pwd -P)"; fi
    if [ "$wd" != "$ROOT/slot-a" ] && [ "$wd" != "$ROOT/slot-b" ]; then
        echo "The installed service does not run from $ROOT/slot-a or slot-b ('${wd:-none}')." >&2
        echo "Bootstrap with 'make service-install' in $ROOT/slot-a (see $DOC)." >&2
        exit 1
    fi
    LIVE="$wd"
    LIVE_NAME="$(basename "$LIVE")"
    if [ "$LIVE_NAME" = slot-a ]; then IDLE="$ROOT/slot-b"; else IDLE="$ROOT/slot-a"; fi
    OLD_SHA="$(git -C "$LIVE" rev-parse HEAD)"
    NEW_SHA="$rev"

    git -C "$LIVE" fetch --quiet origin || build_failed "git fetch failed in $LIVE."
    NEW_SHA="$(git -C "$LIVE" rev-parse --verify --quiet "$rev^{commit}")" \
        || { NEW_SHA="$rev"; build_failed "Unknown revision '$rev'."; }

    if [ "$OLD_SHA" = "$NEW_SHA" ] && healthy \
        && [ "$(readlink "$ROOT/current" 2> /dev/null || true)" = "$LIVE_NAME" ]; then
        log_attempt already-deployed
        echo "Already deployed: ${NEW_SHA:0:12} on $LIVE_NAME."
        exit 0
    fi

    local roots
    roots="$("$LIVE/.venv/bin/python" "$self/scripts/service_roots.py")" \
        || build_failed "Could not resolve the data roots with $LIVE/.venv/bin/python."
    DATA_ROOT="${roots%%$'\n'*}"
    roots="${roots#*$'\n'}"
    CONFIG_ROOT="${roots%%$'\n'*}"
    BACKUPS="${roots#*$'\n'}"

    prepare_idle

    STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
    stop_service
    if ! take_snapshot; then
        echo "The pre-deploy snapshot failed; restarting $LIVE_NAME without deploying." >&2
        install_slot "$LIVE" || true
        log_attempt rolled-back
        exit 1
    fi

    if install_slot "$IDLE" && verify; then
        ln -sfn "$(basename "$IDLE")" "$ROOT/current"
        log_attempt ok
        echo "Deployed ${OLD_SHA:0:12} ($LIVE_NAME) -> ${NEW_SHA:0:12} ($(basename "$IDLE"))."
        exit 0
    fi
    rollback
}

main "$@"
