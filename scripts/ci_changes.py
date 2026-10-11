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


def needs_full_suite(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in FULL_PATHS)


def needs_packaged_artifacts(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in ARTIFACT_PATHS)


def needs_browser_e2e(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in BROWSER_E2E_PATHS)


if __name__ == "__main__":
    full = True
    artifacts = True
    e2e = True
    if os.environ["EVENT_NAME"] == "pull_request":
        paths = subprocess.check_output(
            ["git", "diff", "--name-only", os.environ["BASE_SHA"], os.environ["HEAD_SHA"]],
            text=True,
        ).splitlines()
        full = needs_full_suite(paths)
        artifacts = needs_packaged_artifacts(paths)
        e2e = needs_browser_e2e(paths)
    print(f"full={str(full).lower()}")
    print(f"artifacts={str(artifacts).lower()}")
    print(f"e2e={str(e2e).lower()}")
