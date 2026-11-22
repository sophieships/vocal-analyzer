"""Measure how far each displayed metric moves between recordings of an unchanged voice.

For every stratum in ``benchmarks.no_change_strata`` and every displayed metric, the run
reports the standard error of measurement (SEM), the minimal detectable change (MDC95),
paired differences and the between-speaker spread (#1376; statistics in
``benchmarks.no_change_stats``). Files are analyzed with the app's default
``AnalysisConfig``, not the pinned benchmark configuration. Per-file results are cached by
audio hash and analysis method key, so a rerun or a resumed crash analyses only new files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
from functools import partial
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path
from statistics import fmean
from typing import Any

import parselmouth

from benchmarks.download import materialize_manifest
from benchmarks.metric_lookup import flatten_numeric_metrics
from benchmarks.no_change_stats import GroupValues, metric_statistics
from benchmarks.no_change_strata import (
    DIFFERENT_TEXT,
    SOURCES,
    Group,
    Stratum,
    duration_draws,
    group_entries,
    speaker_of,
)
from benchmarks.paths import CACHE_DIR
from benchmarks.reporting import environment_metadata, git_metadata, now_utc, write_json
from benchmarks.suites import corpus_provenance
from benchmarks.transfer import hash_file
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file
from vocal_analyzer.engine.audio import AudioLoadError, AudioTooShortError, UnusableAudioError
from vocal_analyzer.engine.method_versions import analysis_method_versions

DURATION_KS = (1, 2, 4, 8)


@dataclass(frozen=True)
class Metric:
    """One displayed metric: its result field path, unit and optional log view (semitones,
    or 100 times the natural log, so a difference reads as a percentage)."""

    key: str
    path: str
    unit: str
    semitones: bool = False
    log_percent: bool = False

    def value(self, flat: dict[str, float]) -> float | None:
        value = flat.get(self.path)
        if value is None or not (self.semitones or self.log_percent):
            return value
        if value <= 0:
            return None
        return 12.0 * math.log2(value) if self.semitones else 100.0 * math.log(value)


_WHOLE = "formants.whole_recording"
METRICS: tuple[Metric, ...] = (
    Metric("f0", "pitch.median", "Hz"),
    Metric("f0_st", "pitch.median", "ST", semitones=True),
    Metric("f0_p5", "pitch.p5_hz", "Hz"),
    Metric("f0_p95", "pitch.p95_hz", "Hz"),
    Metric("pitch_range", "pitch.range", "Hz"),
    Metric("pitch_expressiveness", "pitch.std_dev_semitones", "ST"),
    Metric("pitch_dynamism_quotient", "pitch.pitch_dynamism_quotient", ""),
    Metric("percentage_voiced", "pitch.percentage_voiced", "fraction"),
    Metric("formant_dispersion", f"{_WHOLE}.formant_dispersion_hz", "Hz"),
    Metric("formant_dispersion_log", f"{_WHOLE}.formant_dispersion_hz", "log %", log_percent=True),
    Metric("resonance_scale", "resonance_scale.scale", "log %", log_percent=True),
    Metric("vtl_cm", f"{_WHOLE}.vtl_cm", "cm"),
    *(Metric(f"f{i}_median", f"{_WHOLE}.f{i}_median", "Hz") for i in range(1, 5)),
    Metric("formant_ceiling_hz", f"{_WHOLE}.formant_ceiling_hz", "Hz"),
    Metric("hnr_db", "harmonicity.mean_hnr_db", "dB"),
    Metric("corrected_h1_h2", "voice_quality.corrected_h1_h2_db", "dB"),
    Metric("h1_a3", "voice_quality.h1_a3_db", "dB"),
    Metric("cpps_db", "voice_quality.cpps_db", "dB"),
    Metric("alpha_ratio", "voice_quality.alpha_ratio_db", "dB"),
    Metric("hammarberg_index", "voice_quality.hammarberg_index_db", "dB"),
    Metric("spectral_slope", "voice_quality.spectral_slope_db_per_oct", "dB/oct"),
    Metric("jitter_local", "voice_quality.jitter_local_percent", "%"),
    Metric("shimmer_local", "voice_quality.shimmer_local_percent", "%"),
    Metric("sibilant_cog", "sibilants.center_of_gravity_hz", "Hz"),
    Metric("sibilant_spread", "sibilants.spread_hz", "Hz"),
    Metric("sibilant_skewness", "sibilants.skewness", ""),
    Metric("sibilant_kurtosis", "sibilants.kurtosis", ""),
    Metric("voice_quality_perception", "voice_quality_perception.severity", "VAS"),
    Metric("f0_tilt_coherence", "f0_tilt_coherence.score", ""),
)


def analysis_method_key(config: AnalysisConfig, package: Traversable | None = None) -> str:
    """Hash of the analysis configuration, every method version it can stamp, and the content
    of every trained file under an ``artifacts`` folder of *package* (default: the installed
    ``vocal_analyzer``).

    A method version names an algorithm; a retrained artifact changes results under the same
    version, so its bytes are part of the key.
    """
    versions = [
        analysis_method_versions(
            ceiling_search_ran=True,
            reduced_order_search_ran=True,
            f4_refit_adopted=f4_refit_adopted,
            per_vowel_only=False,
        )
        for f4_refit_adopted in (False, True)
    ]
    digests = {
        f"{part.name}/{item.name}": hashlib.sha256(item.read_bytes()).hexdigest()
        for part in (package or files("vocal_analyzer")).iterdir()
        if part.joinpath("artifacts").is_dir()
        for item in part.joinpath("artifacts").iterdir()
        if item.is_file()
    }
    payload = json.dumps(
        {"config": asdict(config), "versions": versions, "artifacts": digests}, sort_keys=True
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def analyze(path: Path, *, cache_dir: Path, method_key: str) -> dict[str, Any]:
    """Return one file's numeric result fields, from the cache when present."""
    cached = cache_dir / "analysis" / f"{hash_file(path, 'sha256')}-{method_key}.json"
    if cached.exists():
        return json.loads(cached.read_text())
    try:
        payload = analyze_file(path, config=AnalysisConfig()).to_dict()
        record: dict[str, Any] = {"metrics": flatten_numeric_metrics(payload), "error": None}
    except (AudioLoadError, AudioTooShortError, UnusableAudioError, parselmouth.PraatError) as exc:
        record = {"metrics": {}, "error": f"{type(exc).__name__}: {exc}"}
    cached.parent.mkdir(parents=True, exist_ok=True)
    partial_path = cached.with_suffix(f".{os.getpid()}.tmp")
    partial_path.write_text(json.dumps(record))
    partial_path.replace(cached)
    return record


