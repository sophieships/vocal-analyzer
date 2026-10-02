"""Offline intervention comparisons over saved medians and explicitly labeled support."""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from typing import Any

import numpy as np

from benchmarks.repeatability import DEFINITIONS, _stats, attribution, definition_matrix


def pair_metrics(
    reference: dict[str, Any] | None, variant: dict[str, Any] | None, scale: float
) -> dict[str, Any]:
    """Retain missing denominators and support transitions for all four saved definitions."""
    if reference is None or variant is None:
        missing = {
            "delta_hz": None,
            "absolute_delta_hz": None,
            "ratio": None,
            "relative_recovery_error": None,
            "opposite_direction": None,
            "denominator_status": "unavailable",
            "support_stratum": "unavailable",
        }
        return {
            "state": "unavailable",
            "definitions": {name: dict(missing) for name in DEFINITIONS},
            "formants": {f"f{i}": dict(missing) for i in range(1, 5)},
        }
    a, b = (definition_matrix(r["medians_hz"]) for r in (reference, variant))
    definitions = {}
    for name in DEFINITIONS:
        left, right = a[name], b[name]
        x, y = left["dispersion_hz"], right["dispersion_hz"]
        raw_x = (
            sum(c * reference["medians_hz"][key] for key, c in left["coefficients"].items())
            if left["coefficients"]
            else None
        )
        delta = y - x if x is not None and y is not None else None
        ratio = y / x if x is not None and x != 0 and y is not None else None
        support = (
            "changed-support"
            if left["support"] != right["support"]
            else "full-support"
            if left["state"] == right["state"] == "complete"
            else "unchanged-reduced-support"
        )
        definitions[name] = {
            "reference_hz": x,
            "variant_hz": y,
            "delta_hz": delta,
            "absolute_delta_hz": abs(delta) if delta is not None else None,
            "ratio": ratio,
            "relative_recovery_error": ratio / scale - 1 if ratio is not None else None,
            "opposite_direction": delta * (scale - 1) < 0
            if delta is not None and scale != 1
            else None,
            "denominator_status": "zero" if raw_x == 0 else "missing" if x is None else "available",
            "raw_reference_fit_hz": raw_x,
            "support_stratum": support,
            "reference_support": left["support"],
            "variant_support": right["support"],
            "reference_state": left["state"],
            "variant_state": right["state"],
        }
    formants = {}
    for name, x in reference["medians_hz"].items():
        y = variant["medians_hz"][name]
        ratio = y / x if x is not None and x != 0 and y is not None else None
        formants[name] = {
            "delta_hz": y - x if x is not None and y is not None else None,
            "absolute_delta_hz": abs(y - x) if x is not None and y is not None else None,
            "support_stratum": "both-missing"
            if x is None and y is None
            else "gained-support"
            if x is None
            else "lost-support"
            if y is None
            else "full-support",
            "denominator_status": "missing" if x is None else "zero" if x == 0 else "available",
            "opposite_direction": (y - x) * (scale - 1) < 0
            if x is not None and y is not None and scale != 1
            else None,
            "ratio": ratio,
            "relative_recovery_error": ratio / scale - 1 if ratio is not None else None,
            "expected_scaled_reference_hz": x * scale if x is not None else None,
            "recovery_error_hz": y - x * scale if x is not None and y is not None else None,
        }
    return {
        "state": "available",
        "definitions": definitions,
        "formants": formants,
        "attribution": attribution({**reference, "definitions": a}, {**variant, "definitions": b}),
        "reference_ceiling_hz": reference["ceiling_hz"],
        "variant_ceiling_hz": variant["ceiling_hz"],
        "reference_f0_hz": reference["median_f0_hz"],
        "variant_f0_hz": variant["median_f0_hz"],
    }


def distribution(values: list[float]) -> dict[str, Any]:
    """Reuse empirical summaries and add signed extrema without inferential intervals."""
    return {
        **_stats(values),
        **(
            {
                "min": min(values),
                "max": max(values),
                "mean": float(np.mean(values)),
                "p10": float(np.percentile(values, 10)),
                "p25": float(np.percentile(values, 25)),
                "p75": float(np.percentile(values, 75)),
            }
            if values
            else {}
        ),
    }


