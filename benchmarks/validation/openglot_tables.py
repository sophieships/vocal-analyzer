"""Markdown tables for the OPENGLOT measurements."""

from __future__ import annotations

from collections import defaultdict
from statistics import median

from benchmarks.metric_lookup import numeric_metric
from benchmarks.validation.openglot import MeasurementRow as Row
from vocal_analyzer.engine.voice_quality_primitives import _SLOPE_HIGH_HZ, _SLOPE_LOW_HZ

PERIODICITY_AND_TILT = (
    ("cpps_db", "CPPS (dB)"),
    ("hnr_db", "HNR (dB)"),
    ("spectral_slope_db_per_oct", "LTAS slope (dB/octave)"),
    ("alpha_ratio_db", "Alpha ratio (dB)"),
    ("hammarberg_index_db", "Hammarberg (dB)"),
)


def _table(headings: tuple[str, ...], rows: list[tuple[object, ...]]) -> str:
    lines = [headings, ("---",) * len(headings), *rows]
    return "".join("| " + " | ".join(map(str, line)) + " |\n" for line in lines)


def _median(values: list[float]) -> str:
    return f"{median(values):z.2f}" if values else "-"


def _mae(values: list[float]) -> str:
    return f"{sum(map(abs, values)) / len(values):.2f}" if values else "-"


def _differences(rows: list[Row], left: str, right: str) -> list[float]:
    return [
        x - y
        for row in rows
        if (x := numeric_metric(row, left)) is not None
        and (y := numeric_metric(row, right)) is not None
    ]


def _agreement(group: list[Row]) -> tuple[object, ...]:
    raw = "analysis.pressure.raw_h1_h2_db"
    corrected = "analysis.pressure.corrected_h1_h2_db"
    reference = "analysis.source.h1_h2_db"
    matched = [
        r
        for r in group
        if numeric_metric(r, raw) is not None and numeric_metric(r, corrected) is not None
    ]
    raw_errors = _differences(matched, raw, reference)
    corrected_errors = _differences(matched, corrected, reference)
    flow_errors = _differences(matched, corrected, "analysis.source.flow_h1_h2_db")
    a3_errors = _differences(group, "analysis.pressure.h1_a3_db", "analysis.source.h1_a3_db")
    # Applied (raw - corrected) minus observed (projection - source).
    transfer_errors = [
        p - q - t
        for row in matched
        if (p := numeric_metric(row, raw)) is not None
        and (q := numeric_metric(row, corrected)) is not None
        and (t := numeric_metric(row, "analysis.observed_transfer_h1_h2_db")) is not None
    ]
    return (
        f"{len(corrected_errors)}/{len(group)}",
        _mae(raw_errors),
        _median(corrected_errors),
        _mae(corrected_errors),
        _mae(flow_errors),
        _mae(transfer_errors),
        f"{len(a3_errors)}/{len(group)}",
        _median(a3_errors),
        _mae(a3_errors),
    )


def _descriptors(
    group: list[Row], metrics: tuple[str, ...], *, paired: bool = False
) -> tuple[str, ...]:
    summaries = []
    for metric in metrics:
        selected = [r for r in group if metric != "cpps_db" or r["analysis"]["cpps_in_band"]]
        path = f"analysis.pressure.{metric}"
        if paired:
            pairs = [
                (pressure, source)
                for row in selected
                if (pressure := numeric_metric(row, path)) is not None
                and (source := numeric_metric(row, f"analysis.source.{metric}")) is not None
            ]
            pressure_median = _median([p for p, _ in pairs])
            source_median = _median([s for _, s in pairs])
            delta = _median([p - s for p, s in pairs])
            summaries.append(f"{pressure_median} / {source_median} / {delta} ({len(pairs)})")
        else:
            values = [value for r in selected if (value := numeric_metric(r, path)) is not None]
            summaries.append(f"{_median(values)} ({len(values)})")
    return tuple(summaries)