def concatenate(members: Sequence[Path], cache_dir: Path) -> Path:
    """Write the members end to end as one WAV, named by the members' audio hashes."""
    if len(members) == 1:
        return members[0]
    digest = hashlib.sha256("".join(hash_file(p, "sha256") for p in members).encode())
    target = cache_dir / "concat" / f"{digest.hexdigest()[:24]}.wav"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        sound = parselmouth.Sound.concatenate([parselmouth.Sound(str(p)) for p in members])
        partial_path = target.with_suffix(f".{os.getpid()}.tmp.wav")
        sound.save(str(partial_path), parselmouth.SoundFileFormat.WAV)
        partial_path.replace(target)
    return target


def duration_strata(
    groups: Sequence[Group], ks: Sequence[int], *, seed: int, cache_dir: Path
) -> list[Stratum]:
    """One stratum per k: each speaker's disjoint concatenations of k sentences."""
    strata = []
    for k in ks:
        derived = []
        for group in groups:
            by_name = {str(path): path for path in group.members}
            draws = duration_draws(list(by_name), k, seed=seed, key=group.group_id)
            members = tuple(concatenate([by_name[m] for m in draw], cache_dir) for draw in draws)
            derived.append(Group(f"{group.group_id}-k{k}", group.speaker_id, members))
        strata.append(Stratum(f"duration_k{k}", tuple(derived)))
    return strata


