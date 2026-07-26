"""Tests for benchmarks.perf.run helper and CLI validation paths."""

from __future__ import annotations

import argparse
import json

import pytest

import benchmarks.perf.paths as perf_paths
import benchmarks.perf.run as perf_run


class TestBuildHistoryRecord:
    def test_uses_defaults_for_missing_metadata(self):
        record = perf_run._build_history_record(
            timestamp="20260401T180000Z",
            git={},
            env={},
            file_info={"duration_s": 120.0},
            analysis={"modes": {}},
            memory={},
            scaling_linear=True,
            artifact_dir="/tmp/run",
        )

        assert record["branch"] == "unknown"
        assert record["short_sha"] == "unknown"
        assert record["machine"] == "unknown"
        assert record["both_median_ms"] is None
        assert record["artifact_dir"] == "/tmp/run"

    def test_records_realtime_websocket_metrics(self):
        record = perf_run._build_history_record(
            timestamp="20260401T180000Z",
            git={},
            env={},
            file_info={},
            analysis={"modes": {}},
            memory={},
            scaling_linear=True,
            artifact_dir="/tmp/run",
            realtime_websocket={
                "p95_ms": 2.5,
                "packet_count": 55,
                "finalization": {"p95_ms": 12.0},
            },
        )

        assert record["realtime_ws_p95_ms"] == 2.5
        assert record["realtime_ws_packet_count"] == 55
        assert record["realtime_ws_finalization_p95_ms"] == 12.0


class TestAppendHistory:
    def test_writes_jsonl_record(self, tmp_path, monkeypatch):
        history_file = tmp_path / "history.jsonl"
        monkeypatch.setattr(perf_run, "PERF_HISTORY_FILE", history_file)
        monkeypatch.setattr(perf_run, "ensure_perf_layout", lambda: None)

        perf_run._append_history({"timestamp": "20260401T180000Z", "both_median_ms": 123})

        rows = history_file.read_text().splitlines()
        assert len(rows) == 1
        assert json.loads(rows[0])["both_median_ms"] == 123


class TestParseScalingDurations:
    def test_uses_defaults_when_missing(self):
        assert perf_run._parse_scaling_durations(None) == perf_run.DEFAULT_SCALING_DURATIONS

    def test_parses_positive_ints_and_full(self):
        assert perf_run._parse_scaling_durations("30, 60, full") == [30, 60, "full"]

    @pytest.mark.parametrize("raw", ["", "30,oops,full", "0,full", "-5"])
    def test_rejects_invalid_values(self, raw):
        with pytest.raises(ValueError):
            perf_run._parse_scaling_durations(raw)


class TestPrintSummary:
    def test_includes_actual_fixture_path(self, capsys, tmp_path):
        fixture_path = tmp_path / "custom.wav"
        perf_run._print_summary(
            fixture_path=fixture_path,
            file_info={"duration_s": 10.0, "channels": 1, "sample_rate": 44100},
            git={"short_sha": "abc1234", "branch": "feat/perf", "dirty": False},
            env={"machine": "box", "platform": "macOS", "python_version": "3.12.0"},
            imports={"parselmouth_ms": 1.0, "vocal_analyzer_ms": 2.0},
            analysis={
                "modes": {
                    "whole": {"median_ms": 1.0, "min_ms": 1.0, "max_ms": 1.0, "std_ms": 0.0},
                    "per_vowel": {
                        "median_ms": 2.0,
                        "min_ms": 2.0,
                        "max_ms": 2.0,
                        "std_ms": 0.0,
                    },
                    "both": {"median_ms": 3.0, "min_ms": 3.0, "max_ms": 3.0, "std_ms": 0.0},
                }
            },
            memory={"peak_rss_mb": 100.0, "analysis_peak_mb": 10.0},
            scaling=[{"duration_s": 10.0, "both_ms": 3.0, "ms_per_s": 0.3}],
            scaling_linear=True,
            run_dir=tmp_path / "run-dir",
        )

        output = capsys.readouterr().out
        assert str(fixture_path) in output


