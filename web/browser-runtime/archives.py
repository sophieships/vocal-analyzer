"""Pinned archives: hashing, hash-verified download and unpacking."""

import hashlib
import shutil
import tarfile
import urllib.request

# urllib sets no socket timeout, so a host that stops sending mid-body blocks the build
# for as long as the job runs, and in CI it holds a heavy-job slot while it sleeps.
# Bound each read and retry a stalled or truncated download with a fresh request.
READ_TIMEOUT_SECONDS = 60
ATTEMPTS = 3


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(path, expected):
    if sha256(path) != expected:
        raise ValueError(f"SHA-256 mismatch: {path}")


def fetch(spec, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        verify(destination, spec["sha256"])
        return destination
    partial = destination.with_name(destination.name + ".part")
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with (
                urllib.request.urlopen(spec["url"], timeout=READ_TIMEOUT_SECONDS) as response,
                partial.open("wb") as output,
            ):
                shutil.copyfileobj(response, output)
            # A connection closed early ends the copy without an error; the hash catches it.
            verify(partial, spec["sha256"])
            break
        except (OSError, ValueError):
            partial.unlink(missing_ok=True)
            if attempt == ATTEMPTS:
                raise
    partial.replace(destination)
    return destination


def extract(archive, destination):
    destination.mkdir(parents=True)
    with tarfile.open(archive) as source:
        source.extractall(destination, filter="data")
    return next(destination.iterdir())


def download(work, sources):
    """Fetch every lock source with a URL into work/downloads, verifying each hash."""
    downloads = work / "downloads"
    for name, spec in sources.items():
        if "url" in spec:
            fetch(spec, downloads / f"{name}.tar")
    return downloads


def vendored_package(work, name):
    """Extract a pure-Python sdist the lock pins, so the bundle ships the package the
    license notices cover."""
    destination = work / name
    shutil.rmtree(destination, ignore_errors=True)
    return extract(work / "downloads" / f"{name}.tar", destination)
