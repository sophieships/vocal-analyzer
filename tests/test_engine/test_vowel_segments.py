"""Tests for vowel segment detection and classification."""

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch
from vocal_analyzer.engine.vowel_segments import (
    _classify_vowel,
    _expand_and_validate_segment,
    _merge_overlapping,
    compute_weighted_formants,
    detect_vowel_segments,
    measure_aligned_vowel_segments,
    summarize_by_vowel_class,
)
from vocal_analyzer.models.results import VowelSegment
from vocal_analyzer.models.timeline import AlignedVowelSegment

# --- Vowel classification tests ---


def test_classify_close_front_vowel():
    """High F2, low F1 should classify as close-front (/i/)."""
    assert _classify_vowel(f1=310, f2=2500) == "close-front"


def test_classify_open_vowel():
    """High F1, mid-low F2 should classify as open (ah)."""
    assert _classify_vowel(f1=730, f2=1200) == "open"


def test_classify_close_back_vowel():
    """Low F1, low F2 should classify as close-back (/u/)."""
    assert _classify_vowel(f1=350, f2=900) == "close-back"


def test_classify_mid_central_vowel():
    """Mid F1, mid F2 should classify as mid-central."""
    assert _classify_vowel(f1=600, f2=1400) == "mid-central"


def test_classify_mid_front_vowel():
    """Mid F1, high-ish F2 should classify as mid-front."""
    assert _classify_vowel(f1=530, f2=2000) == "mid-front"


# --- Segment merging tests ---


def _seg(
    start: float,
    end: float,
    vowel_class: str = "open",
    stability: float = 0.8,
) -> VowelSegment:
    return VowelSegment(
        start_time=start,
        end_time=end,
        duration=end - start,
        f1=500.0,
        f2=1500.0,
        f3=2800.0,
        stability_score=stability,
        vowel_class=vowel_class,
    )


def test_merge_overlapping_same_class():
    segments = [_seg(0.1, 0.2, "open"), _seg(0.19, 0.3, "open")]
    merged = _merge_overlapping(segments)
    assert len(merged) == 1
    assert merged[0].start_time == 0.1
    assert merged[0].end_time == 0.3


def test_no_merge_different_class():
    segments = [_seg(0.1, 0.2, "open"), _seg(0.19, 0.3, "close-front")]
    merged = _merge_overlapping(segments)
    assert len(merged) == 2


def test_no_merge_non_overlapping():
    segments = [_seg(0.1, 0.2, "open"), _seg(0.5, 0.6, "open")]
    merged = _merge_overlapping(segments)
    assert len(merged) == 2


def test_merge_empty():
    assert _merge_overlapping([]) == []


def test_merge_keeps_better_stability():
    low = _seg(0.1, 0.2, "open", stability=0.3)
    high = _seg(0.19, 0.3, "open", stability=0.9)
    merged = _merge_overlapping([low, high])
    assert len(merged) == 1
    assert merged[0].stability_score == 0.9


def test_merge_does_not_mutate_input_list():
    first = _seg(0.19, 0.3, "open")
    second = _seg(0.1, 0.2, "open")
    segments = [first, second]

    _merge_overlapping(segments)

    assert segments == [first, second]


def test_merge_adjacent_segments_does_not_count_gap_in_duration():
    segments = [_seg(0.1, 0.2, "open"), _seg(0.205, 0.3, "open")]

    merged = _merge_overlapping(segments)

    assert len(merged) == 1
    assert merged[0].end_time == 0.3
    assert merged[0].duration == 0.195


def test_merge_nested_segments_keeps_the_outer_duration():
    outer = VowelSegment(
        0.0, 4.0, 4.0, f1=800.0, f2=1400.0, f3=3000.0, stability_score=0.6, vowel_class="open"
    )
    inner = VowelSegment(
        1.0, 1.5, 0.5, f1=810.0, f2=1410.0, f3=3000.0, stability_score=0.5, vowel_class="open"
    )

    merged = _merge_overlapping([outer, inner])

    assert len(merged) == 1
    assert merged[0].start_time == 0.0
    assert merged[0].end_time == 4.0
    assert merged[0].duration == 4.0


