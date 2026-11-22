"""Behavior of the dispersion -> vocal-tract length conversion."""

import pytest

from vocal_analyzer.models.acoustics import vtl_cm_from_dispersion


@pytest.mark.parametrize(
    ("dispersion_hz", "expected_cm"),
    [
        # 17500 / 1120 = 15.625, an exact binary tie at the second decimal: half to even.
        (1120.0, 15.62),
    ],
)
def test_vtl_cm_rounds_to_two_decimals_half_to_even(
    dispersion_hz: float, expected_cm: float
) -> None:
    assert vtl_cm_from_dispersion(dispersion_hz) == expected_cm
