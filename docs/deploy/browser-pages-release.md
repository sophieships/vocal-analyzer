# Browser release on Cloudflare Pages

A Pages release combines the Vite browser build, the pinned acoustic distribution,
licenses, corresponding source, and an integrity inventory. The release stays static:
analysis, recordings, reports, transcripts, and embeddings run and remain on the
visitor's device. Publish after the browser release gate and deployed-origin smoke
checks pass.

## Assemble a release

Build the runtime from the release checkout using
[the runtime recipe](../../web/browser-runtime/README.md). Use its successful matched
native/browser evidence. Build the application from that same checkout:

```sh
npm ci
npm run typecheck
npm run contracts:test
node --test tests/test_web/pages-release.test.mjs
VITE_APPLICATION_MODE=browser npm run build
VOCAL_ANALYZER_DATA_DIR=/tmp/vocal-pages-data VOCAL_ANALYZER_CONFIG_DIR=/tmp/vocal-pages-config make docs-browser DOCS_OUTPUT=/tmp/vocal-pages-docs
node web/deploy/assemble.mjs \
  --app-dir src/vocal_analyzer/web/build \
  --runtime-dir /tmp/vocal-wasm-build/distribution \
  --docs-dir /tmp/vocal-pages-docs \
  --output /tmp/vocal-pages-release \
  --previous-release /tmp/vocal-live-release
node web/deploy/check.mjs --dir /tmp/vocal-pages-release
```

`--previous-release` names the assembled directory of the release that is live now.
A tab of that release keeps its shell until all its tabs close, and installs that
release's runtime from `/runtime/<manifest-sha256>/` on first use. Assembly copies the
previous runtime directory and its source parts into the new release after checking them
against their checksums, and the sources page lists them. Omit it only for the first
release. Get that directory from the live site before assembling, with the origin
checker: it downloads every file listed in the site's `/delivery.json`, verifies it, and
writes it to a new directory:

```sh
node web/deploy/check.mjs --url "$LIVE_ORIGIN" --save /tmp/vocal-live-release
```