class TestMainValidation:
    def test_resolves_default_fixture_via_extension_glob(self, tmp_path, monkeypatch):
        fixtures_dir = tmp_path / "fixtures"
        fixture = fixtures_dir / "sample-recording.mp3"
        fixtures_dir.mkdir(parents=True)
        fixture.write_text("fixture")
        monkeypatch.setattr(perf_paths, "FIXTURES_DIR", fixtures_dir)

        assert perf_paths.resolve_default_fixture() == fixture

    def test_rejects_missing_fixture(self, tmp_path, monkeypatch):
        fixture = tmp_path / "missing.wav"
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations=None),
        )

        with pytest.raises(SystemExit, match="Fixture not found"):
            perf_run.main()

    def test_rejects_runs_below_one(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=0, scaling_durations=None),
        )

        with pytest.raises(SystemExit, match="--runs must be >= 1"):
            perf_run.main()

    def test_rejects_invalid_scaling_durations(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations="30,oops,full"),
        )

        with pytest.raises(SystemExit, match="Invalid scaling duration 'oops'"):
            perf_run.main()

    def test_rejects_corrupt_fixture_load(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations=None),
        )
        monkeypatch.setattr(
            perf_run,
            "_load_fixture_sound",
            lambda _path: (_ for _ in ()).throw(
                ValueError(f"Failed to load fixture audio: {fixture}")
            ),
        )

        with pytest.raises(SystemExit, match="Failed to load fixture audio"):
            perf_run.main()

    def test_surfaces_measurement_phase_failures(self, tmp_path, monkeypatch):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations=None),
        )
        monkeypatch.setattr(perf_run, "_load_fixture_sound", lambda _path: object())
        monkeypatch.setattr(
            perf_run,
            "measure_file_info",
            lambda _sound: {
                "duration_s": 10.0,
                "channels": 1,
                "sample_rate": 44100,
                "array_mb": 1.0,
            },
        )
        monkeypatch.setattr(
            perf_run,
            "measure_imports",
            lambda: {
                "parselmouth_ms": 1.0,
                "vocal_analyzer_ms": 2.0,
            },
        )
        monkeypatch.setattr(
            perf_run,
            "measure_analysis",
            lambda _sound, runs: (_ for _ in ()).throw(RuntimeError("boom")),
        )

        with pytest.raises(SystemExit, match="Failed during analysis measurement: boom"):
            perf_run.main()

    def test_prints_summary_before_artifact_write_failure(self, tmp_path, monkeypatch, capsys):
        fixture = tmp_path / "fixture.wav"
        fixture.write_text("fixture")
        run_dir = tmp_path / "artifacts" / "run-dir"
        monkeypatch.setattr(
            perf_run,
            "_parse_args",
            lambda: argparse.Namespace(fixture=fixture, runs=1, scaling_durations=None),
        )
        monkeypatch.setattr(perf_run, "_load_fixture_sound", lambda _path: object())
        monkeypatch.setattr(
            perf_run,
            "measure_file_info",
            lambda _sound: {
                "duration_s": 10.0,
                "channels": 1,
                "sample_rate": 44100,
                "array_mb": 1.0,
            },
        )
        monkeypatch.setattr(
            perf_run,
            "measure_imports",
            lambda: {"parselmouth_ms": 1.0, "vocal_analyzer_ms": 2.0},
        )
        monkeypatch.setattr(
            perf_run,
            "measure_analysis",
            lambda _sound, runs: {
                "modes": {
                    "whole": {"median_ms": 1.0, "min_ms": 1.0, "max_ms": 1.0, "std_ms": 0.0},
                    "per_vowel": {"median_ms": 2.0, "min_ms": 2.0, "max_ms": 2.0, "std_ms": 0.0},
                    "both": {"median_ms": 3.0, "min_ms": 3.0, "max_ms": 3.0, "std_ms": 0.0},
                }
            },
        )
        monkeypatch.setattr(
            perf_run,
            "measure_memory",
            lambda _sound: {"peak_rss_mb": 100.0, "analysis_peak_mb": 10.0, "audio_array_mb": 1.0},
        )
        monkeypatch.setattr(
            perf_run,
            "measure_scaling",
            lambda _sound, _durations: [
                {
                    "duration_s": 10.0,
                    "both_ms": 3.0,
                    "whole_ms": 2.0,
                    "segments": 1,
                    "ms_per_s": 0.3,
                }
            ],
        )
        monkeypatch.setattr(
            perf_run,
            "check_scaling_linearity",
            lambda _rows: True,
        )
        monkeypatch.setattr(
            perf_run,
            "measure_realtime_stream",
            lambda runs: {"status": "ok", "p95_ms": 1.0, "packet_count": runs},
        )
        monkeypatch.setattr(
            perf_run,
            "measure_exercise_scoring_latency",
            lambda runs: {
                "status": "ok",
                "p95_ms": 1.5,
                "packet_count": runs,
                "exercise_id": "constant-pitch",
            },
        )
        monkeypatch.setattr(
            perf_run,
            "measure_realtime_websocket_loopback",
            lambda runs: {
                "status": "ok",
                "p95_ms": 2.0,
                "packet_count": runs,
                "finalization": {"p95_ms": 3.0},
            },
        )
        monkeypatch.setattr(
            perf_run,
            "git_metadata",
            lambda: {
                "sha": "abc",
                "short_sha": "abc1234",
                "branch": "feat/perf",
                "dirty": False,
            },
        )
        monkeypatch.setattr(
            perf_run,
            "environment_metadata",
            lambda: {
                "machine": "box",
                "platform": "macOS",
                "python_version": "3.12.0",
                "parselmouth_version": "1.0.0",
            },
        )
        monkeypatch.setattr(perf_run, "timestamp_slug", lambda: "20260402T000000Z")
        monkeypatch.setattr(perf_run, "_build_run_dir", lambda _ts, _git: run_dir)
        monkeypatch.setattr(perf_run, "_print_summary", lambda **_kwargs: print("SUMMARY PRINTED"))
        monkeypatch.setattr(
            perf_run,
            "_write_artifacts",
            lambda **_kwargs: (_ for _ in ()).throw(
                ValueError(f"Failed to write benchmark artifacts under {run_dir}: disk full")
            ),
        )

        with pytest.raises(
            SystemExit,
            match=r"Failed to write benchmark artifacts under .*disk full",
        ):
            perf_run.main()

        output = capsys.readouterr().out
        assert "SUMMARY PRINTED" in output


