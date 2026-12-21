"""Realtime resonance DTOs (legacy LPC F1-F3 preview and streaming resonance_scale)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from vocal_analyzer.realtime import validation as rv
from vocal_analyzer.realtime import wire_keys


@dataclass(frozen=True)
class RealtimeResonanceEstimate:
    """Experimental live resonance preview values."""

    confidence: rv.RealtimeConfidenceLabel
    reasons: tuple[rv.RealtimeReasonCode, ...] = field(default_factory=tuple)
    f1_median_hz: float | None = None
    f2_median_hz: float | None = None
    f3_median_hz: float | None = None
    formant_dispersion_hz: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "confidence", rv.validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", rv.coerce_reasons(self.reasons))
        for name in (
            "f1_median_hz",
            "f2_median_hz",
            "f3_median_hz",
            "formant_dispersion_hz",
        ):
            object.__setattr__(
                self,
                name,
                rv.optional_non_negative(name, getattr(self, name)),
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "f1_median_hz": self.f1_median_hz,
            "f2_median_hz": self.f2_median_hz,
            "f3_median_hz": self.f3_median_hz,
            "formant_dispersion_hz": self.formant_dispersion_hz,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeResonanceEstimate:
        wire_keys.reject_unknown_keys(
            "RealtimeResonanceEstimate",
            data,
            {
                "confidence",
                "reasons",
                "f1_median_hz",
                "f2_median_hz",
                "f3_median_hz",
                "formant_dispersion_hz",
            },
        )
        wire_keys.require_wire_key("RealtimeResonanceEstimate", data, "confidence")
        return cls(
            confidence=rv.validate_confidence(
                rv.require_string("RealtimeResonanceEstimate", data, "confidence")
            ),
            reasons=rv.coerce_reasons(
                rv.optional_string_sequence(
                    "RealtimeResonanceEstimate",
                    data,
                    "reasons",
                    (),
                )
            ),
            f1_median_hz=data.get("f1_median_hz"),
            f2_median_hz=data.get("f2_median_hz"),
            f3_median_hz=data.get("f3_median_hz"),
            formant_dispersion_hz=data.get("formant_dispersion_hz"),
        )


@dataclass(frozen=True)
class RealtimeResonanceScaleEstimate:
    """Streaming harmonic-envelope resonance scale estimate."""

    confidence: rv.RealtimeConfidenceLabel
    reasons: tuple[rv.RealtimeReasonCode, ...] = field(default_factory=tuple)
    scale: float | None = None
    uncertainty_pct: float | None = None
    voiced_s: float = 0.0
    template_variety: float | None = None
    margin: float | None = None
    fit_rms_db: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "confidence", rv.validate_confidence(self.confidence))
        object.__setattr__(self, "reasons", rv.coerce_reasons(self.reasons))
        if self.scale is not None:
            object.__setattr__(self, "scale", rv.validate_positive("scale", self.scale))
        object.__setattr__(
            self,
            "uncertainty_pct",
            rv.optional_non_negative("uncertainty_pct", self.uncertainty_pct),
        )
        object.__setattr__(self, "voiced_s", rv.validate_non_negative("voiced_s", self.voiced_s))
        object.__setattr__(
            self,
            "template_variety",
            rv.optional_non_negative("template_variety", self.template_variety),
        )
        if self.margin is not None:
            object.__setattr__(self, "margin", rv.validate_probability("margin", self.margin))
        object.__setattr__(
            self,
            "fit_rms_db",
            rv.optional_non_negative("fit_rms_db", self.fit_rms_db),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "scale": self.scale,
            "uncertainty_pct": self.uncertainty_pct,
            "voiced_s": self.voiced_s,
            "template_variety": self.template_variety,
            "margin": self.margin,
            "fit_rms_db": self.fit_rms_db,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> RealtimeResonanceScaleEstimate:
        wire_keys.reject_unknown_keys(
            "RealtimeResonanceScaleEstimate",
            data,
            {
                "confidence",
                "reasons",
                "scale",
                "uncertainty_pct",
                "voiced_s",
                "template_variety",
                "margin",
                "fit_rms_db",
            },
        )
        wire_keys.require_wire_key("RealtimeResonanceScaleEstimate", data, "confidence")
        return cls(
            confidence=rv.validate_confidence(
                rv.require_string("RealtimeResonanceScaleEstimate", data, "confidence")
            ),
            reasons=rv.coerce_reasons(
                rv.optional_string_sequence(
                    "RealtimeResonanceScaleEstimate",
                    data,
                    "reasons",
                    (),
                )
            ),
            scale=data.get("scale"),
            uncertainty_pct=data.get("uncertainty_pct"),
            voiced_s=rv.optional_number("RealtimeResonanceScaleEstimate", data, "voiced_s", 0.0),
            template_variety=data.get("template_variety"),
            margin=data.get("margin"),
            fit_rms_db=data.get("fit_rms_db"),
        )
