# Practice Save in Chromium

The worker accounted for 98.2–99.8% of the wait from Save to the reading
on the twelve long takes. At the five-minute limit with 6× CPU slowdown,
there was also a separate delay before Save. The held recording became
recoverable a median 4.2 seconds after the final packet. The analysis
worker took a median 94.3 seconds after dispatch. Profile these two paths
separately before changing the scheduler or reusing more work.

## The 200 ms short-take goal

Measure from clicking Save with a prepared result. At normal speed all
three reports committed and appeared within 200 ms. With 6× slowdown one
of three reports committed within 200 ms and none appeared that quickly.
The median Practice record commit took 109 ms under slowdown. Using that
earlier event would overstate how quickly people can see their results.

Preparation had already used a median 1.6 seconds at normal speed and
1.9 seconds under slowdown. On immediate Save the worker was still running
in all six cases. None of those readings appeared within 200 ms.
The short captures lasted 4.2–5.4 seconds. Differences between conditions
include variation in duration and scheduling.

## Timing and memory

Chromium 159.0.8154.6 ran on macOS on an Apple M2 Max with 32 GiB of
memory. Each row covers three fresh browser contexts in concurrent
Playwright workers on the same computer. The 6× setting slows the renderer
using Chromium’s developer protocol. It does not simulate a particular
phone or apply the same slowdown to every process. Other local test work
overlapped parts of capture. Use the results to locate the wait on this
machine. Three observations cannot establish a population percentile.

Each timing cell gives the median and maximum in milliseconds. “Audio”
means the recoverable held recording. “Record” means the saved Practice
record. “Report” means the committed analysis. “Notice” means the visible
result in Practice.

| Case | Stop → audio | Audio → Save | Audio → report | Save → record | Save → report | Report → notice | Save → notice |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Immediate 1× | 28 / 30 | 73 / 109 | 1,284 / 1,335 | 21 / 34 | 1,184 / 1,262 | 10 / 11 | 1,194 / 1,273 |
| Immediate 6× | 142 / 144 | 263 / 335 | 1,611 / 1,627 | 139 / 142 | 1,319 / 1,348 | 79 / 83 | 1,396 / 1,427 |
| Prepared 1× | 34 / 36 | 1,614 / 1,616 | 1,650 / 1,654 | 27 / 28 | 36 / 37 | 13 / 21 | 51 / 57 |
| Prepared 6× | 141 / 167 | 2,043 / 2,055 | 2,241 / 2,266 | 109 / 114 | 212 / 223 | 109 / 111 | 318 / 324 |
| Recovered 1× | 36 / 38 | 216 / 224 | 1,684 / 1,724 | 13 / 23 | 1,483 / 1,500 | — | — |
| Recovered 6× | 155 / 241 | 783 / 966 | 2,753 / 3,150 | 43 / 94 | 1,971 / 2,184 | — | — |
| Calibrated 1× | 27 / 29 | 58 / 64 | 1,317 / 1,339 | 22 / 32 | 1,260 / 1,281 | 13 / 16 | 1,271 / 1,295 |
| Calibrated 6× | 139 / 147 | 141 / 269 | 1,697 / 1,702 | 130 / 151 | 1,556 / 1,571 | 85 / 143 | 1,652 / 1,699 |
| Delayed 1× | 30 / 37 | 97 / 117 | 1,196 / 1,202 | 23 / 24 | 1,086 / 1,131 | 11 / 12 | 1,098 / 1,140 |
| Delayed 6× | 150 / 163 | 203 / 208 | 1,199 / 1,228 | 130 / 166 | 996 / 1,061 | 88 / 91 | 1,080 / 1,149 |
| Guided 1× | 92 / 92 | 91 / 92 | 26,034 / 27,398 | 42 / 54 | 25,942 / 27,307 | 43 / 46 | 25,985 / 27,350 |
| Guided 6× | 295 / 303 | 153 / 171 | 29,361 / 30,297 | 145 / 145 | 29,208 / 30,126 | 278 / 282 | 29,468 / 30,407 |
| Cap 1× | 118 / 160 | 303 / 467 | 72,318 / 73,317 | 27 / 27 | 72,046 / 72,850 | 90 / 157 | 72,137 / 72,931 |
| Cap 6× | 4,165 / 4,202 | 420 / 438 | 95,105 / 95,150 | 180 / 188 | 94,693 / 94,730 | 592 / 607 | 95,285 / 95,305 |

Worker time is the median and maximum in milliseconds. The memory columns
give the largest observation across all three takes. The worker reports
the larger linear memory size of the two saved-analysis stages. The
browser number sums resident memory for descendants of each test worker,
sampled every 250 ms from setup through the initial save checks. It
includes the renderer, browser, test instrumentation and shared pages.
Summing can count shared pages twice and miss short peaks or processes
outside that tree. These numbers overlap and should not be added together.

