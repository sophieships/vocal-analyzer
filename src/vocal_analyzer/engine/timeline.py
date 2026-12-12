"""Extract frame-by-frame contour data for the web timeline visualization."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import parselmouth

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.formant_analysis import prepare_formant_analysis
from vocal_analyzer.engine.intensity import intensity_track
from vocal_analyzer.engine.pitch import PitchFrameTrack, extract_pitch_frame_track
from vocal_analyzer.engine.saved import BurgTrack
from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.engine.voicing import (
    DEFAULT_VOICING_TOLERANCE_S,
    validate_voiced_times,
)
from vocal_analyzer.models.timeline import TimelineData

if TYPE_CHECKING:
    from vocal_analyzer.engine.analyzer import AnalysisWorkspace


def extract_timeline(
    sound: parselmouth.Sound,
    pitch_floor: float = 75.0,
    pitch_ceiling: float = 600.0,
    max_formant: float | None = None,
    pitch_median_hz: float | None = None,
    pitch_frame_track: PitchFrameTrack | None = None,
    voiced_times: np.ndarray | None = None,
    formant_obj: BurgTrack | None = None,
) -> TimelineData:
    """Extract time-series contour data from a Sound for visualization.

    Returns a ``TimelineData`` containing pitch contour, formant tracks,
    intensity contour, and a peak-envelope downsampled waveform —
    everything the Canvas timeline needs.

    Workspace reuse parameters
    --------------------------
    When the caller has already run a pitch / formant analysis (e.g.
    via :func:`prepare_analysis_workspace`), it can short-circuit the
    analysis passes by passing them in:

    * ``pitch_frame_track`` — replaces the internal pitch extraction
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
      unvoiced (zero in the pitch track).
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
        pitch_frame_track = extract_pitch_frame_track(
            sound, pitch_floor, pitch_ceiling, adaptive=False
        )
    track = pitch_frame_track
    pitch = list(zip(track.times_s.tolist(), track.frequencies_hz.tolist(), strict=True))
    if voiced_times is None:
        voiced_times = track.times_s[track.frequencies_hz > 0]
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
    intensity = intensity_track(sound, pitch_floor)
    return TimelineData.from_dict(
        stage2(
            "timeline",
            sound.values[0],
            rate=sound.sampling_frequency,
            duration=duration,
            pitch=pitch,
            voiced=voiced_times.tolist(),
            formants=formant_tracks,
            tolerance=DEFAULT_VOICING_TOLERANCE_S,
            first=intensity.first_time_s,
            step=intensity.step_s,
            intensity=intensity.values_db.tolist(),
        )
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


def _extract_formant_tracks(
    formant: BurgTrack,
    voiced_times: np.ndarray,
) -> list[list[float]]:
    """Supply raw poles on their own grid. Rust applies the voiced gate before rounding."""
    validate_voiced_times(voiced_times)
    times = (formant.get_time_from_frame_number(i + 1) for i in range(formant.n_frames))
    return [[t, *(formant.get_value_at_time(k, t) for k in (1, 2, 3))] for t in times]
