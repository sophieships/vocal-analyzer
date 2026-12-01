"""Check prerequisites for CI jobs on a clean hosted runner."""

import json
import os
import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _job(workflow: str, name: str) -> dict:
    return yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text())["jobs"][name]


def _evaluate(expressions: list[str], **context: object) -> list:
    # These selectors use the JavaScript-compatible subset of Actions expressions.
    bodies = [expr.removeprefix("${{").removesuffix("}}") for expr in expressions]
    result = subprocess.run(
        [
            "node",
            "-e",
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


RUNNER_VARS = {"CI_RUNNER": "fleet", "CI_RUNNER_LIGHT": "fleet-light", "CI_RUNNER_MAC": "fleet-mac"}


def _pull_request(login: str, head_repo: str) -> dict:
    return {
        "event_name": "pull_request",
        "ref": "refs/pull/1/merge",
        "event": {
            "pull_request": {"user": {"login": login}, "head": {"repo": {"full_name": head_repo}}}
        },
        "repository": "upstream/project",
    }


def _ci_runners(github: dict) -> list:
    return _evaluate(
        [
            _job("ci.yml", "lint-and-test")["runs-on"],
            _job("ci.yml", "browser-e2e")["runs-on"],
            _job("ci.yml", "changes")["runs-on"],
            _job("ci.yml", "packaged-artifacts")["runs-on"],
        ],
        github=github,
        vars=RUNNER_VARS,
    )


def test_dependabot_pull_requests_use_the_linux_runners_never_the_mac() -> None:
    github = _pull_request("dependabot[bot]", "upstream/project")
    assert _ci_runners(github) == ["fleet", "fleet", "fleet-light", "fleet"]


def test_dependabot_branch_dispatches_use_the_linux_runners() -> None:
    github = {
        "event_name": "workflow_dispatch",
        "ref": "refs/heads/dependabot/npm_and_yarn/example-1.2.3",
        "event": {},
        "repository": "upstream/project",
    }
    assert _ci_runners(github) == ["fleet", "fleet", "fleet-light", "fleet"]


def test_fork_pull_requests_use_hosted_runners() -> None:
    github = _pull_request("contributor", "contributor/project")
    assert _ci_runners(github) == ["ubuntu-24.04"] * 4


def test_same_repository_pull_requests_use_the_mac_for_lint_and_browser_tests() -> None:
    github = _pull_request("contributor", "upstream/project")
    assert _ci_runners(github) == ["fleet-mac", "fleet-mac", "fleet-light", "fleet"]


def test_hosted_browser_jobs_can_download_chromium() -> None:
    labels = _evaluate(
        [
            _job("ci.yml", "browser-e2e")["runs-on"],
            _job("browser-runtime.yml", "build-and-probe")["runs-on"],
        ],
        github=_pull_request("contributor", "contributor/project"),
        vars=RUNNER_VARS,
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
