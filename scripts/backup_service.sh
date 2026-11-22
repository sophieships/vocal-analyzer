#!/usr/bin/env bash
# Export a backup (.vab) from the running service into DEST and keep the newest
# VOCAL_BACKUP_KEEP (default 7) of them. DEST defaults to <backups>/nightly,
# where <backups> is the folder beside the data root named "<data root>-backups".
# See docs/deploy/personal-server.md for the nightly timer.
#
# Usage:  make service-backup
#         scripts/backup_service.sh [DEST]
#
# No heredocs: see install_service.sh (#981).
set -euo pipefail

PORT="${VOCAL_PORT:-8642}"
KEEP="${VOCAL_BACKUP_KEEP:-7}"
case "$KEEP" in
    '' | *[!0-9]*)
        echo "VOCAL_BACKUP_KEEP must be a whole number, got '$KEEP'." >&2
        exit 1
        ;;
esac

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
if [ -n "${1:-}" ]; then
    DEST="$1"
else
    roots="$("$REPO/.venv/bin/python" "$REPO/scripts/service_roots.py")"
    DEST="${roots##*$'\n'}/nightly"
fi
mkdir -p "$DEST"

NAME="vocal-analyzer-$(date -u +%Y%m%dT%H%M%SZ).vab"
PARTIAL="$DEST/$NAME.partial"
trap 'rm -f "$PARTIAL"' EXIT

if ! curl -sSf --max-time 1800 -o "$PARTIAL" "http://127.0.0.1:$PORT/api/v1/backup"; then
    echo "Backup download from 127.0.0.1:$PORT failed; nothing was kept." >&2
    exit 1
fi
mv "$PARTIAL" "$DEST/$NAME"
echo "Backup: $DEST/$NAME"

backups=("$DEST"/vocal-analyzer-*.vab)
drop=$((${#backups[@]} - KEEP))
for ((i = 0; i < drop; i++)); do
    rm -f "${backups[$i]}"
done
