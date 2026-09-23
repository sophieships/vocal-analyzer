# Release evidence: a4a3ecca

Evidence for the first browser release candidate, recorded for
[#603](https://github.com/sophieships/vocal-analyzer/issues/603). The same values are
in [release-a4a3ecca.json](release-a4a3ecca.json).

The commit that adds this file comes after the release commit and changes no code.
It adds only this evidence and one link in `docs/deploy/`.

## Release candidate

| Item | Value |
| --- | --- |
| Release commit | `a4a3ecca624a63fa04ef29be79fa4ffb3be57122` (`feat/browser-product`) |
| Runtime workflow run | [35825765861](https://github.com/sophieships/vocal-analyzer/actions/runs/35825765861), `workflow_dispatch`, clean build, success |
| Pages release run | [35826862985](https://github.com/sophieships/vocal-analyzer/actions/runs/35826862985), success, `first_release=true` |
| `runtime_id` | `parselmouth-0.4.7-pyodide-0.29.5-r1-a63474a64bfb400f` |
| Runtime manifest sha256 | `e940500eb57053e764478ee3a86d8f269a2cdd46b22acc498522d35d290e4ad9` |
| Parselmouth wheel sha256 | `bffdd59169c8f77cddd268a70cdf9c4be2315604ddee3e8dcc0f1e87f51b1055` |
| `application.zip` sha256 | `00a2766547ce9e9dca3eeeb038fe015e0ed7ff358ea1a88e5cb562afdca8c165` |
| `pyodide.asm.wasm` sha256 | `54309a5a2cfd757b1f0fdbc9093c92503f7b341500110329d932487183912718` |
| Corresponding source sha256 | `b8071ab98bdc995400ff586dfe6ddbb6bb8f0e30786b80daea37bb1b114859ec` |
| Pages `releaseId` | `a86b31bda63ec4c94fa36be2db8cd41e79d9ef27040ff46134f3c4172cbedab9` |
| Runtime versions | Pyodide 0.29.5, Python 3.13.2, NumPy 2.2.5, Parselmouth 0.4.7, Praat 6.1.38, Emscripten 4.0.9 |
| Runtime build host | Self-hosted runner `vocal-1`, Linux 6.17.0-19 x86_64 |

## 1. The Pages release serves the runtime artifact unchanged

Checked by computing sha256 of every file in the Pages artifact
`browser-pages-a4a3ecca…` and the runtime artifact `browser-runtime-a4a3ecca…`.

- The release's `runtime/e940500e…/` holds 88 files. The runtime distribution
  (`wasm-build/distribution/`) holds 89. All 88 common files have identical sha256.
  The one file not under `runtime/` is `corresponding-source.tar.gz`, which the
  release serves as three parts under `sources/b8071ab9…/`; the joined parts hash to
  the distribution's `corresponding-source.tar.gz` and to `release.json`
  `source.sha256`.
- `sha256(manifest.json)` equals the directory name, `release.json`
  `runtimeManifestSha256`, and the distribution's manifest.
- `release.json` `runtimeId` and `applicationSourceRevision` match the manifest's
  `runtime_id` and the release commit.
- All 17 served files listed in `manifest.json` and all 87 served files listed in
  `SHA256SUMS` match their recorded hashes.
- All 159 entries of `delivery.json` (88 of them under `runtime/`) match the files
  in the release.
- `shell-manifest.json` (version `f65d2599…`, 62 files) lists no `runtime/` paths;
  the runtime is not part of the application shell.
- `build-record.json` `wheel_sha256` (`bb09682d…`) is the wheel as compiled, before
  `build.py package` rewrites it with fixed timestamps and compression. The served
  wheel is the rewritten one and matches the manifest (`bffdd591…`).

Result: pass.

## 2. Parity gate in Chromium, Firefox and WebKit (CI, Linux x86_64)

Runtime run 35825765861 ran the parity harness through the production entry point
(`browser_entry.analyze_json`) against a native x86_64 Linux oracle (Python 3.13.2,
NumPy 2.2.5, Parselmouth 0.4.7, Praat 6.1.38). Source: the run's
`browser-evidence/` artifact (`matrix.json`, `*/comparison.json`,
`*/browser.json`).

| Engine | Version | Platform | Gate | Fixtures | Metric deltas |
| --- | --- | --- | --- | --- | --- |
| Playwright Chromium | 145.0.7632.6 | Linux x86_64 | passed | 22 | 0 of 620 nonzero |
| Playwright Firefox | 146.0.1 | Linux x86_64 | passed | 22 | 0 of 620 nonzero |
| Playwright WebKit | 26.0 | Linux x86_64 | passed | 22 | 0 of 620 nonzero |

- The 22 results cover 21 matrix fixtures plus the repeated-speech check. They
  include WAV, mono MP3, stereo 44.1 kHz MP3, 24-bit WAV, float32 WAV and AIFF
  inputs. `short.wav` and `silence.wav` are rejected with the native error in every
  engine; the other 20 produce full reports.
- Every engine passed the six binding-operation checks and reported no page errors.
- `matrix.json` `passed: true`; `physical_mobile_devices_tested: false`.
- Firefox logs a warning that the WebAssembly exception-handling `try` instruction
  is deprecated in favour of `try_table`. It does not affect the results.

## 3. Playwright real-runtime proof (local, macOS arm64)

Command: `make web-e2e-runtime E2E_RELEASE=<Pages artifact directory>`, which serves
the downloaded Pages release as it is. Both browsers ran muted
(`tests/e2e/browsers.mjs`). Host: macOS 27.0 (26A428) arm64, Playwright 1.58.2,
Node 24.18.0.

Result: 18 passed, 0 failed, 0 skipped (3.3 min, 6 workers). No test needed a rerun.

| Proof item (#603) | Spec | Chromium 145.0.7632.6 | Firefox 146.0.1 |
| --- | --- | --- | --- |
| upload → report → save → reload/playback | `runtime/analysis.spec.mjs`: an uploaded WAV is analyzed and saved; after a reload its report opens and its recording plays | pass | pass |
| MP3 upload | `runtime/analysis.spec.mjs`: an uploaded MP3 is analyzed | pass | pass |
| synthetic mic → Practice save | `runtime/practice.spec.mjs`: a Practice take is saved to the practice log and is listed after a reload | pass | pass |
| backup | `runtime/backup.spec.mjs`: a backup restores the saved session, its report and its recording in a new browser profile | pass | pass |
| multi-tab | `runtime/multi-tab.spec.mjs`: a tab cannot remove the runtime while another tab analyzes with it, and both tabs list the saved session | pass | pass |
| offline reload | `runtime/offline.spec.mjs`: after the runtime is installed, the page reloads and analyzes an uploaded file with the network off | pass | pass |
| update N→N+1 | `runtime/update.spec.mjs`: after the update from release N to N+1, saved sessions stay and N+1 analyzes with its own runtime | pass | pass |
| package install/remove | `runtime/packages.spec.mjs`: the analysis runtime installs from Settings, analyzes, and removing it frees its storage | pass | pass |
| package install/remove | `runtime/packages.spec.mjs`: after Remove package, reloading and browsing the library does not download the runtime; the next analysis does | pass | pass |

The synthetic microphone is Chromium's fake capture device playing a speech WAV and
Firefox's fake device playing a 220 Hz tone. CI does not run these runtime specs;
this local run is the record for them.

## 4. WebKit and devices

| Target | Result |
| --- | --- |
| Playwright WebKit 26.0 (Linux x86_64, CI) | Runs the parity harness: gate passed (section 2). Cannot start the application: Linux Playwright WebKit has no `navigator.storage`. |
| Playwright WebKit (macOS arm64, local) | Cannot start the application: macOS rejects `navigator.storage.getDirectory()` with `UnknownError`. Not used for this proof. |
| Real Safari 27 (macOS) | Real Safari: pending (lead) |
| Physical iOS | Not tested for the first release. |
| Physical Android | Not tested for the first release. |

## 5. Reproducibility

Compared the runtime distributions of two clean `workflow_dispatch` builds:

| | Build A | Build B (release) |
| --- | --- | --- |
| Run | [35812879599](https://github.com/sophieships/vocal-analyzer/actions/runs/35812879599) | [35825765861](https://github.com/sophieships/vocal-analyzer/actions/runs/35825765861) |
| Commit | `228b276867309eff851a04ee5da5e2061d2da719` | `a4a3ecca624a63fa04ef29be79fa4ffb3be57122` |
| Runner | `vocal-1` | `vocal-1` |
| Wheel sha256 | `a7df6763186d96d95daf50a72ee7085aa4282e55f0c36ab80c23ccc2486bb6af` | `bffdd59169c8f77cddd268a70cdf9c4be2315604ddee3e8dcc0f1e87f51b1055` |
| `runtime_id` | `…-r1-07cfbbeec26040da` | `…-r1-a63474a64bfb400f` |

Result: **byte-for-byte reproducibility is not achieved.** The compiled
Parselmouth module differs between the two builds; the difference is confined to
the placement of exception-handling blocks.

- Distribution: 83 of 89 files are identical. The 6 that differ:
  - `application.zip` and `corresponding-source.tar.gz` differ because the commits
    differ: `web/browser-runtime/browser_entry.py` changed between them. This is
    expected.
  - The Parselmouth wheel (below).
  - `manifest.json`, `SHA256SUMS` and `build-record.json` differ only in the hashes,
    sizes and `runtime_id` derived from the files above. `build-record.json` differs
    only in `wheel_sha256`: compile flags, link flags, compiler, lock hash and
    `SOURCE_DATE_EPOCH` are identical.
- Wheel: 6 members in each, same names. 4 are identical. `dist-info/RECORD`
  differs only in the `.so` hash line. `parselmouth.cpython-313-wasm32-emscripten.so`
  has the same size (30,052,434 bytes) in both and differs in 640 bytes at 62 places.
- Disassembly (`wasm-objdump -d`, wabt 1.0.39): both modules have 13,862 functions
  and the same number of disassembled lines (4,304,646). The differences are in 15
  functions, at 62 sites.
  At every site the same five instructions appear in both builds
  (`try`, `i32.const 1`, `call __cxa_allocate_exception`, `local.set`, `delegate`),
  but the next `try` block opens before this block in one build and after it in the
  other. The `delegate` depth differs by one to match, so it targets the same
  handler in both builds. All other instructions, including all numeric code, are
  identical.

A previous comparison of build A with a cached pull-request build found the same
kind of difference at 20 places (199 bytes). The count varies between builds, so
the nondeterminism is in how the compiler orders these exception-handling blocks,
not in a fixed set of places.

## 6. Coverage of the #603 "Done when" items

| "Done when" item | Evidence | Status |
| --- | --- | --- |
| A release assembled from the head commit passes the parity matrix through the production entry point, including MP3, in Chromium, Firefox and WebKit | Sections 1 and 2: the gate passed in all three engines against the runtime and application that the Pages release serves unchanged | Covered |
| A Playwright proof covers upload → report → save → reload/playback, synthetic mic → Practice save, backup, multi-tab, offline reload, update N→N+1, and package install/remove | Section 3: all items in Chromium and Firefox against the downloaded release | Covered in Chromium and Firefox; WebKit cannot start the application (section 4) |
| Evidence files record the commit, runtime hash and architecture | This file and `release-a4a3ecca.json` | Covered |
| Reproducibility and device results are recorded | Sections 4 and 5 | Recorded; real Safari pending (lead); physical devices not tested |
