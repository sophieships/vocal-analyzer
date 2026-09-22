#!/usr/bin/env bash
# Install (or remove) the vocal-analyzer web server as a run-at-login user
# service: starts at login, restarts on crash, binds 127.0.0.1:$PORT.
# macOS uses a launchd user agent; Linux uses a systemd --user unit.
#
# The service runs the venv's console script directly (not `uv run`) so a
# lockfile drift can never trigger a dependency re-sync inside the supervisor.
# It serves the frontend bundle in src/vocal_analyzer/web/build, which is not
# committed and must be built with Node.js 22.12+ and npm. The server refuses
# to start when that bundle is missing or older than the frontend sources, so
# restarting the service after `git pull` is not enough: run `make sync` and
# then `make service-install` again. That target installs the npm packages,
# builds the bundle and then runs this script (the installer is idempotent).
#
# Usage:  make service-install      (or scripts/install_service.sh after
#                                    `make web-install web-build`)
#         scripts/install_service.sh --uninstall
set -euo pipefail

LABEL="com.vocal-analyzer.serve"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
UNIT_NAME="vocal-analyzer.service"
UNIT_PATH="$HOME/.config/systemd/user/$UNIT_NAME"
LOG_DIR="$HOME/Library/Logs/vocal-analyzer"
SERVICE_CONFIG_DIR="$HOME/.config/vocal-analyzer"
ENV_FILE="$SERVICE_CONFIG_DIR/service.env"
PORT="${VOCAL_PORT:-8642}"
HEALTH_URL="http://127.0.0.1:$PORT/api/v1/health"

OS="$(uname -s)"

# --- Uninstall (needs no repo context — usable even if the checkout moved) ---

uninstall_macos() {
    launchctl bootout "gui/$(id -u)/$LABEL" 2> /dev/null || true
    rm -f "$PLIST"
    echo "Removed $LABEL (plist deleted; service stopped if it was running)."
}

uninstall_linux() {
    systemctl --user disable --now "$UNIT_NAME" 2> /dev/null || true
    rm -f "$UNIT_PATH"
    systemctl --user daemon-reload 2> /dev/null || true
    echo "Removed $UNIT_NAME (unit deleted; service stopped if it was running)."
}

if [ "${1:-}" = "--uninstall" ]; then
    case "$OS" in
        Darwin) uninstall_macos ;;
        Linux) uninstall_linux ;;
        *)
            echo "Unsupported OS '$OS'; nothing to uninstall." >&2
            exit 1
            ;;
    esac
    exit 0
fi

# --- Shared install preflight ---

REPO_ROOT="$(git rev-parse --show-toplevel)"
BINARY="$REPO_ROOT/.venv/bin/vocal-analyzer"

if [ ! -x "$BINARY" ]; then
    echo "Missing $BINARY — run 'make sync' first." >&2
    exit 1
fi

# Catch a venv synced without the web extra — or a broken install (e.g. an
# arch-mismatched wheel) — before the supervisor loops on it. Show the real
# error: "run make sync" is wrong advice for a broken-but-present install.
if ! import_err="$("$REPO_ROOT/.venv/bin/python" -c "import uvicorn, fastapi" 2>&1)"; then
    echo "Web dependencies missing or broken in .venv — run 'make sync'. Details:" >&2
    printf '%s\n' "$import_err" >&2
    exit 1
fi

# The server exits at startup without a current frontend bundle; report that
# here instead of leaving the service manager to restart it in a loop.
if ! bundle_err="$("$REPO_ROOT/.venv/bin/python" -m vocal_analyzer.web.frontend_bundle 2>&1)"; then
    printf '%s\n' "$bundle_err" >&2
    echo "'make service-install' builds the frontend before installing the service." >&2
    exit 1
fi

# Keep a previously configured key on reinstall when no replacement is supplied.
mkdir -p "$SERVICE_CONFIG_DIR"
chmod 700 "$SERVICE_CONFIG_DIR"
"$REPO_ROOT/.venv/bin/python" - "$ENV_FILE" <<'PYENV'
import json
import os
import sys
from pathlib import Path

path = Path(sys.argv[1])
if "VOCAL_WEB_SECRET" in os.environ or not path.exists():
    secret = os.environ.get("VOCAL_WEB_SECRET", "")
    if any(ord(c) < 32 or ord(c) == 127 for c in secret):
        sys.exit("VOCAL_WEB_SECRET must not contain control characters")
    # An empty VOCAL_WEB_SECRET is the documented way to disable the guard, and
    # a stale empty export looks the same — say which key is being cleared.
    if not secret and path.exists() and json.loads(path.read_text().split("=", 1)[1]):
        print(
            f"VOCAL_WEB_SECRET is empty — clearing the key in {path}; "
            "the write guard will be off."
        )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write("VOCAL_WEB_SECRET=" + json.dumps(secret, ensure_ascii=False) + "\n")
else:
    path.chmod(0o600)
PYENV

# --- Install (macOS launchd) ---

install_macos() {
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
        <string>$REPO_ROOT/.venv/bin/python</string>
        <string>$REPO_ROOT/scripts/run_service.py</string>
        <string>$ENV_FILE</string>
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
}

# --- Install (Linux systemd --user) ---

install_linux() {
    if ! command -v systemctl > /dev/null 2>&1; then
        echo "systemctl not found — this Linux branch needs systemd (a --user manager)." >&2
        exit 1
    fi

    mkdir -p "$(dirname "$UNIT_PATH")"

    # No PATH override here: a systemd --user unit inherits the user manager's
    # environment, which already includes the distro's ffmpeg on PATH.
    # EnvironmentFile= takes the rest of the line verbatim, so the path is
    # unquoted: systemd would read a leading quote as part of the filename,
    # reject it as not absolute, and start the server without the secret.
    cat > "$UNIT_PATH" <<UNIT
[Unit]
Description=vocal-analyzer web server
After=network-online.target
Wants=network-online.target

[Service]
EnvironmentFile=$ENV_FILE
ExecStart=$BINARY serve --host 127.0.0.1 --port $PORT --no-open
WorkingDirectory=$REPO_ROOT
Restart=on-failure
RestartSec=2

[Install]
WantedBy=default.target
UNIT

    systemctl --user daemon-reload
    systemctl --user enable "$UNIT_NAME"
    # restart (not just start) so a re-install picks up the rewritten unit even
    # when the service was already running.
    systemctl --user restart "$UNIT_NAME"

    for _ in $(seq 1 20); do
        if curl -sf --max-time 2 "$HEALTH_URL" > /dev/null 2>&1; then
            echo "Service $UNIT_NAME is up: http://127.0.0.1:$PORT"
            echo "Logs: journalctl --user -u $UNIT_NAME -f"
            echo "For boot-without-login: loginctl enable-linger $USER"
            exit 0
        fi
        sleep 0.5
    done

    echo "Service installed but $HEALTH_URL never answered (it may be crash-looping)." >&2
    echo "--- recent logs ---" >&2
    journalctl --user -u "$UNIT_NAME" -n 20 --no-pager >&2 || true
    exit 1
}

case "$OS" in
    Darwin) install_macos ;;
    Linux) install_linux ;;
    *)
        echo "Unsupported OS '$OS' — this installer supports macOS (launchd) and Linux (systemd)." >&2
        exit 1
        ;;
esac
