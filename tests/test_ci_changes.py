import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.ci_changes import (
    changed_tests,
    needs_browser_e2e,
    needs_browser_runtime,
    needs_full_suite,
    needs_packaged_artifacts,
    needs_release_check,
    needs_rust_core,
    needs_ui_lane,
)


@pytest.mark.parametrize(
    "path",
    [
        "web/browser-runtime/operations.py",
        "web/browser-runtime/build.py",
        "spikes/fixtures/cmu-slt-a0001.wav",
        "web/app/application/catalog.json",
        "web/app/application/audio-length.ts",
        "web/app/application/audio-decode.ts",
        "rust/crates/vocal-core/src/mp3.rs",
        ".github/workflows/browser-runtime.yml",
    ],
)
def test_runtime_changes_select_browser_runtime(path: str) -> None:
    assert needs_browser_runtime([path])


# The workflow runs the parity matrix and no runtime e2e spec, so application code
# the matrix does not read leaves the check out.
@pytest.mark.parametrize(
    "path",
    [
        "tests/e2e/runtime/practice.spec.mjs",
        "tests/e2e/runtime-on-demand.spec.mjs",
        "package-lock.json",
        "scripts/ci_changes.py",
    ],
)
def test_changes_the_parity_matrix_does_not_read_skip_browser_runtime(path: str) -> None:
    assert not needs_browser_runtime([path])


# ADR 0007's application-boundary parity cases (test_runtime_parity_cases.py and
# runtime-parity-cases.test.ts) run in the full suite, so the shell and storage owners of
# both builds select it. The browser-runtime matrix reads none of these files.
@pytest.mark.parametrize(
    "path",
    [
        "src/vocal_analyzer/web/sessions_api.py",
        "src/vocal_analyzer/web/results_view.py",
        "src/vocal_analyzer/web/session_embedding_sidecar.py",
        "src/vocal_analyzer/web/analysis_runtime.py",
        "src/vocal_analyzer/storage/jobs.py",
        "src/vocal_analyzer/storage/session_embeddings.py",
        "web/app/application/browser.ts",
        "web/app/application/browser-bootstrap.ts",
        "web/app/storage/database.ts",
        "web/app/inference/speaker-analysis.ts",
        "web/app/inference/speaker-history.ts",
        "tests/fixtures/web/runtime-parity-cases.json",
    ],
)
def test_shell_and_storage_owners_select_the_parity_cases(path: str) -> None:
    assert needs_full_suite([path])
    assert not needs_browser_runtime([path])


@pytest.mark.parametrize(
    "path",
    [
        "rust/crates/vocal-core/src/resampling.rs",
        "rust/Cargo.lock",
        "web/vocal-core/vocal-core.ts",
        "web/vocal-core/vocal_core_wasm.wasm",
        "web/app/worker/live-worker.ts",
        "tests/test_rust_core/test_analyzer_parity.py",
        "tests/fixtures/rust_core/analyzer_packets.json.xz",
        "src/vocal_analyzer/realtime/core_analyzer.py",
        "src/vocal_analyzer/web/realtime_sessions.py",
        "src/vocal_analyzer/engine/analyzer.py",
        "src/vocal_analyzer/engine/saved.py",
        "src/vocal_analyzer/engine/quality.py",
        "benchmarks/praat_cpps.py",
        "scripts/generate_resonance_scale_templates_rust.py",
        "web/app/sample/sample.wav",
        "tests/fixtures/perception_analysis_result.json",
        "tests/helpers/interpreter.py",
        "src/vocal_analyzer/engine/coherence.py",
        "src/vocal_analyzer/engine/saved_stage2.py",
        "src/vocal_analyzer/engine/sibilants.py",
        "src/vocal_analyzer/engine/timeline.py",
        "src/vocal_analyzer/perception/features.py",
        "src/vocal_analyzer/perception/pvqd_voice_quality.py",
        "src/vocal_analyzer/exercises/scoring.py",
        "src/vocal_analyzer/models/profiles.py",
        "scripts/ci_rust_toolchain.sh",
        "rust/rust.mk",
        "scripts/install_rustup.sh",
        "scripts/ci_changes.py",
        "package.json",
        "tests/conftest.py",
    ],
)
def test_the_core_its_hosts_and_what_its_tests_import_select_the_rust_job(path: str) -> None:
    assert needs_rust_core([path])


@pytest.mark.parametrize(
    "path",
    [
        "rust/crates/vocal-core/assets/pvqd_voice_quality_v4.json",
        "src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json",
    ],
)
def test_pvqd_model_changes_run_parity_and_packaging(path: str) -> None:
    assert needs_rust_core([path])
    assert needs_packaged_artifacts([path])


