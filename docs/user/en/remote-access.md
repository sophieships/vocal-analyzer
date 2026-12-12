---
title: Use it from another device
slug: remote-access
category: how-to
versions: installed
---

# Use it from another device

This page sets up one computer as the server and lets your phone or another device use it over your private [Tailscale](https://tailscale.com) network. Nothing is exposed to the public internet, and recordings stay on the server. It assumes the native install from [Install and run](/docs/install#without-docker).

## Run it at login

```bash
make sync
make service-install
```

`make service-install` builds the interface and installs a service that starts the server at login, restarts it if it crashes and listens on `127.0.0.1:8642` only. On macOS it is a launchd agent that logs to `~/Library/Logs/vocal-analyzer/serve.log`; on Linux it is a systemd user service (logs: `journalctl --user -u vocal-analyzer`). A Linux user service runs only while you are logged in; run `loginctl enable-linger $USER` once to start it at boot. After a `git pull`, run both commands again. `make service-uninstall` removes the service.

On Apple Silicon the native server can use the MLX transcription backend, which Docker can't.

## Reach it over Tailscale

Install Tailscale and log in on the server and on your phone, with MagicDNS and HTTPS certificates turned on in the tailnet admin console (both are on by default for new tailnets). Find the server's full DNS name in the Tailscale admin console. Use that name in place of `<machine>.<tailnet>.ts.net`.

Before opening the port, restrict access to it to the devices that should read your recordings. Review existing [Tailscale grants](https://tailscale.com/docs/features/access-control/grants) and remove any broader rules that still allow other devices to reach this server and port.

On the server, set an access key and allow the tailnet hostname. Save the key in your password manager.

```bash
export VOCAL_WEB_SECRET="$(openssl rand -base64 24)"
export VOCAL_ALLOWED_HOSTS='<machine>.<tailnet>.ts.net'
make service-install
make service-verify
make tailnet-on
```

`make tailnet-on` checks that the running server answers the tailnet name and has its access-key guard enabled before configuring Serve. It prints the HTTPS address. Tailscale provides the certificate and forwards requests to the server. HTTPS lets the browser use the microphone. `make tailnet-off` stops serving the app to the tailnet.

The installer retains names and the key when you reinstall without setting the variables. Separate several allowed names with commas.

On the phone, with Tailscale connected, open that address in Safari and choose Share → **Add to Home Screen**. The app then opens full-screen with its own icon.

## Security

- The server has no accounts. Any device your tailnet policy allows to reach this port can read your recordings. Verify both a permitted device and a device that should be denied before you rely on the policy.
- Keep the server on `127.0.0.1` and let Tailscale expose it. Never bind it to `0.0.0.0` on a local network. `vocal-analyzer serve --host` with an address other devices can reach prints a warning when no access key is set. With `--host <address>` the server answers that address; with `--host 0.0.0.0` it answers only the loopback names and the names you allow with `VOCAL_ALLOWED_HOSTS` or `--allow-host <name>`.
- Requests addressed to any other name are refused. This stops a web page on another site whose name its owner points at your computer from reading your recordings.
- Never use `tailscale funnel`; it puts the server on the public internet.
- Tailscale requests a public certificate, so the machine name appears in public Certificate Transparency logs. Rename the machine in the Tailscale admin console before turning this on if the name is personal.

## Require an access key for changes

The server refuses changes sent by a web page from another site. An access key also protects writes and live Practice from other programs on devices that can reach the server. The localhost-only install works without a key. Set one before giving another device access:

```bash
export VOCAL_WEB_SECRET="$(openssl rand -base64 24)"
make service-install
make service-verify
```

The installer saves the key in `~/.config/vocal-analyzer/service.env`, readable only by you, and keeps it when you reinstall without setting the variable. To turn the key off, stop tailnet exposure first, then install with `VOCAL_WEB_SECRET=""`. `make service-verify` checks that the running server refuses a change without the key and accepts it with the key. For Docker, export the variable, and `VOCAL_ALLOWED_HOSTS` if you need it, before `make up`.

With the key set, every upload, save, delete and settings change, and live Practice, needs the key. Reading existing recordings does not. On each device, go to Settings → **Remote access** → **Access key** and paste the key; it is stored only on that device. The status reads **Key accepted and saved on this device.** when the server accepts it. Scripts send the key in an `X-Vocal-Auth` header.

## Notes

- `VOCAL_PORT` changes the port: `VOCAL_PORT=9000 make service-install`, then `VOCAL_PORT=9000 make tailnet-on`.
- The server must be awake. On a desktop Mac, turn off automatic sleep in System Settings → Energy.
- The macOS log file grows without limit; delete it occasionally.
- Live Practice sends about 1.5 Mbps of audio from the phone. Wi-Fi handles this easily; on mobile data it depends on your upload speed.

## If it doesn't work

- **The service doesn't start:** on macOS, read the end of `~/Library/Logs/vocal-analyzer/serve.log`, or run `launchctl print gui/$UID/com.vocal-analyzer.serve`.
- **The address doesn't open:** run `tailscale serve status` on the server and check that Tailscale is connected on the phone.
- **The page says "This server does not answer requests for" the address:** allow the name with `VOCAL_ALLOWED_HOSTS=<machine>.<tailnet>.ts.net make service-install` ([Reach it over Tailscale](#reach-it-over-tailscale)).
- **Saving fails on the phone:** the server has an access key and this device doesn't have it, or has a different one. Check Settings → **Remote access**.
- **Live Practice keeps disconnecting:** WebSocket connections have been reported to drop through `tailscale serve` in some setups. Please open an issue if this happens.
