from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from vocal_analyzer.prom.longitudinal import (
    AnalysisMetricPoint,
    analysis_point_from_result,
    build_prom_trend_report,
)
from vocal_analyzer.prom.tvq_mtf import (
    TVQ_MTF_ITEM_COUNT,
    TVQ_MTF_SCHEMA_VERSION,
    TVQMtfResponse,
    tvq_mtf_instrument_metadata,
)
from vocal_analyzer.storage.prom import (
    PromStorageError,
    PromStore,
    UnsupportedPromSchemaVersionError,
)


def _responses(value: int) -> tuple[int, ...]:
    return (value,) * TVQ_MTF_ITEM_COUNT


def test_tvq_mtf_response_scores_total_and_mean() -> None:
    response = TVQMtfResponse(
        id="row-1",
        created_at="2026-06-02T12:00:00+00:00",
        responses=_responses(2),
    )

    assert response.score.total == 60
    assert response.score.mean == 2.0
    assert response.score.min_total == 30
    assert response.score.max_total == 120
    assert TVQMtfResponse.from_dict(response.to_dict()) == response


@pytest.mark.parametrize(
    "responses",
    [
        (1,) * 29,
        (1,) * 31,
        (0,) * 30,
        (5,) * 30,
        (True,) * 30,
    ],
)
def test_tvq_mtf_response_rejects_invalid_item_payloads(
    responses: tuple[object, ...],
) -> None:
    with pytest.raises(ValueError):
        TVQMtfResponse(
            id="bad",
            created_at="2026-06-02T12:00:00+00:00",
            responses=responses,  # type: ignore[arg-type]
        )


def test_tvq_mtf_metadata_exposes_scoring_without_item_text() -> None:
    metadata = tvq_mtf_instrument_metadata()

    assert metadata["item_count"] == 30
    assert metadata["total_score_min"] == 30
    assert metadata["total_score_max"] == 120
    assert metadata["item_text_policy"] == "not_bundled_copyrighted_instrument_text"


def test_prom_store_appends_and_lists_tvq_mtf_responses(tmp_path) -> None:
    store = PromStore(tmp_path)

    older = store.create_tvq_mtf_response(
        response_id="older",
        created_at="2026-06-01T12:00:00+00:00",
        responses=_responses(1),
    )
    newer = store.create_tvq_mtf_response(
        response_id="newer",
        created_at="2026-06-02T12:00:00+00:00",
        responses=_responses(3),
        notes="practice week",
        linked_job_id="job-123",
    )

    rows = store.list_tvq_mtf_responses()

    assert rows == [newer, older]
    assert json.loads(store.tvq_mtf_path.read_text().splitlines()[0])["id"] == "older"


def test_prom_store_sorts_responses_by_parsed_datetime(tmp_path) -> None:
    store = PromStore(tmp_path)
    later = store.create_tvq_mtf_response(
        response_id="later",
        created_at="2026-06-02T12:00:00+00:00",
        responses=_responses(2),
    )
    earlier_with_larger_clock_hour = store.create_tvq_mtf_response(
        response_id="earlier",
        created_at="2026-06-02T13:00:00+02:00",
        responses=_responses(1),
    )

    rows = store.list_tvq_mtf_responses()

    assert rows == [later, earlier_with_larger_clock_hour]


def test_prom_store_rejects_unsupported_schema(tmp_path) -> None:
    store = PromStore(tmp_path)
    store.tvq_mtf_path.write_text(
        json.dumps(
            {
                "schema_version": "future",
                "instrument_version": "tvq-mtf-2012",
                "id": "row",
                "created_at": "2026-06-02T12:00:00+00:00",
                "responses": list(_responses(1)),
            }
        )
        + "\n"
    )

    with pytest.raises(UnsupportedPromSchemaVersionError):
        store.list_tvq_mtf_responses()


def test_prom_store_wraps_malformed_json_rows(tmp_path) -> None:
    store = PromStore(tmp_path)
    store.tvq_mtf_path.write_text("{not-json}\n")

    with pytest.raises(PromStorageError, match="Malformed PROM row"):
        store.list_tvq_mtf_responses()


