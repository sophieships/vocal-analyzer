"""Tests for the hybrid pitch rule: Praat voicing, SwiftF0 octave (#1279)."""

from __future__ import annotations

import numpy as np

from benchmarks.pitch_hybrid import HybridRule, hybrid_octave_hz


def test_hybrid_moves_octave_toward_swift_f0_and_keeps_baseline_voicing() -> None:
    baseline = np.array([150.0, 200.0, 0.0, 300.0])
    swift = np.array([300.0, 210.0, 250.0, 151.0])
    confidence = np.array([0.9, 0.9, 0.9, 0.9])

    hybrid = hybrid_octave_hz(baseline, swift, confidence)

    # 150 Hz doubles to SwiftF0's 300 Hz; 200 Hz is 84 cents from 210 Hz and stays;
    # the unvoiced frame stays unvoiced; 300 Hz halves to 150 Hz, 12 cents from 151 Hz.
    assert hybrid.tolist() == [300.0, 200.0, 0.0, 150.0]


def test_hybrid_tolerance_and_confidence_hold_the_baseline_octave() -> None:
    baseline = np.array([150.0, 150.0, 150.0])
    swift = np.array([300.0, 250.0, 300.0])
    confidence = np.array([0.9, 0.9, 0.2])

    tolerant = hybrid_octave_hz(baseline, swift, confidence, HybridRule(tolerance_cents=100.0))
    confident = hybrid_octave_hz(baseline, swift, confidence, HybridRule(min_confidence=0.5))

    # 300 Hz against 250 Hz is 316 cents, outside a 100-cent tolerance, so frame 2 stays.
    assert tolerant.tolist() == [300.0, 150.0, 300.0]
    assert confident.tolist() == [300.0, 300.0, 150.0]
