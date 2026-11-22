"""Stored per-vowel results refuse vowel classes the analyzer does not produce."""

import pytest

from vocal_analyzer.models.results import VowelClassSummary, VowelSegment


def test_vowel_segment_from_dict_rejects_invalid_vowel_class():
    with pytest.raises(ValueError, match="Unsupported vowel_class"):
        VowelSegment.from_dict(
            {
                "start_time": 0.1,
                "end_time": 0.2,
                "duration": 0.1,
                "f1": 500.0,
                "f2": 1700.0,
                "f3": 2800.0,
                "stability_score": 0.9,
                "vowel_class": "banana",
            }
        )


def test_vowel_segment_direct_constructor_rejects_invalid_vowel_class():
    with pytest.raises(ValueError, match="Unsupported vowel_class"):
        VowelSegment(
            start_time=0.1,
            end_time=0.2,
            duration=0.1,
            f1=500.0,
            f2=1700.0,
            f3=2800.0,
            stability_score=0.9,
            vowel_class="banana",  # type: ignore[arg-type]
        )


def test_vowel_class_summary_from_dict_rejects_invalid_vowel_class():
    with pytest.raises(ValueError, match="Unsupported vowel_class 'zz'"):
        VowelClassSummary.from_dict(
            {
                "vowel_class": "zz",
                "count": 1,
                "f1_median": 500.0,
                "f2_median": 1700.0,
                "f3_median": 2800.0,
                "f1_std": 0.0,
                "f2_std": 0.0,
            }
        )
