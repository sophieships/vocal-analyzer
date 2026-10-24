"""The committed VTL parity fixture matches models.acoustics.vtl_cm_from_dispersion.

tests/test_web/vtl-parity.test.ts asserts the browser's `vtlCm` against the same
fixture, so the Python and TypeScript conversions are compared through one table.
Regenerate after an intentional change with:

    UPDATE_FIXTURES=1 uv run pytest tests/test_models/test_vtl_parity_fixture.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from vocal_analyzer.models.acoustics import vtl_cm_from_dispersion

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "web" / "vtl-parity.json"

# Whole-recording dispersions measured on real sessions (rounded to 0.1 Hz as stored).
REAL_DISPERSIONS_HZ = [
    762.5, 802.6, 921.3, 945.8, 953.4, 960.5, 961.6, 971.1, 980.0, 988.7,
    990.8, 995.8, 1006.2, 1026.8, 1029.3, 1040.0, 1061.3, 1076.9, 1108.1, 1186.7,
]  # fmt: skip
# Around the engine's 25 cm storage cap; the conversion itself has no cap.
CAP_EDGE_HZ = [699.99, 700.0, 700.01]


def _exact_tie_dispersions() -> list[float]:
    """Dispersions whose VTL is an exact binary tie at the second decimal.

    VTL = m / 8 with m odd ends in .125, .375, .625 or .875. Every fourth odd m
    across the 300-3000 Hz sweep is kept when the division lands on it exactly.
    """
    ties = []
    for m in range(47, 467, 8):
        dispersion_hz = 17500.0 / (m / 8)
        if 35000.0 / (2.0 * dispersion_hz) == m / 8:
            ties.append(dispersion_hz)
    return ties


def _inputs() -> list[float]:
    sweep = [300.0 + 20.0 * i for i in range(136)]  # 300 .. 3000 Hz
    return sorted(set(sweep + REAL_DISPERSIONS_HZ + CAP_EDGE_HZ + _exact_tie_dispersions()))


def _rows() -> list[dict[str, float]]:
    return [{"dispersion_hz": d, "vtl_cm": vtl_cm_from_dispersion(d)} for d in _inputs()]


def _render(rows: list[dict[str, float]]) -> str:
    lines = ",\n".join("  " + json.dumps(row) for row in rows)
    return "[\n" + lines + "\n]\n"


def test_vtl_parity_fixture_is_current() -> None:
    generated = _render(_rows())
    if os.environ.get("UPDATE_FIXTURES") == "1":
        FIXTURE.write_text(generated, encoding="utf-8")
    committed = FIXTURE.read_text(encoding="utf-8") if FIXTURE.exists() else ""
    assert committed == generated, (
        f"{FIXTURE.name} is out of date with vtl_cm_from_dispersion. Regenerate it with "
        "UPDATE_FIXTURES=1 uv run pytest tests/test_models/test_vtl_parity_fixture.py "
        "and review the diff."
    )


def test_vtl_parity_fixture_covers_ties_and_the_cap_edge() -> None:
    rows = json.loads(FIXTURE.read_text(encoding="utf-8"))
    by_input = {row["dispersion_hz"]: row["vtl_cm"] for row in rows}
    # 17500 / 1120 = 15.625 and 17500 / 800 = 21.875: exact ties, half to even.
    assert by_input[1120.0] == 15.62
    assert by_input[800.0] == 21.88
    # Below 700 Hz the conversion keeps going past 25 cm: 17500 / 300 = 58.333...
    assert by_input[300.0] == 58.33
    assert by_input[700.0] == 25.0
