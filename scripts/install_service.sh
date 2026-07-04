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
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG_DIR="$HOME/Library/Logs/vocal-analyzer"
PORT="${VOCAL_PORT:-8642}"
HEALTH_URL="http://127.0.0.1:$PORT/api/v1/health"

if [ "$(uname -s)" != "Darwin" ]; then
    echo "launchd services are macOS-only; on Linux use a systemd user unit." >&2
    exit 1
fi

# Uninstall needs no repo context — keep it usable even if the checkout
# moved or is gone.
if [ "${1:-}" = "--uninstall" ]; then
    launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
    rm -f "$PLIST"
    echo "Removed $LABEL (plist deleted; service stopped if it was running)."
    exit 0
fi

REPO_ROOT="$(git rev-parse --show-toplevel)"
BINARY="$REPO_ROOT/.venv/bin/vocal-analyzer"

if [ ! -x "$BINARY" ]; then
    echo "Missing $BINARY — run 'make sync' first." >&2
    exit 1
fi

# Catch a venv synced without the web extra — or a broken install (e.g. an
# arch-mismatched wheel) — before launchd loops on it. Show the real error:
# "run make sync" is wrong advice for a broken-but-present install.
if ! import_err="$("$REPO_ROOT/.venv/bin/python" -c "import uvicorn, fastapi" 2>&1)"; then
    echo "Web dependencies missing or broken in .venv — run 'make sync'. Details:" >&2
    printf '%s\n' "$import_err" >&2
    exit 1
fi

# Stop any prior instance of this service first, so the port check below
# sees only foreign listeners. bootout is async — a free port is NOT enough
# (bootstrap races the job teardown and fails with "Bootstrap failed: 5"),
# so wait until launchd no longer knows the label at all.
launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
for _ in $(seq 1 20); do
    launchctl print "gui/$(id -u)/$LABEL" > /dev/null 2>&1 || break
    sleep 0.5
done

# A foreign listener (docker `make up`, a stray dev-serve) would make the
# launchd job crash-loop on EADDRINUSE while the health probe below gets a
# 200 from the wrong process and reports false success. Refuse instead.
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN > /dev/null 2>&1; then
    echo "Port $PORT is already in use by another process (docker 'make up'? a dev-serve?)." >&2
    echo "Stop it first — otherwise the login service would crash-loop behind it." >&2
    exit 1
fi

mkdir -p "$LOG_DIR" "$(dirname "$PLIST")"

# launchd gives jobs only /usr/bin:/bin:/usr/sbin:/sbin — no Homebrew — so
# ffmpeg (whisper transcription) needs the explicit prefix dirs.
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
        <string>--port</string>
        <string>$PORT</string>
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

if ! launchctl bootstrap "gui/$(id -u)" "$PLIST"; then
    echo "launchctl bootstrap failed — a previous instance may still be unloading. Try:" >&2
    echo "  launchctl bootout gui/$(id -u)/$LABEL; make service-install" >&2
    echo "Details: launchctl print gui/$(id -u)/$LABEL" >&2
    exit 1
fi

# Bounded readiness probe (~10s). The port-conflict guard above means a 200
# here can only come from our own service.
for _ in $(seq 1 20); do
    if curl -sf --max-time 2 "$HEALTH_URL" > /dev/null 2>&1; then
        echo "Service $LABEL is up: http://127.0.0.1:$PORT (logs: $LOG_DIR/serve.log)"
        exit 0
    fi
    sleep 0.5
done

echo "Service installed but $HEALTH_URL never answered (it may be crash-looping)." >&2
echo "--- last 20 lines of $LOG_DIR/serve.log ---" >&2
tail -20 "$LOG_DIR/serve.log" >&2 || true
echo "More: launchctl print gui/$(id -u)/$LABEL" >&2
exit 1
