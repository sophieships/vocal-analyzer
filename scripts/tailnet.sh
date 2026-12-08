#!/usr/bin/env bash
# Expose (or stop exposing) the local vocal-analyzer server to your Tailscale
# tailnet over HTTPS.
#
# `tailscale serve` terminates TLS in tailscaled with an auto-renewed
# Let's Encrypt certificate for this machine's ts.net name, then proxies to
# the loopback-only server — the server itself never listens beyond
# 127.0.0.1, and only devices on your tailnet can reach it. The real HTTPS
# origin is what lets Safari/WebViews grant microphone access (getUserMedia
# requires a secure context; plain http:// over a LAN/VPN IP is blocked).
#
# Usage:  scripts/tailnet.sh on|off|status
set -euo pipefail

PORT="${VOCAL_PORT:-8642}"

# The Mac App Store / standalone GUI app doesn't put `tailscale` on PATH.
if command -v tailscale > /dev/null 2>&1; then
    TAILSCALE="tailscale"
elif [ -x "/Applications/Tailscale.app/Contents/MacOS/Tailscale" ]; then
    TAILSCALE="/Applications/Tailscale.app/Contents/MacOS/Tailscale"
else
    echo "tailscale CLI not found (install Tailscale, or add it to PATH)." >&2
    exit 1
fi

require_connected() {
    if ! "$TAILSCALE" status > /dev/null 2>&1; then
        echo "Tailscale is installed but not connected — open the Tailscale app and log in first." >&2
        exit 1
    fi
}

dns_name() {
    # Self.DNSName ends with a trailing dot: strip it.
    "$TAILSCALE" status --json | python3 -c \
        'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'
}

case "${1:-}" in
    on)
        require_connected
        if ! url="$(dns_name)" || [ -z "$url" ]; then
            echo "The tailnet DNS name is unavailable. Check that MagicDNS is enabled." >&2
            exit 1
        fi

        # Verify the running server using the same Host that Serve forwards.
        # A key set in this shell alone says nothing about the running guard.
        if ! curl --fail --silent --max-time 5 -H "Host: $url" \
            "http://127.0.0.1:$PORT/api/v1/health" |
            python3 -c 'import json,sys; health=json.load(sys.stdin); sys.exit(not (
                health.get("status") == "ok" and health.get("shared_secret_enabled") is True
            ))' 2>/dev/null; then
            echo "Start the service with $url in VOCAL_ALLOWED_HOSTS and a configured access key before enabling Tailscale Serve." >&2
            echo "See /docs/remote-access for setup." >&2
            exit 1
        fi

        "$TAILSCALE" serve --bg --https=443 "http://127.0.0.1:$PORT"
        echo "Serving to your tailnet: https://$url"
        echo "Only grant trusted devices access to this server's HTTPS port. The access key protects changes and live Practice."
        ;;
    off)
        "$TAILSCALE" serve --https=443 off
        echo "Stopped tailnet exposure."
        ;;
    status)
        "$TAILSCALE" serve status
        ;;
    *)
        echo "Usage: scripts/tailnet.sh on|off|status" >&2
        exit 2
        ;;
esac
