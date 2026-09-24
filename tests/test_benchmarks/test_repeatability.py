from __future__ import annotations

from benchmarks import repeatability


def _entry(reference: float | None, shifted: dict[str, float | None]) -> dict[str, object]:
    values: dict[str, dict[str, float | None]] = {
        "reference": dict.fromkeys(repeatability.HEADLINE_METRICS, reference)
    }
    for variant in repeatability.VARIANTS:
        measured = shifted.get(variant.variant_id, reference)
        values[variant.variant_id] = dict.fromkeys(repeatability.HEADLINE_METRICS, measured)
    return {"entry_id": "entry", "values": values}


def test_summarize_reports_absolute_deltas_per_variant_and_pooled() -> None:
    entries = [
        _entry(1167.0, {"mp3-64k": 1188.0}),
        _entry(1100.0, {"mp3-64k": 1090.0, "resample-22k": 1103.0}),
    ]

    summary = repeatability.summarize(entries)["formant_dispersion_hz"]

    mp3 = summary["variants"]["mp3-64k"]
    assert mp3["n"] == 2
    assert mp3["max"] == 21.0
    assert mp3["median"] == 15.5
    pooled = summary["pooled"]
    assert pooled["n"] == 2 * len(repeatability.VARIANTS)
    assert pooled["max"] == 21.0


def test_summarize_counts_unavailable_pairs_without_comparing_them() -> None:
    entries = [
        _entry(None, {}),
        _entry(150.0, {"mp3-128k": None}),
    ]

    summary = repeatability.summarize(entries)["median_f0_hz"]

    assert summary["variants"]["mp3-128k"] == {"n": 0, "unavailable": 2}
    assert summary["variants"]["reanalysis"]["n"] == 1
    assert summary["variants"]["reanalysis"]["unavailable"] == 1
    assert summary["variants"]["reanalysis"]["max"] == 0.0
