Work on this codebase as its long-term maintainer would; its design is up to you.

# vocal-analyzer — Agent Guide

Claude Code loads this file through the `@AGENTS.md` import in `CLAUDE.md`; edit this
file, never `CLAUDE.md`. It holds only what the code, the Makefile and `docs/` do not
already say. Where it disagrees with the source, the source is right and this file
needs fixing.

## Running and verifying

- Run Makefile targets, not the commands they wrap; `make help` lists them.
  The test suite runs once per ready head, in CI; `CI success` is the gate. Before a
  push run `make verify`: the static checks, a collection of the suite and the test files
  the diff since `BASE_REF` (default `origin/main`) changes. Run the tests that cover
  your change with `make test TEST_PATHS=...`. `make ci` runs what CI's `lint-and-test`
  runs; use it to diagnose a CI failure, never as a step before each push. The
  `pre-push` hook runs `make static`.
- When every path changed since `BASE_REF` is in `SCIENCE_PATHS` in
  `scripts/ci_changes.py`, the PR's CI leaves out `web-test` and the tests marked
  `frontend`, and `make static` leaves out `web-typecheck`.
- Every node test in `tests/test_web` is marked `frontend` unless it is marked
  `live_python`: a node test that checks web/app against Python output computed during the
  test needs that marker, or science-only diffs skip it.
- PR CI installs `dev` and `docs`. Nightly and manual CI also install `validation-comparators`
  on Python 3.11 and `web`, `transcribe` and `neural` on Python 3.14. `make verify` collects the
  suite in `.venv-ci` with the PR dependency set, so a test module that imports a package only an
  extra brings fails locally too.
- Install with `make sync` and `make web-install`. A partial `uv sync --extra web`
  installs cleanly but silently disables transcription and speaker similarity.
- pytest isolates its own data directories. Any other process that must not touch the
  user's real sessions (a script, an ad-hoc server, a subagent) needs
  `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` pointed at a temp directory.
  Tests never write to a personal instance (`docs/deploy/personal-server.md`); they run
  their own server and data directory.
- `make web-build` produces the Vite bundle, including the stylesheets from `web/ui-src/`. The build output is ignored.
- A benchmark suite runs for several minutes; start it in the background and resume on
  its completion notification. A new worktree has no corpora: run `make bench-cache-link`
  in it first, so the suite reads the ones the machine already holds in
  `~/.cache/vocal-analyzer/benchmarks` and adds the ones it downloads.

## Pull requests

- Open PRs as drafts, push after `make verify` passes, and mark a PR ready only when
  it should merge. A draft runs only the gate, metrics and docs jobs and reports them as
  `Draft checks`. Marking the PR ready starts the test jobs, Benchmark Smoke and the
  required `CI success` check. In a stack of PRs, only the integration PR is marked ready.
- The maintainer merges with `gh pr merge --auto --merge`, which merges when
  `CI success` passes; never squash or rebase.
- Commits are conventional (`type(scope): subject`) and atomic, one logical change each.

## Public text

- Commit messages, pull request and issue titles and bodies, comments and files are
  public. They carry no local file paths, links into the maintainer's private notes,
  local session IDs or transcript paths, host or machine names, or values measured from
  the maintainer's own recordings. The `Claude-Session:` trailer that Claude Code on the
  web adds may stay. Evidence that needs those details stays outside the
  repository; describe the result in words or reproduce it with a public fixture.
- Code comments, docstrings, user-visible strings and docs say the reason where the code
  or text is and cite no issue or pull request numbers; those numbers belong in commit
  messages and pull request bodies.
- `repo-gates public-text` enforces this, except for recorded values, which no pattern
  can recognize. The pre-commit hook checks the staged lines, the `commit-msg` hook the
  message, `make public-text` (part of `make gates` and the pre-push hook) the commits
  since `BASE_REF`, and the `Public text` workflow a pull request's commits, title and
  body, again after each edit. Check a pull request or issue body before posting it with
  `uvx --from git+https://github.com/sophieships/repo-gates@<sha> repo-gates public-text --file body.md`,
  where `<sha>` is `version` in `.repo-gates.toml`.
- The hooks and `make public-text` also check the private-terms file repo-gates reads
  (`REPO_GATES_PRIVATE_TERMS`, or its default path) when it exists. A placeholder that a
  pattern fails, such as an invented host in a test, goes under `[public_text] allow` in
  `.repo-gates.toml`, which needs `ratchet-loosen`. Never allow a real detail; replace it.

## CI

- Every job for a fork pull request uses GitHub-hosted Ubuntu 24.04. A maintainer
  approves the first workflow run of a new contributor.
- Same-repository pull requests, pushes, merge-train runs of same-repository code,
  and schedules use the repository runner variables. `CI_RUNNER` selects the Linux x86_64
  runners, `CI_RUNNER_LIGHT` selects the sub-minute runners, and `CI_RUNNER_MAC` selects
  the arm64 macOS runners for `lint-and-test` and `browser-e2e` on same-repository PRs.
  The optional variables fall back to `CI_RUNNER` when unset or when `CI_RUNNER` is `ubuntu-latest`.
