# Personal server: run at login, use from your phone

This guide turns one Mac into the always-on analysis server and any other
device (iPhone included) into a thin client — the same UI, reached over
your private Tailscale network. Nothing here exposes the server to the
public internet, and recordings never leave hardware you own.

```
iPhone / other devices                 Mac (server of record)
┌─────────────────────┐   tailnet    ┌──────────────────────────────┐
│ Safari / Home-Screen │◄───HTTPS───►│ tailscale serve (TLS, :443)  │
│ web app              │     WSS     │  └─► serve on 127.0.0.1:8642 │
└─────────────────────┘              └──────────────────────────────┘
```

## Why native (not Docker) for this setup

The launchd service runs the server natively so it starts at login without
Docker Desktop, and — on Apple Silicon — so transcription can use the
`mlx-whisper` backend, which the Linux container can never offer.

## 1. Run the server as a login service

```bash
make sync             # install all extras into .venv
make service-install  # npm ci, builds the frontend, writes + loads a launchd user agent
```

`make service-install` needs Node.js 22.12+ and npm: the frontend bundle in
`src/vocal_analyzer/web/build/` is not committed, so the target installs the
npm packages and builds it before installing the service.

The service binds `127.0.0.1:8642` only, restarts on crash, starts at
login, and logs to `~/Library/Logs/vocal-analyzer/serve.log`. The server
refuses to start when the frontend bundle is missing or was built from
different frontend sources, so restarting the service after a `git pull` is
not enough. After a `git pull` or dependency change, run
`make sync && make service-install` again (the installer is idempotent).
Remove it with `make service-uninstall`.

On Linux, `make service-install` writes a systemd `--user` unit to
`~/.config/systemd/user/vocal-analyzer.service` and runs
`systemctl --user enable --now` instead — same `make service-install` /
`make service-uninstall` commands, logs via `journalctl --user -u
vocal-analyzer`. A `--user` service only runs while you are logged in;
for boot-without-login run `loginctl enable-linger $USER` once. (The Linux
path is validated by review and `bash -n`; it is not exercised on CI.)

Native installs can prefetch the Whisper weights so the first transcription
does not block on a download (or fail offline):

```bash
uv run vocal-analyzer warm-whisper --model small
```

Run `uv run vocal-analyzer doctor` to see which optional capabilities
(transcription, speaker similarity, ffmpeg) are installed on this host.

## 2. Expose it to your tailnet

