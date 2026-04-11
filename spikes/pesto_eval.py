"""Compare PESTO v2 neural pitch tracking against Praat AC (De Looze-Hirst)."""

from __future__ import annotations

import argparse
import contextlib
import importlib.metadata
import logging
import sys
import time
from dataclasses import dataclass
from pathlib import Path

# Bootstrap imports for standalone execution.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "src"))
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import numpy as np  # noqa: E402
import parselmouth  # noqa: E402
import torch  # noqa: E402

try:
    import pesto
except ImportError:
    pesto = None  # type: ignore[assignment]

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
from vocal_analyzer.engine.pitch import (  # noqa: E402
    _std_dev_semitones,
    extract_pitch,
)

logger = logging.getLogger(__name__)

CONFIDENCE_THRESHOLDS = (0.3, 0.5, 0.7)
PESTO_STEP_SIZE_MS = 10.0

PITCH_METRICS = (
    "mean", "median", "min", "max", "std_dev",
    "std_dev_semitones", "range", "percentage_voiced",
)

TOLERANCE_KEYS = {
    "mean": "pitch.mean",
    "median": "pitch.median",
    "min": "pitch.min",
    "max": "pitch.max",
    "std_dev": "pitch.std_dev",
    "std_dev_semitones": "pitch.std_dev_semitones",
    "range": "pitch.range",
    "percentage_voiced": "pitch.percentage_voiced",
}


# ── Data structures ──────────────────────────────────────────────────


@dataclass
class PestoCandidate:
    threshold: float
    mean: float
    median: float
    min_hz: float
    max_hz: float
    std_dev: float
    range_hz: float
    percentage_voiced: float
    std_dev_semitones: float | None
    min_p5_hz: float | None
    voiced_count: int
    total_frames: int


@dataclass
class EntryResult:
    entry_id: str
    suite: str
    audio_path: str
    praat: dict
    praat_runtime_ms: float
    pesto_runtime_ms: float
    candidates: dict[str, dict]  # threshold -> candidate stats + drift
    agreement: dict | None  # per-frame agreement at best threshold


# ── PESTO stat derivation ────────────────────────────────────────────


def derive_pesto_stats(
    pitch_hz: np.ndarray,
    confidence: np.ndarray,
    total_frames: int,
    threshold: float,
) -> PestoCandidate:
    """Derive PitchResult-equivalent stats from PESTO per-frame output."""
    voiced_mask = (pitch_hz > 0) & (confidence >= threshold)
    voiced = pitch_hz[voiced_mask]

    if len(voiced) == 0:
        return PestoCandidate(
            threshold=threshold,
            mean=0.0, median=0.0, min_hz=0.0, max_hz=0.0,
            std_dev=0.0, range_hz=0.0, percentage_voiced=0.0,
            std_dev_semitones=None, min_p5_hz=None,
            voiced_count=0, total_frames=total_frames,
        )

    mean = float(np.mean(voiced))
    median = float(np.median(voiced))
    min_hz = float(np.min(voiced))
    max_hz = float(np.max(voiced))
    std_dev = float(np.std(voiced)) if len(voiced) > 1 else 0.0
    range_hz = max_hz - min_hz
    pct_voiced = len(voiced) / total_frames if total_frames > 0 else 0.0

    st_dev = None
    if len(voiced) > 1 and median > 0:
        st_dev = float(_std_dev_semitones(voiced))

    p5 = float(np.percentile(voiced, 5)) if len(voiced) >= 20 else None

    return PestoCandidate(
        threshold=threshold,
        mean=round(mean, 2),
        median=round(median, 2),
        min_hz=round(min_hz, 2),
        max_hz=round(max_hz, 2),
        std_dev=round(std_dev, 2),
        range_hz=round(range_hz, 2),
        percentage_voiced=round(pct_voiced, 4),
        std_dev_semitones=round(st_dev, 2) if st_dev is not None else None,
        min_p5_hz=round(p5, 2) if p5 is not None else None,
        voiced_count=len(voiced),
        total_frames=total_frames,
    )