def test_merge_partially_overlapping_segment_adds_only_its_new_span():
    segments = [_seg(0.0, 1.0), _seg(0.2, 0.4), _seg(0.5, 1.5)]

    merged = _merge_overlapping(segments)

    assert len(merged) == 1
    assert merged[0].duration == 1.5


def test_aggregate_of_nested_segments_stays_within_segment_values():
    segments = [
        VowelSegment(
            0.0, 4.0, 4.0, f1=800.0, f2=1400.0, f3=3000.0, stability_score=0.6, vowel_class="open"
        ),
        *(
            VowelSegment(
                start,
                start + 0.5,
                0.5,
                f1=900.0,
                f2=1300.0,
                f3=2600.0,
                stability_score=0.9,
                vowel_class="open",
            )
            for start in (0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
        ),
    ]

    f1, f2, f3 = compute_weighted_formants(_merge_overlapping(segments))

    assert 800.0 <= f1 <= 900.0
    assert 1300.0 <= f2 <= 1400.0
    assert f3 is not None and 2600.0 <= f3 <= 3000.0


def test_weighted_formants_ignore_segments_with_non_positive_duration():
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=2800.0, stability_score=1.0, vowel_class="open"
        ),
        VowelSegment(
            0.2,
            0.3,
            -0.09,
            f1=600.0,
            f2=1800.0,
            f3=3000.0,
            stability_score=1.0,
            vowel_class="open",
        ),
    ]

    assert compute_weighted_formants(segments) == (400.0, 1600.0, 2800.0)


# --- Weighted formants tests ---


def test_weighted_formants_basic():
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=2800.0, stability_score=1.0, vowel_class="open"
        ),
        VowelSegment(
            0.2, 0.3, 0.1, f1=600.0, f2=1800.0, f3=3000.0, stability_score=1.0, vowel_class="open"
        ),
    ]
    f1, f2, f3 = compute_weighted_formants(segments)
    assert f1 == 500.0
    assert f2 == 1700.0
    assert f3 == 2900.0


def test_weighted_formants_stability_bias():
    """Higher stability should shift the weighted result."""
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=2800.0, stability_score=0.1, vowel_class="open"
        ),
        VowelSegment(
            0.2, 0.3, 0.1, f1=600.0, f2=1800.0, f3=3000.0, stability_score=0.9, vowel_class="open"
        ),
    ]
    f1, f2, _f3 = compute_weighted_formants(segments)
    assert f1 > 500.0
    assert f2 > 1700.0


def test_weighted_formants_empty():
    assert compute_weighted_formants([]) == (0.0, 0.0, None)


def test_weighted_formants_zero_stability_falls_back_to_median(
    caplog: pytest.LogCaptureFixture,
):
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=2800.0, stability_score=0.0, vowel_class="open"
        ),
        VowelSegment(
            0.2, 0.3, 0.1, f1=600.0, f2=1800.0, f3=3000.0, stability_score=0.0, vowel_class="open"
        ),
    ]
    with caplog.at_level(logging.WARNING):
        f1, f2, f3 = compute_weighted_formants(segments)

    assert f1 == 500.0  # median of 400, 600
    assert f2 == 1700.0
    assert f3 == 2900.0
    assert "falling back to unweighted medians" in caplog.text


def test_weighted_formants_with_no_positive_f3_returns_none_for_f3():
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=None, stability_score=1.0, vowel_class="open"
        ),
        VowelSegment(
            0.2, 0.3, 0.1, f1=600.0, f2=1800.0, f3=None, stability_score=1.0, vowel_class="open"
        ),
    ]

    f1, f2, f3 = compute_weighted_formants(segments)

    assert f1 == 500.0
    assert f2 == 1700.0
    assert f3 is None


