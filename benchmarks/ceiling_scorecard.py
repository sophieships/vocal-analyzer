"""Score the saved formant ceiling: window stability, synthetic F4 truth and acceptance rows.

A change to ceiling selection (#1191) is judged on four kinds of evidence:

- ``synthetic``: 24 sketch renders whose configured F1-F4 are known, so F4 error is exact.
- ``librispeech``: 16 LibriSpeech test-clean utterances pinned by SHA-256, cut into windows.
- ``private``: long recordings in ``--private-dir``, cut into the same windows; skipped when absent.
- ``acceptance``: the sustained-vowel baselines and the female /a/ F4 row.

With ``--hillenbrand-candidate`` and ``--hillenbrand-baseline`` it also compares two
``make bench-hillenbrand`` runs token by token. Every recording is measured through the saved
analysis entry point the app uses (``prepare_analysis_workspace`` with ``AnalysisConfig()``).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import wave
from dataclasses import replace
from itertools import product
from pathlib import Path
from statistics import median

import numpy as np
import parselmouth

from benchmarks.repeatability import _formant_values
from benchmarks.resonance_scale.corpus import split_dir
from benchmarks.run import run_suite
from benchmarks.validation.hillenbrand_compare import compare_run_dirs
from vocal_analyzer.benchmark_reader.baselines import latest_blessed_baseline
from vocal_analyzer.benchmark_reader.compare import compare_to_baseline
from vocal_analyzer.benchmark_reader.metric_lookup import numeric_metric
from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR
from vocal_analyzer.benchmark_reader.tolerances import METRIC_TOLERANCES
from vocal_analyzer.engine.analyzer import AnalysisConfig, prepare_analysis_workspace
from vocal_analyzer.engine.audio import SUPPORTED_EXTENSIONS, load_audio
from vocal_analyzer.engine.formants import _compute_formant_dispersion_hz

SECTIONS = ("synthetic", "librispeech", "private", "acceptance")
FORMANTS = ("f1", "f2", "f3", "f4")
GAP_KEYS = ("dispersion_hz", "ceiling_hz")
# The first eight are the tournament's phase-0 set, the last eight its holdout set.
LIBRISPEECH_CLIPS = {
    "61-70968-0000": "fd3c84146d8b357efc7f0d21de86de770721fc5ddac7e6577688dbf3cdabff5b",
    "121-121726-0000": "81378fdb3e648b43efb1cb8c4f87da3fc9cfbe19c5dda97e9e7361c4a2470d2f",
    "237-126133-0000": "25466538df82602d1e597b0cb016e4dd0ce11031cb8994a4289d1c07170878ee",
    "260-123286-0000": "d654a43d06f0e8b586b525e8ec83d6e3c0dc83c3f4742f8e25fd291db77248b3",
    "672-122797-0000": "776b1ce553e7ecb2dc0254b2aa4b35af0bde50db65dbf7bdbdfa1560a2c9ec36",
    "908-157963-0000": "1f11115c9c3be561851f6e41eed9b176b42d084d07dd75d8436f42c8d2b5da22",
    "1089-134686-0000": "30885601173f96b0d8ddd020dc959b055c6c1582b85a33e3fcab8c4b08ed94c2",
    "1188-133604-0000": "4a10149395cb5af8aa5d04ef3adb49b3980baa93114d0851046e6343744b26cb",
    "1221-135766-0000": "1f6b9ba126dc0f0a3cb813b04e2c970ff9583beeaf8cfaa8f7c8199244aa2514",
    "1284-1180-0000": "1b76cef86ab0f918aac7f576be7398f29bfa968e6c78bdf024c335faedd378f1",
    "1320-122612-0000": "2f914687b13e1864d267282c3749ab6f0b6a5b7dcb2b772f28b6a3af7854859e",
    "1580-141083-0000": "59123e88017e4bf645e39506a878b5734b3d94fe990018de25b712ba881cf7a5",
    "1995-1826-0000": "74596627a026feb72e3acba17ee9268f120ee25e9f4afb935bb2f3d3ba779e57",
    "2094-142345-0000": "557af1a29773cd4d78e62aa9e1ad55e2e46db5cde88b7a84c4692427df765279",
    "2300-131720-0000": "84cb3f03857e7a68d5811c2f07f14725f8583a61d3a280816e30ec44956d8d7e",
    "2830-3979-0000": "b21719bb12120d2ec798c65e4b251c3dca7a002d2c5fda59859524b171fa9d5c",
}
# Female /a/ F4 measured independently of the analyzer on the middle 40% of the recording:
# autocorrelation LPC at 12 settings gave 4,131 Hz, a cepstral envelope 4,132 Hz (#1191).
FEMALE_A_ENTRY = "spaa-female-a"
FEMALE_A_F4_HZ = 4131.0
F4_TOLERANCE = METRIC_TOLERANCES["formants.f4_median"]


def window_bounds(samples: int, rate: float) -> dict[str, tuple[int, int] | None]:
    """Sample ranges of each window. A fixed-length window needs a longer recording, else None."""
    minute, ninety, third, half = round(60 * rate), round(90 * rate), samples // 3, samples // 2
    return {
        "full": (0, samples),
        "first_60_s": (0, minute) if samples > minute else None,
        "first_90_s": (0, ninety) if samples > ninety else None,
        "middle_third": (third, samples - third),
        "last_90_s": (samples - ninety, samples) if samples > ninety else None,
        "first_half": (0, half),
        "second_half": (half, samples),
    }


def cut_windows(sound: parselmouth.Sound) -> dict[str, parselmouth.Sound | None]:
    values, rate = sound.values, sound.sampling_frequency
    return {
        name: None if span is None else parselmouth.Sound(values[:, span[0] : span[1]], rate)
        for name, span in window_bounds(values.shape[1], rate).items()
    }


def measure(sound: parselmouth.Sound) -> dict[str, float | None]:
    """Saved ceiling, dispersion and F1-F4 medians, as the stored analysis reports them."""
    workspace = prepare_analysis_workspace(sound, AnalysisConfig())
    if workspace.formant_analysis is None:
        return dict.fromkeys(("ceiling_hz", "dispersion_hz", *FORMANTS))
    values = _formant_values(workspace, workspace.formant_analysis)
    return {
        "ceiling_hz": values["ceiling_hz"],
        "dispersion_hz": values["formant_dispersion_hz"],
        **values["canonical_medians_hz"],
    }


def _gap(window: dict, full: dict, key: str) -> float | None:
    return None if window[key] is None or full[key] is None else window[key] - full[key]


def window_record(label: str, sound: parselmouth.Sound) -> dict[str, object]:
    windows = {name: measure(part) for name, part in cut_windows(sound).items() if part is not None}
    full = windows["full"]
    gaps = {
        name: {key: _gap(values, full, key) for key in GAP_KEYS}
        for name, values in windows.items()
        if name != "full"
    }
    return {"recording": label, "duration_s": sound.duration, "windows": windows, "gaps": gaps}


def _absolute_summary(values: list[float | None]) -> dict[str, object]:
    measured = [abs(value) for value in values if value is not None]
    return {
        "n": len(measured),
        "missing": len(values) - len(measured),
        "median_abs_hz": median(measured) if measured else None,
        "max_abs_hz": max(measured, default=None),
    }


def gap_summary(records: list[dict]) -> dict[str, object]:
    """Median and largest absolute gap to the full recording, per window and over all windows.

    Every window is listed; ``too_short`` counts recordings too short to have it.
    """
    names = [name for name in window_bounds(1, 1) if name != "full"]
    groups = {name: [r["gaps"][name] for r in records if name in r["gaps"]] for name in names}
    short = {name: len(records) - len(groups[name]) for name in names}
    groups["all windows"] = [gap for r in records for gap in r["gaps"].values()]
    short["all windows"] = sum(short.values())
    return {
        name: {
            "too_short": short[name],
            **{key: _absolute_summary([g[key] for g in gaps]) for key in GAP_KEYS},
        }
        for name, gaps in groups.items()
    }


def _section(records: list[dict]) -> dict[str, object]:
    return {"status": "measured", "rows": records, "summary": gap_summary(records)}


def librispeech_section() -> dict[str, object]:
    root = split_dir("test-clean")
    records = []
    for clip, expected in LIBRISPEECH_CLIPS.items():
        speaker, chapter, _ = clip.split("-")
        path = root / speaker / chapter / f"{clip}.flac"
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"LibriSpeech clip {clip} does not match its pinned SHA-256")
        records.append(window_record(clip, load_audio(path)))
    return _section(records)


def private_section(directory: Path | None) -> dict[str, object]:
    """Window records for every audio file in ``directory``, labeled by position only."""
    if directory is None:
        return {
            "status": "skipped",
            "reason": "Private recordings skipped: no --private-dir given.",
        }
    if not directory.is_dir():
        return {
            "status": "skipped",
            "reason": f"Private recordings skipped: {directory} is not a directory.",
        }
    files = sorted(p for p in directory.iterdir() if p.suffix.lower() in SUPPORTED_EXTENSIONS)
    if not files:
        return {
            "status": "skipped",
            "reason": f"Private recordings skipped: no audio files in {directory}.",
        }
    return _section([window_record(f"private-{i}", load_audio(p)) for i, p in enumerate(files, 1)])


def _error_stats(values: list[float | None]) -> dict[str, object]:
    measured = np.array([value for value in values if value is not None], dtype=float)
    present = measured.size > 0
    return {
        "n": int(measured.size),
        "missing": len(values) - int(measured.size),
        "signed_median_hz": float(np.median(measured)) if present else None,
        "abs_median_hz": float(np.median(np.abs(measured))) if present else None,
        "abs_p90_hz": float(np.percentile(np.abs(measured), 90)) if present else None,
    }


def synthetic_section() -> dict[str, object]:
    """24 four-second static renders, seed 0: F4 error and D4 error against the configured tract."""
    from vocal_analyzer.synthesis import render_sketch, sketch_from_targets
    from vocal_analyzer.synthesis.render import SynthesisUnavailable

    rows = []
    for f0, target, vowel in product((110, 160, 210), (950, 1250), ("a", "i", "u", None)):
        sketch = sketch_from_targets(
            {"low": f0, "high": f0}, {"low": target, "high": target}, vowel=vowel, duration_s=4
        )
        params = replace(
            sketch, vowel=None
        )  # Static formants: the configured values hold throughout.
        try:
            wav = render_sketch(params, seed=0)
        except SynthesisUnavailable as exc:
            return {"status": "skipped", "reason": f"Synthetic renders skipped: {exc}."}
        with wave.open(io.BytesIO(wav)) as reader:
            samples = np.frombuffer(reader.readframes(reader.getnframes()), dtype="<i2")
            sound = parselmouth.Sound(samples / 32768.0, sampling_frequency=reader.getframerate())
        saved = measure(sound)
        truth = dict(zip(FORMANTS, params.formants_hz[:4], strict=True))
        d_saved, d_true = saved["dispersion_hz"], _compute_formant_dispersion_hz(**truth)
        rows.append(
            {
                "vowel": vowel or "neutral",
                "f0_hz": f0,
                "target_hz": target,
                "pcm16_sha256": hashlib.sha256(wav).hexdigest(),
                "configured_hz": truth,
                "saved": saved,
                "f4_error_hz": None if saved["f4"] is None else saved["f4"] - truth["f4"],
                "d4_error_hz": None if d_saved is None else d_saved - d_true,
            }
        )
    summary = {
        key: _error_stats([row[key] for row in rows]) for key in ("f4_error_hz", "d4_error_hz")
    }
    return {"status": "measured", "rows": rows, "summary": summary}


def female_a_check(results: list[dict]) -> dict[str, object]:
    """Female /a/ F4 against its independent measurement; a missing entry or F4 fails."""
    row = next((r for r in results if r["entry_id"] == FEMALE_A_ENTRY), None)
    f4 = None if row is None else numeric_metric(row["result"], "formants.f4_median")
    allowed = F4_TOLERANCE.allowed_delta(FEMALE_A_F4_HZ)
    return {
        "check": f"{FEMALE_A_ENTRY} F4 within {allowed:.0f} Hz of {FEMALE_A_F4_HZ:.0f} Hz",
        "passed": f4 is not None and abs(f4 - FEMALE_A_F4_HZ) <= allowed,
        "detail": "F4 missing"
        if f4 is None
        else f"F4 {f4:.1f} Hz, off by {f4 - FEMALE_A_F4_HZ:+.1f} Hz",
    }


def acceptance_section() -> dict[str, object]:
    """Sustained-vowel baselines in both corridor legs; female /a/ F4 against its measurement."""
    rows = []
    for corridor in ("off", "on"):
        baseline = latest_blessed_baseline("sustained-vowel", corridor=corridor)
        run_dir = run_suite("sustained-vowel", corridor=corridor)
        verdict = compare_to_baseline(run_dir, baseline, suite_name="sustained-vowel")
        rows.append(
            {
                "check": f"sustained-vowel corridor {corridor} against {baseline}",
                "passed": verdict["passed"],
                "detail": f"{len(verdict['failures'])} failures,"
                f" {len(verdict['warnings'])} warnings",
            }
        )
        if corridor == "on":  # The saved analysis runs the ceiling search.
            rows.append(female_a_check(json.loads((run_dir / "results.json").read_text())))
    rows.append(
        {
            "check": "public-seed and gold-standard baselines",
            "passed": None,
            "detail": "not run here: make bench-smoke and make bench-gold",
        }
    )
    return {"status": "measured", "rows": rows}


def _hz(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def _percent(value: float | None) -> str:
    return "-" if value is None else f"{100 * value:.1f}%"


def _table(header: list[str], rows: list[list[object]]) -> list[str]:
    align = ["---"] + ["---:"] * (len(header) - 1)
    return ["| " + " | ".join(map(str, line)) + " |" for line in (header, align, *rows)] + [""]


def _largest_gap(gaps: dict, key: str) -> str:
    measured = {w: g[key] for w, g in gaps.items() if g[key] is not None}
    worst = max(measured, key=lambda w: abs(measured[w]), default=None)
    return "-" if worst is None else f"{measured[worst]:+.1f} ({worst})"


def _window_tables(section: dict) -> list[str]:
    summary = [
        [window, s["too_short"], s["dispersion_hz"]["n"], s["dispersion_hz"]["missing"]]
        + [f"{_hz(s[k]['median_abs_hz'])} / {_hz(s[k]['max_abs_hz'])}" for k in GAP_KEYS]
        for window, s in section["summary"].items()
    ]
    recordings = [
        [row["recording"], f"{row['duration_s']:.1f}"]
        + [_hz(row["windows"]["full"][key]) for key in ("ceiling_hz", "dispersion_hz")]
        + [_largest_gap(row["gaps"], key) for key in GAP_KEYS]
        for row in section["rows"]
    ]
    gap_columns = [f"{name} median / max abs. gap (Hz)" for name in ("Dispersion", "Ceiling")]
    largest_columns = [f"Largest {name} gap (Hz)" for name in ("dispersion", "ceiling")]
    return _table(
        ["Window", "Too short", "Dispersion gaps", "Dispersion missing", *gap_columns], summary
    ) + _table(
        ["Recording", "Duration (s)", "Ceiling (Hz)", "Dispersion (Hz)", *largest_columns],
        recordings,
    )


def _hillenbrand_table(section: dict) -> list[str]:
    rows = []
    for cohort, stats in section["cohorts"].items():
        for formant in FORMANTS:
            s = stats[formant]
            old, new = s["baseline"], s["candidate"]
            rows.append(
                [
                    f"{cohort} ({stats['tokens']})",
                    formant.upper(),
                    s["labeled"],
                    _hz(old["mae_hz"]),
                    _hz(new["mae_hz"]),
                    f"{s['matched']}: {_hz(s['matched_mae_hz']['baseline'])}"
                    f" / {_hz(s['matched_mae_hz']['candidate'])}",
                    f"{_percent(old['within_tolerance'])} / {_percent(new['within_tolerance'])}",
                    s["better"],
                    s["worse"],
                    s["lost"],
                    s["gained"],
                ]
            )
    note = (
        f"Better or worse: a token's absolute error moved by more than {section['margin_hz']:.0f}"
        " Hz. Shared-token MAE uses the tokens both runs measured; the other MAE and"
        " tolerance columns use each run's own tokens."
    )
    header = [
        "Cohort",
        "Formant",
        "Labeled",
        "Baseline MAE (Hz)",
        "Candidate MAE (Hz)",
        "Shared tokens: MAE baseline / candidate (Hz)",
        "Within tolerance, baseline / candidate",
        "Better",
        "Worse",
        "Lost",
        "Gained",
    ]
    return [note, "", *_table(header, rows)]


def render_markdown(card: dict) -> str:
    lines = ["# Formant ceiling scorecard", ""]
    for name in (*SECTIONS, "hillenbrand"):
        section = card[name]
        lines += [f"## {name}", ""]
        if section["status"] == "skipped":
            lines += [section["reason"], ""]
        elif name == "synthetic":
            keys = ("signed_median_hz", "abs_median_hz", "abs_p90_hz")
            lines += _table(
                [
                    "Error",
                    "n",
                    "Missing",
                    "Signed median (Hz)",
                    "Abs. median (Hz)",
                    "Abs. p90 (Hz)",
                ],
                [
                    [k, s["n"], s["missing"], *(_hz(s[x]) for x in keys)]
                    for k, s in section["summary"].items()
                ],
            )
        elif name == "acceptance":
            result = {True: "pass", False: "FAIL", None: "-"}
            lines += _table(
                ["Check", "Result", "Detail"],
                [[r["check"], result[r["passed"]], r["detail"]] for r in section["rows"]],
            )
        elif name == "hillenbrand":
            lines += _hillenbrand_table(section)
        else:
            lines += _window_tables(section)
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=ARTIFACTS_DIR / "ceiling-scorecard")
    parser.add_argument(
        "--sections",
        default=",".join(SECTIONS),
        help=f"comma-separated subset of {', '.join(SECTIONS)}",
    )
    parser.add_argument("--private-dir", type=Path, help="directory of long private recordings")
    parser.add_argument(
        "--hillenbrand-candidate", type=Path, help="candidate bench-hillenbrand output"
    )
    parser.add_argument(
        "--hillenbrand-baseline", type=Path, help="baseline bench-hillenbrand output"
    )
    parser.add_argument(
        "--margin-hz",
        type=float,
        default=20.0,
        help="per-token error change that counts as better or worse (default 20 Hz)",
    )
    args = parser.parse_args()
    chosen = args.sections.split(",")
    if unknown := set(chosen) - set(SECTIONS):
        parser.error(f"unknown sections: {', '.join(sorted(unknown))}")
    runners = {
        "synthetic": synthetic_section,
        "librispeech": librispeech_section,
        "private": lambda: private_section(args.private_dir),
        "acceptance": acceptance_section,
    }
    card = {
        name: runners[name]()
        if name in chosen
        else {"status": "skipped", "reason": f"Section {name} not selected."}
        for name in SECTIONS
    }
    if args.hillenbrand_candidate and args.hillenbrand_baseline:
        card["hillenbrand"] = {
            "status": "measured",
            **compare_run_dirs(
                args.hillenbrand_candidate, args.hillenbrand_baseline, margin_hz=args.margin_hz
            ),
        }
    else:
        card["hillenbrand"] = {
            "status": "skipped",
            "reason": "Hillenbrand comparison skipped: "
            "pass --hillenbrand-candidate and --hillenbrand-baseline.",
        }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "scorecard.json").write_text(json.dumps(card, indent=2, allow_nan=False) + "\n")
    (args.output / "scorecard.md").write_text(render_markdown(card))
    print(render_markdown(card))
    print(f"Wrote {args.output / 'scorecard.json'} and scorecard.md")


if __name__ == "__main__":
    main()