class TestTransactionalArtifacts:
    def test_write_artifacts_cleans_up_staging_and_skips_history_on_failure(
        self, tmp_path, monkeypatch
    ):
        run_dir = tmp_path / "runs" / "20260402T000000Z-abc1234"
        recorded_history: list[dict[str, object]] = []
        real_write_json = perf_run.write_json

        def flaky_write_json(path, payload):
            real_write_json(path, payload)
            if path.name == "results.json":
                raise OSError("disk full")

        monkeypatch.setattr(perf_run, "write_json", flaky_write_json)
        monkeypatch.setattr(perf_run, "_append_history", recorded_history.append)

        with pytest.raises(
            ValueError,
            match=r"Failed to write benchmark artifacts under .*disk full",
        ):
            perf_run._write_artifacts(
                run_dir=run_dir,
                results_payload={"timestamp": "20260402T000000Z"},
                summary_md="# Summary\n",
                history_record={"artifact_dir": str(run_dir)},
            )

        assert run_dir.exists() is False
        assert recorded_history == []
        assert (run_dir.parent / ".staging").exists() is False

    def test_write_artifacts_clears_stale_staging_dir_before_reuse(self, tmp_path, monkeypatch):
        run_dir = tmp_path / "runs" / "20260402T000000Z-abc1234"
        staging_dir = run_dir.parent / ".staging" / run_dir.name
        recorded_history: list[dict[str, object]] = []

        staging_dir.mkdir(parents=True, exist_ok=True)
        (staging_dir / "stale.txt").write_text("old perf artifacts")
        monkeypatch.setattr(perf_run, "_append_history", recorded_history.append)

        perf_run._write_artifacts(
            run_dir=run_dir,
            results_payload={"timestamp": "20260402T000000Z"},
            summary_md="# Summary\n",
            history_record={"artifact_dir": str(run_dir)},
        )

        assert recorded_history == [{"artifact_dir": str(run_dir)}]
        assert (run_dir / "stale.txt").exists() is False
        assert json.loads((run_dir / "results.json").read_text()) == {
            "timestamp": "20260402T000000Z"
        }
        assert (run_dir.parent / ".staging").exists() is False