def _rate_comparison(groups: dict[str, list[Row]]) -> str:
    rows = []
    for repository, group in sorted(groups.items()):
        source_harmonics = (
            ("h1_h2_db", "Derivative H1-H2 (dB)"),
            ("h1_a3_db", "Derivative H1-A3 (dB)"),
        )
        pressure_harmonics = (
            ("raw_h1_h2_db", "Raw H1-H2 (dB)"),
            ("corrected_h1_h2_db", "Corrected H1-H2 (dB)"),
            ("h1_a3_db", "Corrected H1-A3 (dB)"),
        )
        for role, harmonics in (("pressure", pressure_harmonics), ("source", source_harmonics)):
            if role == "source" and repository == "IV":
                continue
            for metric, label in (*harmonics, *PERIODICITY_AND_TILT):
                selected = group
                if metric == "h1_a3_db":
                    selected = [
                        row
                        for row in selected
                        if numeric_metric(row, "analysis.a3_harmonic")
                        == numeric_metric(row, "native.a3_harmonic")
                    ]
                if metric == "cpps_db":
                    selected = [
                        r
                        for r in selected
                        if r["analysis"]["cpps_in_band"] and r["native"]["cpps_in_band"]
                    ]
                path = f"{role}.{metric}"
                deltas = _differences(selected, f"analysis.{path}", f"native.{path}")
                maximum = f"{max(map(abs, deltas)):.2f}" if deltas else "-"
                rows.append((repository, role, label, len(deltas), _median(deltas), maximum))
    return _table(
        ("Repo", "Channel", "Metric", "Pairs", "Median shift", "Max absolute shift"), rows
    )


def _ltas_fit_band(row: Row) -> str:
    upper_hz = min(_SLOPE_HIGH_HZ, row["analysis"]["rate_hz"] / 2)
    return f"{_SLOPE_LOW_HZ:g}-{upper_hz:g}"


def render_tables(rows: list[Row]) -> str:
    by_repository = defaultdict(list)
    by_frequency = defaultdict(list)
    by_ltas_band = defaultdict(list)
    natural = defaultdict(list)
    for row in rows:
        repository = row["repository"]
        by_repository[repository].append(row)
        if repository == "IV":
            natural[row["model"], row["phonation"], row["register"]].append(row)
        else:
            by_ltas_band[_ltas_fit_band(row)].append(row)
            model = row["model"] if repository == "II" else "-"
            key = repository, model, row["nominal_f0_hz"], row["phonation"] or "-"
            by_frequency[key].append(row)
    frequencies = sorted(by_frequency.items())
    known_rows = [r for r in rows if r["repository"] != "IV"]
    key_columns = ("Repo", "Model", "Nominal F0 (Hz)", "Phonation / adduction")
    descriptor_metrics = tuple(metric for metric, _ in PERIODICITY_AND_TILT)
    descriptor_columns = tuple(label for _, label in PERIODICITY_AND_TILT)
    agreement = _table(
        (
            *key_columns,
            "H1-H2 n/N",
            "Raw MAE (dB)",
            "Corrected median error (dB)",
            "Corrected MAE (dB)",
            "Corrected MAE vs. flow (dB)",
            "Transfer MAE (dB)",
            "H1-A3 n/N",
            "H1-A3 median error (dB)",
            "H1-A3 MAE (dB)",
        ),
        [("I-III", "All", "All", "All", *_agreement(known_rows))]
        + [
            (repo, "All", "All", "All", *_agreement(group))
            for repo, group in sorted(by_repository.items())
            if repo != "IV"
        ]
        + [(*key, *_agreement(group)) for key, group in frequencies],
    )
    descriptors = _table(
        (*key_columns, "LTAS fit band (Hz)", *descriptor_columns),
        [
            (
                "All",
                "All",
                "All",
                "All",
                band,
                *_descriptors(group, descriptor_metrics, paired=True),
            )
            for band, group in sorted(by_ltas_band.items())
        ]
        + [
            (*key, _ltas_fit_band(group[0]), *_descriptors(group, descriptor_metrics, paired=True))
            for key, group in frequencies
        ],
    )
    natural_metrics = (
        "f0_hz",
        "raw_h1_h2_db",
        "corrected_h1_h2_db",
        "h1_a3_db",
        *descriptor_metrics,
    )
    natural_groups = [
        (("All", "All", "All"), by_repository.get("IV", [])),
        *sorted(natural.items()),
    ]
    natural_table = _table(
        (
            "Cohort",
            "Phonation",
            "Register",
            "Clips",
            "Measured F0 (Hz)",
            "Raw H1-H2 (dB)",
            "Corrected H1-H2 (dB)",
            "Corrected H1-A3 (dB)",
            *descriptor_columns,
        ),
        [
            (*key, len(group), *_descriptors(group, natural_metrics))
            for key, group in natural_groups
        ],
    )
    return (
        "## Harmonic agreement at the analysis rate\n\n"
        + agreement
        + "\n## Pressure and source periodicity and tilt at the analysis rate\n\n"
        + "Cells give median pressure / median source / median paired difference (pair count).\n\n"
        + descriptors
        + "\n## Analysis rate minus native rate on the same clips\n\n"
        + _rate_comparison(by_repository)
        + "\n## Repository IV natural vowels at the analysis rate\n\n"
        + natural_table
    )
