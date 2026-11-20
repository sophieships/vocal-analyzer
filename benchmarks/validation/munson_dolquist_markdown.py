"""Render the offline OSF stimulus analysis as Markdown."""

from __future__ import annotations

from collections.abc import Mapping


def render_markdown(report: Mapping[str, object]) -> str:
    """Render the report's summary tables as Markdown."""
    rows = report["rows"]
    assert isinstance(rows, Mapping)
    lines = [
        "# Munson-Dolquist 2025 report",
        "",
        f"{rows['analysed']} of {rows['stimuli']} stimuli analyzed, {rows['rated']} rated, "
        f"{rows['speakers']} speakers ({rows['rated_speakers']} in the rated subset). Conditions: "
        + ", ".join(f"{k} {v}" for k, v in dict(rows["by_condition"]).items())
        + ".",
        "",
        "## Comparator (ours minus workbook, rated rows)",
        "",
        "| Ours | Workbook | Unit | Workbook n | Pairs | Speakers | Ours median | "
        "Workbook median | Difference median [IQR] | Spearman rho |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: |",
    ]
    for item in _items(report["comparator"]):
        paired = _mapping(item["difference"])
        workbook = _mapping(item["workbook_available"])
        ours = _mapping(item["ours_paired"])["median"]
        theirs = _mapping(item["workbook_paired"])["median"] if paired["n"] else workbook["median"]
        metric = f"`{item['metric']}`" if item["metric"] else "No analyzer counterpart"
        lines.append(
            f"| {metric} | `{item['workbook']}` | {item['unit']} | {workbook['n']} | "
            f"{paired['n']} | {item['speakers_paired']} | "
            f"{'-' if ours is None else ours} | {'-' if theirs is None else theirs} | "
            f"{_median_iqr(paired)} | {'-' if item['spearman'] is None else item['spearman']} |"
        )
    perturbation = _items(report["perturbation"])
    metrics = list(_mapping(perturbation[0]["ratios"])) if perturbation else []
    lines += [
        "",
        "## Perturbation (ratio of paired conditions, median [IQR])",
        "",
        "| Contrast | Nominal ratio | Pairs | Speakers | "
        + " | ".join(f"`{metric}`" for metric in metrics)
        + " |",
        "| --- | ---: | ---: | ---: | "
        + " | ".join("---" for _ in range(len(metrics)))
        + " |",
    ]
    for item in perturbation:
        ratios = _mapping(item["ratios"])
        cells = []
        for value in ratios.values():
            stats = _mapping(value)
            cells.append(f"{stats['median']} [{stats['p25']}, {stats['p75']}] n={stats['n']}")
        lines.append(
            f"| {item['change']} | {item['nominal_ratio']} | "
            f"{item['pairs']} | {item['speakers']} | "
            + " | ".join(cells)
            + " |"
        )
    band = report.get("sibilant_band")
    if isinstance(band, Mapping):
        lines += [
            "",
            "## /s/ band",
            "",
            f"{band['rows_with_segments']} recordings with detected segments across "
            f"{band['speakers_with_segments']} speakers. The 16 kHz center of gravity matched the "
            f"continuity run in {band['rows_matching_run_cog']} recordings. "
            f"The workbook has {band['workbook_m1_above_8k']} centers of gravity above 8 kHz.",
            "The 16 kHz path uses 1-8 kHz. At the native rate, wide means 1-11 kHz, "
            "full means 1 kHz to Nyquist, and native means 0 Hz to Nyquist.",
            "Comparisons with the 16 kHz path change both the sample rate and frequency window.",
            "",
            "| Measurement | Recordings | Median [IQR] (Hz) |",
            "| --- | ---: | --- |",
        ]
        for key, value in band.items():
            if key.endswith("_hz") and key != "source_rates_hz":
                lines.append(f"| `{key}` | {_mapping(value)['n']} | {_median_iqr(value)} |")
    lines += [
        "",
        "## Listener association (Spearman rho, 95% speaker-bootstrap interval)",
        "",
        "| Predictor | Group | Answer | n | rho | 95% CI |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for item in _items(report["listener_association"]):
        lines.append(
            f"| `{item['predictor']}` | {item['group']} | {item['answer']} | {item['n']} | "
            f"{item['spearman']} | {item['ci95']} |"
        )
    return "\n".join(lines) + "\n"


def _items(value: object) -> list[Mapping[str, object]]:
    assert isinstance(value, list)
    return [item for item in value if isinstance(item, Mapping)]


def _mapping(value: object) -> Mapping[str, object]:
    assert isinstance(value, Mapping)
    return value


def _median_iqr(value: object) -> str:
    stats = _mapping(value)
    if not stats["n"]:
        return "-"
    return f"{stats['median']} [{stats['p25']}, {stats['p75']}]"