- Dependabot pull requests and manual dispatches on `dependabot/` branches use the
  self-hosted Linux runners (`CI_RUNNER` and `CI_RUNNER_LIGHT`), never `CI_RUNNER_MAC`:
  the Linux runners run as an isolated unprivileged account, and the macOS runners do not.
- Keep unmerged fork commits out of self-hosted merge-train batches and
  out of refs dispatched to self-hosted runners. To retry a run created before this
  rule, update the pull request to include the rule and start a new pull-request run.
  GitHub reruns use the original workflow revision.
- A pull request tests Python 3.11 and Chromium. The nightly run of `main` on Linux adds
  coverage, Python 3.12 through 3.14, Firefox and WebKit, and reports a failure in the open
  issue "Nightly CI failed on main". Its 3.11 leg also installs the `anchors` group
  (klattwerk at a pinned commit) for the klattwerk reference tests.
- A CPU-heavy step starts through `scripts/ci_heavy.sh`, which waits for a heavy-job slot
  on a runner host that has `ci-slot` and runs the command at once anywhere else.
- Each CI job has a time budget in seconds in `.repo-gates.toml`
  (`[ci_budget.jobs."ci.yml"]`). The daily `CI time audit` workflow compares it with
  the job's median over the last 60 pull-request runs and reports a job over budget in
  the open issue "CI over budget". Fix the job that got slower. Raising a budget needs
  `ratchet-loosen`; `repo-gates ci-audit --workflow ci.yml --update` lowers budgets to
  1.25 times the current medians and needs no label.
- `[ci_budget.slot_wait_p95]` caps each workflow's 95th-percentile wait for a runner,
  and the CI time audit reports a workflow over it the same way.
- A metric being driven to its target has a `due` date and a `pace_start` in
  `.repo-gates.toml`. The weekly `Weekly metrics report` workflow updates the open issue
  of that name with each dated metric's status (done, on pace, behind, overdue).
  Changing or removing `due` or `pace_start` needs `ratchet-loosen`.
- To check a change to a workflow that PR CI does not run, an agent starts that workflow
  by hand on its own PR branch, at most twice per change. Never on `main`, never a
  workflow that publishes, deploys or writes stored data, and never with an input that
  selects GitHub-hosted runners. The merge check still comes from PR CI. Every workflow
  file an agent adds is meant to merge; there are no temporary diagnostic workflows.
- CI refuses a pull request that loosens a gate (a metric in
  `scripts/metrics-baseline.json`, a file-size allowance or ceiling, a `.gitattributes`
  class, the repo-gates pin) unless it carries the `ratchet-loosen` label. The
  maintainer applies the label after reading the diff, and the pull request body says
  what is loosened and why. A label does not rerun CI; push afterward.

## Agent skills

- Issues are GitHub Issues in this repo; `docs/agents/issue-tracker.md` has the `gh` conventions.
- `ready-for-agent` marks a fully specified ticket; `needs-decision` marks one waiting on the
  maintainer (`docs/agents/triage-labels.md`).
- Read `GLOSSARY.md` and `docs/adr/` before exploring; `docs/agents/domain.md` has the rules.

## Invariants

- Whole-recording formants are the continuity baseline for history, benchmarks and
  comparisons, so older sessions stay comparable. Per-vowel formants add to them and
  never replace them.
- Each metric family has one canonical default field (`docs/design/presentation-policy.md`).
  Resonance's is whole-recording formant dispersion in Hz (D4), shown by the headline,
  history, benchmarks and Compare's headline row; vocal-tract length in cm is a display
  unit, never a 0–100 score. F1–F3 spacing, (F3 − F1) / 2, is a second user-facing number
  named "Resonance (F1–F3)" on every surface that shows it (the live gauge, the timeline,
  Compare's lane and the saved-take card), follows the resonance unit setting and is never
  shown with a band or a score. For a saved take, `summaries/timeline_resonance.py` is the
  one implementation of the rule over the stored formant tracks.
- Web payloads carry the classification and the reference ranges; no web surface draws
  them until the help sheet does. The CLI applies `show_classification` to its own output.
- Scalar settings live in `config.toml`; structured web preferences live in
  `preferences.json` behind `/api/v1/preferences`, and layouts are validated against
  the UI catalog.
- Frontend code builds DOM with `createElement`, `textContent` and `setAttribute`
  because rendered strings include user labels and transcripts. Raw-HTML setters such
  as `innerHTML` are not used.
- A change to `ApplicationOperations` ships in both adapters, or the browser adapter
  throws `CAPABILITY_UNAVAILABLE` for it and the PR body names the gap and its issue.

## Migrations

A migration replaces one form of code with another. Start one only when three things exist:
a lint rule that rejects the old form in new and changed code; a count of the remaining old
sites, kept by an ESLint suppressions file or a repo-gates metric, that can only fall; and a
codemod or a finish date on the tracker. A pull request that removes old sites lowers the
baseline in the same commit.

## Design

- The redesign spec in `docs/design/redesign/` describes UI that ships surface by
  surface; for those surfaces the spec leads and the code follows. Amend the spec in the
  PR that changes the behavior. The maintainer's Figma files picture the spec and are
  not public; where they and the spec disagree, the spec is right.