def candidate_to_comparable(c: PestoCandidate) -> dict:
    """Convert candidate to dict with keys matching PitchResult for drift."""
    return {
        "mean": c.mean,
        "median": c.median,
        "min": c.min_hz,
        "max": c.max_hz,
        "std_dev": c.std_dev,
        "std_dev_semitones": c.std_dev_semitones,
        "range": c.range_hz,
        "percentage_voiced": c.percentage_voiced,
        "min_p5_hz": c.min_p5_hz,
    }


# ── Drift computation ────────────────────────────────────────────────


def compute_drift(praat_stats: dict, pesto_stats: dict) -> dict:
    """Compute per-metric drift and tolerance checks."""
    drifts: dict[str, dict] = {}
    for metric in PITCH_METRICS:
        p_val = praat_stats.get(metric)
        pe_val = pesto_stats.get(metric)
        if p_val is None or pe_val is None:
            drifts[metric] = {
                "absolute": None, "relative": None,
                "allowed": None, "within_tolerance": None,
            }
            continue

        abs_drift = abs(pe_val - p_val)
        rel_drift = abs_drift / abs(p_val) if p_val != 0 else None

        tol_key = TOLERANCE_KEYS.get(metric)
        tol = METRIC_TOLERANCES.get(tol_key) if tol_key else None
        if tol is not None:
            allowed = tol.allowed_delta(p_val)
            within = abs_drift <= allowed
        else:
            allowed = None
            within = None

        drifts[metric] = {
            "absolute": round(abs_drift, 4),
            "relative": round(rel_drift, 4) if rel_drift is not None else None,
            "allowed": round(allowed, 4) if allowed is not None else None,
            "within_tolerance": within,
        }
    return drifts


# ── Per-frame agreement ──────────────────────────────────────────────


def compute_agreement(
    sound: parselmouth.Sound,
    praat_result: dict,
    pesto_timestamps_ms: np.ndarray,
    pesto_pitch_hz: np.ndarray,
    pesto_confidence: np.ndarray,
    threshold: float,
) -> dict | None:
    """Compute per-frame F0 agreement between Praat and PESTO."""
    floor = praat_result.get("effective_floor_hz") or 75.0
    ceiling = praat_result.get("effective_ceiling_hz") or 600.0

    pitch_obj = sound.to_pitch_ac(
        pitch_floor=floor, pitch_ceiling=ceiling, very_accurate=True,
    )

    # Build Praat frame series
    n_frames = pitch_obj.n_frames
    praat_times_s = np.array([pitch_obj.get_time_from_frame_number(i + 1) for i in range(n_frames)])
    praat_f0 = np.array([pitch_obj.get_value_in_frame(i + 1) for i in range(n_frames)])
    praat_voiced = ~np.isnan(praat_f0)

    # PESTO voiced mask
    pesto_times_s = pesto_timestamps_ms / 1000.0
    pesto_voiced = (pesto_pitch_hz > 0) & (pesto_confidence >= threshold)

    if not np.any(praat_voiced) or not np.any(pesto_voiced):
        return None

    # Nearest-neighbor alignment: for each PESTO frame, find closest Praat frame
    aligned_count = 0
    within_semitone = 0

    for i in range(len(pesto_times_s)):
        if not pesto_voiced[i]:
            continue
        idx = int(np.argmin(np.abs(praat_times_s - pesto_times_s[i])))
        if not praat_voiced[idx]:
            continue
        aligned_count += 1
        semitone_delta = abs(12.0 * np.log2(pesto_pitch_hz[i] / praat_f0[idx]))
        if semitone_delta <= 1.0:
            within_semitone += 1

    if aligned_count == 0:
        return None

    return {
        "aligned_voiced_frames": aligned_count,
        "within_1_semitone": within_semitone,
        "agreement_pct": round(within_semitone / aligned_count * 100, 1),
    }


# ── Threshold selection ──────────────────────────────────────────────


def select_best_threshold(
    all_entries: list[EntryResult],
) -> float:
    """Select the run-level threshold with fewest tolerance exceedances."""
    scores: dict[float, tuple[int, float]] = {}

    for thr in CONFIDENCE_THRESHOLDS:
        thr_str = str(thr)
        total_exc = 0
        total_voiced_drift = 0.0
        count = 0
        for entry in all_entries:
            cand = entry.candidates.get(thr_str)
            if cand is None:
                continue
            drifts = cand.get("drift", {})
            for m in PITCH_METRICS:
                if drifts.get(m, {}).get("within_tolerance") is False:
                    total_exc += 1
            vd = drifts.get("percentage_voiced", {}).get("absolute")
            if vd is not None:
                total_voiced_drift += vd
                count += 1

        mean_vd = total_voiced_drift / count if count > 0 else 0.0
        scores[thr] = (total_exc, mean_vd)

    return min(scores, key=lambda t: scores[t])