def test_unrelated_frontend_and_benchmark_changes_skip_the_rust_job() -> None:
    paths = ("benchmarks/no_change.py", "web/app/practice.ts", "tests/helpers/unrelated.py")
    assert needs_rust_core([*paths, "benchmarks/resonance_scale/reference.py"])
    for path in paths:
        assert not needs_rust_core([path]), path


def test_python_version_selects_both_host_checks() -> None:
    assert needs_full_suite([".python-version"])
    assert needs_rust_core([".python-version"])


def test_the_rust_loader_runs_the_full_suite_for_its_type_check() -> None:
    assert needs_full_suite(["web/vocal-core/vocal-core.ts"])


def test_rust_core_changes_run_the_server_tests_and_the_image_build() -> None:
    for path in ("rust/crates/vocal-core/src/analyzer.rs", "rust/Cargo.lock"):
        assert needs_full_suite([path]), path
        assert needs_packaged_artifacts([path]), path


def test_the_local_gate_runs_the_changed_test_files_that_still_exist(tmp_path: Path) -> None:
    for name in (
        "tests/test_engine/test_pitch.py",
        "tests/test_engine/pitch_cases.py",
        "tests/test_web/practice.test.ts",
        "tests/test_web/pages-release.test.mjs",
        "tests/e2e/practice.spec.mjs",
        "src/vocal_analyzer/engine/pitch.py",
    ):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")

    pytest_files, node_files = changed_tests(
        [
            "tests/test_engine/test_pitch.py",
            "tests/test_engine/test_deleted.py",
            "tests/test_engine/pitch_cases.py",
            "tests/test_web/practice.test.ts",
            "tests/test_web/pages-release.test.mjs",
            "tests/test_web/deleted.test.ts",
            "tests/e2e/practice.spec.mjs",
            "src/vocal_analyzer/engine/pitch.py",
        ],
        root=tmp_path,
    )

    assert pytest_files == ["tests/test_engine/test_pitch.py"]
    assert node_files == [
        "tests/test_web/practice.test.ts",
        "tests/test_web/pages-release.test.mjs",
    ]


def test_practice_docs_only_skips_browser_runtime() -> None:
    assert not needs_browser_runtime(["docs/user/en/practice.md"])


def test_docs_only_skips_full_suite() -> None:
    assert not needs_full_suite(["docs/user/en/pitch.md", "docs/user/layout.html"])


def test_runtime_and_tooling_changes_run_full_suite() -> None:
    for path in ("Dockerfile", "compose.yml", "scripts/install_service.sh", "src/app.py"):
        assert needs_full_suite([path]), path
    for path in ("eslint.config.mjs", "eslint-suppressions.json"):
        assert needs_full_suite([path]), path


def test_frontend_changes_verify_built_and_packaged_app() -> None:
    for path in (
        "web/app/main.ts",
        "vite.config.ts",
        "tsconfig.json",
        "package-lock.json",
        "src/vocal_analyzer/web/static/index.html",
    ):
        assert needs_full_suite([path]), path
        assert needs_packaged_artifacts([path]), path
    assert not needs_packaged_artifacts(["docs/deploy/browser-pages-release.md"])


def test_release_changes_check_the_deployed_predecessor() -> None:
    for path in ("web/deploy/check.mjs", "scripts/browser_release.sh", "pyproject.toml"):
        assert needs_release_check([path])
    assert not needs_release_check(["web/app/main.ts", "docs/user/en/practice.md"])


def test_browser_release_changes_run_browser_tests() -> None:
    for path in (
        "web/app/packages/service-worker.ts",
        "web/deploy/assemble.mjs",
        "tests/e2e/service-worker.spec.mjs",
        "tests/test_web/pages-release-previous.test.mjs",
        "tests/test_web/pages-release.test.mjs",
        "vite.config.ts",
        "package-lock.json",
        "web/vocal-core/vocal_core_wasm.wasm",
        "docs/user/en/pitch.md",
        "scripts/build_docs.py",
    ):
        assert needs_browser_e2e([path]), path
    for path in (
        "docs/deploy/browser-pages-release.md",
        "src/vocal_analyzer/engine/pitch.py",
        "tests/test_ci_changes.py",
    ):
        assert not needs_browser_e2e([path]), path


@pytest.mark.parametrize(
    "path", ["src/vocal_analyzer/web/app.py", "src/vocal_analyzer/web/realtime_api.py"]
)
def test_server_changes_run_installed_browser_tests(path: str) -> None:
    assert needs_browser_e2e([path])


