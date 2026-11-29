"""Check prerequisites for CI jobs on a clean hosted runner."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from scripts.encode_flac_fixture import encode_flac_fixture

ROOT = Path(__file__).resolve().parents[1]


def _job(workflow: str, name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"][name]


def _evaluate(expressions: list[str], **context: object) -> list:
    # These selectors use the JavaScript-compatible subset of Actions expressions.
    bodies = [expr.removeprefix("${{").removesuffix("}}") for expr in expressions]
    result = subprocess.run(
        [
            "node", "-e",
            """
            const [expressions, context] = JSON.parse(require('node:fs').readFileSync(0));
            const startsWith = (value, prefix) => value.toLowerCase().startsWith(prefix);
            const evaluate = expression => Function(
              'startsWith', ...Object.keys(context), 'return (' + expression + ')'
            )(startsWith, ...Object.values(context));
            process.stdout.write(JSON.stringify(expressions.map(evaluate)));
            """,
        ],
        input=json.dumps([bodies, context]),
        text=True,
        capture_output=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_hosted_lint_and_test_can_encode_the_provenance_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    steps = _job("ci.yml", "lint-and-test")["steps"]
    pytest_step = next(i for i, step in enumerate(steps) if "uv run pytest" in step.get("run", ""))
    setup = next(
        step["uses"] for step in steps[:pytest_step] if step.get("uses", "").startswith("./")
    )
    setup_steps = yaml.safe_load((ROOT / setup / "action.yml").read_text())["runs"]["steps"]
    apt_steps = [
        step for step in setup_steps
        if step.get("uses", "").startswith("awalsh128/cache-apt-pkgs-action@")
    ]
    active = _evaluate(
        [step.get("if", "true") for step in apt_steps],
        runner={"environment": "github-hosted", "os": "Linux"},
    )
    ffmpeg = shutil.which("ffmpeg")
    monkeypatch.setenv("PATH", str(tmp_path))
    for step, runs in zip(apt_steps, active, strict=True):
        if runs and "ffmpeg" in step["with"]["packages"].split():
            # Simulate the apt action making the executable available on PATH.
            assert ffmpeg is not None, "local verification requires FFmpeg"
            (tmp_path / "ffmpeg").symlink_to(ffmpeg)

    assert encode_flac_fixture(tmp_path / "sample.flac").read_bytes().startswith(b"fLaC")


def test_hosted_browser_jobs_can_download_chromium() -> None:
    repo = "upstream/project"
    labels = _evaluate(
        [
            _job("ci.yml", "browser-e2e")["runs-on"],
            _job("browser-runtime.yml", "build-and-probe")["runs-on"],
        ],
        github={
            "event_name": "pull_request",
            "event": {"pull_request": {"user": {"login": "dependabot[bot]"},
                                       "head": {"repo": {"full_name": repo}}}},
            "repository": repo,
        },
        vars={"CI_RUNNER": "ci-linux", "CI_RUNNER_MAC": "ci-mac"},
    )
    for label in set(labels):
        release = "26.04" if label == "ubuntu-latest" else label.removeprefix("ubuntu-")
        install = subprocess.run(
            ["node", "node_modules/playwright/cli.js", "install", "--dry-run", "chromium"],
            cwd=ROOT,
            env={**os.environ, "PLAYWRIGHT_HOST_PLATFORM_OVERRIDE": f"ubuntu{release}-x64"},
            capture_output=True,
            text=True,
            check=True,
        )
        chromium = install.stdout.split("\n\n", 1)[0]
        assert re.search(r"(?m)^  Download url: +https://", chromium), (label, chromium)