# ── Per-entry comparison ─────────────────────────────────────────────


def compare_entry(
    entry_id: str,
    suite: str,
    audio_path: str,
) -> EntryResult | None:
    """Run Praat + PESTO on one audio file."""
    sound = parselmouth.Sound(audio_path)

    # Praat baseline
    t0 = time.perf_counter()
    praat_result, _voiced_info = extract_pitch(sound)
    praat_ms = (time.perf_counter() - t0) * 1000

    praat_dict = praat_result.to_dict()

    # PESTO
    audio = torch.from_numpy(sound.values.flatten().astype(np.float32))
    sr = int(sound.sampling_frequency)

    t0 = time.perf_counter()
    timestamps, pitch_hz, confidence, _activations = pesto.predict(
        audio, sr, step_size=PESTO_STEP_SIZE_MS,
    )
    pesto_ms = (time.perf_counter() - t0) * 1000

    timestamps = np.asarray(timestamps, dtype=np.float64)
    pitch_hz = np.asarray(pitch_hz, dtype=np.float64)
    confidence = np.asarray(confidence, dtype=np.float64)
    total_frames = len(pitch_hz)

    # Evaluate all thresholds
    candidates: dict[str, dict] = {}
    for thr in CONFIDENCE_THRESHOLDS:
        cand = derive_pesto_stats(pitch_hz, confidence, total_frames, thr)
        cand_dict = candidate_to_comparable(cand)
        drift = compute_drift(praat_dict, cand_dict)
        candidates[str(thr)] = {
            "stats": cand_dict,
            "voiced_count": cand.voiced_count,
            "total_frames": cand.total_frames,
            "drift": drift,
        }

    return EntryResult(
        entry_id=entry_id,
        suite=suite,
        audio_path=audio_path,
        praat=praat_dict,
        praat_runtime_ms=round(praat_ms, 1),
        pesto_runtime_ms=round(pesto_ms, 1),
        candidates=candidates,
        agreement=None,  # filled after threshold selection
    )


# ── Summary statistics ───────────────────────────────────────────────


def compute_summary(
    entries: list[EntryResult],
    threshold: float,
    suite: str,
) -> dict:
    """Aggregate per-entry results at the selected threshold."""
    thr_str = str(threshold)
    drift_lists: dict[str, list[float]] = {m: [] for m in PITCH_METRICS}
    exc_counts: dict[str, int] = {m: 0 for m in PITCH_METRICS}
    runtime_ratios: list[float] = []
    agreements: list[float] = []

    for entry in entries:
        cand = entry.candidates.get(thr_str)
        if cand is None:
            continue
        drifts = cand.get("drift", {})
        for m in PITCH_METRICS:
            d = drifts.get(m, {})
            if d.get("absolute") is not None:
                drift_lists[m].append(d["absolute"])
            if d.get("within_tolerance") is False:
                exc_counts[m] += 1

        if entry.praat_runtime_ms > 0:
            runtime_ratios.append(entry.pesto_runtime_ms / entry.praat_runtime_ms)

        if entry.agreement is not None:
            agreements.append(entry.agreement["agreement_pct"])

    def _stats(vals: list[float]) -> dict:
        if not vals:
            return {"mean": None, "median": None, "max": None}
        return {
            "mean": round(float(np.mean(vals)), 4),
            "median": round(float(np.median(vals)), 4),
            "max": round(float(max(vals)), 4),
        }

    return {
        "suite": suite,
        "total_entries": len(entries),
        "selected_threshold": threshold,
        "drift_stats": {m: _stats(drift_lists[m]) for m in PITCH_METRICS},
        "tolerance_exceedances": exc_counts,
        "runtime_ratio": _stats(runtime_ratios),
        "agreement": _stats(agreements),
    }


# ── Dependency analysis ──────────────────────────────────────────────


