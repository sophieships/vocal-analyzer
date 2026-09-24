from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from benchmarks import suites

WORKFLOW_PATH = Path(".github/workflows/benchmark-baselines.yml")


def _legs_job() -> dict[str, Any]:
    # BaseLoader preserves GitHub's literal ``on`` key instead of applying
    # YAML 1.1's obsolete on/off boolean coercion.
    loaded = yaml.load(WORKFLOW_PATH.read_text(), Loader=yaml.BaseLoader)
    return loaded["jobs"]["legs"]


def _legs() -> list[dict[str, str]]:
    return json.loads(_legs_job()["env"]["LEGS"])


def _select_legs(tmp_path: Path, registry: dict[str, str]) -> tuple[list[dict[str, str]], str]:
    """Run the workflow's leg-selection step against a fixture registry.

    The fixture goes where the job's own checkout step puts the repository.
    """
    job = _legs_job()
    (checkout,) = [
        step for step in job["steps"] if step.get("uses", "").startswith("actions/checkout@")
    ]
    checkout_root = tmp_path / checkout.get("with", {}).get("path", ".")
    registry_path = checkout_root / "benchmarks" / "baselines" / "registry.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(json.dumps(registry))
    output_path = tmp_path / "github-output"
    (step,) = [step for step in job["steps"] if step.get("id") == "select"]
    completed = subprocess.run(
        ["bash", "-e", "-c", step["run"]],
        cwd=tmp_path,
        env={**os.environ, "LEGS": job["env"]["LEGS"], "GITHUB_OUTPUT": str(output_path)},
        capture_output=True,
        text=True,
        check=True,
    )
    key, _, value = output_path.read_text().strip().partition("=")
    assert key == "include"
    return json.loads(value), completed.stdout


_RELEASE_REGISTRY = {
    "gold-standard": "gold-standard-v1",
    "public-seed": "public-seed-v1",
    "sustained-vowel": "sustained-vowel-v1",
}


def test_every_leg_compares_against_the_registry_key_of_its_own_corridor_mode() -> None:
    legs = _legs()

    assert {leg["corridor"] for leg in legs} == set(suites.corridor_choices())
    for leg in legs:
        assert leg["subset"] in suites.subset_choices()
        assert leg["baseline_key"] == suites.registry_key(leg["suite"], corridor=leg["corridor"])


requires_jq = pytest.mark.skipif(shutil.which("jq") is None, reason="the step runs jq")


@requires_jq
def test_an_unblessed_corridor_on_leg_is_skipped_with_a_notice(tmp_path: Path) -> None:
    selected, stdout = _select_legs(tmp_path, _RELEASE_REGISTRY)

    assert [leg for leg in selected if leg["corridor"] == "on"] == []
    assert "::notice title=Benchmark leg skipped::sustained-vowel corridor-on" in stdout
    assert len(selected) == len([leg for leg in _legs() if leg["corridor"] == "off"])


@requires_jq
def test_a_blessed_corridor_on_leg_runs(tmp_path: Path) -> None:
    registry = {**_RELEASE_REGISTRY, "sustained-vowel:corridor-on": "sustained-vowel-cc-v1"}

    selected, stdout = _select_legs(tmp_path, registry)

    assert selected == _legs()
    assert "::notice" not in stdout


@requires_jq
def test_a_corridor_off_leg_runs_without_a_registry_key(tmp_path: Path) -> None:
    # The compare step then fails on the missing key instead of the gate going
    # quietly green.
    selected, _stdout = _select_legs(tmp_path, {})

    assert [leg["corridor"] for leg in selected] == ["off"] * len(selected)
    assert len(selected) == len([leg for leg in _legs() if leg["corridor"] == "off"])
