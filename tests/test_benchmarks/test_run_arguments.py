"""Tests for the benchmark runner's command-line arguments."""

from __future__ import annotations

import pytest

from benchmarks import run


def test_run_argparse_defaults_the_corridor_to_off(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--suite", "sustained-vowel"])

    args = run._parse_args()

    assert args.corridor == "off"


def test_run_argparse_accepts_corridor_on_and_rejects_anything_else(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--corridor", "on"])
    assert run._parse_args().corridor == "on"

    monkeypatch.setattr("sys.argv", ["benchmarks.run", "--corridor", "sideways"])
    with pytest.raises(SystemExit):
        run._parse_args()


def test_run_main_rejects_an_unknown_subset_as_a_usage_error(monkeypatch, capsys) -> None:
    monkeypatch.setattr(
        "sys.argv", ["benchmarks.run", "--suite", "public-seed", "--subset", "bogus"]
    )

    def fail_if_reached(*_args, **_kwargs):
        raise AssertionError("an unknown subset must be refused before the suite runs")

    monkeypatch.setattr(run, "run_suite", fail_if_reached)

    with pytest.raises(SystemExit) as exit_info:
        run.main()

    assert exit_info.value.code == 2
    assert "argument --subset: invalid choice: 'bogus'" in capsys.readouterr().err
