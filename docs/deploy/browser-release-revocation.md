# Revoke a broken release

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
   add `--revoke <shell version>` to the `assemble.mjs` command in
   [Assemble a release](browser-pages-release.md#assemble-a-release), together with
   `--previous-release`. Assembly rejects a value that is not a 64-character hex SHA-256.
3. Check that the package lists it:

   ```sh
   cat /tmp/vocal-pages-release/revoked-releases.json
   ```

4. Deploy and verify the package as in [Preview, smoke, and production](browser-pages-release.md#preview-smoke-and-production),
   then confirm the deployed list with
   `curl --fail "$ORIGIN/revoked-releases.json"`.
5. In a browser profile that still has the broken release installed, open the application
   online. The page reloads once and shows the new release: `/release.json` in that tab
   reports the new `releaseId`.

The list is carried into every later release assembled with `--previous-release`, so a
revocation stays in effect.
