"""Extract frame-by-frame contour data for the web timeline visualization."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import parselmouth

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.formant_analysis import prepare_formant_analysis
from vocal_analyzer.engine.pitch import PitchFrameTrack
from vocal_analyzer.engine.voicing import (
    DEFAULT_VOICING_TOLERANCE_S,
    is_near_voiced_time,
    validate_voiced_times,
)
from vocal_analyzer.models.timeline import TimelineData

if TYPE_CHECKING:
    from vocal_analyzer.engine.analyzer import AnalysisWorkspace

TARGET_WAVEFORM_POINTS = 4000


def extract_timeline(
    sound: parselmouth.Sound,
    pitch_floor: float = 75.0,
    pitch_ceiling: float = 600.0,
    max_formant: float | None = None,
    pitch_median_hz: float | None = None,
    pitch_frame_track: PitchFrameTrack | None = None,
    voiced_times: np.ndarray | None = None,
    formant_obj: parselmouth.Formant | None = None,
) -> TimelineData:
    """Extract time-series contour data from a Sound for visualization.

    Returns a ``TimelineData`` containing pitch contour, formant tracks,
    intensity contour, and a peak-envelope downsampled waveform —
    everything the Canvas timeline needs.

    Workspace reuse parameters
    --------------------------
    When the caller has already run a pitch / formant analysis (e.g.
    via :func:`prepare_analysis_workspace`), it can short-circuit the
    expensive Praat passes by passing them in:

    * ``pitch_frame_track`` — replaces the internal ``to_pitch_ac``
      call. ``pitch_floor`` / ``pitch_ceiling`` are then ignored for
      the contour but are still used for the intensity pass below.
    * ``voiced_times`` — used directly for formant-track gating;
      otherwise derived from the pitch source.
    * ``formant_obj`` — replaces the internal
      :func:`prepare_formant_analysis` call. ``max_formant`` and
      ``pitch_median_hz`` are ignored when ``formant_obj`` is provided.

    Callers should normally use :func:`extract_timeline_from_workspace`,
    which wires all three from the workspace; the standalone form
    exists for tests and ad-hoc callers without a workspace.

    This function does NOT populate ``TimelineData.word_segments`` —
    that field is filled in by callers that also run transcription
    (currently ``web/api.py``). When ``extract_timeline`` is called
    standalone, ``word_segments`` defaults to an empty list.

    Pitch / formant gating asymmetry
    --------------------------------
    The pitch contour and formant tracks use *different* gating policies
    on purpose:

    * **Pitch contour**: emits one point per pitch frame. The value
      is ``None`` whenever the pitch tracker marks the frame
      unvoiced — via NaN on the legacy ``to_pitch_ac`` path, or via
      the ``frequencies_hz <= 0`` zero-sentinel on the
      ``pitch_frame_track`` path. Both conventions yield the same
      semantic result; the source just differs by API. Voiced regions
      report a numeric f0; unvoiced regions are sparse.
    * **Formant tracks**: emit one point per *formant* frame, but the
      value is gated to ``None`` whenever the timestamp is more than
      ``DEFAULT_VOICING_TOLERANCE_S`` away from a voiced frame in
      ``voiced_times``. Even if the LPC fit produced a finite F1/F2/F3
      value at that timestamp, it is suppressed because LPC artifacts
      in unvoiced regions are not real formants.

    Consequence for downstream consumers: timeline JSON can show numeric
    pitch values in regions where formant tracks are ``None``. This is
    not a bug — it reflects the fact that the pitch tracker has its own
    voiced/unvoiced decision built in, while the formant extractor does
    not, so the formant gate is layered on top.
    """
    duration = sound.get_total_duration()

    if pitch_frame_track is None:
        pitch_contour, voiced_times = _extract_pitch_contour(sound, pitch_floor, pitch_ceiling)
    else:
        pitch_contour, track_voiced_times = _extract_pitch_contour_from_track(
            pitch_frame_track,
        )
        if voiced_times is None:
            voiced_times = track_voiced_times
    formant_tracks = []
    if sound.sampling_frequency >= LOW_SAMPLE_RATE_SKIP_HZ:
        if formant_obj is None:
            formant_analysis = prepare_formant_analysis(
                sound,
                pitch_median_hz=pitch_median_hz,
                max_formant=max_formant,
                optimize_ceiling=False,
            )
            formant_obj = formant_analysis.formant
        formant_tracks = _extract_formant_tracks(
            formant_obj,
            voiced_times=voiced_times,
        )
    intensity_contour = _extract_intensity_contour(sound, pitch_floor)
    waveform_samples, waveform_sr = _extract_waveform(sound)

    return TimelineData(
        duration=duration,
        pitch_contour=pitch_contour,
        formant_tracks=formant_tracks,
        intensity_contour=intensity_contour,
        waveform_samples=waveform_samples,
        waveform_sample_rate=waveform_sr,
    )


def extract_timeline_from_workspace(workspace: AnalysisWorkspace) -> TimelineData:
    """Build a :class:`TimelineData` from a prepared workspace.

    Bypasses the pitch and Burg formant passes inside
    :func:`extract_timeline` by threading the workspace's already-
    computed ``pitch_frame_track``, ``voiced_times``, and Praat
    ``Formant`` object through the injection parameters.
    """
    return extract_timeline(
        workspace.sound,
        pitch_floor=workspace.effective_pitch_floor_hz,
        pitch_ceiling=workspace.effective_pitch_ceiling_hz,
        max_formant=workspace.selected_formant_ceiling_hz,
        pitch_median_hz=workspace.pitch_result.median,
        pitch_frame_track=workspace.pitch_frame_track,
        voiced_times=workspace.voiced_info.voiced_times,
        formant_obj=(
            workspace.formant_analysis.formant if workspace.formant_analysis is not None else None
        ),
    )


def _extract_pitch_contour(
    sound: parselmouth.Sound,
    pitch_floor: float,
    pitch_ceiling: float,
) -> tuple[list[tuple[float, float | None]], np.ndarray]:
    """Extract contour points plus voiced timestamps from the pitch analysis."""
    pitch = sound.to_pitch_ac(
        pitch_floor=pitch_floor,
        pitch_ceiling=pitch_ceiling,
        very_accurate=True,
    )
    contour: list[tuple[float, float | None]] = []
    voiced_time_list: list[float] = []
    pitch_values = pitch.selected_array["frequency"]
    for i in range(pitch.n_frames):
        t = pitch.get_time_from_frame_number(i + 1)
        f0 = pitch.get_value_in_frame(i + 1)
        contour.append((round(t, 4), round(f0, 1) if not math.isnan(f0) else None))
        if pitch_values[i] > 0:
            voiced_time_list.append(t)
    return contour, np.asarray(voiced_time_list, dtype=float)


def _extract_pitch_contour_from_track(
    track: PitchFrameTrack,
) -> tuple[list[tuple[float, float | None]], np.ndarray]:
    contour: list[tuple[float, float | None]] = []
    voiced_time_list: list[float] = []
    for t, f0 in zip(track.times_s, track.frequencies_hz, strict=True):
        contour.append((round(float(t), 4), round(float(f0), 1) if f0 > 0 else None))
        if f0 > 0:
            voiced_time_list.append(float(t))
    return contour, np.asarray(voiced_time_list, dtype=float)


def _extract_formant_tracks(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
    voicing_tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
) -> list[tuple[float, float | None, float | None, float | None]]:
    """Extract (time, f1, f2, f3) tuples from formant analysis.

    ``voiced_times`` is required: ``None`` would silently disable voicing gating. Pass
    ``np.array([])`` to indicate "no voiced frames in this recording" — every track row will be
    gated to None.
    """
    validate_voiced_times(voiced_times)
    tracks: list[tuple[float, float | None, float | None, float | None]] = []
    for i in range(formant.n_frames):
        t = formant.get_time_from_frame_number(i + 1)
        rounded_time = round(t, 4)
        if not is_near_voiced_time(
            t,
            voiced_times,
            tolerance_s=voicing_tolerance_s,
        ):
            tracks.append((rounded_time, None, None, None))
            continue
        vals: list[float | None] = []
        for fn in (1, 2, 3):
            v = formant.get_value_at_time(fn, t)
            vals.append(round(v, 1) if not math.isnan(v) else None)
        tracks.append((rounded_time, vals[0], vals[1], vals[2]))
    return tracks


def _extract_intensity_contour(
    sound: parselmouth.Sound,
    min_pitch: float,
) -> list[tuple[float, float]]:
    """Extract (time, dB) pairs from the intensity analysis."""
    intensity = sound.to_intensity(minimum_pitch=min_pitch)
    contour: list[tuple[float, float]] = []
    # Access intensity values through the underlying matrix (row 0)
    values = intensity.values[0]
    for i in range(intensity.n_frames):
        t = intensity.get_time_from_frame_number(i + 1)
        db = float(values[i])
        if not math.isnan(db):
            contour.append((round(t, 4), round(db, 1)))
    return contour


def _extract_waveform(
    sound: parselmouth.Sound,
) -> tuple[list[float], float]:
    """Downsample audio to ~4000 points for waveform display.

    Returns (samples, effective_sample_rate).
    """
    samples = sound.values[0]  # first channel
    n = len(samples)
    sr = sound.sampling_frequency

    if n <= TARGET_WAVEFORM_POINTS:
        return [round(float(s), 6) for s in samples], sr

    # Downsample to a peak envelope: split into TARGET_WAVEFORM_POINTS
    # bins and take the max absolute value in each bin. This preserves
    # transient energy that mean-downsampling would average away.
    bin_size = n // TARGET_WAVEFORM_POINTS
    n_bins = n // bin_size
    trimmed = samples[: n_bins * bin_size].reshape(n_bins, bin_size)
    peaks = np.max(np.abs(trimmed), axis=1)
    effective_sr = sr / bin_size

    return [round(float(p), 6) for p in peaks], effective_sr