# --- Vowel class summary tests ---


def test_summarize_by_vowel_class():
    segments = [
        VowelSegment(
            0.0, 0.1, 0.1, f1=400.0, f2=1600.0, f3=2800.0, stability_score=0.8, vowel_class="open"
        ),
        VowelSegment(
            0.2, 0.3, 0.1, f1=420.0, f2=1620.0, f3=2820.0, stability_score=0.9, vowel_class="open"
        ),
        VowelSegment(
            0.4,
            0.5,
            0.1,
            f1=300.0,
            f2=2400.0,
            f3=3100.0,
            stability_score=0.7,
            vowel_class="close-front",
        ),
    ]
    summaries = summarize_by_vowel_class(segments)
    assert len(summaries) == 2

    open_summary = next(s for s in summaries if s.vowel_class == "open")
    assert open_summary.count == 2
    assert open_summary.f1_median == 410.0

    front_summary = next(s for s in summaries if s.vowel_class == "close-front")
    assert front_summary.count == 1


def test_summarize_empty():
    assert summarize_by_vowel_class([]) == []


# --- Integration: segment detection with synthetic audio ---


def test_detect_segments_silence_returns_empty(silence: parselmouth.Sound):
    empty_info = VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([]),
        total_frames=0,
    )
    assert detect_vowel_segments(silence, empty_info) == []


class _SequenceFormant:
    def __init__(self, values: dict[int, list[float]]) -> None:
        self.values = values
        self.calls = {index: 0 for index in values}

    def get_value_at_time(self, formant_index: int, _time: float) -> float:
        values = self.values[formant_index]
        call_index = self.calls[formant_index]
        self.calls[formant_index] += 1
        return values[min(call_index, len(values) - 1)]


def test_measure_aligned_vowel_segments_trims_transition_edges() -> None:
    aligned = [AlignedVowelSegment(label="AA", start=0.1, end=0.2)]
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.2, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    formant = _SequenceFormant(
        {
            1: [450.0] * 4 + [540.0 + 5.0 * i for i in range(12)] + [450.0] * 4,
            2: [1450.0] * 4 + [1600.0 + 10.0 * i for i in range(12)] + [1450.0] * 4,
            3: [2600.0] * 4 + [2800.0 + 10.0 * i for i in range(12)] + [2600.0] * 4,
        }
    )

    segments = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        formant,  # type: ignore[arg-type]
        sound_duration=1.0,
    )

    assert len(segments) == 1
    assert segments[0].f1 == 567.5
    assert segments[0].f2 == 1655.0


def test_measure_aligned_vowel_segments_falls_back_to_formant_class() -> None:
    aligned = [AlignedVowelSegment(label="AA", start=0.1, end=0.2)]
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.2, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    formant = _SequenceFormant({1: [720.0] * 20, 2: [1250.0] * 20, 3: [2800.0] * 20})

    segments = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        formant,  # type: ignore[arg-type]
        sound_duration=1.0,
    )

    assert segments[0].vowel_class == "open"


def test_measure_aligned_vowel_segments_rejects_short_or_unvoiced_segments() -> None:
    formant = _SequenceFormant({1: [500.0] * 20, 2: [1600.0] * 20, 3: [2800.0] * 20})

    assert (
        measure_aligned_vowel_segments(
            [AlignedVowelSegment(label="AA", start=0.1, end=0.11)],
            VoicedFrameInfo(
                voiced_times=np.arange(0.1, 0.2, 0.005),
                voiced_mask=np.array([True] * 20),
                total_frames=20,
            ),
            formant,  # type: ignore[arg-type]
            sound_duration=1.0,
        )
        == []
    )
    assert (
        measure_aligned_vowel_segments(
            [AlignedVowelSegment(label="AA", start=0.1, end=0.2)],
            VoicedFrameInfo(
                voiced_times=np.array([]),
                voiced_mask=np.array([]),
                total_frames=0,
            ),
            formant,  # type: ignore[arg-type]
            sound_duration=1.0,
        )
        == []
    )