Prerequisites: [Tailscale](https://tailscale.com) installed and logged in
on the Mac and on your phone, MagicDNS + HTTPS certificates enabled in the
tailnet admin console (both are on by default for new tailnets).

```bash
make tailnet-on
# → Serving to your tailnet: https://<machine>.<tailnet>.ts.net
```

`tailscale serve` terminates TLS with an auto-renewed Let's Encrypt
certificate and proxies to the loopback server. The HTTPS origin matters:
microphone capture (`getUserMedia`) requires a secure context, so a plain
`http://` LAN or Tailscale IP would load the UI but block the mic.

`make tailnet-off` stops the exposure; `scripts/tailnet.sh status` shows
the current proxy config.

## 3. Install on the phone

Open `https://<machine>.<tailnet>.ts.net` in Safari on the phone (with
Tailscale connected), then Share → **Add to Home Screen**. The app
installs standalone with its own icon — no App Store, no signing.

## Security model — read this once

- The server ships with **no authentication of its own**; the tailnet boundary
  is the access control. Anyone on your tailnet can read your sessions, so
  keep the tailnet personal (or restrict access with Tailscale ACLs). For a
  cheap extra layer on write access, set a shared secret (below).
- Never bind the server to `0.0.0.0` on a LAN. Keep it on loopback and let
  `tailscale serve` do the exposure.
- Do **not** use `tailscale funnel` — that is public-internet exposure.

## Optional: require a shared secret on writes

Exposing the app at a *known* tailnet hostname widens one specific hole: a
malicious web page you visit on any device can script a cross-site
`POST`/`PUT`/`PATCH`/`DELETE` at `https://<machine>.<tailnet>.ts.net/api/...`
(an upload is a CORS-*simple* request, so the browser sends it with no
preflight). It cannot read the response, but it can still trigger writes —
queue analyses, fill your disk, delete sessions.

Set a shared secret to close that hole. It is **off by default** — localhost
stays zero-config — and turns on when the `VOCAL_WEB_SECRET` environment
variable is present:

```bash
# Generate a key and install the service with it (native launchd/systemd):
export VOCAL_WEB_SECRET="$(openssl rand -base64 24)"
make service-install
make service-verify
```

Pass the same variable to `make up` for Docker, or export it before
`vocal-analyzer serve`. Keep it out of shell history / committed files; it is a
credential, which is why it lives in an env var rather than `config.toml`.
The native installer persists it in `~/.config/vocal-analyzer/service.env`
(mode `0600`, containing directory `0700`); launchd loads it through the service
wrapper and systemd uses `EnvironmentFile`. Reinstalling without a replacement
preserves the key. To disable it explicitly, install with `VOCAL_WEB_SECRET=""`.
Keep the generated key in your password manager for entering on client devices.
Docker Compose passes the exported variable into the container.

`make service-verify` checks a harmless unauthenticated POST is rejected and the
same authenticated POST succeeds. It reads the exported key, or the native env
file when no variable is exported; it fails if the guard is off. Use `VOCAL_PORT`
for a non-default port. `/api/v1/health` reports only `shared_secret_enabled` as
a boolean, never the credential.

With the secret set:

- **Every mutating API route** (`POST`/`PUT`/`PATCH`/`DELETE` under `/api/`)
  requires the key in the `X-Vocal-Auth` header, compared in constant time. A
  missing key returns `401 auth_required`; a wrong one `403 auth_invalid`. All
  read-only `GET`s stay open.
- **The realtime practice WebSocket** requires the same access key in a
  `vocal-auth.<base64url-encoded UTF-8 key>` subprotocol, checked before it reads
  any message. The bundled browser client uses the key saved in Settings. Browser
  origins must match `Host`; `X-Forwarded-Host` is ignored, so proxies must retain
  the public `Host`. Non-browser clients may omit `Origin` but still need the key.
  With no secret configured, missing-Origin admission remains unchanged.
  See [the realtime protocol](../api/realtime.md) for encoding details.

### Tell each device its key

The bundled UI reads the key from **Settings → Remote access → Access key** and
stores it on that device (browser `localStorage`, never sent back to the
server), then attaches it to every write automatically — uploads on Analyze,
save/delete on Practice and Home, and preference changes. Set it once per
device:

1. On the phone, open the app (`https://<machine>.<tailnet>.ts.net`) and go to
   **Settings**. The Remote access row shows *"This server requires a key."*
2. Paste the same value you set as `VOCAL_WEB_SECRET` and tab out — it saves
   immediately. Uploads and practice saves now work; without it they are
   refused.

A device that has not been given the key can still browse existing sessions
(reads are open) but cannot upload, record-and-save, or delete.

Non-browser callers (scripts, `curl`) send the key directly:

```bash
curl -H "X-Vocal-Auth: $VOCAL_WEB_SECRET" -X DELETE \
  https://<machine>.<tailnet>.ts.net/api/v1/sessions/<id>
```

## Privacy notes

- `tailscale serve` requests a public Let's Encrypt certificate, so the
  machine name (`<machine>.<tailnet>.ts.net`) lands in public Certificate
  Transparency logs. Pick a machine name you'd be comfortable seeing in a
  public index; rename in the Tailscale admin console before enabling.
- Voice recordings and analysis results stay on the Mac
  (`~/Library/Application Support/vocal-analyzer`) — back that directory
  up (Time Machine covers it) and note that audio dominates its size.

## Operational notes

- The port defaults to `8642`. To use a different one, set `VOCAL_PORT`
  before installing the service or exposing the tailnet
  (`VOCAL_PORT=9000 make service-install`, `VOCAL_PORT=9000 make tailnet-on`).
  For Docker, `VOCAL_PORT` remaps the host port and `VOCAL_MEM_LIMIT`
  (default `2g`) caps the container's memory (`VOCAL_PORT=9000 make up`);
  the container-internal port stays `8642`.
- The Mac must be awake to serve. On a desktop: System Settings → Energy →
  prevent automatic sleeping (or `sudo pmset -a sleep 0`). A sleeping
  laptop means "wake the Mac first".
- `~/Library/Logs/vocal-analyzer/serve.log` grows unbounded for an
  always-on service; prune it occasionally (or add a `newsyslog.d` rule).
- The realtime practice gauge streams ~1.5 Mbps of PCM upstream from the
  phone. On Wi-Fi (even via Tailscale) this is imperceptible; on cellular
  it depends on your uplink, and the gauge's rolling-median design
  tolerates the extra jitter.
- Job progress (file analysis) streams over SSE and survives phone
  lock/reconnect — jobs are durable on the server and the UI re-fetches on
  reopen.

## Verify the setup

```bash
curl -s https://<machine>.<tailnet>.ts.net/api/v1/health   # from any tailnet device
```

Then, from the phone: upload a recording on the Analyze surface (exercises
the REST + SSE path) and run the Practice gauge for a few minutes (the
WebSocket path). If the gauge disconnects repeatedly, see the
troubleshooting note below.

## Troubleshooting

- **Service won't start:** `launchctl print gui/$UID/com.vocal-analyzer.serve`
  and `tail -50 ~/Library/Logs/vocal-analyzer/serve.log`.
- **`https://…ts.net` unreachable:** check `tailscale serve status` on the
  Mac and that the phone's Tailscale is connected; then
  `tailscale ping <machine>` from the phone's Tailscale app.
- **Practice gauge drops through the proxy:** there are open reports of
  WebSocket connections dropping through `tailscale serve` under some
  configurations. The fallback is to skip the proxy: run uvicorn with TLS
  directly using certificates from `tailscale cert` and bind to the
  Tailscale interface. File an issue if you hit this — the `serve` command
  can grow `--ssl-certfile/--ssl-keyfile` passthrough.
