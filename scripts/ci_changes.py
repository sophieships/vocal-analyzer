"""Classify expensive CI work without filtering out required workflow checks."""

import fnmatch
import os
import subprocess
import sys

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
    ".python-version",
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
    # `make web-lint` reads these; neither reaches the packaged app.
    "eslint.config.mjs",
    "eslint-suppressions.json",
    ".github/workflows/**",
    ".github/actions/**",
    # Browser-only sources: tested by the full suite, not part of the packaged app.
    "web/deploy/**",
    "web/browser-speech/**",
    "web/browser-runtime/**",
    # Type-checked with web/app by `make web-typecheck`.
    "web/vocal-core/**",
    # The binding the server's live sessions run.
    "rust/**",
    *FRONTEND_PATHS,
)

# The core embeds the model under rust/crates/vocal-core/assets. Its Python
# package resource must match those bytes in both parity and packaging jobs.
CORE_PACKAGE_PATHS = (
    "rust/**",
    "src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json",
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
    *CORE_PACKAGE_PATHS,
    "scripts/install_rustup.sh",
    *FRONTEND_PATHS,
)

# The browser tests exercise the Pages release and the installed server.
BROWSER_E2E_PATHS = (
    "package.json",
    "package-lock.json",
    "vite.config.*",
    "web/app/**",
    "web/deploy/**",
    "src/vocal_analyzer/web/*.py",
    "src/vocal_analyzer/web/static/**",
    "tests/e2e/**",
    # The live worker's WebAssembly module ships in the release.
    "web/vocal-core/**",
    "tests/test_web/pages-release*.test.mjs",
    # The tests assemble the release with the browser help pages.
    "docs/user/**",
    "scripts/build_docs.py",
)

# The browser-runtime workflow builds the runtime and runs the parity matrix, and
# nothing else, so the selection is what that build and matrix read.
BROWSER_RUNTIME_PATHS = (
    "rust/crates/vocal-core/src/goal_profiles.rs",
    "rust/crates/vocal-core/src/exercise_targets.rs",
    "rust/crates/*/src/profiles.rs",
    "web/vocal-core/**",
    "web/browser-runtime/**",
    "spikes/praat_browser/**",
    # The parity fixtures: generated signals, the recorded CMU sample, and the request
    # defaults and audio-length limits the oracle reads from the application.
    "tests/helpers/streaming_audio.py",
    "spikes/fixtures/**",
    "web/app/application/catalog.json",
    "web/app/application/audio-length.ts",
    "web/app/application/audio-decode.ts",
    "web/app/application/audio-layout.ts",
    "web/app/application/upload-formats.ts",
    "web/app/application/wav.ts",
    "rust/crates/*/src/mp3.rs",
    "src/vocal_analyzer/__init__.py",
    "src/vocal_analyzer/pipeline.py",
    "src/vocal_analyzer/engine/**",
    "src/vocal_analyzer/models/**",
    "src/vocal_analyzer/perception/**",
    "src/vocal_analyzer/summaries/**",
    "src/vocal_analyzer/visualizations/**",
    "src/vocal_analyzer/exercises/**",
    "src/vocal_analyzer/realtime/**",
    # The native oracle's repo imports, with the packages that hold them.
    "src/vocal_analyzer/benchmark_reader/**",
    "tests/__init__.py",
    "tests/helpers/__init__.py",
    ".github/workflows/browser-runtime.yml",
)

# Paths whose change cannot alter what web/app does or what a `frontend`-marked test
# asserts: the bundle's inputs (vite.config.ts) are all outside these, and a node test that
# reads Python output computed during the test is marked `live_python` and stays in the
# science lane. A diff made only of these runs no frontend lane.
SCIENCE_PATHS = (
    "src/vocal_analyzer/engine/**",
    "src/vocal_analyzer/models/**",
    "src/vocal_analyzer/perception/**",
    "src/vocal_analyzer/summaries/**",
    "src/vocal_analyzer/visualizations/**",
    "src/vocal_analyzer/exercises/**",
    "src/vocal_analyzer/realtime/**",
    "benchmarks/**",
    "tests/test_engine/**",
    "tests/test_models/**",
    "tests/test_perception/**",
    "tests/test_summaries/**",
    "tests/test_visualizations/**",
    "tests/test_exercises/**",
    "tests/test_realtime/**",
    "tests/test_benchmarks/**",
)


def needs_ui_lane(paths):
    return not paths or not all(
        not path.endswith((".ts", ".tsx", ".mts", ".cts"))
        and any(fnmatch.fnmatch(path, pattern) for pattern in SCIENCE_PATHS)
        for path in paths
    )