def test_measure_aligned_vowel_segments_drops_out_of_band_f3() -> None:
    """An F3 above the Burg ceiling is impossible and is discarded, not averaged.

    Mirrors the #421 Linux CI defect where an out-of-band formant reading
    leaked into a per-vowel median. With the ceiling guard the spurious F3
    is dropped (f3 becomes None); without a ceiling the same reading survives.
    """
    aligned = [AlignedVowelSegment(label="AA", start=0.1, end=0.2)]
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.2, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    formant = _SequenceFormant(
        {1: [500.0] * 20, 2: [1600.0] * 20, 3: [14050.9] * 20},
    )

    guarded = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        formant,  # type: ignore[arg-type]
        sound_duration=1.0,
        ceiling_hz=6500.0,
    )
    assert len(guarded) == 1
    assert guarded[0].f1 == 500.0
    assert guarded[0].f3 is None

    unguarded_formant = _SequenceFormant(
        {1: [500.0] * 20, 2: [1600.0] * 20, 3: [14050.9] * 20},
    )
    unguarded = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        unguarded_formant,  # type: ignore[arg-type]
        sound_duration=1.0,
    )
    assert len(unguarded) == 1
    assert unguarded[0].f3 == 14050.9


def test_measure_aligned_vowel_segments_excludes_out_of_band_survivors() -> None:
    """A run of out-of-band F2 readings drops its paired F1 samples too, so the
    surviving in-band samples alone drive the median. Without the guard the same
    impossible spread makes the segment fail the CV stability check entirely."""
    aligned = [AlignedVowelSegment(label="AA", start=0.1, end=0.2)]
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.2, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    values = {1: [500.0] * 20, 2: [1600.0] * 12 + [14050.9] * 8, 3: [2500.0] * 20}

    guarded = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        _SequenceFormant(values),  # type: ignore[arg-type]
        sound_duration=1.0,
        ceiling_hz=6500.0,
    )
    assert len(guarded) == 1
    assert guarded[0].f1 == 500.0
    assert guarded[0].f2 == 1600.0
    assert guarded[0].f3 == 2500.0

    unguarded = measure_aligned_vowel_segments(
        aligned,
        voiced_info,
        _SequenceFormant(values),  # type: ignore[arg-type]
        sound_duration=1.0,
    )
    assert unguarded == []


def test_expand_and_validate_segment_drops_out_of_band_f3() -> None:
    """The heuristic detect path guards through _expand_and_validate_segment:
    an out-of-band F3 is discarded while stable in-band F1/F2 keep the segment."""

    class _FlatIntensity:
        def get_value(self, _time: float) -> float:
            return 70.0

    class _FlatSound:
        def get_total_duration(self) -> float:
            return 1.0

    formant = _SequenceFormant(
        {1: [500.0] * 400, 2: [1600.0] * 400, 3: [14050.9] * 400},
    )

    segment = _expand_and_validate_segment(
        0.5,
        _FlatIntensity(),  # type: ignore[arg-type]
        formant,  # type: ignore[arg-type]
        lambda _time: True,
        _FlatSound(),  # type: ignore[arg-type]
        ceiling_hz=6500.0,
    )
    assert segment is not None
    assert segment.f1 == 500.0
    assert segment.f3 is None


def test_measure_aligned_vowel_segments_rejects_unstable_formants() -> None:
    aligned = [AlignedVowelSegment(label="AA", start=0.1, end=0.2)]
    voiced_info = VoicedFrameInfo(
        voiced_times=np.arange(0.1, 0.2, 0.005),
        voiced_mask=np.array([True] * 20),
        total_frames=20,
    )
    formant = _SequenceFormant(
        {
            1: [300.0, 900.0] * 10,
            2: [900.0, 2500.0] * 10,
            3: [2800.0] * 20,
        }
    )

    assert (
        measure_aligned_vowel_segments(
            aligned,
            voiced_info,
            formant,  # type: ignore[arg-type]
            sound_duration=1.0,
        )
        == []
    )


