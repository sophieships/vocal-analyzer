"""Behaviour of the dispersion -> vocal-tract length conversion."""

import pytest

from vocal_analyzer.models.acoustics import vtl_cm_from_dispersion


@pytest.mark.parametrize(
    ("dispersion_hz", "expected_cm"),
    [
        # 17500 / 1000 = 17.5 exactly.
        (1000.0, 17.5),
        # 17500 / 1120 = 15.625, an exact binary tie at the second decimal: half to even.
        (1120.0, 15.62),
        # 17500 / 800 = 21.875, the other side of a tie: half to even rounds up.
        (800.0, 21.88),
        # 17500 / 1026.8 = 17.0432...
        (1026.8, 17.04),
    ],
)
def test_vtl_cm_rounds_to_two_decimals_half_to_even(
    dispersion_hz: float, expected_cm: float
) -> None:
    assert vtl_cm_from_dispersion(dispersion_hz) == expected_cm


def test_vtl_cm_is_not_capped_below_700_hz() -> None:
    # 17500 / 500 = 35 cm, above the 25 cm storage cap the engine applies.
    assert vtl_cm_from_dispersion(500.0) == 35.0
