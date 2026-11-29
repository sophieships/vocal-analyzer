"""Resonance as a speaker scale factor, measured beside formant dispersion (#1477)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from math import isfinite
from typing import Annotated, Any

from annotated_types import Ge, Gt

logger = logging.getLogger(__name__)

Positive = Annotated[float, Gt(0)]


@dataclass(frozen=True)
class ResonanceScaleResult:
    """How far the recording's spectral envelope sits along the frequency axis.

    ``scale`` is the ratio of the recording's resonances to the reference, the
    geometric mean of the template set's training speakers: 1.1 means every
    resonance about 10 % higher. ``interval_low`` and ``interval_high`` bound its
    95 % interval. ``voiced_s`` is the voiced audio the fit used, ``fit_rms_db``
    the RMS residual of the best template per harmonic at the estimate, and
    ``template_variety`` the effective number of templates the frames used (a
    single sustained vowel uses few). Formant dispersion stays the canonical
    resonance field.
    """

    scale: Positive
    interval_low: Positive
    interval_high: Positive
    voiced_s: Positive
    fit_rms_db: Annotated[float, Ge(0)]
    template_variety: Positive

    def __post_init__(self) -> None:
        for name in ("scale", "interval_low", "interval_high", "voiced_s", "template_variety"):
            value = getattr(self, name)
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive, got {value!r}")
        if not isfinite(self.fit_rms_db) or self.fit_rms_db < 0:
            raise ValueError(f"fit_rms_db must be finite and non-negative, got {self.fit_rms_db!r}")
        if self.interval_low > self.interval_high:
            raise ValueError(
                f"interval_low {self.interval_low!r} exceeds interval_high {self.interval_high!r}"
            )

    def to_dict(self) -> dict[str, float]:
        return {
            "scale": self.scale,
            "interval_low": self.interval_low,
            "interval_high": self.interval_high,
            "voiced_s": self.voiced_s,
            "fit_rms_db": self.fit_rms_db,
            "template_variety": self.template_variety,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ResonanceScaleResult | None:
        """Rehydrate; ``None`` when the payload is malformed."""
        try:
            return cls(
                scale=float(data["scale"]),
                interval_low=float(data["interval_low"]),
                interval_high=float(data["interval_high"]),
                voiced_s=float(data["voiced_s"]),
                fit_rms_db=float(data["fit_rms_db"]),
                template_variety=float(data["template_variety"]),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning("Ignoring malformed ResonanceScaleResult payload.", exc_info=True)
            return None
