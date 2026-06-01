---
title: Live microphone preview
slug: realtime
category: how-to
---

# Live microphone preview

The Live Mic mode streams microphone audio from your browser to the
local Vocal Analyzer server and shows low-latency preview metrics while
you speak. It is meant for quick feedback during practice. The saved
report after you press **Stop** is still produced by the normal batch
analysis pipeline.

## Requirements

Live preview needs a browser that supports microphone capture,
AudioWorklet, and same-origin WebSockets. It works on `localhost` and
`127.0.0.1` without HTTPS because browsers treat local origins as
trusted for microphone access. Use the same origin consistently:
`http://localhost:8642` and `http://127.0.0.1:8642` are separate sites
for browser permissions.

If you expose the app from another host name, LAN address, or public
domain, local-origin exceptions no longer apply. Use HTTPS, an
authenticating reverse proxy, and the deployment hardening controls in
the Docker docs before allowing microphone capture from that origin.

When the browser asks for permission, choose the microphone you intend
to use. If permission is denied, the dashboard will show an error and
you can allow the site in browser settings before trying again.

## What the live numbers mean

Live values are previews, not the final analysis. They are computed from
short trailing windows so the display can update quickly:

- **Input** shows peak level and clipping from the incoming packet.
- **Pitch** shows a browser-session F0 preview when the recent audio is
  voiced enough to estimate.
- **Rolling F0** summarizes the recent trailing window and may show
  "warming up" until enough frames have arrived.
- **Status** shows queue depth and dropped stale packets if the server
  falls behind.
- **Experimental resonance preview** is hidden in a collapsible panel
  because it is lower-confidence and intended as an exploratory cue.

Final results can differ from live values. The final report uses the
saved WAV and the existing whole-recording analysis, transcription,
alignment, and summary pipeline. That pipeline has more context than
the live preview and remains the canonical record in history.

## Stop versus discard

Press **Stop** when you want to keep the take. The browser stops sending
new audio, the server writes a WAV, and the dashboard follows the normal
job progress stream until the final report is ready.

Press **Discard** when you do not want to keep the take. The server
clears the realtime session and removes temporary audio. Discarded live
previews do not create history entries.

## Local-only behavior

The realtime connection is local browser to local FastAPI WebSocket. The
app does not send microphone audio to a hosted service. Completed takes
are stored the same way as uploaded recordings: in the local data
directory or Docker volume until you delete the session.

Live preview packets themselves are not saved as analysis results. Only
the finalized WAV and normal batch result are stored after Stop.

## Latency and backpressure

The browser sends small PCM packets, roughly every 20 ms. Some metrics
need more context than one packet, so "20 ms" is the display cadence,
not an accuracy promise for every tile.

If the Status tile reports dropped packets, the server is intentionally
dropping stale live audio instead of growing memory without bound. Try:

- closing other CPU-heavy apps;
- using a shorter take;
- disabling optional live metrics in future builds if that control is
  available;
- using Docker or local `make dev-serve` on the machine with the
  microphone rather than reaching across a slow network.

Dropped live packets do not by themselves corrupt a stopped final
report, because Stop finalizes the recorded audio through the batch
pipeline.