def collect_dependency_analysis() -> dict:
    """Measure installed package sizes for key dependencies."""
    result: dict[str, dict] = {}
    for pkg in ("pesto-pitch", "torch", "torchaudio", "onnxruntime"):
        try:
            dist = importlib.metadata.distribution(pkg)
            version = dist.metadata["Version"]
            files = dist.files or []
            total_bytes = 0
            for f in files:
                with contextlib.suppress(OSError, TypeError):
                    total_bytes += f.locate().stat().st_size
            result[pkg] = {
                "version": version,
                "installed_size_mb": round(total_bytes / (1024 * 1024), 1),
            }
        except importlib.metadata.PackageNotFoundError:
            result[pkg] = {"version": None, "installed_size_mb": None}
    return result


# ── Report writers ───────────────────────────────────────────────────


def write_json_report(
    entries: list[EntryResult],
    summaries: list[dict],
    threshold: float,
    output_path: Path,
) -> None:
    """Write structured JSON report."""
    payload = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "pesto_version": _pkg_version("pesto-pitch"),
        "torch_version": _pkg_version("torch"),
        "parameters": {
            "step_size_ms": PESTO_STEP_SIZE_MS,
            "thresholds_tested": list(CONFIDENCE_THRESHOLDS),
            "selected_threshold": threshold,
        },
        "suites": summaries,
        "entries": [_serialize_entry(e) for e in entries],
        "dependency_analysis": collect_dependency_analysis(),
    }
    write_json(output_path, payload)


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _serialize_entry(e: EntryResult) -> dict:
    return {
        "entry_id": e.entry_id,
        "suite": e.suite,
        "praat": {
            k: v for k, v in e.praat.items()
            if k not in ("effective_floor_hz", "effective_ceiling_hz")
        },
        "praat_runtime_ms": e.praat_runtime_ms,
        "pesto_runtime_ms": e.pesto_runtime_ms,
        "candidates": e.candidates,
        "agreement": e.agreement,
    }


