"""Every resonance reading the app computes, and three stand-ins that know no anatomy."""

from __future__ import annotations

from typing import Any

import numpy as np
import parselmouth
from vocal_analyzer_core import (
    NARROW_PEAK_FILTER,
    StreamingDecimator,
    StreamingResonanceAccumulator,
)

from vocal_analyzer.engine.analyzer import analyze_workspace, prepare_analysis_workspace
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import DEFAULT_MIN_LEVEL_DBFS, RealtimeConfig
from vocal_analyzer.summaries.timeline_resonance import f1_f3_resonance

PACKET_S = 0.02
LEAD_PACKETS = 50
LEAD_RMS = 10.0 ** (-70.0 / 20.0)
"""A second of faint room noise before each take, as a person pauses before speaking."""
LOG_READINGS = ("dispersion", "f1_f3", "gauge", "narrow", "scale", "live_scale")
STAND_INS = ("centroid", "treble", "pitch")
READINGS = LOG_READINGS + STAND_INS


def live_traces(samples: np.ndarray, rate: int) -> dict[str, np.ndarray]:
    """Each live reading at every 20 ms packet; not-a-number where nothing would show."""
    hop = round(rate * PACKET_S)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=rate,
            enabled_metrics=("levels", "pitch", "resonance", "resonance_scale"),
        )
    )
    decimator = StreamingDecimator(source_rate_hz=rate)
    narrow = StreamingResonanceAccumulator(
        sample_rate_hz=decimator.output_rate_hz, peak_filter=NARROW_PEAK_FILTER
    )
    gate = 10.0 ** (DEFAULT_MIN_LEVEL_DBFS / 20.0)
    rows = []
    lead = LEAD_RMS * np.random.default_rng(5).standard_normal(LEAD_PACKETS * hop)
    audio = np.concatenate([lead, samples]).astype(np.float32)
    for start in range(0, len(audio) - hop + 1, hop):
        block = audio[start : start + hop]
        (packet,) = analyzer.accept_samples(block, sample_rate_hz=rate, timestamp_s=start / rate)
        narrow.add_samples(decimator.process(block), min_rms=gate)
        voiced = packet.frame.voiced
        gauge = packet.resonance.formant_dispersion_hz if packet.resonance else None
        scale = packet.resonance_scale.scale if packet.resonance_scale else None
        rows.append(
            [
                gauge if voiced else None,
                narrow.metrics().formant_dispersion_hz if voiced else None,
                scale,
            ]
        )
    table = np.array(rows[LEAD_PACKETS:], dtype=float)
    return {name: table[:, column] for column, name in enumerate(("gauge", "narrow", "live_scale"))}


def _last(trace: np.ndarray) -> float | None:
    known = trace[np.isfinite(trace)]
    return float(known[-1]) if len(known) else None


def _median(trace: np.ndarray) -> float | None:
    known = trace[np.isfinite(trace)]
    return float(np.median(known)) if len(known) else None


def spectrum_stand_ins(samples: np.ndarray, rate: int) -> dict[str, float]:
    """Spectral centroid in Hz and treble balance in dB, over frames within 30 dB of the loudest."""
    size = round(0.04 * rate)
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[:: size // 2]
    level = np.sqrt(np.mean(frames**2, axis=1))
    loud = frames[level > level.max() * 10.0 ** (-30.0 / 20.0)] * np.hanning(size)
    power = np.mean(np.abs(np.fft.rfft(loud, axis=1)) ** 2, axis=0)
    hz = np.fft.rfftfreq(size, 1.0 / rate)
    band = (hz >= 50.0) & (hz < 8000.0)
    high = band & (hz >= 2000.0)
    return {
        "centroid": float(np.sum(hz[band] * power[band]) / np.sum(power[band])),
        "treble": float(10.0 * np.log10(np.sum(power[high]) / np.sum(power[band & ~high]))),
    }


def measure(samples: np.ndarray, rate: int) -> dict[str, Any]:
    """Every reading of one recording, with the saved report's own caveats."""
    workspace = prepare_analysis_workspace(parselmouth.Sound(samples, rate))
    result = analyze_workspace(workspace)
    timeline = extract_timeline_from_workspace(workspace).to_dict()
    whole = result.formants.whole_recording if result.formants else None
    traces = live_traces(samples, rate)
    evidence = result.metric_evidence
    return {
        "dispersion": whole.formant_dispersion_hz if whole else None,
        "f1_f3": f1_f3_resonance(timeline).summary.value_hz,
        "gauge": _median(traces["gauge"]),
        "narrow": _median(traces["narrow"]),
        "scale": result.resonance_scale.scale if result.resonance_scale else None,
        "live_scale": _last(traces["live_scale"]),
        **spectrum_stand_ins(samples, rate),
        "pitch": result.pitch.median,
        "caveats": {
            name: [item.confidence, *item.reasons]
            for name, item in evidence.items()
            if "resonance" in name or "formant" in name
        },
    }
