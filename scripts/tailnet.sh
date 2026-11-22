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
        # Keep tailscale's own output visible — it reports the mapping and
        # cert-provisioning notes.
        "$TAILSCALE" serve --bg --https=443 "http://127.0.0.1:$PORT"
        # A blank URL framed as success is worse than an error: fail loudly
        # if the DNS name can't be read (MagicDNS off, JSON shape change).
        if ! url="$(dns_name)" || [ -z "$url" ]; then
            echo "serve accepted the config but the tailnet DNS name is unavailable (MagicDNS enabled?)." >&2
            echo "Check: $TAILSCALE serve status" >&2
            exit 1
        fi
        echo "Serving to your tailnet: https://$url"
        echo "(HTTPS only, tailnet-only — not public internet exposure. First run may take"
        echo " a few seconds while the Let's Encrypt certificate provisions.)"
        # tailscale serve forwards the tailnet name as the Host header, and the server
        # answers only the names it was given. Ask it the way a tailnet request would.
        status="$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 \
            -H "Host: $url" "http://127.0.0.1:$PORT/api/v1/health" || true)"
        if [ "$status" = "400" ]; then
            echo "The server does not answer requests for $url yet. Allow the name, then reinstall:" >&2
            echo "  VOCAL_ALLOWED_HOSTS=$url make service-install" >&2
        elif [ "$status" != "200" ]; then
            echo "Could not reach the server on 127.0.0.1:$PORT to check that it answers $url." >&2
        fi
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
