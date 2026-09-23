# Release evidence: 307824f0

Evidence for the first browser release, recorded for
[#603](https://github.com/sophieships/vocal-analyzer/issues/603). The same values are
in [release-307824f0.json](release-307824f0.json).

Release candidate `a4a3ecca` was rebuilt as this release after the pre-publication
audit, with the audit fixes in #650/#652 and #647/#649.

The commit that adds this file comes after the release commit and changes no code.
It adds only this evidence, one link in `docs/deploy/`, and a `.gitignore` exception
for the evidence JSON.

## Release

| Item | Value |
| --- | --- |
| Release commit | `307824f0072564a9cf08ef1105591fc0a660e6d1` (`feat/browser-product`) |
| Runtime workflow run | [35830493677](https://github.com/sophieships/vocal-analyzer/actions/runs/35830493677), `workflow_dispatch`, clean build, success |
| Pages release run | [35831782489](https://github.com/sophieships/vocal-analyzer/actions/runs/35831782489), success, `first_release=true` |
| `runtime_id` | `parselmouth-0.4.7-pyodide-0.29.5-r1-faab8e3092c8410a` |
| Runtime manifest sha256 | `1c1ef345ba059f5f6308a8445981cb5a4589c5c9c79761d476f08a352a945500` |
| Parselmouth wheel sha256 | `9e64c286576060f69eed2bae0f61f71e29445c5c6b5546ce88c5e0d66654d7d7` |
| `application.zip` sha256 | `00a2766547ce9e9dca3eeeb038fe015e0ed7ff358ea1a88e5cb562afdca8c165` |
| `pyodide.asm.wasm` sha256 | `54309a5a2cfd757b1f0fdbc9093c92503f7b341500110329d932487183912718` |
| Corresponding source sha256 | `cf7d9ba2ee63650a2c720aa6681fd9469cc32d78ad5038939600f15228daa809` |
| Pages `releaseId` | `4d9a89397affa679a7562901889e03ff56b0a8daf7db950d0b2b164f60978b2b` |
| Runtime versions | Pyodide 0.29.5, Python 3.13.2, NumPy 2.2.5, Parselmouth 0.4.7, Praat 6.1.38, Emscripten 4.0.9 |
| Runtime build host | `Linux-x86_64-glibc-2.39` (the record no longer names the runner) |

## 1. The Pages release serves the runtime artifact unchanged

Checked by computing sha256 of every file in the Pages artifact
`browser-pages-307824f0…` and the runtime artifact `browser-runtime-307824f0…`.

- The release's `runtime/1c1ef345…/` holds 80 files. The runtime distribution
  (`wasm-build/distribution/`) holds 81. All 80 common files have identical sha256.
  The one file not under `runtime/` is `corresponding-source.tar.gz`, which the
  release serves as three parts under `sources/cf7d9ba2…/`; the joined parts hash to
  the distribution's `corresponding-source.tar.gz` and to `release.json`
  `source.sha256`.
- `sha256(manifest.json)` equals the directory name, `release.json`
  `runtimeManifestSha256`, and the distribution's manifest.
- `release.json` `runtimeId` and `applicationSourceRevision` match the manifest's
  `runtime_id` and the release commit.
- All 9 served files listed in `manifest.json` and all 79 served files listed in
  `SHA256SUMS` match their recorded hashes.
- All 153 entries of `delivery.json` (80 of them under `runtime/`) match the files
  in the release.
- `shell-manifest.json` (64 files) lists no `runtime/` paths; the runtime is not part
  of the application shell.
- `build-record.json` `wheel_sha256` (`2ce67462…`) is the wheel as compiled, before
  `build.py package` rewrites it with fixed timestamps and compression. The served
  wheel is the rewritten one and matches the manifest (`9e64c286…`).

Result: pass.

Cloudflare's local Pages runtime: the lead ran `wrangler@4.136.1 pages dev` on the
same Pages artifact, and `node web/deploy/check.mjs --url http://127.0.0.1:8789`
verified 153 assets and the corresponding source.

## 2. Parity gate in Chromium, Firefox and WebKit (CI, Linux x86_64)

Runtime run 35830493677 ran the parity harness through the production entry point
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

## 3. Playwright real-runtime proof (local, macOS arm64)

Command: `make web-e2e-runtime E2E_RELEASE=<Pages artifact directory>`, which serves
the downloaded Pages release as it is. Both browsers ran muted
(`tests/e2e/browsers.mjs`). Host: macOS 27.0 (26A428) arm64, Playwright 1.58.2,
Node 24.18.0.

Result: 17 passed, 1 failed in the full run (4.6 min, 6 workers); the failed test
passed when re-run once serially.

- Failed in the full run: Firefox, `runtime/packages.spec.mjs` "after Remove
  package, reloading and browsing the library does not download the runtime; the
  next analysis does". After clicking Remove package, the status stayed
  "Installed · 22 MB download · 60 MB of files on this device" for the 120-second
  timeout instead of changing to "Ready to install".
- Re-run with `--project=firefox --workers=1 packages.spec.mjs`: 2 passed (2.2 min),
  including that test (57 s).
- The same test passed in both browsers in the full run against candidate
  `a4a3ecca`. The test was not changed.
- The full run overlapped a local `make verify` on the same machine. Afterwards,
  that test alone in Firefox with `--repeat-each=8 --workers=4` passed 8 of 8
  (2.1 min). The failure is tracked in
  [#653](https://github.com/sophieships/vocal-analyzer/issues/653).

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
| package install/remove | `runtime/packages.spec.mjs`: after Remove package, reloading and browsing the library does not download the runtime; the next analysis does | pass | failed in the full run; passed on serial re-run |

The synthetic microphone is Chromium's fake capture device playing a speech WAV and
Firefox's fake device playing a 220 Hz tone. CI does not run these runtime specs;
this local run is the record for them.

## 4. WebKit and devices

| Target | Result |
| --- | --- |
| Playwright WebKit 26.0 (Linux x86_64, CI) | Runs the parity harness: gate passed (section 2). Cannot start the application: Linux Playwright WebKit has no `navigator.storage`. |
| Playwright WebKit (macOS arm64, local) | Cannot start the application: macOS rejects `navigator.storage.getDirectory()` with `UnknownError`. Not used for this proof. |
| Real Safari 27.0 (macOS 27.0, arm64) | Pass. Driven through `safaridriver` (WebDriver) against the downloaded Pages artifact served by `web/deploy/preview.mjs` on a fresh loopback origin, audio never played. First load: the service worker controlled the page, `navigator.storage.getDirectory()` succeeded, Home rendered, the shell cache held 65 entries and no `runtime/` file had been requested or cached. Uploaded `cmu-slt-a0001.wav` (5.6 s including the runtime download) and `cmu-slt-a0001-stereo-44100.mp3` (2.3 s): both reported median pitch 189 Hz and the status "Analysis done" with no transcription warning. After a reload Home listed both sessions as ready. `navigator.storage.persisted()` was false in the automation session. |
| Physical iOS | Not tested for the first release. |
| Physical Android | Not tested for the first release. |

## 5. Security audit and machine-specific strings

The pre-publication security audit of the `a4a3ecca` artifact found no secrets,
personal data, third-party requests, or email addresses in HTML. Its should-fix items
were fixed in #652 and #649 and are part of this release.

Scan of the final Pages artifact for `/home/`, `/Users/`, `actions-runner`,
`vocal-1` and `vocal-2`: 154 files, and 19,243 members inside the zip, wheel and tar
archives they contain (including `application.zip`, both wheels, and the joined
source parts with the upstream tarballs inside them).

- `actions-runner`, `vocal-1`, `vocal-2`: no occurrences.
- `build-record.json`, `application.zip`, and the `application/` and `recipe/` trees
  of the corresponding source: no occurrences of any pattern.
- `/home/` occurs 1,152 times in 67 files and `/Users/` 65 times in 22 files, all in
  third-party content and none from the build machine:
  - Emscripten's virtual file system paths `/home/pyodide` and `/home/web_user` in
    `pyodide.mjs`, `pyodide.asm.js`, and the two worker bundles that include them.
  - The upstream NumPy wheel's `numpy/__config__.py`, which records Pyodide's own
    build path `/home/runner/work/pyodide-recipes/…`, and example paths in NumPy
    docstrings.
  - The Parselmouth module: Praat's eSpeak default data path
    `~/projects/espeak-ng/espeak-ng-data`, from
    `praat/external/espeak/espeak_io.h`.
  - Example paths in documentation, tests and comments of the upstream source
    tarballs (CPython, NumPy, Parselmouth/Praat, Pyodide, platformdirs).
- Three nested test fixtures in the upstream sources could not be opened as archives
  (a deliberately broken zip and tar in NumPy's vendored Meson tests, and CPython's
  `recursion.tar`); they were still scanned as bytes.

## 6. Reproducibility

Three clean `workflow_dispatch` runtime builds:

| | Build A | Build B | Build C (release) |
| --- | --- | --- | --- |
| Run | [35812879599](https://github.com/sophieships/vocal-analyzer/actions/runs/35812879599) | [35825765861](https://github.com/sophieships/vocal-analyzer/actions/runs/35825765861) | [35830493677](https://github.com/sophieships/vocal-analyzer/actions/runs/35830493677) |
| Commit | `228b2768` | `a4a3ecca` | `307824f0` |
| Runner in `build-record.json` | `vocal-1` | `vocal-1` | not recorded |
| Wheel sha256 | `a7df6763…` | `bffdd591…` | `9e64c286…` |
| `.so` sha256 | `d216502e…` | `c132fa53…` | `fb0c1b02…` |

Result: **byte-for-byte reproducibility is not achieved.** Each pair of builds
produces a different Parselmouth module. The differences are confined to the
placement of exception-handling blocks.

| Pair | `.so` bytes differing | Places | Functions | Other instructions |
| --- | --- | --- | --- | --- |
| A vs B | 640 | 62 | 15 | identical |
| A vs C | 389 | 37 | 11 | identical |
| B vs C | 391 | 39 | 16 | identical |

- The module is 30,052,434 bytes in all three builds. Disassembly
  (`wasm-objdump -d`, wabt 1.0.39) gives 13,862 functions and 4,304,646 lines for
  each.
- At every differing place the same five instructions appear in both builds
  (`try`, `i32.const 1`, `call __cxa_allocate_exception`, `local.set`, `delegate`),
  but the next `try` block opens before this block in one build and after it in the
  other. The `delegate` depth differs by one to match, so it targets the same
  handler in both builds. All other instructions, including all numeric code, are
  identical.
- The sets of affected functions overlap but differ between pairs, and a previous
  comparison of build A with a cached pull-request build found 20 places. The
  compiler orders these blocks nondeterministically, not at a fixed set of places.
- Wheel: of 6 members, only the `.so` and `dist-info/RECORD` (its hash line) differ
  in every pair.
- Other distribution files, A vs B: `application.zip` and
  `corresponding-source.tar.gz` differ because `web/browser-runtime/browser_entry.py`
  changed between those commits, which is expected. `manifest.json`, `SHA256SUMS`
  and `build-record.json` differ only in values derived from the changed files;
  `build-record.json` differs only in `wheel_sha256`.
- Build C: `application.zip` is identical to build B's. C's distribution has 81 files
  instead of 89 because #652 stopped shipping the unused Pyodide command-line and
  declaration files. The source archive differs because `build.py` changed.
- `build-record.json`, B or A vs C: the compile and link flags differ as recorded,
  because C writes the work directory as `/build` (#652). After replacing A's and
  B's work directory with `/build` in the same way, the compile and link flags are
  equal. `compiler`, `host_python` and `lock_sha256` are equal. `host` differs because C
  records only the system, machine and C library (`Linux-x86_64-glibc-2.39`), without
  the kernel release. `build_environment` differs only in the
  work directory inside `-ffile-prefix-map`. The `.so` compile inputs are therefore
  unchanged. Because the record no longer contains a runner path, builds on `vocal-1`
  and `vocal-2` give the same record.

## 7. Coverage of the #603 "Done when" items

| "Done when" item | Evidence | Status |
| --- | --- | --- |
| A release assembled from the head commit passes the parity matrix through the production entry point, including MP3, in Chromium, Firefox and WebKit | Sections 1 and 2: the gate passed in all three engines against the runtime and application that the Pages release serves unchanged | Covered |
| A Playwright proof covers upload → report → save → reload/playback, synthetic mic → Practice save, backup, multi-tab, offline reload, update N→N+1, and package install/remove | Section 3: all items in Chromium and Firefox against the downloaded release | Covered in Chromium and Firefox; WebKit cannot start the application (section 4) |
| Evidence files record the commit, runtime hash and architecture | This file and `release-307824f0.json` | Covered |
| Reproducibility and device results are recorded | Sections 4 and 6 | Recorded; real Safari passed; physical devices not tested |