def family_statistics(observations: dict[str, list[float | None]]) -> dict[str, Any]:
    """Give each available family one mean and retain its missing observation count."""
    per_family = {}
    for family, values in sorted(observations.items()):
        finite = [v for v in values if v is not None]
        per_family[family] = {**distribution(finite), "unavailable": len(values) - len(finite)}
    return {
        "families": per_family,
        "equal_family_mean_distribution": distribution(
            [v["mean"] for v in per_family.values() if v["n"]]
        ),
    }


def summarize(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare registered adjacent F0 rows and scale controls within each complete family."""
    families: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in entries:
        if row["population"] == "development":
            families[row["family"]].append(row)
    lanes = sorted({lane for row in entries for lane in row["values"]})
    pairs, sweeps = [], []
    for family, rows in sorted(families.items()):
        f0_rows = sorted((r for r in rows if r["lane"] == "f0-sweep"), key=lambda r: r["f0_hz"])
        comparisons = [(a, b, "f0-sweep", 1.0) for a, b in pairwise(f0_rows)]
        for row in (r for r in rows if r["lane"] == "filter-scale"):
            control = next(
                r
                for r in rows
                if r["lane"] == "filter-scale" and r["f0_hz"] == row["f0_hz"] and r["scale"] == 1.0
            )
            comparisons.append((control, row, "filter-scale", row["scale"]))
        for a, b, experiment, scale in comparisons:
            for lane in lanes:
                pair = {
                    "family": family,
                    "analysis_lane": lane,
                    "experiment": experiment,
                    "reference_id": a["entry_id"],
                    "variant_id": b["entry_id"],
                    "requested_scale": scale,
                    "requested_f0_hz": [a["f0_hz"], b["f0_hz"]],
                    "domain_stratum": "safe" if a["safe_domain"] and b["safe_domain"] else "stress",
                    "qualification_stratum": "unresolved",
                    "boundary_hz": next(
                        (t for t in (150, 180) if t - 1 <= a["f0_hz"] < b["f0_hz"] <= t + 1), None
                    ),
                    **pair_metrics(a["values"].get(lane), b["values"].get(lane), scale),
                }
                pairs.append(pair)
        for lane in lanes:
            for definition in DEFINITIONS:
                values = [
                    definition_matrix(r["values"][lane]["medians_hz"])[definition]["dispersion_hz"]
                    if r["values"].get(lane) is not None
                    else None
                    for r in f0_rows
                ]
                present = [v for v in values if v is not None]
                boundary = [
                    p["definitions"][definition]["absolute_delta_hz"]
                    for p in pairs
                    if p["family"] == family
                    and p["analysis_lane"] == lane
                    and p["experiment"] == "f0-sweep"
                    and p["boundary_hz"] is not None
                    and definition in p["definitions"]
                ]
                boundary = [v for v in boundary if v is not None]
                sweeps.append(
                    {
                        "family": family,
                        "analysis_lane": lane,
                        "definition": definition,
                        "range_hz": max(present) - min(present) if present else None,
                        "available": len(present),
                        "unavailable": len(values) - len(present),
                        "max_boundary_adjacent_jump_hz": max(boundary) if boundary else None,
                        "definition_support": [
                            definition_matrix(r["values"][lane]["medians_hz"])[definition][
                                "support"
                            ]
                            if r["values"].get(lane) is not None
                            else None
                            for r in f0_rows
                        ],
                        "values": values,
                        "movement_from_first_hz": [
                            v - values[0] if v is not None and values[0] is not None else None
                            for v in values
                        ],
                        "requested_f0_hz": [r["f0_hz"] for r in f0_rows],
                        "selected_ceilings_hz": [
                            r["values"][lane]["ceiling_hz"]
                            if r["values"].get(lane) is not None
                            else None
                            for r in f0_rows
                        ],
                    }
                )
    grouped: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for pair in pairs:
        for definition, values in (pair["definitions"] | pair.get("formants", {})).items():
            key = (
                pair["analysis_lane"],
                pair["experiment"],
                definition,
                values["support_stratum"],
                pair["domain_stratum"],
                pair["requested_scale"],
                pair["requested_f0_hz"][0] if pair["experiment"] == "filter-scale" else 0,
            )
            grouped[key][pair["family"]].append(values)
    summaries = []
    for key, by_family in sorted(grouped.items()):
        metrics = {}
        for metric in ("delta_hz", "absolute_delta_hz", "ratio", "relative_recovery_error"):
            metrics[metric] = family_statistics(
                {
                    family: [v[metric] for v in observations]
                    for family, observations in by_family.items()
                }
            )
        summaries.append(
            dict(
                zip(
                    (
                        "analysis_lane",
                        "experiment",
                        "definition",
                        "support_stratum",
                        "domain_stratum",
                        "requested_scale",
                        "fixed_f0_hz",
                    ),
                    key,
                    strict=True,
                )
            )
            | {
                "metrics": metrics,
                "qualification_stratum": "unresolved",
                "opposite_direction_count": sum(
                    v["opposite_direction"] is True
                    for observations in by_family.values()
                    for v in observations
                ),
                "zero_denominator_count": sum(
                    v["denominator_status"] == "zero"
                    for observations in by_family.values()
                    for v in observations
                ),
            }
        )
    nominal_errors: dict[tuple, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for row in entries:
        domain = "safe" if row["safe_domain"] else "stress"
        for lane in lanes:
            if row["population"] != "development":
                continue
            measured = row["values"].get(lane)
            for i in range(1, 5):
                value = measured["nominal_errors_hz"][f"f{i}"] if measured is not None else None
                nominal_errors[(row["population"], lane, domain, i)][row["family"]].append(value)
        for version in ("raw", "normalized"):
            reference = row["qualification"].get(version)
            for i in range(1, 6):
                value = reference["nominal_slot_signed_error_hz"][i - 1] if reference else None
                nominal_errors[(row["population"], f"checker-{version}", domain, i)][
                    row["family"]
                ].append(value)
    spec_links: dict[str, list[str]] = defaultdict(list)
    for row in entries:
        spec_links[row["spec_sha256"]].append(row["entry_id"])
    return {
        "pairs": pairs,
        "sweeps": sweeps,
        "family_summaries": summaries,
        "nominal_error_summaries": [
            {
                "population": key[0],
                "analysis_lane": key[1],
                "domain_stratum": key[2],
                "formant": key[3],
                "qualification_stratum": "unresolved",
                "target_basis": "declared-poles",
                "signed_hz": family_statistics(values),
                "absolute_hz": family_statistics(
                    {
                        family: [abs(v) if v is not None else None for v in errors]
                        for family, errors in values.items()
                    }
                ),
            }
            for key, values in sorted(nominal_errors.items())
        ],
        "spec_links": dict(spec_links),
        "checker_status_counts": {
            version: {
                status: sum(
                    r["qualification"].get(version, {}).get("status", "unavailable") == status
                    for r in entries
                )
                for status in ("ok", "inconclusive", "failed", "unavailable")
            }
            for version in ("raw", "normalized")
        },
        "failures_by_row": {r["entry_id"]: r["failures"] for r in entries if r["failures"]},
        "unavailable_pairs": sum(p["state"] == "unavailable" for p in pairs),
        "identity_controls": [r["identity"] for r in entries if r.get("identity") is not None],
        "identity_disagreements": sum(r.get("identity", {}).get("equal") is False for r in entries),
        "identity_unavailable": sum(
            r.get("repeat_render", False) and r.get("identity", {}).get("equal") is None
            for r in entries
        ),
        "failure_counts": {
            stage: sum(stage in r["failures"] for r in entries)
            for stage in sorted({stage for r in entries for stage in r["failures"]})
        },
        "qualification_counts": {
            "expected_input_versions": 2 * len(entries),
            "completed_input_versions": sum(
                version in r["qualification"] for r in entries for version in ("raw", "normalized")
            ),
            "filter_rows": sum("filter" in r["qualification"] for r in entries),
        },
        "uncertainty_status": "unavailable",
        "acoustic_identification_uncertainty_hz": None,
        "independent_units": "12 related synthetic families; no inferential interval",
    }