def load_groups(path: Path) -> list[Stratum]:
    """Read strata from JSON: ``{"strata": [{"name", "ordered", "groups": [...]}]}``.

    Each group has ``group_id``, ``speaker_id`` and ``members`` (paths relative to the file).
    """
    payload = json.loads(path.read_text())
    return [
        Stratum(
            stratum["name"],
            tuple(
                Group(g["group_id"], g["speaker_id"], tuple(path.parent / m for m in g["members"]))
                for g in stratum["groups"]
            ),
            bool(stratum.get("ordered", False)),
        )
        for stratum in payload["strata"]
    ]


def corpus_strata(names: Sequence[str], speakers: set[str] | None) -> tuple[list[Stratum], list]:
    """Download the named corpora and group them by stratum; also return their provenance."""
    by_stratum: dict[str, list[Group]] = {}
    provenance: list[dict[str, object]] = []
    for name in names:
        source = SOURCES[name]
        manifest = source.manifest()
        entries = tuple(
            e
            for e in manifest.entries
            if (speaker := speaker_of(source, e)) and (speakers is None or speaker in speakers)
        )
        manifest = replace(manifest, entries=entries)
        paths = materialize_manifest(manifest)
        by_stratum.setdefault(source.stratum, []).extend(group_entries(source, entries, paths))
        provenance.extend({"corpus": name} | row for row in corpus_provenance(manifest))
    ordered = {SOURCES["ravdess"].stratum}
    strata = [Stratum(s, tuple(g), s in ordered) for s, g in by_stratum.items()]
    return strata, provenance


def summarize(
    strata: Sequence[Stratum], records: dict[Path, dict[str, Any]], *, seed: int, resamples: int
) -> dict[str, Any]:
    """Statistics per stratum and metric, with recording counts and mean durations."""
    summary: dict[str, Any] = {}
    for stratum in strata:
        flats = [records[path]["metrics"] for group in stratum.groups for path in group.members]
        durations = [
            f["audio_info.duration_seconds"] for f in flats if "audio_info.duration_seconds" in f
        ]
        voiced = [
            f["audio_info.duration_seconds"] * f["pitch.percentage_voiced"]
            for f in flats
            if "audio_info.duration_seconds" in f and "pitch.percentage_voiced" in f
        ]
        metrics = {}
        for metric in METRICS:
            values = [
                GroupValues(
                    g.group_id,
                    g.speaker_id,
                    tuple(metric.value(records[p]["metrics"]) for p in g.members),
                )
                for g in stratum.groups
            ]
            stats = metric_statistics(
                values, ordered=stratum.ordered, seed=seed, resamples=resamples
            )
            metrics[metric.key] = {"path": metric.path, "unit": metric.unit} | stats
        summary[stratum.name] = {
            "ordered": stratum.ordered,
            "groups": len(stratum.groups),
            "speakers": len({g.speaker_id for g in stratum.groups}),
            "recordings": len(flats),
            "failed_recordings": sum(
                records[p]["error"] is not None for g in stratum.groups for p in g.members
            ),
            "mean_duration_s": fmean(durations) if durations else None,
            "mean_voiced_s": fmean(voiced) if voiced else None,
            "metrics": metrics,
        }
    return summary


def _fmt(value: float | None) -> str:
    if value is None:
        return ""
    magnitude = abs(value)
    digits = 0 if magnitude >= 100 else 1 if magnitude >= 10 else 2 if magnitude >= 1 else 3
    return f"{value:.{digits}f}"


def _interval(bounds: Sequence[float] | None) -> str:
    return f"{_fmt(bounds[0])} to {_fmt(bounds[1])}" if bounds else ""


