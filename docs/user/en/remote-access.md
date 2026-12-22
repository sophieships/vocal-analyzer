---
title: Use it from another device
slug: remote-access
category: how-to
versions: installed
---

# Use it from another device

Browsers block microphone access on plain `http://` pages from another device. Keep Vocal Analyzer bound to `127.0.0.1` and reach it over HTTPS through [Tailscale](https://tailscale.com), a private network between your own devices.

In the installed app, the access key protects changes; it does not stop anyone who can reach the address from reading recordings. Never use `tailscale funnel` or bind to `0.0.0.0`.

## Setup

1. Install and sign in to Tailscale on the server and your phone, with MagicDNS and HTTPS enabled. Restrict your [Tailscale access policy](https://tailscale.com/docs/features/access-control/grants) so only trusted devices can reach this server's HTTPS port. Note that Tailscale HTTPS certificates record your machine's `.ts.net` name in public Certificate Transparency logs.
2. Find the server's `.ts.net` hostname with `tailscale status`.
3. Set an access key and allowed hostname, then install the login service (or export both variables before every `make up` in Docker, or before `uv run vocal-analyzer serve --no-open`):

```bash
export VOCAL_WEB_SECRET="$(openssl rand -base64 24)"
export VOCAL_ALLOWED_HOSTS="<machine>.<tailnet>.ts.net"
make service-install
make service-verify
make tailnet-on
```

Save the access key in your password manager. `make tailnet-on` checks that the key and host allowlist are active, then serves `http://127.0.0.1:8642` over HTTPS on your tailnet.

4. On your phone, open `https://<machine>.<tailnet>.ts.net`, go to **Settings**, open **Remote access** and paste the key into **Access key**. The key stays saved on that device.

## Turn it off

Run `make tailnet-off` (or `tailscale serve --https=443 off`) to stop tailnet exposure. Run `make service-uninstall` to remove the login service.