`--revoke <shell version>` withdraws a broken release; see
[Revoke a broken release](#revoke-a-broken-release).

The output directory must be new. `make docs-browser` renders the help pages with the
canonical reference bands and leaves out the pages marked `versions: installed`, so the
release has no help for features only the installed app has. It writes outside the
package tree, so the installed app's docs under `src/vocal_analyzer/web/docs/en` stay
complete. Assembly copies them under `/docs/`, preserving
the report and sidebar links at `/docs/{slug}`; Pages resolves the generated HTML
using those extensionless URLs. Help pages join the verified offline shell inventory. The assembler checks every runtime file against
`SHA256SUMS` and every manifest descriptor against its hash and size. Application
assets retain Vite's fingerprinted names. `/release.json` selects an exact immutable
`/runtime/<manifest-sha256>/manifest.json`; `releaseId` hashes both input inventories.
The runtime manifest retains its original bytes, ABI versions, Python source revision,
and checksums. `/delivery.json` inventories the assembled files. Assembly finalizes
`/shell-manifest.json` with each app asset and the exact release descriptor, then hashes
that inventory for the shell version. The active service worker serves its pinned
release descriptor, keeping cached application code paired with its compatible runtime.
Network bootstrap requests revalidate; a new shell installs completely and waits for
the previous application tabs to close before activation.

`.github/workflows/browser-pages.yml` packages a selected successful **Browser acoustic
runtime** workflow run (`runtime_run_id`) from the same commit. The run must be a manual (`workflow_dispatch`)
run, which compiles the runtime from source; pull-request runs reuse a cached compiled
runtime and are rejected. It fails unless that run's
`browser-evidence/matrix.json` lists Chromium, Firefox and WebKit and each engine's
`browser-evidence/<engine>/comparison.json` reports a passed release gate for this
commit and this runtime manifest, against the reference architecture declared in
`web/browser-runtime/runtime.lock.json`. Set exactly one of two inputs:
`live_origin`, the HTTPS origin that serves the release that is live now, or
`first_release` when no release has been published. With `live_origin` the workflow
copies the live release with `check.mjs --url ... --save` and assembles with
`--previous-release`; the copy runs the full origin check and fails if a header or any
file of the live site does not match its `/delivery.json`. The live origin is used rather than an earlier workflow artifact because
deployment is a separate manual step, so the most recent artifact need not be the one that
is live, and workflow artifacts expire. Setting both inputs or neither fails the run.
`revoke_shell_versions` passes `--revoke` for each listed version.

`package_purpose` defaults to `release`, preserving the complete `browser-pages-SHA`
artifact for 14 days, long enough to run the acceptance gate, deploy it and copy it to
durable release storage. Rollback uses the previous Pages deployment and that archive,
not the workflow artifact. Select `experimental`
only for a disposable testing package; `browser-pages-experimental-SHA` expires after
seven days. Both choices contain the same complete runtime, licenses, corresponding
sources and verified previous runtime/source parts. A run on any branch other than
`main` always produces an experimental package, whatever `package_purpose` says. If an
experiment becomes a release, merge it, package it again from `main` with `release` and
archive it before distribution.

Actions retention is temporary: archive releases and source materials in durable
release storage before public distribution, and retain the previous complete
deployment and its archive for rollback. The workflow has read-only permissions and
produces the package; deployment follows the browser acceptance gate below.

## Asset sizes and source delivery

[Pages limits](https://developers.cloudflare.com/pages/platform/limits/) allow 25 MiB
per asset and 20,000 files on the Free plan. Assembly and delivery validation fail
above either limit. The measured source-built runtime used for packaging verification
has an 8,647,684-byte WASM core, a 7,121,823-byte Parselmouth wheel, and a
67,335,057-byte corresponding-source archive. Core runtime assets fit individually.

The source archive is distributed as ordered 24 MiB parts under
`/sources/<archive-sha256>/part-NNN`. `/sources.html` links every part, every runtime
license in `LICENSES/` and every web application license in `/licenses/`, and gives `curl`, streaming `cat`, and SHA-256 verification commands. `/release.json`
contains each part's size/hash and the complete archive's original size/hash. The
checker reconstructs the archive hash using bounded streaming memory. Reconstruction
writes to disk, so no source-archive buffer is allocated by the application.

The runtime manifest's `source.path` records the original archive filename. Source
delivery resolves through `release.json.source.parts` and `/sources.html`; that original
single-file path is not published. The acoustic installer downloads the core runtime,
wheel, and application package. Source downloads are initiated from the source page.
In browser mode the page footer links `/sources.html` and the runtime `NOTICES.md`
from `release.json`, so both are reachable before and during the runtime download.
Preserve all parts, licenses, notices, manifest, and build materials for every
publicly distributed runtime release.

Optional model packages need their own measured immutable assets and installer
contracts. The current release has a same-origin network policy. A package larger
than the Pages cap must have a tested chunk installer or an explicitly configured
static origin. For an external static R2 origin, set an exact allowed origin in CSP,
configure CORS for the app origins and required range headers, and verify CORP and
cache headers using real installer traffic before publishing that package. The core
source-archive splitting mechanism does not implement model reassembly.

## Headers and browser behavior

The generated `_headers` configures COOP `same-origin`, COEP `require-corp`, and CORP
`same-origin`, plus microphone permission for the current origin. Fonts and runtime
assets are served from that origin. WASM uses `application/wasm`. The page CSP allows
WASM compilation (`wasm-unsafe-eval`) but not JavaScript evaluation; workers may use
same-origin and blob URLs. Only the Pyodide worker scripts, which Vite emits under
`/assets/pyodide-worker/`, get a separate policy that also allows `unsafe-eval` and
blob: module scripts: `runtime.ts` imports the verified Pyodide loader from blob: URLs,
and the pinned Emscripten glue evaluates generated JavaScript. A worker takes its policy
from its own response, so `_headers` removes the page policy for those scripts
(`! Content-Security-Policy`) before setting theirs; otherwise Pages appends the second
value and the browser enforces both. `connect-src 'self'` restricts network destinations.

Assembly writes `/404.html`, so Pages answers unknown paths, including `/api/v1/*`, with
HTTP 404 instead of treating the site as a single-page app. It also rejects an application
build whose `shell-manifest.json` does not record `applicationMode: "browser"`; the Vite
build records the `VITE_APPLICATION_MODE` it used. The service worker opens the cached
application only for `/` and `/index.html`, and help pages under `/docs/`; source,
notice, license and unknown paths go to the network. Notices and license files are
served as `text/plain`. The source page fills in its own origin in the download commands. Uploaded audio is read through
local file APIs. `tests/e2e/network-audit.spec.mjs` checks that upload, a Practice take,
backup export and reload make only same-origin GET requests for release files.

Entry pages, release inventories, and the root package service worker revalidate over HTTP. Fingerprinted
Vite assets, the runtime directory, and source parts have one-year immutable caching.
Unfingerprinted public helper scripts retain Pages' normal validation behavior.
`_headers` targets static responses; introducing a Function would require reviewing
its response headers separately. Header rules avoid duplicate Cache-Control values,
which Pages otherwise joins. [Cloudflare header rules](https://developers.cloudflare.com/pages/configuration/headers/).

## Preview, smoke, and production

`make web-e2e` builds the application and the browser help pages, assembles them with a
small fixture runtime, and
tests the release through the real service worker in Chromium, Firefox and WebKit
([tests/e2e](../../tests/e2e/README.md)). It serves the release with
`web/deploy/preview.mjs`, a local server that follows the Pages routing and `_headers`
rules the release depends on. For a release candidate, use Cloudflare's local Pages
runtime to apply the assembled `_headers` rules and its static routing behavior before
deployment:

```sh
CI=1 WRANGLER_SEND_METRICS=false npx --yes wrangler@4.136.1 pages dev \
  /tmp/vocal-pages-release --ip 127.0.0.1 --port 8789 \
  --compatibility-date 2026-09-21 --persist-to /tmp/vocal-pages-state
```

Run the transport audit and browser smoke against `http://127.0.0.1:8789`. Loopback
HTTP is a browser secure context for the local microphone/service-worker tests; the
delivery checker requires HTTPS for all other origins. Wrangler serves the actual
Pages rules, including the `.html` redirect behavior. Keep preview persistence and
logs outside the checkout. [Cloudflare local development](https://developers.cloudflare.com/pages/functions/local-development/).

```sh
node web/deploy/check.mjs --url http://127.0.0.1:8789
```

The project and hostname are described under [Production host](#production-host). Keep a
preview branch distinct from the project's configured production branch. Use a preview
during release validation and retain the exact validated output directory.

After configuring the project and its preview access policy, publish the reviewed
package with the locally pinned/approved Wrangler version:

```sh
wrangler pages deploy /tmp/vocal-pages-release \
  --project-name "$PAGES_PROJECT" --branch browser-preview
node web/deploy/check.mjs --url "$PREVIEW_ORIGIN"
```

The origin checker downloads all published assets, verifies hashes and reconstructed
source, and asserts HTTPS, MIME, isolation, cache, and CSP headers, the Pyodide worker
policy, and 404 responses for unknown paths. Cloudflare Access
must be configured to admit the smoke browser and asset verifier if the preview is
protected. This command does not log into Access. Repeat it against the final hostname
after promotion. Pages can normalize `.html` paths; both the source page and its
extensionless path receive the revalidation header.

Run the release browser tests against the assembled package with these acceptance
cases before promoting it:

- Fresh isolated profile: open all four surfaces, install the core runtime, and produce
  the complete acoustic report from the public-domain speech fixture. Check errors,
  worker/package URLs, metric missingness, artifact rendering, and runtime identity.
- Microphone allow/deny/revoke: record and run live practice, stop cleanly, save a
  session, and confirm that a denial has an actionable UI state. The final hostname
  needs its own microphone grant. `make web-e2e` covers denial
  (`microphone-denied.spec.mjs`) and a revocation during a take
  (`microphone-revoked.spec.mjs`) in Chromium and Firefox.
- Install, disconnect, reload: open the installed app and saved sessions offline,
  rerun a report, and verify optional packages expose accurate installed/unavailable
  states. Exercise interrupted downloads, retry, cancellation, and an update.
- Record all requests during upload, recording, analysis, model inference, export,
  reload, and offline recovery. Reject any transmitted audio, transcript, embedding,
  report, unexpected API call, or unapproved origin. Retain a sanitized request log.
  `make web-e2e` runs this audit for upload, recording, export and reload against a
  fixture runtime (`network-audit.spec.mjs`); analysis, model inference and offline
  recovery need the real runtime and a manual capture.
- Export data, clear the isolated test origin, import the backup, and verify history,
  audio, preferences, references, and comparison behavior.

Keep browser/version/device, app release ID, runtime manifest hash, fixture identity,
results, and screenshots with the release evidence. The delivery script checks static
transport and integrity; the browser cases establish product behavior.

To promote, use the project's actual configured production branch and the exact
validated package, then rerun origin and browser smoke tests. Add the custom hostname
through the Pages project's **Custom domains** flow before configuring its DNS;
verify active HTTPS and the release ID there.
[Cloudflare custom domains](https://developers.cloudflare.com/pages/configuration/custom-domains/).

### Production host

Production is the Pages project `vocal-analyzer` (subdomain `vocal-analyzer-2by.pages.dev`,
production branch `main`, preview branch `browser-preview`), served at
`https://vocal-analyzer.example.com` through a proxied CNAME to the Pages subdomain. The
zone `example.com` hosts other sites, so four rules scoped to
`http.host eq "vocal-analyzer.example.com"` make the proxied host serve the release
unchanged. `check.mjs` fails on the custom domain without them.

| Phase | Rule | Why |
| --- | --- | --- |
| `http_config_settings` | `email_obfuscation`, `rocket_loader` and `automatic_https_rewrites` off; `disable_rum`, `disable_zaraz` | The service worker checks the SHA-256 of `index.html`, `docs/*.html` and the bundles in `shell-manifest.json` at install. Any feature that rewrites response bytes breaks installation. The zone has email obfuscation on. |
| `http_request_cache_settings` | `browser_ttl: respect_origin` | The zone's Browser Cache TTL (4 hours) replaces `no-cache` on `.js` and `.svg` responses, including `package-service-worker.js`, which would delay updates. |
| `http_response_headers_transform` | `X-Robots-Tag: noindex`, `Strict-Transport-Security: max-age=31536000` | `_headers` sets `noindex` only for `*.pages.dev`. Remove the `X-Robots-Tag` header from this rule to let search engines list the site. |
| `http_request_dynamic_redirect` | 301 from `http:` to `https:` | The zone's Always Use HTTPS is off. |

Undo: delete the CNAME, remove the custom domain from the project, delete the four rules
(`DELETE /zones/<zone>/rulesets/<ruleset>/rules/<rule>`), then delete the project. The
certificate for the hostname stays in the public Certificate Transparency logs.

Browser storage belongs to its origin. Preview history remains at the preview origin;
a hostname change requires export/import. Users should export backups before moving
origins or accepting storage/schema migrations. Browser eviction, cleared site data,
and private-browsing lifetimes can remove local sessions. There is no server copy to
restore them from.

## Updates and rollback

Retain the previous complete Pages deployment and its durable source/release archive.
Promote app and runtime as one release. Never overwrite an immutable runtime or source
URL with different bytes. The installed-package manager owns package availability
and update transitions; inspect its state during offline/update smoke tests.

Rollback is safe only while the previous app can read the current local storage
schema. Check the storage migration contract and restore a representative exported
backup in an isolated profile before rollback. If the schema is incompatible, ship
a forward fix or provide a validated export/import path. Record the deployment and
release IDs selected for rollback, then repeat fresh-load, saved-session, offline,
report, microphone, and request-audit checks.

## Revoke a broken release

An installed application updates when its page code registers the new service worker.
If a deployed release's page fails before it does that (for example, a startup error
in the application bundle), its installed worker keeps serving the broken shell from
cache, and deploying a fixed release does not reach those visitors. Revoke the broken
release in that case. A release whose page still loads does not need revocation: the
next release installs and activates when its tabs close.

Revocation does not depend on the broken page code. On each navigation to `/` or
`/index.html`, an installed worker fetches `/revoked-releases.json`; if the list contains its own shell version, it
unregisters and reloads its pages, which then load the deployed release from the
network. A visitor who is offline keeps the broken release until they next open the
application online.

1. Find the broken release's shell version, the `version` field of its
   `shell-manifest.json`. While it is live:

   ```sh
   curl --fail --silent "$LIVE_ORIGIN/shell-manifest.json" | node -p 'JSON.parse(require("fs").readFileSync(0, "utf8")).version'
   ```

   Otherwise read `shell-manifest.json` in its retained release package.
2. Build the fixed release. Run the Pages workflow with `live_origin` set as usual and
   `revoke_shell_versions` set to that version (separate several with spaces). By hand,
   add `--revoke <shell version>` to the `assemble.mjs` command above, together with
   `--previous-release`. Assembly rejects a value that is not a 64-character hex SHA-256.
3. Check that the package lists it:

   ```sh
   cat /tmp/vocal-pages-release/revoked-releases.json
   ```

4. Deploy and verify the package as in [Preview, smoke, and production](#preview-smoke-and-production),
   then confirm the deployed list with
   `curl --fail "$ORIGIN/revoked-releases.json"`.
5. In a browser profile that still has the broken release installed, open the application
   online. The page reloads once and shows the new release: `/release.json` in that tab
   reports the new `releaseId`.

The list is carried into every later release assembled with `--previous-release`, so a
revocation stays in effect.