| Case | Analysis worker (ms) | Largest analysis heap (MiB) | Peak browser RSS (MiB) |
| --- | ---: | ---: | ---: |
| Immediate 1× | 1,279 / 1,329 | 13.9 | 641 |
| Immediate 6× | 1,571 / 1,584 | 14.3 | 653 |
| Prepared 1× | 1,571 / 1,575 | 14.4 | 580 |
| Prepared 6× | 1,920 / 1,937 | 14.3 | 656 |
| Recovered 1× | 1,461 / 1,464 | 14.3 | 655 |
| Recovered 6× | 1,826 / 2,013 | 14.3 | 595 |
| Calibrated 1× | 1,216 / 1,236 | 14.1 | 656 |
| Calibrated 6× | 1,303 / 1,358 | 14.3 | 663 |
| Delayed 1× | 1,190 / 1,196 | 14.3 | 632 |
| Delayed 6× | 1,154 / 1,155 | 14.3 | 634 |
| Guided 1× | 25,859 / 27,238 | 108.6 | 680 |
| Guided 6× | 28,991 / 29,883 | 108.6 | 754 |
| Cap 1× | 72,006 / 72,814 | 130.4 | 889 |
| Cap 6× | 94,348 / 94,409 | 130.4 | 728 |

## Recovery and integrity

The test checks microphone sequence numbers and compares every quantized
PCM block to the stored WAV, including the final partial block. It checks
the exact frame count, sample rate and one linked Practice record, job and
report. On the page that saves, it checks one analysis request for that job,
one result and release of the worker for reuse or termination. Reloading
must preserve the report digest and job links. Recordings must show 200 Hz
and play the saved audio for at least one second.

All 42 takes passed these checks. Each delayed-preview run dropped 13
packets. Each five-minute take under slowdown dropped five or six preview
packets. All six five-minute recordings contained exactly 14,400,000 samples
at 48 kHz. Reaching the limit saves the final samples without submitting
that packet to preview. The difference between captured and displayed
packet counts can therefore exceed the queue’s drop count.

The [offline retry test](offline-resume.spec.mjs) interrupts a recovered
Practice Save after the first stage reaches the journal. With the original
page closed and the server stopped, retry must restore pitch and formants,
preserve the audio hash, complete the same job and clear the checkpoint.
Chromium and Firefox exercised this path. The fake microphone is unavailable
in the WebKit test environment. All three engines exercised the upload
controls for unchanged and updated releases. The
[journal tests](../test_web/browser-analysis-journal.test.ts) also check
resumed report equality and reject stale claims.

## Reproduce the measurements

Use `make sync`, `make web-install` and `make web-e2e-install` with temporary
application data and configuration directories. Run these commands from
the repository root. Each command emits a JSON line for each passing take.
With three workers, the three repetitions share the machine. Use one worker
to measure isolated runs separately.

```sh
export VOCAL_ANALYZER_RUN_THROTTLE=1
args='practice-throttled.spec.mjs --project=chromium --workers=3 --repeat-each=3'
for seconds in 120 300 short; do
  if [ "$seconds" = short ]; then
    unset VOCAL_ANALYZER_PRACTICE_SECONDS
  else
    export VOCAL_ANALYZER_PRACTICE_SECONDS="$seconds"
  fi
  VOCAL_ANALYZER_PRACTICE_CPU=1 make web-e2e E2E_ARGS="$args"
  VOCAL_ANALYZER_PRACTICE_CPU=6 make web-e2e E2E_ARGS="$args"
done
make web-e2e E2E_ARGS='offline-resume.spec.mjs'
make web-test
```

The [Practice test](practice-throttled.spec.mjs) feeds a muted 200 Hz sawtooth
through the capture worklet. The assembled test app runs the real Rust
WebAssembly for preview and saved analysis. The short runs wait for at least
four seconds of logged audio, the guided warmup for 120 seconds. Free Practice
stops automatically at the 300-second limit.

- **Immediate** clicks Save as soon as Playwright reaches the recap.
  Analysis can already be underway.
- **Prepared** waits for the worker result before clicking Save. Preparing
  this result takes time even though it falls outside the Save interval.
- **Recovered** reloads the recap before saving the held take. This loses
  the in-memory preparation. Recovery shows a save acknowledgement without
  the Practice reading notice.
- **Calibrated** locks a vowel baseline. This and the long takes start
  analysis after Save. Preparation is limited to eligible takes up to 15 seconds.
- **Delayed** defers one preview message by 350 ms so the preview queue
  drops packets while the capture continues.

## What the clocks measure

The first event is the Stop click or acceptance of the last sample at the
limit. Audio becomes recoverable as a held job when the IndexedDB transaction
linking it to the closed WAV completes. During recording, a separate take log
already protects earlier chunks. Save then commits the Practice record.
Report commit is the completion of the transaction that stores the result
and marks the job done. The notice time is the first observation of a
visible “The full reading is ready” title in the DOM. Display paint can
follow later. Page time origins align timestamps across recovery.

The gap between held audio and Save includes locating and clicking controls,
deliberate waiting, reloads or reviewing the automatic stop. Worker time
runs from analysis dispatch to page receipt. It can overlap the gap before
Save. Each column summarizes its own samples.