def test_browser_port_sources_run_full_suite_without_packaging() -> None:
    for path in (
        "web/deploy/assemble.mjs",
        "web/browser-speech/binding.cpp",
        "web/browser-runtime/operations.py",
    ):
        assert needs_full_suite([path]), path
        assert not needs_packaged_artifacts([path]), path


def test_ci_test_setup_changes_run_full_suite() -> None:
    assert needs_full_suite([".github/actions/ci-test-setup/action.yml"])


def test_image_build_and_boot_inputs_run_packaged_smoke() -> None:
    for path in (
        "Dockerfile",
        "compose.yml",
        "compose.ci.yml",
        "docker/entrypoint.sh",
        "scripts/install_rustup.sh",
        "uv.lock",
        "pyproject.toml",
        ".github/workflows/ci.yml",
    ):
        assert needs_packaged_artifacts([path]), path
    assert not needs_packaged_artifacts(["docs/user/en/install.md"])


def test_a_docs_only_branch_behind_main_skips_the_expensive_work(tmp_path: Path) -> None:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "-q", "-b", "main")
    (tmp_path / "README.md").write_text("start\n")
    git("add", ".")
    git("commit", "-q", "-m", "start")
    git("checkout", "-q", "-b", "docs")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/practice.md").write_text("docs\n")
    git("add", ".")
    git("commit", "-q", "-m", "docs")
    head = git("rev-parse", "HEAD")
    git("checkout", "-q", "main")
    (tmp_path / "src/vocal_analyzer/engine").mkdir(parents=True)
    (tmp_path / "src/vocal_analyzer/engine/pitch.py").write_text("x = 1\n")
    git("add", ".")
    git("commit", "-q", "-m", "engine")
    base = git("rev-parse", "HEAD")

    script = Path(__file__).resolve().parents[1] / "scripts/ci_changes.py"
    env = {**os.environ, "EVENT_NAME": "pull_request", "BASE_SHA": base, "HEAD_SHA": head}
    output = subprocess.run(
        [sys.executable, str(script)],
        cwd=tmp_path,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert output == [
        "full=false",
        "artifacts=false",
        "e2e=false",
        "runtime=false",
        "rust=false",
        "release=false",
        "ui=true",
    ]


def test_science_only_changes_leave_out_the_frontend_lane() -> None:
    assert not needs_ui_lane(
        [
            "src/vocal_analyzer/engine/pitch.py",
            "src/vocal_analyzer/models/acoustics.py",
            "src/vocal_analyzer/models/ranges.py",
            "src/vocal_analyzer/summaries/metric_registry.py",
            "src/vocal_analyzer/realtime/recorder.py",
            "benchmarks/run.py",
            "tests/test_engine/test_pitch.py",
            "tests/test_benchmarks/test_compare.py",
        ]
    )


# Anything a frontend test or the bundle can read, and any path the list does not name.
@pytest.mark.parametrize(
    "path",
    [
        "web/ui-src/input.css",
        "benchmarks/contrast-vowels.ts",
        "src/vocal_analyzer/web/results_view.py",
        "src/vocal_analyzer/pipeline.py",
        "tests/helpers/streaming_audio.py",
        "tests/fixtures/web/take_context.json",
        "tests/conftest.py",
        "tests/test_web/test_api.py",
        "pyproject.toml",
        "Makefile",
        "docs/user/en/pitch.md",
    ],
)
def test_a_change_outside_the_science_code_runs_the_frontend_lane(path: str) -> None:
    assert needs_ui_lane([path])
    assert needs_ui_lane(["src/vocal_analyzer/engine/pitch.py", path])


def test_an_empty_change_runs_the_frontend_lane() -> None:
    assert needs_ui_lane([])


def test_the_local_gate_classifies_uncommitted_and_untracked_files(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    def ui_output() -> str:
        script = Path(__file__).resolve().parents[1] / "scripts/ci_changes.py"
        env = {**os.environ, "EVENT_NAME": "pull_request", "BASE_SHA": "main"}
        env.pop("HEAD_SHA", None)
        output = subprocess.run(
            [sys.executable, str(script)],
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        return output[-1]

    engine = tmp_path / "src/vocal_analyzer/engine"
    engine.mkdir(parents=True)
    (engine / "pitch.py").write_text("x = 1\n")
    git("init", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-q", "-m", "start")
    git("checkout", "-q", "-b", "science")

    (engine / "pitch.py").write_text("x = 2\n")
    (engine / "formants.py").write_text("y = 1\n")
    assert ui_output() == "ui=false"

    (tmp_path / "web/app").mkdir(parents=True)
    (tmp_path / "web/app/main.ts").write_text("export {};\n")
    assert ui_output() == "ui=true"