def write_markdown_report(
    entries: list[EntryResult],
    summaries: list[dict],
    threshold: float,
    output_path: Path,
) -> None:
    """Write human-readable markdown summary."""
    lines: list[str] = []
    lines.append("# PESTO Pitch Evaluation Spike\n")
    lines.append(f"Generated: {now_utc().isoformat()}")
    lines.append(f"Selected threshold: {threshold}")
    pv = _pkg_version("pesto-pitch")
    tv = _pkg_version("torch")
    lines.append(f"PESTO version: {pv}, torch version: {tv}\n")

    for s in summaries:
        lines.append(f"\n## Suite: {s['suite']}\n")
        lines.append(f"- Entries: {s['total_entries']}\n")

        ds = s.get("drift_stats", {})
        exc = s.get("tolerance_exceedances", {})
        lines.append("### Drift Summary\n")
        lines.append("| Metric | Mean | Median | Max | Exceeds |")
        lines.append("|--------|------|--------|-----|---------|")
        for m in PITCH_METRICS:
            d = ds.get(m, {})
            mean = f"{d['mean']:.3f}" if d.get("mean") is not None else "N/A"
            med = f"{d['median']:.3f}" if d.get("median") is not None else "N/A"
            mx = f"{d['max']:.3f}" if d.get("max") is not None else "N/A"
            lines.append(f"| {m} | {mean} | {med} | {mx} | {exc.get(m, 0)} |")

        rt = s.get("runtime_ratio", {})
        lines.append("\n### Runtime\n")
        lines.append(f"- Mean PESTO/Praat ratio: {rt.get('mean', 'N/A')}")

        ag = s.get("agreement", {})
        lines.append("\n### Per-Frame Agreement\n")
        ag_mean = ag.get("mean")
        ag_str = f"{ag_mean:.1f}%" if ag_mean is not None else "N/A"
        lines.append(f"- Mean agreement (within 1 semitone): {ag_str}")

    # Dependency analysis
    lines.append("\n## Dependency Analysis\n")
    deps = collect_dependency_analysis()
    for pkg, info in deps.items():
        v = info.get("version") or "not installed"
        sz = info.get("installed_size_mb")
        sz_str = f"{sz} MB" if sz is not None else "N/A"
        lines.append(f"- **{pkg}**: {v} ({sz_str})")

    # Recommendation
    lines.append("\n## Recommendation\n")
    total_exc = sum(
        s.get("tolerance_exceedances", {}).get(m, 0)
        for s in summaries
        for m in ("mean", "median", "std_dev")
    )
    total_entries = sum(s.get("total_entries", 0) for s in summaries)
    mean_agreements = [
        s.get("agreement", {}).get("mean")
        for s in summaries
        if s.get("agreement", {}).get("mean") is not None
    ]
    avg_agreement = (
        np.mean(mean_agreements) if mean_agreements else None
    )

    if total_entries == 0:
        lines.append("**No data** — all entries failed.\n")
    elif total_exc == 0 and avg_agreement is not None and avg_agreement > 90:
        lines.append(
            f"**Swap candidate**: PESTO stays within tolerance "
            f"with {avg_agreement:.1f}% frame agreement.\n"
        )
    elif total_exc <= 3 and avg_agreement is not None and avg_agreement > 80:
        lines.append(
            f"**Opt-in candidate**: {total_exc} tolerance "
            f"exceedances, {avg_agreement:.1f}% agreement. "
            f"Consider `--pitch-tracker=neural` flag.\n"
        )
    else:
        lines.append(
            f"**Reject for now**: {total_exc} tolerance exceedances "
            f"across {total_entries} entries.\n"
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
    """Run the full PESTO evaluation."""
    all_entries: list[EntryResult] = []

    # Warm-up call to avoid cold-start skew
    _warmup = torch.from_numpy(
        np.sin(np.linspace(0, 1, 44100)).astype(np.float32),
    )
    pesto.predict(_warmup, 44100, step_size=PESTO_STEP_SIZE_MS)

    for suite_name, manifest in _manifests_for_suite(suite):
        print(f"Normalizing {suite_name} corpus...")
        normalized = normalize_manifest(manifest)

        for entry in manifest.entries:
            audio_path = normalized[entry.entry_id]
            print(f"  [{suite_name}] {entry.entry_id}...", end=" ", flush=True)
            try:
                result = compare_entry(entry.entry_id, suite_name, audio_path)
                if result is not None:
                    all_entries.append(result)
                    print("ok")
                else:
                    print("skipped")
            except Exception as exc:
                print(f"FAILED: {exc}")

    # Select best threshold across all entries
    threshold = select_best_threshold(all_entries)
    print(f"\nSelected threshold: {threshold}")

    # Compute per-frame agreement at selected threshold for each entry
    print("Computing per-frame agreement...")
    for entry in all_entries:
        try:
            sound = parselmouth.Sound(entry.audio_path)
            audio = torch.from_numpy(
                sound.values.flatten().astype(np.float32),
            )
            sr = int(sound.sampling_frequency)
            timestamps, pitch_hz, confidence, _ = pesto.predict(
                audio, sr, step_size=PESTO_STEP_SIZE_MS,
            )
            entry.agreement = compute_agreement(
                sound, entry.praat,
                np.asarray(timestamps, dtype=np.float64),
                np.asarray(pitch_hz, dtype=np.float64),
                np.asarray(confidence, dtype=np.float64),
                threshold,
            )
        except Exception as exc:
            logger.warning("Agreement failed for %s: %s", entry.entry_id, exc)

    # Compute summaries per suite
    summaries = []
    for suite_name, _ in _manifests_for_suite(suite):
        suite_entries = [e for e in all_entries if e.suite == suite_name]
        if suite_entries:
            summaries.append(compute_summary(suite_entries, threshold, suite_name))

    output_dir.mkdir(parents=True, exist_ok=True)
    write_json_report(all_entries, summaries, threshold, output_dir / "pesto_results.json")
    write_markdown_report(all_entries, summaries, threshold, output_dir / "pesto_summary.md")
    print(f"Results written to {output_dir}/")


# ── CLI ──────────────────────────────────────────────────────────────


def main() -> None:
    if pesto is None:
        sys.exit(
            "pesto-pitch is not installed. Install with:\n"
            "  uv add --dev pesto-pitch\n"
            "Then retry: uv run python spikes/pesto_eval.py"
        )

    logging.basicConfig(level=logging.WARNING)
    parser = argparse.ArgumentParser(
        description="Compare PESTO v2 vs Praat AC on benchmark audio.",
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
