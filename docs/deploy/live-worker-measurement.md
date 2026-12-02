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

## Results

### Mac, Chromium, 2026-12-01

Commit cf698b85, a 12-core arm64 Mac, Node 24.22.1 and Playwright's headless Chromium
159.0.8154.6, cross-origin isolated. Two invocations of
`node scripts/live-worker-bench.mjs --runs 5 --seconds 30`, so 10 takes of 30 s at
`--pace realtime`, 1,500 feeds each. The core ran its default metrics: levels, pitch,
rolling pitch, sibilants and quality. The 1-minute load average was 9.49 before and 3.64
after the first invocation, and 3.08 before and 10.63 after the second.

The ranges are across the 8 takes after each invocation's first:

**Run** — `scripts/live-worker-bench.mjs` (CMU ARCTIC speech, Chromium) on 2026-12-01 at `cf698b85`.

| Per take | Median (ms) | p95 (ms) | Max (ms) |
|---|---|---|---|
| `compute_ms` | 0.575–1.06 | 0.64–3.015 | 0.94–3.775 |
| `latency_ms` | 0.655–1.185 | 0.77–3.235 | 1.25–20.95 |

- Seven of those takes had a `compute_ms` median of 0.575–0.615 ms and one had 1.06 ms.
  The two first takes had medians of 0.975 and 1.02 ms.
- `start_ms` was 29.19 and 18.63 ms for the two first takes. Those include fetching,
  verifying and compiling the module. The later takes took 0.13–2.02 ms.
- `memory_bytes` was 3,080,192 B after every one of the 10 takes. `live_allocations` was
  52 allocations of 928,814 B after every take.
- `performance.measureUserAgentSpecificMemory()` was not available in headless Chromium.
  It raised a `SecurityError` although the page was cross-origin isolated, so the
  results have no browser-wide memory figure.

Every take after the first met all three bounds above.

### Against the Pyodide path, 2026-11-15

The script measures only the WebAssembly path. Before the live worker moved to the Rust
core, the two paths were timed in one Node 24.22.1 process at commit 51c5d71e5, on the
same Mac. The old path was the base commit's `BrowserRealtimeSession` in Pyodide 0.29.5
(Python 3.13.2, NumPy 2.2.5, Parselmouth 0.4.7). Each configuration ran 5 × 30 s, at a
load average of 8.2–13.8. The ranges are across those 5 runs. The harness timed the
handler's feed steps in Node, not a worker in a browser, so compare the two paths within
this table and not with the browser times above.

**Run** — Node live-feed harness (Pyodide and WebAssembly; fixture unrecorded) on 2026-11-15 at `51c5d71e5`.

| Metrics | Pyodide per feed, median (ms) | WebAssembly per feed, median (ms) |
|---|---|---|
| Practice's: levels, pitch, resonance | 1.105–1.166 | 0.384–0.394 |
| The default five | 1.824–1.887 | 1.563–1.569 |
| Studio's six | 2.314–2.496 | 1.683–1.708 |

The Pyodide runtime's WebAssembly heap was 189,333,504–193,658,880 B. The core's linear
memory was 2,359,296–4,194,304 B. Loading Pyodide, NumPy and Parselmouth and importing
the session took 1.6–1.7 s with the files cached, and 16.3 s on the first, cold run. The
WebAssembly worker loads one 397,469 B module.
