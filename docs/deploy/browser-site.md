# The browser version's live site

The browser version is a static release on Cloudflare Pages.
[Browser release on Cloudflare Pages](browser-pages-release.md) describes how a release is
built and checked; this page covers where it is served and how to update it.

## Publish an approved browser and GitHub release

Use a clean checkout at the approved tip of `origin/main`. Run `make sync`, `make web-install`
and `make web-e2e-install` first. Use Node 24, FFmpeg, GitHub CLI with workflow, tag and
release access, and the Cloudflare credentials below. Keep the reviewed release notes
outside the checkout. Confirm a backup and recovery plan for any database upgrade.

After approval for the exact commit, preview, live site and GitHub release, run one command.
Use the full 40-character commit ID and the version from `pyproject.toml` with a `v` prefix.

```sh
make browser-release-publish RELEASE_SHA="$approved_commit" RELEASE_TAG="$approved_tag" RELEASE_NOTES="$notes_file"
```

- The command checks the revision, tag and public text before dispatch. It runs local
  verification, native and WebAssembly checks and the application tests alongside the CI
  build. The command reuses a complete, unexpired CI package or runtime for the same main commit. The release directory
  keeps the package and both browser evidence files.
- The preview deployment runs alongside the package runtime suite. Chromium and WebKit
  check the report, audio, playback and offline import in disposable profiles. Chromium
  also saves a simulated microphone take and restores a backup into a fresh profile.
  The evidence directory holds screenshots and request summaries. Physical phones still
  need a separate check.
- Before promotion, the checkout, main revision and served preview must still match.
  Both deployments wait for the release, delivery and shell manifests to match the
  package before checking all assets. The same browser checks run on production before
  the command pushes the annotated tag and publishes the GitHub release.
- The command reports elapsed time at each stage. On macOS it also requests one
  desktop notification on success or failure. When running unattended, wrap the whole
  command in the job runner once. No stage depends on a chat session waking up.

On failure, check the last stage and the live version before retrying with the same
inputs. A production check can fail after the site changes. The command keeps the
deployment when its release descriptor matches, checks it again, and refuses to move
a tag. If interrupted, confirm no release is running before removing a leftover
`.publishing` lock in the release directory. Follow the
[recovery procedure](browser-pages-release.md#updates-and-rollback) if the site needs
repair. This command never deploys the installed service.

Release tooling and version pull requests in this repository also run
`make browser-release-preflight`. It reads the live files into temporary storage
using the candidate checker so a change that breaks copying the previous site fails
before release day. It has no deployment step.

## Preview and promotion as separate steps

Two commands publish `origin/main` to `https://app.vocal-analyzer.com`. They need `gh`,
Node and the Cloudflare credentials (`CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`) in
the environment:

```sh
make browser-release           # package origin/main on CI, deploy it to the preview, check it
make browser-release-promote   # deploy that package to the live site, check it
```

`make browser-release` (`scripts/browser_release.sh`) starts a from-source **Browser
acoustic runtime** run for the head of `main`, then a **Browser Pages release package**
run with `live_origin` set to the live site, and waits for both. It keeps the package under
`~/.local/share/vocal-analyzer/browser-releases/<commit>/`, deploys it to the Pages branch
`browser-preview` and runs the origin checker against
`https://browser-preview.vocal-analyzer-2by.pages.dev`. Open the preview and try the change
there; its storage is separate from the live site's. The first release, on 16 November
2026, took 99 minutes with other jobs on the CI runners (one run): 59 for the runtime
run, of which 24 compiled the runtime and 32 ran the parity gate in Chromium and WebKit,
then 34 waiting for a runner for the package job, which ran for 90 seconds.

`make browser-release-promote` deploys the package the preview serves, from the kept copy,
to the production branch and runs the origin checker against the live site. An open tab
keeps the release it loaded until every tab of the app is closed.

Either command can be run again after a failure: a CI run that passed for the commit, a
kept package and a deployment of the same commit are reused. If `main` moves while a
release is being packaged, the command stops and says to run it again. The kept packages
are the archive that rollback needs ([Updates and rollback](browser-pages-release.md#updates-and-rollback)); each
is about 150 MB, and none is deleted automatically.

## Production host

Production is the Pages project `vocal-analyzer` (subdomain `vocal-analyzer-2by.pages.dev`,
production branch `main`, preview branch `browser-preview`), served at
`https://app.vocal-analyzer.com` through a proxied CNAME to the Pages subdomain. Four rules
on the zone `vocal-analyzer.com`, scoped to `http.host eq "app.vocal-analyzer.com"`, make the
proxied host serve the release unchanged. `check.mjs` fails on the custom domain without
them.

| Phase | Rule | Why |
| --- | --- | --- |
| `http_config_settings` | `email_obfuscation`, `rocket_loader` and `automatic_https_rewrites` off; `disable_rum`, `disable_zaraz` | The service worker checks the SHA-256 of `index.html`, `docs/*.html` and the bundles in `shell-manifest.json` at install. Any feature that rewrites response bytes breaks installation. The zone has email obfuscation and automatic HTTPS rewrites on. |
| `http_request_cache_settings` | `browser_ttl: respect_origin` | The zone's Browser Cache TTL (4 hours) replaces `no-cache` on `.js` and `.svg` responses, including `package-service-worker.js`, which would delay updates. |
| `http_response_headers_transform` | `X-Robots-Tag: noindex`, `Strict-Transport-Security: max-age=31536000` | `_headers` sets `noindex` only for `*.pages.dev`. Remove the `X-Robots-Tag` header from this rule to let search engines list the site. |
| `http_request_dynamic_redirect` | 301 from `http:` to `https:` | The zone's Always Use HTTPS is off. |

The app has a hostname of its own because browser storage and the release's isolation
headers belong to the origin: the apex stays free for another site. Until there is one, a
redirect rule on the zone sends `vocal-analyzer.com` and `www.vocal-analyzer.com` to the app
with a 302; both names have a proxied placeholder `AAAA 100::` record so the rule answers.

The first release was served from 23 September 2026 from a subdomain of the maintainer's
earlier personal domain. A redirect rule on that zone now sends it to the app with a 302. A browser
that installed that release keeps opening its cached copy and the recordings stored at the
old address. **Export backup** there and **Restore backup** here is the way to move them;
a backup from that release has not been restored into a current one.

Undo: delete the CNAME, remove the custom domain from the project, delete the rules
(`DELETE /zones/<zone>/rulesets/<ruleset>/rules/<rule>`), then delete the project. The
certificate for the hostname stays in the public Certificate Transparency logs.