def render_markdown(summary: dict[str, Any]) -> str:
    """One table per stratum, then SEM against recording length for the duration strata."""
    lines: list[str] = []
    for name, stratum in summary.items():
        lines += [
            f"### {name}",
            "",
            f"{stratum['groups']} groups, {stratum['speakers']} speakers, "
            f"{stratum['recordings']} recordings ({stratum['failed_recordings']} failed); "
            f"mean duration {_fmt(stratum['mean_duration_s'])} s, "
            f"mean voiced {_fmt(stratum['mean_voiced_s'])} s.",
            "",
            "| Metric | Unit | Groups | Speakers | Recordings | Dropped | SEM | SEM 95% CI "
            "| MDC95 | MDC95 95% CI | Median abs diff | p95 abs diff | Mean signed diff "
            "| Between-speaker SD | SD / SEM |",
            "|---|---|---:|---:|---:|---:|---:|---|---:|---|---:|---:|---:|---:|---:|",
        ]
        for key, m in stratum["metrics"].items():
            diffs = m["abs_difference"]
            lines.append(
                f"| {key} | {m['unit']} | {m['groups']} | {m['speakers']} | {m['recordings']} "
                f"| {m['dropped_missing']} | {_fmt(m['sem'])} | {_interval(m['sem_ci95'])} "
                f"| {_fmt(m['mdc95'])} | {_interval(m['mdc95_ci95'])} "
                f"| {_fmt(diffs.get('median'))} | {_fmt(diffs.get('p95'))} "
                f"| {_fmt(m['mean_signed_difference'])} | {_fmt(m['between_speaker_sd'])} "
                f"| {_fmt(m['between_speaker_sd_over_sem'])} |"
            )
        lines.append("")
    durations = [name for name in summary if name.startswith("duration_k")]
    if durations:
        lines += [
            "### SEM by recording length",
            "",
            "| Metric | " + " | ".join(durations) + " |",
            "|---|" + "---:|" * len(durations),
            "| mean voiced s | "
            + " | ".join(_fmt(summary[d]["mean_voiced_s"]) for d in durations)
            + " |",
        ]
        for metric in METRICS:
            cells = (_fmt(summary[d]["metrics"][metric.key]["sem"]) for d in durations)
            lines.append(f"| {metric.key} ({metric.unit}) | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", action="append", choices=sorted(SOURCES))
    parser.add_argument("--groups-json", type=Path, help="Extra strata; see load_groups.")
    parser.add_argument("--speaker", action="append", help="Keep only these stratum speakers.")
    parser.add_argument("--duration-k", type=int, action="append")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1376)
    parser.add_argument("--resamples", type=int, default=2000)
    parser.add_argument("--cache-dir", type=Path, default=CACHE_DIR / "no_change")
    parser.add_argument("--output", type=Path, required=True, help="JSON path; .md beside it.")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    names = args.corpus or ([] if args.groups_json else sorted(SOURCES))
    speakers = set(args.speaker) if args.speaker else None
    strata, provenance = corpus_strata(names, speakers)
    if args.groups_json:
        strata += load_groups(args.groups_json)
    if speakers is not None:
        strata = [
            replace(s, groups=tuple(g for g in s.groups if g.speaker_id in speakers))
            for s in strata
        ]
    different = [g for s in strata if s.name == DIFFERENT_TEXT for g in s.groups]
    ks = (args.duration_k or DURATION_KS) if different else []
    strata += duration_strata(different, ks, seed=args.seed, cache_dir=args.cache_dir)
    config = AnalysisConfig()
    method_key = analysis_method_key(config)
    paths = sorted({p for s in strata for g in s.groups for p in g.members})
    worker = partial(analyze, cache_dir=args.cache_dir, method_key=method_key)
    if args.workers > 1:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            records = dict(zip(paths, pool.map(worker, paths), strict=True))
    else:
        records = {path: worker(path) for path in paths}
    summary = summarize(strata, records, seed=args.seed, resamples=args.resamples)
    metadata = {
        "generated_at": now_utc().isoformat(),
        "git": git_metadata(),
        "environment": environment_metadata(),
        "analysis_config": asdict(config),
        "analysis_method_key": method_key,
        "seed": args.seed,
        "bootstrap_resamples": args.resamples,
        "duration_ks": list(ks),
        "corpora": provenance,
        "metrics": {m.key: {"path": m.path, "unit": m.unit} for m in METRICS},
    }
    failures = {str(p): r["error"] for p, r in records.items() if r["error"] is not None}
    write_json(args.output, {"metadata": metadata, "summary": summary, "failures": failures})
    markdown = render_markdown(summary)
    args.output.with_suffix(".md").write_text(markdown + "\n")
    print(markdown)


if __name__ == "__main__":
    main()
