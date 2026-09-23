# Installed browser packages

`PackageInstaller` verifies each declared asset before writing the final manifest
marker. Downloads use one asset buffer at a time; progress reports downloaded
bytes. Cancellation, quota failures and invalid hashes discard the incomplete
version. `status` checks cached content again so eviction/corruption can be repaired
by another install. Application session/audio storage is independent.

Acquire a `PackageLease` before creating a runtime/model worker. Keep it until that
worker is disposed. Shared Web Locks allow reads across tabs and prevent removal
while any worker uses the version. Install a newer package alongside the previous
one, then choose its manifest at the next worker/job boundary. Release the old
lease after termination. Reload closes workers and cancels their unfinished work;
previously saved sessions survive.

`createPackageControls` provides Install, progress, Cancel, Retry and Remove
controls. It reports compressed download and unpacked file sizes. These file sizes
describe package storage; runtime linear memory and inference working memory are
measured separately. Optional models whose assets exceed the deployment file cap
declare physical `assets` and logical `files` with ordered `parts`.
`readPackageFile` verifies the assembled logical file before use.

The Vite worker build emits `package-service-worker.js` at the origin root.
The Pages assembler finalizes `shell-manifest.json` with each built file and
`release.json`, including their hashes/sizes. Registration includes that inventory
version. The worker verifies the whole shell before installation; a failed upgrade
leaves the active application available. A new worker waits until all tabs using
the previous shell close. Its `/release.json` stays pinned to its own verified shell.
Navigations to `/`, `/index.html` and `/docs/` use the cached shell; every other page,
including the source, notice and license pages, comes from the network.
Security and content-type headers are retained for offline navigation.

Runtime/model bytes are served from `/runtime-packages/<package-id>/` after verified
installation. Executable assets are same-package relative paths. Corresponding
source and license links are distribution metadata and remain available through
the site's Sources page. Installers do not download the source archive.

The installer requires a secure context, CacheStorage, Web Crypto and Web Locks.
Model manifests declare additional capabilities such as WebAssembly and Workers.
Run `make web-test` for lifecycle/integrity tests and `make web-e2e` for routing through
the real worker in an assembled release. Browser release testing must also cover an
airplane-mode reload and analysis with the assembled distribution.
