from __future__ import annotations

import pytest

from benchmarks.perception.gender_perception_gate import (
    GenderPerceptionBlessingGate,
    evaluate_gender_perception_blessing,
)


def _report(
    *,
    synthetic: bool = False,
    row_count: int = 600,
    speaker_count: int = 90,
    rater_count: int = 45,
    alpha: float = 0.74,
    macro_mae: float = 11.2,
) -> dict[str, object]:
    return {
        "synthetic": synthetic,
        "evidence_status": "synthetic_dry_run_only" if synthetic else "held_out_real",
        "row_count": row_count,
        "speaker_count": speaker_count,
        "rater_count": rater_count,
        "validation": {"pooled": {"score": {"macro_mae": macro_mae}}},
        "reliability": {"krippendorff_alpha": alpha},
    }


def test_gender_perception_blessing_gate_blocks_synthetic_reports() -> None:
    decision = evaluate_gender_perception_blessing(
        _report(synthetic=True),
        gate=GenderPerceptionBlessingGate(
            minimum_ratings=10,
            minimum_speakers=5,
            minimum_raters=4,
        ),
    )

    assert decision.blessed is False
    assert "synthetic_report" in decision.blocked_reasons
    assert "synthetic_dry_run_only" in decision.blocked_reasons


def test_gender_perception_blessing_gate_blocks_missing_human_floors() -> None:
    decision = evaluate_gender_perception_blessing(
        _report(row_count=20, speaker_count=4, rater_count=3, alpha=0.4, macro_mae=22.0)
    )

    assert decision.blessed is False
    assert set(decision.blocked_reasons) == {
        "insufficient_ratings",
        "insufficient_speakers",
        "insufficient_raters",
        "reliability_floor_not_met",
        "held_out_mae_floor_not_met",
    }


def test_gender_perception_blessing_gate_allows_real_report_past_floors() -> None:
    decision = evaluate_gender_perception_blessing(_report())

    assert decision.blessed is True
    assert decision.blocked_reasons == ()
    assert decision.to_dict()["model_version"] == "gender-perception-v1"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"minimum_ratings": 0}, "positive"),
        ({"minimum_speakers": 0}, "positive"),
        ({"minimum_raters": 0}, "positive"),
        ({"minimum_krippendorff_alpha": -0.1}, "between 0 and 1"),
        ({"minimum_krippendorff_alpha": 1.1}, "between 0 and 1"),
        ({"maximum_macro_mae": -0.1}, "non-negative"),
    ],
)
def test_gender_perception_blessing_gate_rejects_invalid_thresholds(
    kwargs: dict[str, float | int],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        GenderPerceptionBlessingGate(**kwargs)