# --- Data model serialization ---


def test_formant_result_with_segments_round_trip():
    from vocal_analyzer.models.results import (
        FormantAggregate,
        FormantResult,
        PerVowelFormantAnalysis,
        VowelClassSummary,
        WholeRecordingFormantAnalysis,
    )

    seg = VowelSegment(
        start_time=0.1,
        end_time=0.2,
        duration=0.1,
        f1=500.0,
        f2=1600.0,
        f3=2800.0,
        stability_score=0.85,
        vowel_class="open",
    )
    summary = VowelClassSummary(
        vowel_class="open",
        count=1,
        f1_median=500.0,
        f2_median=1600.0,
        f3_median=2800.0,
        f1_std=10.0,
        f2_std=15.0,
    )
    result = FormantResult(
        whole_recording=WholeRecordingFormantAnalysis(
            f1_median=480.0,
            f2_median=1550.0,
            f3_median=2750.0,
            num_voiced_frames=50,
        ),
        per_vowel=PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=500.0,
                f2_median=1600.0,
                f3_median=2800.0,
            ),
            vowel_segments=[seg],
            vowel_summaries=[summary],
        ),
    )
    restored = FormantResult.from_dict(result.to_dict())
    assert len(restored.vowel_segments) == 1
    assert len(restored.vowel_summaries) == 1
    assert restored.vowel_segments[0].vowel_class == "open"
    assert restored.whole_recording is not None
    assert restored.whole_recording.f2_median == 1550.0


def test_formant_result_without_segments_backward_compat():
    """Old data format (no segment keys) should deserialize correctly."""
    from vocal_analyzer.models.results import FormantResult

    old_data = {
        "f1_median": 500.0,
        "f2_median": 1600.0,
        "f3_median": 2800.0,
        "num_voiced_frames": 50,
    }
    restored = FormantResult.from_dict(old_data)
    assert restored.f1_median == 500.0
    assert restored.vowel_segments == []
    assert restored.vowel_summaries == []


@pytest.mark.parametrize("f0", [80, 95, 130, 210])
def test_real_pitch_grid_covers_voiced_span_without_bridging_missing_frame(f0):
    from vocal_analyzer.engine.vowel_segments import _voicing_lookup

    step = 0.75 / max(60, 0.75 * f0)
    times = 0.05 + np.arange(80) * step
    mask = np.ones(80, dtype=bool)
    lookup = _voicing_lookup(VoicedFrameInfo(times, mask, 80))
    assert all(lookup(t) for t in np.arange(times[0], times[-1], 0.001))
    mask[40] = False
    lookup = _voicing_lookup(VoicedFrameInfo(times[mask], mask, 80))
    assert not lookup(times[40])
    assert not lookup(times[40] + step * 0.4)
    assert lookup(times[39]) and lookup(times[41])


@pytest.mark.parametrize("f0", [80, 95, 130, 210])
def test_low_pitch_aligned_vowel_keeps_full_interval(f0):
    from tests.helpers.streaming_audio import vowel_like_harmonic

    fixture = vowel_like_harmonic(f0_hz=f0, duration_s=1)
    sound = parselmouth.Sound(fixture.samples, 16000)
    _, voiced = extract_pitch(sound)

    class StableFormant:
        def get_value_at_time(self, index, time):
            return [500, 1500, 2500][index - 1]

    segments = measure_aligned_vowel_segments(
        [AlignedVowelSegment(label="AA", start=0.2, end=0.8, vowel_class="open")],
        voiced,
        StableFormant(),
        sound_duration=1,
        ceiling_hz=5000,
    )
    assert len(segments) == 1
    assert segments[0].duration == pytest.approx(0.6)
