# Measuring the browser's live worker

`scripts/live-worker-bench.mjs` drives the live worker's handler
(`web/app/worker/live-worker.ts`) and the committed WebAssembly core in a dedicated worker,
through the live protocol, on a fixed input: the CMU ARCTIC sample
`spikes/fixtures/cmu-slt-a0001.wav`, upsampled to 48 kHz and repeated, in 20 ms frames.
Each run is one take. Per run it reports:

- `start_ms`: the start request until `started`; the first run's includes fetching,
  verifying and compiling the module.
- `compute_ms`: the handler's time for one feed inside the worker (median, p95, max).
  At 48 kHz one feed is one packet.
- `latency_ms`: from the page posting a feed to the page receiving its packets.
- `memory_bytes` and `live_allocations`: the core's linear memory and its heap after the
  take, before `close`. `user_agent_memory_bytes` is
  `performance.measureUserAgentSpecificMemory()` where the browser offers it, else its error.

The script measures only the WebAssembly path. The Pyodide path it replaced needs the
runtime distribution that `.github/workflows/browser-runtime.yml` builds, so a comparison
runs the base commit's application against that distribution.

## On the Mac

```sh
uptime
node scripts/live-worker-bench.mjs --runs 5 --seconds 30 --out /tmp/live-worker.json
uptime
```

The browser runs headless and muted. `--browser firefox` or `--browser webkit` picks
another Playwright browser; `--pace fast` posts each frame as soon as the last one is
answered instead of at its time in the take. Record the load average from `uptime` beside
the numbers; under load the maximum grows first.

Playwright's Firefox, a patched Nightly, ran the module about 15 times slower than release
Firefox 154 on the same Mac (25 ms against 1.6 ms a feed, 2026-11-15), also when launched
without Playwright. For Firefox numbers, run with `--serve` and open the printed URL in a
release Firefox.

## On an iPhone

The page needs a secure context (the worker checks the module's SHA-256 with Web Crypto),
so the phone opens it over HTTPS on the tailnet.

1. On the Mac, serve the page:
   `node scripts/live-worker-bench.mjs --serve --port 8765 --runs 5 --seconds 30`.
2. Publish it on the tailnet:
   `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --bg --https=8443 http://127.0.0.1:8765`.
   It prints the `https://<mac>.<tailnet>.ts.net:8443/` URL.
3. For memory, plug the phone in by cable, start the USB developer tunnel
   (`pymobiledevice3 remote tunneld`, as root) and a recorder of its sysmontap stream that
   writes one sample a second (`xctrace` fails on iOS 26.6.2), and note the time.
4. On the phone, in Safari, open the URL, keep the screen on and the phone on the desk, and
   tap Run. A run of 30 s takes about 30 s; the page shows the result after each run and
   the whole JSON at the end. Take a screenshot of it.
5. Stop the recorder, then
   `/Applications/Tailscale.app/Contents/MacOS/Tailscale serve --https=8443 off`, and stop
   the script.

What to read off, per run: `compute_ms.p95` and `compute_ms.max`, `latency_ms.p95`,
`memory_bytes`, and from the recorder the WebContent process's `physFootprint` and
`cpuUsage` while the runs last.

A frame carries 20 ms of audio. The capture keeps one frame in the worker and up to four
waiting (`MAX_PREVIEW_CHUNKS` in `web/app/worker/live-capture.ts`); a frame that arrives
while four wait drops the oldest, and the packet reports it in `dropped_packets`. So the
worker keeps up while compute averages under 20 ms, and one slow feed drops a frame only
when it lasts 80–100 ms, depending on how full the queue was. The result is fine when, in
every run after the first:

- `compute_ms.p95` is under 20 ms;
- `compute_ms.max` is under 80 ms;
- `memory_bytes` is the same in every run (the core's memory does not grow take after take).

A run that misses one of these means the core does not keep up on that phone. The script posts its frames without
the capture queue, so it reports no drops itself; the 80 ms bound is what that queue would
absorb. `latency_ms` minus `compute_ms` is the time spent passing messages between the page
and the worker.
