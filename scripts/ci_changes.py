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
    "docker/**",
    "pyproject.toml",
    "scripts/build_docs.py",
    "scripts/hatch_build.py",
    "scripts/check_packaged_docs.py",
    "src/vocal_analyzer/web/docs_router.py",
    "tests/test_packaging.py",
    *FRONTEND_PATHS,
)


def needs_full_suite(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in FULL_PATHS)


def needs_packaged_artifacts(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in ARTIFACT_PATHS)


if __name__ == "__main__":
    full = True
    artifacts = True
    if os.environ["EVENT_NAME"] == "pull_request":
        paths = subprocess.check_output(
            ["git", "diff", "--name-only", os.environ["BASE_SHA"], os.environ["HEAD_SHA"]],
            text=True,
        ).splitlines()
        full = needs_full_suite(paths)
        artifacts = needs_packaged_artifacts(paths)
    print(f"full={str(full).lower()}")
    print(f"artifacts={str(artifacts).lower()}")
