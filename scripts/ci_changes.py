"""Classify expensive CI work without filtering out required workflow checks."""

import fnmatch
import os
import subprocess

FRONTEND_PATHS = (
    "package.json",
    "package-lock.json",
    "vite.config.*",
    "tsconfig*.json",
    "web/app/**",
    "web/ui-src/**",
    "src/vocal_analyzer/web/static/**",
    "scripts/build_web*",
)

# Dockerfile, compose.yml, scripts/**, and docs/user/** all trigger the
# workflow; docs-only and unrelated changes need only its lightweight job.
FULL_PATHS = (
    "src/**",
    "tests/**",
    "benchmarks/**",
    "scripts/**",
    "Dockerfile",
    ".dockerignore",
    "compose.yml",
    "docker/**",
    "docs/api/openapi.json",
    "pyproject.toml",
    "uv.lock",
    "Makefile",
    ".github/workflows/**",
    # Browser-only sources: tested by the full suite, not part of the packaged app.
    "web/deploy/**",
    "web/browser-speech/**",
    "web/browser-runtime/**",
    *FRONTEND_PATHS,
)

ARTIFACT_PATHS = (
    "Dockerfile",
    ".dockerignore",
    "compose.yml",
    "compose.ci.yml",
    "docker/**",
    "pyproject.toml",
    "uv.lock",
    ".github/workflows/ci.yml",
    "scripts/build_docs.py",
    "scripts/hatch_build.py",
    "scripts/check_packaged_docs.py",
    "src/vocal_analyzer/web/docs_router.py",
    "tests/test_packaging.py",
    *FRONTEND_PATHS,
)

# The browser tests build the application and assemble a Pages release around it.
BROWSER_E2E_PATHS = (
    "package.json",
    "package-lock.json",
    "vite.config.*",
    "web/app/**",
    "web/deploy/**",
    "src/vocal_analyzer/web/static/**",
    "tests/e2e/**",
    "tests/test_web/pages-release.test.mjs",
    # The tests assemble the release with the browser help pages.
    "docs/user/**",
    "scripts/build_docs.py",
)

# The browser-runtime workflow builds the runtime and runs the parity matrix, and
# nothing else, so the selection is what that build and matrix read.
BROWSER_RUNTIME_PATHS = (
    "web/browser-runtime/**",
    "spikes/praat_browser/**",
    # The parity fixtures: generated signals, the recorded CMU sample, and the request
    # defaults and audio-length limits the oracle reads from the application.
    "tests/helpers/streaming_audio.py",
    "spikes/fixtures/**",
    "web/app/application/catalog.json",
    "web/app/application/audio-length.ts",
    "src/vocal_analyzer/__init__.py",
    "src/vocal_analyzer/pipeline.py",
    "src/vocal_analyzer/engine/**",
    "src/vocal_analyzer/models/**",
    "src/vocal_analyzer/perception/**",
    "src/vocal_analyzer/summaries/**",
    "src/vocal_analyzer/visualizations/**",
    "src/vocal_analyzer/exercises/**",
    "src/vocal_analyzer/realtime/**",
    "src/vocal_analyzer/synthesis/**",
    # The native oracle's repo imports, with the packages that hold them.
    "benchmarks/__init__.py",
    "benchmarks/metric_lookup.py",
    "benchmarks/tolerances.py",
    "tests/__init__.py",
    "tests/helpers/__init__.py",
    ".github/workflows/browser-runtime.yml",
)


def needs_full_suite(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in FULL_PATHS)


def needs_packaged_artifacts(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in ARTIFACT_PATHS)


def needs_browser_e2e(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in BROWSER_E2E_PATHS)


def needs_browser_runtime(paths):
    return any(
        fnmatch.fnmatch(path, pattern) for path in paths for pattern in BROWSER_RUNTIME_PATHS
    )


if __name__ == "__main__":
    full = True
    artifacts = True
    e2e = True
    runtime = True
    if os.environ["EVENT_NAME"] == "pull_request":
        paths = subprocess.check_output(
            # Three dots compare the head with its merge base, so commits that landed
            # on the base branch after the PR branched do not count as its changes.
            ["git", "diff", "--name-only", f"{os.environ['BASE_SHA']}...{os.environ['HEAD_SHA']}"],
            text=True,
        ).splitlines()
        full = needs_full_suite(paths)
        artifacts = needs_packaged_artifacts(paths)
        e2e = needs_browser_e2e(paths)
        runtime = needs_browser_runtime(paths)
    print(f"full={str(full).lower()}")
    print(f"artifacts={str(artifacts).lower()}")
    print(f"e2e={str(e2e).lower()}")
    print(f"runtime={str(runtime).lower()}")
