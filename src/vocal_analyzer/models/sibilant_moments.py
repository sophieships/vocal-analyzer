"""Sibilant spectral moments over a stated frequency band."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from math import isfinite

logger = logging.getLogger(__name__)


def check_spectral_moments(
    center_of_gravity_hz: float, spread_hz: float, skewness: float, kurtosis: float
) -> None:
    """Raise ``ValueError`` unless CoG and spread are finite and positive and the
    skewness and kurtosis are finite."""
    for name, value in (("center_of_gravity_hz", center_of_gravity_hz), ("spread_hz", spread_hz)):
        if not isfinite(value) or value <= 0:
            raise ValueError(f"{name} must be finite and positive, got {value!r}")
    for name, value in (("skewness", skewness), ("kurtosis", kurtosis)):
        if not isfinite(value):
            raise ValueError(f"{name} must be finite, got {value!r}")


@dataclass(frozen=True)
class SibilantBandMoments:
    """The accepted sibilant frames' moments over ``band_low_hz`` to ``band_high_hz``.

    ``SibilantResult.wide_band`` holds these for the frames measured again from the
    recording at its own sample rate. The 1-8 kHz moments on ``SibilantResult`` stay
    the canonical sibilant values.
    """

    center_of_gravity_hz: float
    spread_hz: float
    skewness: float
    kurtosis: float
    band_low_hz: float
    band_high_hz: float

    def __post_init__(self) -> None:
        check_spectral_moments(
            self.center_of_gravity_hz, self.spread_hz, self.skewness, self.kurtosis
        )
        if not (isfinite(self.band_high_hz) and 0 <= self.band_low_hz < self.band_high_hz):
            raise ValueError(
                f"band must satisfy 0 <= low < high, got {self.band_low_hz!r}-{self.band_high_hz!r}"
            )

    def to_dict(self) -> dict[str, float]:
        return {
            "center_of_gravity_hz": self.center_of_gravity_hz,
            "spread_hz": self.spread_hz,
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
            "band_low_hz": self.band_low_hz,
            "band_high_hz": self.band_high_hz,
        }

    @classmethod
    def from_dict(cls, data: object) -> SibilantBandMoments | None:
        """Rehydrate; ``None`` when the payload is absent or malformed."""
        if data is None:
            return None
        try:
            if not isinstance(data, dict):
                raise TypeError(f"payload is {type(data).__name__}, not dict")
            return cls(
                center_of_gravity_hz=float(data["center_of_gravity_hz"]),
                spread_hz=float(data["spread_hz"]),
                skewness=float(data["skewness"]),
                kurtosis=float(data["kurtosis"]),
                band_low_hz=float(data["band_low_hz"]),
                band_high_hz=float(data["band_high_hz"]),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning("Ignoring malformed SibilantBandMoments payload.", exc_info=True)
            return None
