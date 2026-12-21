"""Measure rendered sketches with the production fit and experimental Burg settings."""

from __future__ import annotations

import dataclasses
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vocal_analyzer.benchmark_reader.tolerances import comparison_tolerances
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.audio import load_audio
from vocal_analyzer.engine.formant_analysis import (
    CORRIDOR_CEILINGS_HZ,
    PreparedFormantAnalysis,
)
from vocal_analyzer.engine.formants import extract_whole_recording_formants
from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

ANALYSIS_CONFIG = AnalysisConfig(enable_voice_quality_perception=False)
SKETCH_DURATION_S = 1.5
F0_SWEEP_HZ = (80.0, 110.0, 140.0, 170.0, 200.0, 230.0)

CEILING = "ceiling_hz"
FORMANT_COUNT = "max_number_of_formants"
WINDOW = "window_length_s"
PRE_EMPHASIS = "pre_emphasis_from_hz"
PARAMETERS = (CEILING, FORMANT_COUNT, WINDOW, PRE_EMPHASIS)
BURG_DEFAULTS: dict[str, float] = {FORMANT_COUNT: 5.0, WINDOW: 0.025, PRE_EMPHASIS: 50.0}
SWEEP_VALUES: dict[str, tuple[float, ...]] = {
    CEILING: tuple(float(ceiling) for ceiling in CORRIDOR_CEILINGS_HZ),
    FORMANT_COUNT: (4.5, 5.0, 5.5, 6.0),
    WINDOW: (0.015, 0.025, 0.035, 0.05),
    PRE_EMPHASIS: (25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1600.0),
}
# klattwerk's TL range; sketch_from_targets renders at 0 dB.
TILT_SWEEP_DB = (0.0, 6.0, 12.0, 18.0, 24.0)
# Production first, then the candidates the parameter survey points to.
TILT_PRE_EMPHASIS_HZ = (50.0, 400.0, 800.0)
_BURG_KEYWORDS = {
    CEILING: "maximum_formant",
    FORMANT_COUNT: "max_number_of_formants",
    WINDOW: "window_length",
    PRE_EMPHASIS: "pre_emphasis_from",
}


@dataclass(frozen=True)
class Tract:
    """One klattwerk sketch target: tube dispersion and vowel."""

    dispersion_hz: float
    vowel: str


BIAS_CASES: tuple[tuple[float, Tract], ...] = (
    (165.0, Tract(1150.0, "i")),
    (165.0, Tract(1150.0, "u")),
    (220.0, Tract(1050.0, "a")),
)


def render_label(f0_hz: float, tract: Tract) -> str:
    return f"{f0_hz:g}/{tract.dispersion_hz:g}/{tract.vowel}"


def survey_renders() -> list[tuple[float, Tract]]:
    """Each bias case at its own F0, then its tract across ``F0_SWEEP_HZ``."""
    renders = list(BIAS_CASES)
    for _, tract in BIAS_CASES:
        renders.extend((f0, tract) for f0 in F0_SWEEP_HZ)
    return renders


def _analysis_workspace(
    f0_hz: float, tract: Tract, tilt_db: float = 0.0
) -> tuple[tuple[float, ...], AnalysisWorkspace]:
    params = sketch_from_targets(
        {"low": f0_hz, "high": f0_hz},
        {"low": tract.dispersion_hz, "high": tract.dispersion_hz},
        vowel=tract.vowel,
        duration_s=SKETCH_DURATION_S,
    )
    params = dataclasses.replace(params, tilt_db=tilt_db)
    with tempfile.TemporaryDirectory() as directory:
        wav = Path(directory) / "sketch.wav"
        wav.write_bytes(render_sketch(params))
        workspace = prepare_analysis_workspace(load_audio(wav), ANALYSIS_CONFIG, file_path=str(wav))
    return params.formants_hz[:3], workspace


def _errors(
    workspace: AnalysisWorkspace, targets: Sequence[float], settings: Mapping[str, float]
) -> list[float | None]:
    analysis = workspace.formant_analysis
    assert analysis is not None
    # Recomputing the production point in Praat changes the fitted poles.
    if settings != {CEILING: analysis.formant_ceiling_hz, **BURG_DEFAULTS}:
        formant = workspace.sound.to_formant_burg(
            **{_BURG_KEYWORDS[name]: value for name, value in settings.items()}
        )
        analysis = PreparedFormantAnalysis(formant=formant, formant_ceiling_hz=settings[CEILING])
    whole = extract_whole_recording_formants(workspace.voiced_info, analysis=analysis)
    measured = (whole.f1_median, whole.f2_median, whole.f3_median)
    return [
        round(value - target, 2) if value > 0 else None
        for value, target in zip(measured, targets, strict=True)
    ]


def survey_render(f0_hz: float, tract: Tract) -> dict[str, Any]:
    """Render one sketch and sweep each Burg setting one at a time from production."""
    targets, workspace = _analysis_workspace(f0_hz, tract)
    assert workspace.formant_analysis is not None
    tolerances = comparison_tolerances("klattwerk-anchors")
    production = {CEILING: workspace.formant_analysis.formant_ceiling_hz, **BURG_DEFAULTS}
    return {
        "label": render_label(f0_hz, tract),
        "f0_hz": f0_hz,
        "measured_f0_hz": workspace.pitch_result.median,
        "dispersion_hz": tract.dispersion_hz,
        "vowel": tract.vowel,
        "targets_hz": [round(target, 2) for target in targets],
        "bounds_hz": [
            tolerances[f"formants.f{index}_median"].allowed_delta(target)
            for index, target in enumerate(targets, start=1)
        ],
        "inside_safe_domain": targets[0] >= max(250.0, 2.5 * f0_hz),
        "production": production,
        "sweeps": {
            name: [
                {
                    "value": value,
                    "errors_hz": _errors(workspace, targets, {**production, name: value}),
                }
                for value in SWEEP_VALUES[name]
            ]
            for name in PARAMETERS
        },
    }


def survey_tilt_render(f0_hz: float, tract: Tract, tilt_db: float) -> dict[str, Any]:
    """Render one sketch at a source tilt and measure it at each ``TILT_PRE_EMPHASIS_HZ``.

    The ceiling is the one the production corridor search selects for this
    render, so a tilt that moves the selected ceiling shows up in ``ceiling_hz``.
    """
    targets, workspace = _analysis_workspace(f0_hz, tract, tilt_db)
    assert workspace.formant_analysis is not None
    tolerances = comparison_tolerances("klattwerk-anchors")
    production = {CEILING: workspace.formant_analysis.formant_ceiling_hz, **BURG_DEFAULTS}
    return {
        "label": render_label(f0_hz, tract),
        "tilt_db": tilt_db,
        "f0_hz": f0_hz,
        "targets_hz": [round(target, 2) for target in targets],
        "bounds_hz": [
            tolerances[f"formants.f{index}_median"].allowed_delta(target)
            for index, target in enumerate(targets, start=1)
        ],
        "inside_safe_domain": targets[0] >= max(250.0, 2.5 * f0_hz),
        "ceiling_hz": production[CEILING],
        "pre_emphasis": [
            {
                "value": value,
                "errors_hz": _errors(workspace, targets, {**production, PRE_EMPHASIS: value}),
            }
            for value in TILT_PRE_EMPHASIS_HZ
        ],
    }
