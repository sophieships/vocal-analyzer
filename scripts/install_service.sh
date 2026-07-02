#!/usr/bin/env bash
# Install (or remove) the vocal-analyzer web server as a macOS launchd user
# service: starts at login, restarts on crash, binds 127.0.0.1:8642.
#
# The service runs the venv's console script directly (not `uv run`) so a
# lockfile drift can never trigger a dependency re-sync inside launchd;
# after `git pull` or dependency changes, run `make sync` and then
# `make service-install` again (the installer is idempotent).
#
# Usage:  scripts/install_service.sh [--uninstall]
set -euo pipefail

LABEL="com.vocal-analyzer.serve"
REPO_ROOT="$(git rev-parse --show-toplevel)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/vocal-analyzer"
BINARY="$REPO_ROOT/.venv/bin/vocal-analyzer"
HEALTH_URL="http://127.0.0.1:8642/api/v1/health"

if [ "$(uname -s)" != "Darwin" ]; then
    echo "launchd services are macOS-only; on Linux use a systemd user unit." >&2
    exit 1
fi

uninstall() {
    launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
    rm -f "$PLIST"
    echo "Removed $LABEL (plist deleted, service stopped)."
}

if [ "${1:-}" = "--uninstall" ]; then
    uninstall
    exit 0
fi

if [ ! -x "$BINARY" ]; then
    echo "Missing $BINARY — run 'make sync' first." >&2
    exit 1
fi

# Catch a venv synced without the web extra before launchd loops on it.
if ! "$REPO_ROOT/.venv/bin/python" -c "import uvicorn, fastapi" 2> /dev/null; then
    echo "Web dependencies not installed in .venv — run 'make sync' first." >&2
    exit 1
fi

mkdir -p "$LOG_DIR" "$(dirname "$PLIST")"

# PATH must reach ffmpeg (Homebrew) for whisper transcription; launchd
# provides only /usr/bin:/bin by default.
cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$BINARY</string>
        <string>serve</string>
        <string>--no-open</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$REPO_ROOT</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardOutPath</key>
    <string>$LOG_DIR/serve.log</string>
    <key>StandardErrorPath</key>
    <string>$LOG_DIR/serve.log</string>
</dict>
</plist>
PLIST

# Idempotent reinstall: bootout is a no-op when the service isn't loaded.
launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

# Bounded readiness probe (~10s) so failures surface here, not silently in
# the log file.
for _ in $(seq 1 20); do
    if curl -sf --max-time 2 "$HEALTH_URL" > /dev/null 2>&1; then
        echo "Service $LABEL is up: http://127.0.0.1:8642 (logs: $LOG_DIR/serve.log)"
        exit 0
    fi
    sleep 0.5
done

echo "Service installed but $HEALTH_URL is not answering yet." >&2
echo "Check: launchctl print gui/$(id -u)/$LABEL  and  tail -50 $LOG_DIR/serve.log" >&2
exit 1
