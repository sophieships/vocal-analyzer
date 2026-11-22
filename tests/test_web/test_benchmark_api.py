"""Tests for the benchmark dashboard API endpoints."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
from tests.helpers import benchmark_api as benchmark_fixtures
from tests.helpers.benchmark_api import (
    RUN_ID,
    RUN_ID_2,
    SAMPLE_RESULTS,
)
from vocal_analyzer.web.app import create_app

benchmark_tree = benchmark_fixtures.benchmark_tree


@pytest.fixture()
def client(benchmark_tree: Path) -> TestClient:
    return TestClient(create_app())


# ---------------------------------------------------------------------------
# API endpoint tests
# ---------------------------------------------------------------------------


class TestHistoryEndpoint:
    def test_returns_all_records(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 2
        assert len(data["records"]) == 2

    def test_suite_filter(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history?suite=public-seed")
        data = resp.json()
        assert data["total"] == 1
        assert data["records"][0]["suite"] == "public-seed"

    def test_suite_filter_underscore_normalization(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history?suite=public_seed")
        data = resp.json()
        assert data["total"] == 1

    def test_limit(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history?limit=1")
        data = resp.json()
        assert data["total"] == 2
        assert len(data["records"]) == 1

    def test_run_id_extracted(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history")
        data = resp.json()
        assert [record["run_id"] for record in data["records"]] == [RUN_ID, None]

    def test_artifact_dir_removed(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/history")
        data = resp.json()
        assert "artifact_dir" not in data["records"][0]

    def test_empty_history(self, benchmark_tree: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        empty_file = benchmark_tree / "empty.jsonl"
        empty_file.write_text("")
        monkeypatch.setattr("benchmarks.history.HISTORY_FILE", empty_file)
        client = TestClient(create_app())
        resp = client.get("/api/v1/benchmarks/history")
        data = resp.json()
        assert data["total"] == 0
        assert data["records"] == []


class TestPerfHistoryEndpoint:
    def test_returns_records(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/perf/history")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] == 1
        assert data["records"][0]["run_id"] == "20260402T022159Z-64b1b25"

    def test_artifact_dir_removed(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/perf/history")
        data = resp.json()
        assert "artifact_dir" not in data["records"][0]


class TestRunDetailEndpoint:
    def test_valid_run(self, client: TestClient) -> None:
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["run_id"] == RUN_ID
        assert data["result_count"] == 1
        assert data["failure_count"] == 0
        assert data["comparison"] is not None

    def test_invalid_format(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/runs/invalid-id")
        assert resp.status_code == 422

    def test_path_traversal(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/runs/..%2F..%2Fetc%2Fpasswd")
        assert resp.status_code in (404, 422)

    def test_path_traversal_regex(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/runs/20260407T004256Z-cb5372d/../../../etc/passwd")
        assert resp.status_code in (404, 422)

    def test_comparison_not_run(self, benchmark_tree: Path, client: TestClient) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "comparison.json").write_text(json.dumps({"status": "not_run", "summary": ""}))
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}")
        data = resp.json()
        assert data["comparison"] is None


class TestRunResultsEndpoint:
    def test_returns_results(self, client: TestClient) -> None:
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["results"]) == 1
        row = data["results"][0]
        assert row["entry_id"] == "cmu-bdl-a0001"
        assert "metrics" in row
        assert row["metrics"]["pitch.median"] == 118.2

    def test_entry_filter(self, client: TestClient) -> None:
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results?entry_id=nonexistent")
        data = resp.json()
        assert len(data["results"]) == 0

    def test_metric_flattening(self, client: TestClient) -> None:
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")
        metrics = resp.json()["results"][0]["metrics"]
        assert metrics["formants.f1_median"] == 450.0
        assert metrics["formants.formant_dispersion_hz"] == 1050.0
        assert metrics["harmonicity.mean_hnr_db"] == 12.5


class TestCompareEndpoint:
    def test_compare_single_run(self, client: TestClient) -> None:
        resp = client.get(f"/api/v1/benchmarks/compare?metric=pitch.median&run_ids={RUN_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["metric"] == "pitch.median"
        assert len(data["runs"]) == 1
        assert len(data["entries"]) == 1
        assert data["entries"][0]["values"] == [118.2]

    def test_too_many_runs(self, client: TestClient) -> None:
        ids = ",".join(f"2026040{i}T000000Z-000000{i}" for i in range(11))
        resp = client.get(f"/api/v1/benchmarks/compare?metric=pitch.median&run_ids={ids}")
        assert resp.status_code == 422

    def test_invalid_run_id(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/compare?metric=pitch.median&run_ids=bad-id")
        assert resp.status_code == 422

    def test_compare_two_runs(self, client: TestClient) -> None:
        resp = client.get(
            f"/api/v1/benchmarks/compare?metric=pitch.median&run_ids={RUN_ID},{RUN_ID_2}"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["runs"]) == 2
        entries_by_id = {e["entry_id"]: e for e in data["entries"]}
        shared = entries_by_id["cmu-bdl-a0001"]
        assert shared["values"] == [118.2, 119.0]
        new_entry = entries_by_id["new-entry-only-in-run2"]
        assert new_entry["values"] == [None, 128.0]

    def test_compare_with_entry_filter(self, client: TestClient) -> None:
        resp = client.get(
            f"/api/v1/benchmarks/compare?metric=pitch.median"
            f"&run_ids={RUN_ID},{RUN_ID_2}&entry_id=cmu-bdl-a0001"
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["entries"]) == 1
        assert data["entries"][0]["entry_id"] == "cmu-bdl-a0001"

    def test_compare_run_not_found(self, client: TestClient) -> None:
        resp = client.get(
            "/api/v1/benchmarks/compare?metric=pitch.median&run_ids=20260101T000000Z-0000000"
        )
        assert resp.status_code == 404

    def test_compare_corrupt_metadata(self, benchmark_tree: Path, client: TestClient) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "metadata.json").write_text("{bad json")
        resp = client.get(f"/api/v1/benchmarks/compare?metric=pitch.median&run_ids={RUN_ID}")
        assert resp.status_code == 500
        assert "Corrupt" in resp.json()["error"]

    def test_compare_corrupt_results(self, benchmark_tree: Path, client: TestClient) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "results.json").write_text("{bad json")
        resp = client.get(f"/api/v1/benchmarks/compare?metric=pitch.median&run_ids={RUN_ID}")
        assert resp.status_code == 500
        assert "Corrupt" in resp.json()["error"]


class TestCorruptArtifacts:
    def test_corrupt_json_returns_500(self, benchmark_tree: Path, client: TestClient) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "results.json").write_text("{invalid json")
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")
        assert resp.status_code == 500
        assert "Corrupt" in resp.json()["error"]

    def test_run_detail_with_missing_results(
        self, benchmark_tree: Path, client: TestClient
    ) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "results.json").unlink()
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["result_count"] == 0

    def test_run_detail_reports_corrupt_artifacts(
        self, benchmark_tree: Path, client: TestClient
    ) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "results.json").write_text("{bad")
        (run_dir / "failures.json").write_text("{bad")
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}")
        assert resp.status_code == 200
        data = resp.json()
        assert "results.json" in data["corrupt_artifacts"]
        assert "failures.json" in data["corrupt_artifacts"]
        assert data["result_count"] == 0
        assert data["failure_count"] == 0

    def test_run_results_reports_corrupt_failures(
        self, benchmark_tree: Path, client: TestClient
    ) -> None:
        run_dir = benchmark_tree / "runs" / RUN_ID
        (run_dir / "failures.json").write_text("{bad")
        resp = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")
        assert resp.status_code == 200
        data = resp.json()
        assert data["failures_corrupt"] is True
        assert data["failures"] == []


class TestPerfRunDetailEndpoint:
    def test_valid_run(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/perf/runs/20260402T022159Z-64b1b25")
        assert resp.status_code == 200
        data = resp.json()
        assert data["run_id"] == "20260402T022159Z-64b1b25"

    def test_not_found(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/perf/runs/20260101T000000Z-0000000")
        assert resp.status_code == 404

    def test_invalid_format(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/perf/runs/invalid")
        assert resp.status_code == 422

    def test_corrupt_results(self, benchmark_tree: Path, client: TestClient) -> None:
        perf_run_dir = benchmark_tree / "perf" / "runs" / "20260402T022159Z-64b1b25"
        (perf_run_dir / "results.json").write_text("{bad json")
        resp = client.get("/api/v1/benchmarks/perf/runs/20260402T022159Z-64b1b25")
        assert resp.status_code == 500
        assert "Corrupt" in resp.json()["error"]


class TestTolerancesEndpoint:
    def test_returns_tolerances(self, client: TestClient) -> None:
        resp = client.get("/api/v1/benchmarks/tolerances")
        assert resp.status_code == 200
        data = resp.json()
        assert "pitch.median" in data["tolerances"]
        assert data["tolerances"]["pitch.median"]["absolute"] == 5.0


@pytest.mark.parametrize(
    "suite",
    [
        "public-seed",
        "sustained-vowel",
        "gold-standard",
        "pvqd-pilot",
        "munson-dolquist",
        "world-resynth",
        "vocadito",
    ],
)
@pytest.mark.parametrize("value", [None, "absent", 106.0])
def test_dashboard_uses_pinned_comparator(
    benchmark_tree: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    suite: str,
    value: object,
) -> None:
    from types import SimpleNamespace

    from benchmarks.compare import compare_to_baseline
    from benchmarks.suites import latest_blessed_baseline
    from benchmarks.tolerances import MetricTolerance

    baseline_id = latest_blessed_baseline(suite)
    assert baseline_id is not None
    root = benchmark_tree / "baselines"
    baseline = root / baseline_id
    baseline.mkdir(parents=True)
    row = {**SAMPLE_RESULTS[0], "result": {"pitch": {"median": 100.0}}}
    (baseline / "results.json").write_text(json.dumps([row]))
    # A larger-looking directory must never replace the registry pin.
    (root / f"{suite}-v999").mkdir()
    run = benchmark_tree / "runs" / RUN_ID
    actual = {} if value == "absent" else {"median": value}
    (run / "results.json").write_text(json.dumps([{**row, "result": {"pitch": actual}}]))
    (run / "metadata.json").write_text(json.dumps({"suite": suite}))
    monkeypatch.setattr("benchmarks.suites.PUBLIC_BASELINES_DIR", root)
    manifest = SimpleNamespace(metric_tolerances={"pitch.median": MetricTolerance(absolute=10.0)})
    monkeypatch.setattr("benchmarks.suites.get_suite_manifest", lambda _: manifest)

    expected = compare_to_baseline(run, baseline_id, suite_name=suite)
    response = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["baseline_id"] == baseline_id
    assert data["comparison"] == expected
    assert data["comparison"]["passed"] is (value == 106.0)
    assert data["results"][0]["metric_details"]["pitch.median"]["status"] == (
        "pass" if expected["passed"] else "fail"
    )
    assert data["tolerance_provenance"]["pitch.median"] == "manifest override"
    assert data["tolerance_provenance"]["pitch.mean"] == "global"
    assert "Required unavailable run metrics fail" in data["missing_value_policy"]


def test_dashboard_marks_exempt_metric_unchecked(
    benchmark_tree: Path, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    baseline_id = "pvqd-v1"
    root = benchmark_tree / "baselines"
    baseline = root / baseline_id
    baseline.mkdir(parents=True)
    baseline_row = {
        **SAMPLE_RESULTS[0],
        "entry_id": "pvqd-pt085-enss",
        "result": {"pitch": {"mean": 258.1, "median": 105.0}},
    }
    (baseline / "results.json").write_text(json.dumps([baseline_row]))
    run = benchmark_tree / "runs" / RUN_ID
    (run / "results.json").write_text(
        json.dumps([{**baseline_row, "result": {"pitch": {"mean": 271.3, "median": 105.0}}}])
    )
    (run / "metadata.json").write_text(json.dumps({"suite": "pvqd-pilot"}))
    monkeypatch.setattr("benchmarks.suites.PUBLIC_BASELINES_DIR", root)
    monkeypatch.setattr(
        "vocal_analyzer.web.benchmark_api.latest_blessed_baseline",
        lambda *args, **kwargs: baseline_id,
    )

    response = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")

    assert response.status_code == 200, response.text
    data = response.json()
    details = data["results"][0]["metric_details"]
    assert details["pitch.mean"]["status"] == "unknown"
    assert details["pitch.mean"]["allowed"] is None
    assert details["pitch.median"]["status"] == "pass"
    assert data["comparison"]["failures"] == []


def test_saved_anchor_run_uses_static_comparison_criteria(
    benchmark_tree: Path, client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from benchmarks.compare import comparison_tolerances

    monkeypatch.setattr("benchmarks.validation.klattwerk_anchors.find_spec", lambda _: None)
    baseline_id = "klattwerk-anchors-v1"
    root = benchmark_tree / "baselines"
    baseline = root / baseline_id
    baseline.mkdir(parents=True)
    baseline_row = {
        **SAMPLE_RESULTS[0],
        "dataset": "klattwerk_anchors",
        "metadata": {"tags": ["safe_domain"]},
        "result": {"formants": {"f1_median": 400, "f4_median": 3400}},
    }
    (baseline / "results.json").write_text(json.dumps([baseline_row]))
    run = benchmark_tree / "runs" / RUN_ID
    (run / "results.json").write_text(
        json.dumps(
            [{**baseline_row, "result": {"formants": {"f1_median": 500, "f4_median": 5000}}}]
        )
    )
    (run / "metadata.json").write_text(json.dumps({"suite": "klattwerk-anchors"}))
    monkeypatch.setattr("benchmarks.suites.PUBLIC_BASELINES_DIR", root)
    monkeypatch.setattr(
        "vocal_analyzer.web.benchmark_api.latest_blessed_baseline",
        lambda *args, **kwargs: baseline_id,
    )

    response = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")

    assert response.status_code == 200, response.text
    data = response.json()
    details = data["results"][0]["metric_details"]
    assert details["formants.f1_median"]["status"] == "fail"
    assert details["formants.f1_median"]["allowed"] == 80
    assert data["results"][0]["metrics"]["formants.f4_median"] == 5000
    assert data["tolerance_provenance"]["formants.f1_median"] == "manifest override"
    assert data["tolerance_provenance"]["pitch.mean"] == "global"
    assert set(data["tolerance_provenance"]) == set(comparison_tolerances("klattwerk-anchors"))
    assert [finding["metric"] for finding in data["comparison"]["failures"]] == [
        "formants.f1_median"
    ]


@pytest.mark.parametrize(
    ("artifact", "missing_key"),
    [
        ("run", "entry_id"),
        ("run", "classifications"),
        ("baseline", "entry_id"),
        ("baseline", "classifications"),
    ],
)
def test_rows_missing_required_keys_return_corrupt_envelope(
    benchmark_tree: Path,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    artifact: str,
    missing_key: str,
) -> None:
    baseline_id = "public-seed-v1"
    root = benchmark_tree / "baselines"
    baseline = root / baseline_id
    baseline.mkdir(parents=True)
    row = SAMPLE_RESULTS[0]
    broken = {key: value for key, value in row.items() if key != missing_key}
    baseline_rows = [broken if artifact == "baseline" else row]
    run_rows = [broken if artifact == "run" else row]
    (baseline / "results.json").write_text(json.dumps(baseline_rows))
    (benchmark_tree / "runs" / RUN_ID / "results.json").write_text(json.dumps(run_rows))
    monkeypatch.setattr("benchmarks.suites.PUBLIC_BASELINES_DIR", root)
    monkeypatch.setattr(
        "vocal_analyzer.web.benchmark_api.latest_blessed_baseline",
        lambda *args, **kwargs: baseline_id,
    )

    response = client.get(f"/api/v1/benchmarks/runs/{RUN_ID}/results")

    assert response.status_code == 500
    body = response.json()
    assert body["code"] == "benchmark_run_corrupt"
    assert body["details"] == {"baseline_id": "public-seed-v1"}