def test_prom_store_wraps_append_oserror(tmp_path, monkeypatch) -> None:
    store = PromStore(tmp_path)

    def fail_open(*_args, **_kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(type(store.tvq_mtf_path), "open", fail_open)

    with pytest.raises(PromStorageError, match="append"):
        store.create_tvq_mtf_response(responses=_responses(1))


def test_prom_trend_report_correlates_scores_with_analysis_metrics() -> None:
    responses = [
        TVQMtfResponse(
            id="row-1",
            created_at="2026-06-01T12:00:00+00:00",
            responses=_responses(3),
        ),
        TVQMtfResponse(
            id="row-2",
            created_at="2026-06-02T12:00:00+00:00",
            responses=_responses(2),
        ),
    ]
    analysis_points = [
        AnalysisMetricPoint(
            job_id="job-1",
            created_at="2026-06-01T12:05:00+00:00",
            metrics={"pitch_median_hz": 150.0},
        ),
        AnalysisMetricPoint(
            job_id="job-2",
            created_at="2026-06-02T12:05:00+00:00",
            metrics={"pitch_median_hz": 200.0},
        ),
    ]

    report = build_prom_trend_report(
        responses=responses,
        analysis_points=analysis_points,
    )

    assert report["schema_version"] == "prom-longitudinal-v1"
    assert report["paired_count"] == 2
    assert report["max_pairing_days"] == 30
    assert report["correlations"] == [
        {
            "metric": "pitch_median_hz",
            "n": 2,
            "pearson_r": -1.0,
            "boundary": "descriptive_correlation_only_not_causal_or_diagnostic",
        }
    ]


def test_prom_trend_pairing_uses_timezone_normalized_nearest_timestamps() -> None:
    responses = [
        TVQMtfResponse(
            id="invalid-time",
            created_at="not-a-time",
            responses=_responses(4),
        ),
        TVQMtfResponse(
            id="row-1",
            created_at="2026-06-01T12:00:00",
            responses=_responses(3),
        ),
        TVQMtfResponse(
            id="row-2",
            created_at="2026-06-02T12:00:00+00:00",
            responses=_responses(2),
        ),
    ]
    analysis_points = [
        AnalysisMetricPoint(
            job_id="job-2",
            created_at="2026-06-02T12:01:00Z",
            metrics={"pitch_median_hz": 200.0},
        ),
        AnalysisMetricPoint(
            job_id="job-1",
            created_at="2026-06-01T12:01:00+00:00",
            metrics={"pitch_median_hz": 150.0},
        ),
    ]

    report = build_prom_trend_report(
        responses=responses,
        analysis_points=analysis_points,
    )

    assert report["paired_count"] == 2
    by_metric = {row["metric"]: row for row in report["correlations"]}
    assert by_metric["pitch_median_hz"]["pearson_r"] == -1.0


def test_prom_trend_pairing_skips_analyses_outside_window() -> None:
    response = TVQMtfResponse(
        id="row-1",
        created_at="2026-06-01T12:00:00+00:00",
        responses=_responses(3),
    )
    analysis = AnalysisMetricPoint(
        job_id="job-1",
        created_at="2026-05-01T12:00:00+00:00",
        metrics={"pitch_median_hz": 150.0},
    )

    report = build_prom_trend_report(
        responses=[response],
        analysis_points=[analysis],
        max_pairing_days=7,
    )

    assert report["paired_count"] == 0
    assert report["pairing_policy"] == (
        "nearest_unused_analysis_within_window_earlier_timestamp_wins_ties"
    )


def test_analysis_point_from_result_extracts_acoustic_and_perception_metrics() -> None:
    result = SimpleNamespace(
        pitch=SimpleNamespace(median=205.0, mean=200.0, range=45.0),
        harmonicity=SimpleNamespace(mean_hnr_db=24.0),
        formants=SimpleNamespace(
            whole_recording=SimpleNamespace(formant_dispersion_hz=1125.0),
        ),
        voice_quality=SimpleNamespace(raw_h1_h2_db=4.2, cpps_db=15.0),
        voice_quality_perception=SimpleNamespace(
            severity=18.0,
            roughness=12.0,
            breathiness=9.0,
            strain=7.0,
        ),
    )

    point = analysis_point_from_result(
        job_id="job-1",
        created_at="2026-06-02T12:00:00+00:00",
        result=result,  # type: ignore[arg-type]
    )

    assert point.metrics["pitch_median_hz"] == 205.0
    assert point.metrics["formant_dispersion_hz"] == 1125.0
    assert point.metrics["pvqd_severity"] == 18.0
    assert point.to_dict()["job_id"] == "job-1"
    assert TVQ_MTF_SCHEMA_VERSION == "tvq-mtf-response-v1"
