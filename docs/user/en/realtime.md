---
title: Live microphone preview
slug: realtime
category: how-to
---

# Live microphone preview

The Live Mic mode captures microphone audio in your browser and shows
low-latency preview metrics while you speak. It is meant for quick
feedback during practice. The saved report after you press **Stop** is
still produced by the normal full analysis.

Where the live metrics are computed depends on the version:

- **In the browser version**, the browser tab computes them. Audio does
  not leave the device.
- **In the installed app**, the browser streams the audio to the local
  Vocal Analyzer server, which computes them.

## Requirements

Live preview needs a browser that supports microphone capture and
AudioWorklet. Browsers allow microphone access only on HTTPS pages and
on local addresses such as `localhost`.

**In the browser version**, open the app's HTTPS address. The analysis
software must be downloaded once before live preview starts; the app
does this the first time you use it.

**In the installed app**, live preview also needs same-origin
WebSockets. It works on `localhost` and `127.0.0.1` without HTTPS
because browsers treat local origins as trusted for microphone access.
Use the same origin consistently: `http://localhost:8642` and
`http://127.0.0.1:8642` are separate sites for browser permissions.

If you expose the installed app from another host name, LAN address, or
public domain, local-origin exceptions no longer apply. Use HTTPS, an
authenticating reverse proxy, and the deployment hardening controls in
the Docker docs before allowing microphone capture from that origin.

When the browser asks for permission, choose the microphone you intend
to use. If permission is denied, the app will show an error and
you can allow the site in browser settings before trying again.

## What the live numbers mean

Live values are previews, not the final analysis. They are computed from
short trailing windows so the display can update quickly:

- **Input** shows peak level and clipping from the incoming packet.
- **Pitch** shows a browser-session F0 preview when the recent audio is
  voiced enough to estimate.
- **Rolling F0** summarizes the recent trailing window and may show
  "warming up" until enough frames have arrived.
- **Status** shows queue depth and dropped stale packets if the live
  analysis falls behind.
- **Experimental resonance preview** is hidden in a collapsible panel
  because it is lower-confidence and intended as an exploratory cue.

Final results can differ from live values. The final report uses the
saved recording and the full whole-recording analysis (in the installed
app, also transcription and alignment when available). That analysis
has more context than the live preview and remains the canonical record
in history.

## Stop versus discard

Press **Stop** when you want to keep the take. Capture stops, the
recording is saved, and the Studio surface follows the normal analysis
progress until the final report is ready.

Press **Discard** when you do not want to keep the take. The temporary
audio is removed. Discarded live previews do not create history entries.

## Where the take is stored

**In the browser version**, the take is written to the browser's storage
while you record, so it survives a closed or crashed tab: the next time
the app opens, it offers the unsaved take for saving, download or
discard. A stopped take is stored like an uploaded recording, in the
browser's storage for this site, until you delete the session. See
[Storage and privacy](/docs/storage-privacy).

**In the installed app**, the realtime connection is local browser to
local FastAPI WebSocket. The app does not send microphone audio to a
hosted service. On **Stop** the server writes a WAV; completed takes are
stored the same way as uploaded recordings, in the local data directory
or Docker volume until you delete the session.

In both versions, live preview packets are not saved as analysis
results. Only the finalized recording and the full analysis result are
stored after Stop.

## Latency and backpressure

Microphone audio is processed in small packets of about 20 ms. Some metrics
need more context than one packet, so "20 ms" is the display cadence,
not an accuracy promise for every tile.

If the Status tile reports dropped packets, the live analysis is
intentionally dropping stale audio instead of growing memory without
bound. Try:

- closing other CPU-heavy apps;
- using a shorter take;
- disabling optional live metrics in future builds if that control is
  available;
- in the installed app, running the server on the machine with the
  microphone rather than reaching across a slow network.

Dropped live packets do not by themselves corrupt a stopped final
report, because Stop analyzes the full recording.