# The Rust job builds the core in its three hosts and holds its output to the committed
# reference packets, so the selection is the core, its hosts, the fixtures, every Python
# module tests/test_rust_core imports (the engine's sibilant decisions, exercise scoring,
# the wire models and what they import), and the files that configure the job: pytest's
# packages and root conftest, node's module type in package.json, and this selector.
RUST_CORE_PATHS = (
    *CORE_PACKAGE_PATHS,
    "web/vocal-core/**",
    # The browser's host of the WebAssembly module.
    "web/app/worker/live-worker.ts",
    "web/app/worker/live-core.ts",
    "tests/test_rust_core/**",
    "tests/fixtures/rust_core/**",
    # The server's host of the core: the session and its adapter (realtime/core_analyzer.py).
    "src/vocal_analyzer/realtime/**",
    "src/vocal_analyzer/web/realtime_sessions.py",
    "src/vocal_analyzer/__init__.py",
    "src/vocal_analyzer/engine/**",
    "src/vocal_analyzer/exercises/**",
    "src/vocal_analyzer/models/**",
    "src/vocal_analyzer/perception/**",
    ".python-version",
    "scripts/generate_resonance_scale_templates_rust.py",
    "benchmarks/praat_cpps.py",
    "benchmarks/sibilants.py",
    "benchmarks/resonance_scale/**",
    "web/app/sample/sample.wav",
    "tests/fixtures/perception_analysis_result.json",
    "tests/helpers/exercises.py",
    "tests/helpers/interpreter.py",
    "tests/helpers/streaming_audio.py",
    "tests/__init__.py",
    "tests/helpers/__init__.py",
    "tests/conftest.py",
    "pyproject.toml",
    "uv.lock",
    "package.json",
    "Makefile",
    "scripts/ci_rust_toolchain.sh",
    "scripts/install_rustup.sh",
    "scripts/ci_changes.py",
    ".github/workflows/ci.yml",
)


def needs_full_suite(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in FULL_PATHS)


def needs_packaged_artifacts(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in ARTIFACT_PATHS)


def needs_browser_e2e(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in BROWSER_E2E_PATHS)


def needs_release_check(paths):
    return any(
        fnmatch.fnmatch(path, pattern)
        for path in paths
        for pattern in (
            "web/deploy/**",
            "scripts/browser_release.sh",
            "tests/e2e/release-smoke.mjs",
            ".github/workflows/browser-pages.yml",
            "pyproject.toml",
            "vite.config.*",
        )
    )


def needs_browser_runtime(paths):
    return any(
        fnmatch.fnmatch(path, pattern) for path in paths for pattern in BROWSER_RUNTIME_PATHS
    )


def changed_paths(base, head):
    """Paths changed since base's merge base: up to head, or without head in the working
    tree, untracked files included (the local gate)."""

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).splitlines()

    # Moving a file out of a selected directory must still check the original path.
    if head:
        # Three dots compare the head with its merge base, so commits that landed
        # on the base branch after the PR branched do not count as its changes.
        return git("diff", "--no-renames", "--name-only", f"{base}...{head}")
    merge_base = git("merge-base", base, "HEAD")[0]
    return git("diff", "--no-renames", "--name-only", merge_base) + git(
        "ls-files", "--others", "--exclude-standard"
    )


def changed_tests(paths, root="."):
    """The changed paths that are test files still in the tree: (pytest files, node files).
    The local gate runs these; the suite runs in CI."""
    present = [path for path in paths if os.path.isfile(os.path.join(root, path))]
    pytest_files = [
        path
        for path in present
        if path.startswith("tests/") and fnmatch.fnmatch(os.path.basename(path), "test_*.py")
    ]
    node_files = [
        path
        for path in present
        if os.path.dirname(path) == "tests/test_web" and path.endswith((".test.ts", ".test.mjs"))
    ]
    return pytest_files, node_files


def needs_rust_core(paths):
    return any(fnmatch.fnmatch(path, pattern) for path in paths for pattern in RUST_CORE_PATHS)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--changed-tests"]:
        pytest_files, node_files = changed_tests(changed_paths(os.environ["BASE_SHA"], None))
        print("\n".join(pytest_files if sys.argv[2] == "pytest" else node_files))
        sys.exit(0)
    release = False
    full = True
    artifacts = True
    e2e = True
    runtime = True
    rust = True
    ui = True
    if os.environ["EVENT_NAME"] == "pull_request":
        paths = changed_paths(os.environ["BASE_SHA"], os.environ.get("HEAD_SHA"))
        release = needs_release_check(paths)
        full = needs_full_suite(paths)
        artifacts = needs_packaged_artifacts(paths)
        e2e = needs_browser_e2e(paths)
        runtime = needs_browser_runtime(paths)
        rust = needs_rust_core(paths)
        ui = needs_ui_lane(paths)
    print(f"full={str(full).lower()}")
    print(f"artifacts={str(artifacts).lower()}")
    print(f"e2e={str(e2e).lower()}")
    print(f"runtime={str(runtime).lower()}")
    print(f"rust={str(rust).lower()}")
    print(f"release={str(release).lower()}")
    print(f"ui={str(ui).lower()}")
