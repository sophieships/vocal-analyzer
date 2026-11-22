# Installed browser packages

`PackageInstaller` verifies each declared asset before writing the final manifest
marker. Downloads use one asset buffer at a time; progress reports downloaded
bytes. Cancellation and quota failures discard the incomplete version. Any other
failure keeps the assets already verified, and the next `install` of the same manifest
downloads only the rest; `downloadSize` reports that remainder. An installation also copies each asset that another stored
package holds a verified copy of at the same path, so a release that changes only the application bundle downloads only
that bundle. `status` checks cached content again: it returns null for a package that is
absent or never finished installing, and throws `PackageDamagedError` for a finished
installation that no longer verifies; `install` repairs both. A page hashes a package's
assets once for each stored manifest; later `status` and `acquire` calls compare the stored
manifest bytes only. An installation, a removal, or damage found by any verified read
drops that result in every tab through the `vocal-packages:changes` BroadcastChannel.
`readAsset` verifies every asset it returns, and the acoustic worker verifies the runtime
files it loads. When the worker rejects them (`PACKAGE_FAILURE`), the page calls `changed`,
so the next `acquire` verifies the runtime again and a damaged one is reinstalled. A release names its runtime
by manifest hash, so `install` with `expectedManifestSha256` replaces a stored package
that has the same identity but other contents. Application session/audio storage is
independent.

Acquire a `PackageLease` for each operation that reads the package (an analysis, a
practice projection, a speaker inference) and release it when the operation ends; a worker
keeps the runtime it has already loaded. A live capture reads no package (its analyzer is
the WebAssembly module of the application shell), but it still holds a lease from start to
release, because the bootstrap reserves the acoustic worker through the runtime lease and
the take ends in an analysis on that worker. Shared Web Locks
allow reads across tabs and prevent removal while an operation uses the version.
When the application first uses its release's runtime, `removeUnusedRuntimes` removes
every other runtime that no lease or running download holds, including failed downloads. Install a newer package alongside the previous
one, then choose its manifest at the next worker/job boundary. Release the old
lease after termination. Reload closes workers and cancels their unfinished work;
previously saved sessions survive.

`createPackageControls` provides Install, progress, Cancel, Retry and Remove
controls; without a manifest URL it offers only Remove. Remove is refused while an analysis, live recording or download in any
tab holds the package. It reports compressed download and unpacked file sizes. These file sizes
describe package storage; runtime linear memory and inference working memory are
measured separately. Optional models whose assets exceed the deployment file cap
declare physical `assets` and logical `files` with ordered `parts`.
`readPackageFile` verifies the assembled logical file before use.

The Vite worker build emits `package-service-worker.js` at the origin root.
A page that loaded without the worker (a hard reload bypasses it) asks the active
worker to claim it; registration fails after 10 seconds if the page is still not
controlled. Activation deletes the shell caches of earlier versions.
The Pages assembler finalizes `shell-manifest.json` with each built file and
`release.json`, including their hashes/sizes. Registration includes that inventory
version. The worker verifies the whole shell before installation; a failed upgrade
leaves the active application available. A new worker waits until all tabs using
the previous shell close. Its `/release.json` stays pinned to its own verified shell.
Navigations to `/`, `/index.html` and `/docs/` use the cached shell; every other page,
including the source, notice and license pages, comes from the network.
Security and content-type headers are retained for offline navigation.
After answering a navigation to `/` from the shell, the worker fetches
`/revoked-releases.json`; if its version is listed, it unregisters and reloads its
pages from the network. Offline, or with no list, nothing changes.

Runtime/model bytes are served from `/runtime-packages/<package-id>/` after verified
installation. Executable assets are same-package relative paths. Corresponding
source and license links are distribution metadata and remain available through
the site's Sources page. Installers do not download the source archive.

The installer requires a secure context, CacheStorage, Web Crypto and Web Locks.
Model manifests declare additional capabilities such as WebAssembly and Workers.
Run `make web-test` for lifecycle/integrity tests and `make web-e2e` for routing through
the real worker in an assembled release. Browser release testing must also cover an
airplane-mode reload and analysis with the assembled distribution.
