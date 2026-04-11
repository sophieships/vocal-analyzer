"""Compare FormantPath (Weenink 2023) vs corridor Burg search on benchmark corpora."""

from __future__ import annotations

import argparse
import logging
import math
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

# Bootstrap imports for standalone execution: repo root and src/ must be on path.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import numpy as np  # noqa: E402
import parselmouth  # noqa: E402
from parselmouth import praat  # noqa: E402

from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST  # noqa: E402
from benchmarks.manifest_sustained_vowel import SUSTAINED_VOWEL_MANIFEST  # noqa: E402
from benchmarks.normalize import normalize_manifest  # noqa: E402
from benchmarks.reporting import (  # noqa: E402
    environment_metadata,
    git_metadata,
    now_utc,
    write_json,
)
from benchmarks.tolerances import METRIC_TOLERANCES  # noqa: E402
from vocal_analyzer.engine.formant_analysis import (  # noqa: E402
    _score_formant_track,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import (  # noqa: E402
    _compute_formant_dispersion_hz,
    _compute_vtl_cm,
)
from vocal_analyzer.engine.pitch import extract_pitch  # noqa: E402

logger = logging.getLogger(__name__)

# FormantPath default parameters (Weenink 2023, Praat 6.3+)
FP_TIME_STEP = 0.005
FP_MAX_N_FORMANTS = 5
FP_MIDDLE_CEILING = 5500.0
FP_CEILING_STEP_SIZE = 0.05
FP_N_STEPS_UP_DOWN = 4
FP_PRE_EMPHASIS_FROM = 50.0
FP_WINDOW_LENGTH = 0.025

FORMANT_METRICS = (
    "f1_median",
    "f2_median",
    "f3_median",
    "f4_median",
    "formant_dispersion_hz",
    "vtl_cm",
)

TOLERANCE_KEYS = {
    "f1_median": "formants.f1_median",
    "f2_median": "formants.f2_median",
    "f3_median": "formants.f3_median",
    "f4_median": "formants.f4_median",
    "formant_dispersion_hz": "formants.formant_dispersion_hz",
    "vtl_cm": "formants.vtl_cm",
}


# ── Data structures ──────────────────────────────────────────────────


@dataclass
class FormantMetrics:
    f1_median: float | None
    f2_median: float | None
    f3_median: float | None
    f4_median: float | None
    formant_dispersion_hz: float | None
    vtl_cm: float | None
    formant_ceiling_hz: float | None
    roughness: float
    runtime_ms: float


@dataclass
class MetricDrift:
    absolute: float | None
    relative: float | None
    allowed: float | None
    within_tolerance: bool | None


@dataclass
class EntryComparison:
    entry_id: str
    suite: str
    num_voiced_frames: int
    corridor: FormantMetrics
    formantpath: FormantMetrics
    drift: dict[str, MetricDrift]


@dataclass
class SuiteResult:
    suite: str
    entry_count: int
    rows: list[dict]
    failures: list[dict]
    summary: dict


# ── Formant extraction helpers ───────────────────────────────────────


def extract_medians_at_voiced_times(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> tuple[float | None, float | None, float | None, float | None]:
    """Extract F1-F4 medians from a Formant object at voiced times."""
    results: list[float | None] = []
    for fi in (1, 2, 3, 4):
        values = [formant.get_value_at_time(fi, float(t)) for t in voiced_times]
        finite = [v for v in values if not math.isnan(v)]
        if finite:
            results.append(round(float(np.median(finite)), 1))
        else:
            results.append(None)
    return results[0], results[1], results[2], results[3]


def build_formant_metrics(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
    *,
    ceiling_hz: float | None,
    runtime_ms: float,
) -> FormantMetrics:
    """Compute all formant metrics from a Formant object."""
    f1, f2, f3, f4 = extract_medians_at_voiced_times(formant, voiced_times)
    dispersion = _compute_formant_dispersion_hz(f1=f1, f2=f2, f3=f3, f4=f4)
    vtl = _compute_vtl_cm(dispersion)
    roughness = _score_formant_track(formant, voiced_times)
    return FormantMetrics(
        f1_median=f1,
        f2_median=f2,
        f3_median=f3,
        f4_median=f4,
        formant_dispersion_hz=dispersion,
        vtl_cm=vtl,
        formant_ceiling_hz=ceiling_hz,
        roughness=roughness,
        runtime_ms=runtime_ms,
    )


def run_formantpath(
    sound: parselmouth.Sound,
) -> parselmouth.Formant:
    """Run FormantPath (Weenink 2023) and return the optimal Formant object."""
    formant_path = praat.call(
        sound,
        "To FormantPath (burg)",
        FP_TIME_STEP,           # time_step (s)
        FP_MAX_N_FORMANTS,      # max_n_formants
        FP_MIDDLE_CEILING,      # middle_ceiling (Hz)
        FP_WINDOW_LENGTH,       # window_length (s)
        FP_PRE_EMPHASIS_FROM,   # pre_emphasis_from (Hz)
        FP_CEILING_STEP_SIZE,   # ceiling_step_size (log scale)
        FP_N_STEPS_UP_DOWN,     # n_steps_up_down
    )
    return praat.call(formant_path, "Extract Formant")


# ── Drift computation ────────────────────────────────────────────────


def compute_drift(corridor: FormantMetrics, fp: FormantMetrics) -> dict[str, MetricDrift]:
    """Compute per-metric drift between corridor and FormantPath."""
    drifts: dict[str, MetricDrift] = {}
    for metric in FORMANT_METRICS:
        c_val = getattr(corridor, metric)
        fp_val = getattr(fp, metric)
        if c_val is None or fp_val is None:
            drifts[metric] = MetricDrift(
                absolute=None, relative=None, allowed=None, within_tolerance=None,
            )
            continue

        abs_drift = abs(fp_val - c_val)
        rel_drift = abs_drift / abs(c_val) if c_val != 0 else None

        tol_key = TOLERANCE_KEYS.get(metric)
        tol = METRIC_TOLERANCES.get(tol_key) if tol_key else None
        if tol is not None:
            allowed = tol.allowed_delta(c_val)
            within = abs_drift <= allowed
        else:
            allowed = None
            within = None

        drifts[metric] = MetricDrift(
            absolute=round(abs_drift, 2),
            relative=round(rel_drift, 4) if rel_drift is not None else None,
            allowed=round(allowed, 2) if allowed is not None else None,
            within_tolerance=within,
        )
    return drifts


# ── Per-entry comparison ─────────────────────────────────────────────


def compare_entry(
    entry_id: str,
    suite: str,
    audio_path: str,
) -> EntryComparison | None:
    """Run corridor + FormantPath on one audio file and return comparison.

    Returns None if the entry cannot be analyzed (too few voiced frames, etc.).
    """
    sound = parselmouth.Sound(audio_path)
    _pitch_result, voiced_info = extract_pitch(sound)

    if len(voiced_info.voiced_times) < 2:
        logger.warning(
            "Skipping %s: only %d voiced frames.",
            entry_id, len(voiced_info.voiced_times),
        )
        return None

    # Corridor search
    t0 = time.perf_counter()
    corridor_analysis = prepare_formant_analysis(
        sound, optimize_ceiling=True, voiced_times=voiced_info.voiced_times,
    )
    corridor_metrics = build_formant_metrics(
        corridor_analysis.formant,
        voiced_info.voiced_times,
        ceiling_hz=corridor_analysis.formant_ceiling_hz,
        runtime_ms=(time.perf_counter() - t0) * 1000,
    )

    # FormantPath
    t0 = time.perf_counter()
    fp_formant = run_formantpath(sound)
    fp_metrics = build_formant_metrics(
        fp_formant,
        voiced_info.voiced_times,
        ceiling_hz=None,  # FormantPath doesn't expose winning ceiling
        runtime_ms=(time.perf_counter() - t0) * 1000,
    )

    return EntryComparison(
        entry_id=entry_id,
        suite=suite,
        num_voiced_frames=len(voiced_info.voiced_times),
        corridor=corridor_metrics,
        formantpath=fp_metrics,
        drift=compute_drift(corridor_metrics, fp_metrics),
    )


# ── Summary statistics ───────────────────────────────────────────────


def compute_summary(
    comparisons: list[EntryComparison],
    failed_count: int,
    suite: str,
) -> dict:
    """Aggregate per-entry comparisons into summary statistics."""
    if not comparisons:
        return {
            "suite": suite,
            "total_entries": failed_count,
            "successful_entries": 0,
            "failed_entries": failed_count,
            "drift_stats": {},
            "tolerance_exceedances": {},
            "roughness": {},
            "runtime": {},
        }

    # Per-metric drift stats
    drift_stats: dict[str, dict] = {}
    tolerance_exceedances: dict[str, int] = {}

    for metric in FORMANT_METRICS:
        abs_drifts = [
            c.drift[metric].absolute
            for c in comparisons
            if c.drift[metric].absolute is not None
        ]
        exceeds = sum(
            1 for c in comparisons
            if c.drift[metric].within_tolerance is False
        )

        if abs_drifts:
            drift_stats[metric] = {
                "mean": round(float(np.mean(abs_drifts)), 2),
                "median": round(float(np.median(abs_drifts)), 2),
                "max": round(float(max(abs_drifts)), 2),
                "count": len(abs_drifts),
            }
        else:
            drift_stats[metric] = {"mean": None, "median": None, "max": None, "count": 0}
        tolerance_exceedances[metric] = exceeds

    # Roughness comparison
    fp_smoother = sum(
        1 for c in comparisons if c.formantpath.roughness < c.corridor.roughness
    )
    corridor_smoother = sum(
        1 for c in comparisons if c.corridor.roughness < c.formantpath.roughness
    )

    return {
        "suite": suite,
        "total_entries": len(comparisons) + failed_count,
        "successful_entries": len(comparisons),
        "failed_entries": failed_count,
        "drift_stats": drift_stats,
        "tolerance_exceedances": tolerance_exceedances,
        "roughness": {
            "formantpath_smoother_count": fp_smoother,
            "corridor_smoother_count": corridor_smoother,
            "tied_count": len(comparisons) - fp_smoother - corridor_smoother,
            "mean_corridor": round(
                float(np.mean([c.corridor.roughness for c in comparisons])), 1,
            ),
            "mean_formantpath": round(
                float(np.mean([c.formantpath.roughness for c in comparisons])), 1,
            ),
        },
        "runtime": {
            "mean_corridor_ms": round(
                float(np.mean([c.corridor.runtime_ms for c in comparisons])), 1,
            ),
            "mean_formantpath_ms": round(
                float(np.mean([c.formantpath.runtime_ms for c in comparisons])), 1,
            ),
        },
    }


# ── Report writers ───────────────────────────────────────────────────


def _serialize_comparison(c: EntryComparison) -> dict:
    """Serialize one EntryComparison to a JSON-friendly dict."""
    return {
        "entry_id": c.entry_id,
        "suite": c.suite,
        "num_voiced_frames": c.num_voiced_frames,
        "corridor": asdict(c.corridor),
        "formantpath": asdict(c.formantpath),
        "drift": {k: asdict(v) for k, v in c.drift.items()},
    }


def write_json_report(
    suite_results: list[SuiteResult],
    output_path: Path,
) -> None:
    """Write structured JSON report."""
    payload = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "parameters": {
            "corridor": {"optimize_ceiling": True, "max_number_of_formants": 5},
            "formantpath": {
                "time_step_s": FP_TIME_STEP,
                "max_n_formants": FP_MAX_N_FORMANTS,
                "middle_ceiling_hz": FP_MIDDLE_CEILING,
                "window_length_s": FP_WINDOW_LENGTH,
                "ceiling_step_size": FP_CEILING_STEP_SIZE,
                "n_steps_up_down": FP_N_STEPS_UP_DOWN,
                "pre_emphasis_from_hz": FP_PRE_EMPHASIS_FROM,
            },
        },
        "suites": [
            {
                "suite": sr.suite,
                "entry_count": sr.entry_count,
                "rows": sr.rows,
                "failures": sr.failures,
                "summary": sr.summary,
            }
            for sr in suite_results
        ],
    }
    write_json(output_path, payload)


def write_markdown_report(
    suite_results: list[SuiteResult],
    output_path: Path,
) -> None:
    """Write human-readable markdown summary."""
    lines: list[str] = []
    lines.append("# FormantPath Evaluation Spike\n")
    lines.append(f"Generated: {now_utc().isoformat()}\n")

    for sr in suite_results:
        s = sr.summary
        lines.append(f"\n## Suite: {sr.suite}\n")
        lines.append(f"- Entries attempted: {s.get('total_entries', 0)}")
        lines.append(f"- Successful: {s.get('successful_entries', 0)}")
        lines.append(f"- Failed: {s.get('failed_entries', 0)}\n")

        # Drift summary table
        drift_stats = s.get("drift_stats", {})
        tol_exc = s.get("tolerance_exceedances", {})
        lines.append("### Drift Summary\n")
        lines.append("| Metric | Mean | Median | Max | Exceeds Tolerance |")
        lines.append("|--------|------|--------|-----|-------------------|")
        for metric in FORMANT_METRICS:
            ds = drift_stats.get(metric, {})
            mean = f"{ds['mean']:.1f}" if ds.get("mean") is not None else "N/A"
            median = f"{ds['median']:.1f}" if ds.get("median") is not None else "N/A"
            mx = f"{ds['max']:.1f}" if ds.get("max") is not None else "N/A"
            exc = tol_exc.get(metric, 0)
            lines.append(f"| {metric} | {mean} | {median} | {mx} | {exc} |")

        # Roughness comparison
        rough = s.get("roughness", {})
        lines.append("\n### Roughness Comparison\n")
        fp_ct = rough.get("formantpath_smoother_count", 0)
        lines.append(f"- FormantPath smoother: {fp_ct} entries")
        lines.append(f"- Corridor smoother: {rough.get('corridor_smoother_count', 0)} entries")
        lines.append(f"- Tied: {rough.get('tied_count', 0)} entries")
        lines.append(f"- Mean corridor roughness: {rough.get('mean_corridor', 'N/A')}")
        lines.append(f"- Mean FormantPath roughness: {rough.get('mean_formantpath', 'N/A')}")

        # Runtime
        rt = s.get("runtime", {})
        lines.append("\n### Runtime\n")
        corr_ms = rt.get("mean_corridor_ms")
        fp_ms = rt.get("mean_formantpath_ms")
        lines.append(f"- Mean corridor: {f'{corr_ms:.1f}' if corr_ms is not None else 'N/A'} ms")
        lines.append(f"- Mean FormantPath: {f'{fp_ms:.1f}' if fp_ms is not None else 'N/A'} ms")

        # Per-entry table
        if sr.rows:
            lines.append("\n### Per-Entry Drift\n")
            lines.append("| Entry | F1 | F2 | F3 | Disp | Roughness Δ |")
            lines.append("|-------|-----|-----|-----|------|-------------|")
            for row in sr.rows:
                eid = row["entry_id"]
                d = row.get("drift", {})
                f1 = d.get("f1_median", {}).get("absolute", "N/A")
                f2 = d.get("f2_median", {}).get("absolute", "N/A")
                f3 = d.get("f3_median", {}).get("absolute", "N/A")
                disp = d.get("formant_dispersion_hz", {}).get("absolute", "N/A")
                r_corr = row.get("corridor", {}).get("roughness", 0)
                r_fp = row.get("formantpath", {}).get("roughness", 0)
                r_delta = round(r_fp - r_corr, 0) if r_corr and r_fp else "N/A"
                lines.append(f"| {eid} | {f1} | {f2} | {f3} | {disp} | {r_delta} |")

    # Go/no-go recommendation
    lines.append("\n## Recommendation\n")
    total_exc = sum(
        sr.summary.get("tolerance_exceedances", {}).get(m, 0)
        for sr in suite_results
        for m in ("f1_median", "f2_median", "f3_median", "formant_dispersion_hz")
    )
    total_entries = sum(sr.summary.get("successful_entries", 0) for sr in suite_results)
    total_fp_smoother = sum(
        sr.summary.get("roughness", {}).get("formantpath_smoother_count", 0)
        for sr in suite_results
    )

    if total_entries == 0:
        lines.append("**No data** — all entries failed.\n")
    elif total_exc == 0 and total_fp_smoother > total_entries // 2:
        lines.append(
            f"**Go**: FormantPath stays within tolerance on all {total_entries} entries "
            f"and is smoother on {total_fp_smoother}/{total_entries}.\n"
        )
    elif total_exc > total_entries // 4:
        lines.append(
            f"**No-go**: {total_exc} tolerance exceedances across "
            f"{total_entries} entries — drift is too large.\n"
        )
    else:
        lines.append(
            f"**Needs review**: {total_exc} tolerance exceedances across "
            f"{total_entries} entries, FormantPath smoother on "
            f"{total_fp_smoother}/{total_entries}.\n"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n")


# ── Suite runner ─────────────────────────────────────────────────────


def _manifests_for_suite(suite: str) -> list[tuple[str, object]]:
    if suite == "public-seed":
        return [("public-seed", PUBLIC_SEED_MANIFEST)]
    if suite == "sustained-vowel":
        return [("sustained-vowel", SUSTAINED_VOWEL_MANIFEST)]
    return [
        ("public-seed", PUBLIC_SEED_MANIFEST),
        ("sustained-vowel", SUSTAINED_VOWEL_MANIFEST),
    ]


def run_evaluation(suite: str, output_dir: Path) -> None:
    """Run the full evaluation for one or all suites."""
    suite_results: list[SuiteResult] = []

    for suite_name, manifest in _manifests_for_suite(suite):
        print(f"Normalizing {suite_name} corpus...")
        normalized = normalize_manifest(manifest)

        comparisons: list[EntryComparison] = []
        failures: list[dict] = []

        for entry in manifest.entries:
            audio_path = normalized[entry.entry_id]
            print(f"  [{suite_name}] {entry.entry_id}...", end=" ", flush=True)
            try:
                result = compare_entry(entry.entry_id, suite_name, audio_path)
                if result is not None:
                    comparisons.append(result)
                    print("ok")
                else:
                    failures.append({
                        "entry_id": entry.entry_id,
                        "suite": suite_name,
                        "reason": "too few voiced frames",
                    })
                    print("skipped (few voiced frames)")
            except Exception as exc:
                failures.append({
                    "entry_id": entry.entry_id,
                    "suite": suite_name,
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                })
                print(f"FAILED: {exc}")

        summary = compute_summary(comparisons, len(failures), suite_name)
        rows = [_serialize_comparison(c) for c in comparisons]
        suite_results.append(SuiteResult(
            suite=suite_name,
            entry_count=len(manifest.entries),
            rows=rows,
            failures=failures,
            summary=summary,
        ))

    output_dir.mkdir(parents=True, exist_ok=True)
    write_json_report(suite_results, output_dir / "formantpath_results.json")
    write_markdown_report(suite_results, output_dir / "formantpath_summary.md")
    print(f"\nResults written to {output_dir}/")


# ── CLI ──────────────────────────────────────────────────────────────


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(
        description="Compare FormantPath vs corridor search on benchmark audio.",
    )
    parser.add_argument(
        "--suite",
        choices=["public-seed", "sustained-vowel", "all"],
        default="all",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("spikes"),
    )
    args = parser.parse_args()

    try:
        run_evaluation(args.suite, args.output_dir)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
