# Upgrade rehearsal

These scripts install every published release from its Git tag, fill it with a year of use through its own server, command line or pages, upgrade that library to this checkout's last commit (uncommitted changes are not built) and compare what a person can see, and the links, deletions and voices no page shows, before and after. They take minutes, so nothing here runs in the normal suites.

You need the release tags (`git fetch --tags`), `uv`, Node.js 24, the pinned Rust toolchain and, for dates spread over a year, `libfaketime` (Debian and Ubuntu: `apt install faketime`). Everything is built and written under `UPGRADE_REHEARSAL_DIR` (default: a folder in the temporary directory). Each release is a Git worktree of this repository; `git worktree prune` forgets them once the folder is gone. The scripts give every process they start its own data and config folders there and never open a personal library.

| Command | What it rehearses |
|---|---|
| `python3 tests/e2e/upgrade-rehearsal/rehearse.py upgrade` | A year from each release, opened by the current code, opened again, then `migrate --rebuild-index`. `--recordings 18` is a quick run |
| `python3 tests/e2e/upgrade-rehearsal/interrupt.py` | The installed upgrade stopped at 18 places, then tried again: killed at 13, starved of disk, made read-only, and three times after the old release was killed with work in its queue. The disk points mount a small disk, so they need Linux and root |
| `python3 tests/e2e/upgrade-rehearsal/going_back.py` | The old release started on an upgraded library, then the current code again |
| `python3 tests/e2e/upgrade-rehearsal/exchange.py` | `.vab` backups between releases, and with `--browser NAME=RELEASE_DIR` through the browser version |
| `VOCAL_ANALYZER_RUN_REHEARSAL=1 npx playwright test -c tests/e2e/upgrade-rehearsal/playwright.config.mjs` | The browser version updated from each release in Chromium and rolled back, and the v0.3.0 storage upgrade interrupted at 8 places |

Each script lists every value that was lost, changed or unreadable. It exits 1 when there is one, except for changes that `going_back.py` and `exchange.py` print as limits of an old release or of the backup format. Some fail today because the current code does lose something there. Do not add an exception to make them pass: fix the loss, or print it as a stated limit of the old release.

## What the seed holds and leaves out

Recordings are the public CMU ARCTIC clip at a different sample rate each time, so every take has its own bytes and numbers. The seed also has named takes, linked practice takes, ratings, deletions, analyses repeated with other settings, corrected transcripts, a goal, custom bands, display choices and two enrolled voices, as far as each release supports them. Enrolled voices hold made-up vectors, because the model that computes real ones is a separate download. Whisper transcripts, failed or held analyses and the setting for how long failed ones are kept are not covered.

v0.1.0 keeps only its 50 newest web recordings, so a year with that release is shorter. v0.2.0 is a tag without a published release page and is included because people could install it.
