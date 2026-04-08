"""Gender perception range definitions based on published acoustic phonetics data.

Range boundaries are approximate and derived from multiple studies. They represent
general tendencies in gender perception, not hard clinical cutoffs. Individual
variation is significant, and factors like language, age, and speaking style
all influence perception.

Key sources:
- Leung et al. (2018): F0 accounts for ~42% of gender perception variance
- Gelfer & Bennett (2013), Davies et al. (2015), Holmberg et al. (2010):
  F0 boundary calibration
- Pisanski & Rendall (2011): Formant dispersion and perceived masculinity
- Reby & McComb (2003): formant-dispersion regression method
- Klatt & Klatt (1990): Spectral tilt (H1-H2) gender differences

Notes:
- Pitch boundaries are practical perceptual cutoffs, not physiological limits.
- Dispersion boundaries are continuity-oriented heuristics and do not have the
  same perceptual validation depth as the pitch ranges.
- Spectral-tilt ranges remain defined for backward compatibility with legacy
  displays, but the current app treats voice quality descriptively instead of
  classifying it with these cutoffs.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Range:
    """A labeled numeric range."""

    label: str
    low: float
    high: float

    def contains(self, value: float) -> bool:
        return self.low <= value < self.high


@dataclass(frozen=True)
class MetricRanges:
    """Gender perception ranges for a single acoustic metric.

    Ranges are ordered: masculine < androgynous < feminine.
    Values below masculine.low or above feminine.high are classified
    as the nearest category.
    """

    metric_name: str
    unit: str
    masculine: Range
    androgynous: Range
    feminine: Range

    def classify(self, value: float) -> str:
        """Classify a value into masculine/androgynous/feminine.

        Returns the label of the range the value falls into.
        Values outside all ranges are assigned to the nearest category.

        Raises:
            TypeError: if ``value`` is ``None``. Callers must decide
                upstream what to render for missing data — a "missing
                measurement" placeholder is a different UX from a real
                classification, and we can't make that policy decision
                inside this function. This raise is the explicit
                contract closing #53; pre-#53, ``None`` would surface
                as a bare ``TypeError`` from the comparison operator
                with no actionable message.
        """
        if value is None:
            raise TypeError(
                f"{self.metric_name}.classify() requires a numeric value, "
                "not None. Guard upstream — missing measurements should "
                "be rendered as 'unavailable', not classified."
            )
        if value < self.androgynous.low:
            return "masculine"
        elif value < self.feminine.low:
            return "androgynous"
        else:
            return "feminine"

    def position(self, value: float) -> float:
        """Return 0.0-1.0 position across the full range span.

        0.0 = bottom of masculine range, 1.0 = top of feminine range.
        Values outside the range are clamped.
        """
        full_low = self.masculine.low
        full_high = self.feminine.high
        if full_high == full_low:
            return 0.5
        raw = (value - full_low) / (full_high - full_low)
        return max(0.0, min(1.0, raw))


# --- Fundamental Frequency (F0) ---
# Male typical: ~90-155 Hz (avg ~120 Hz)
# Female typical: ~165-255 Hz (avg ~210 Hz)
# Androgynous perception: ~155-165 Hz
PITCH_RANGES = MetricRanges(
    metric_name="Fundamental Frequency (F0)",
    unit="Hz",
    masculine=Range("Masculine", 90, 155),
    androgynous=Range("Androgynous", 155, 165),
    feminine=Range("Feminine", 165, 255),
)

# --- Formant Dispersion / VTL proxy ---
# Whole-recording dispersion provides a vowel-independent resonance estimate.
# Lower dispersion corresponds to a longer vocal tract; higher dispersion
# corresponds to a shorter vocal tract.
#
# Boundaries follow the 2026 scientific audit (§10) — "Option B" from issue
# #75: round numbers centered on the audit's stated overlap region
# (~1050-1170 Hz), with the feminine onset at 1175 Hz aligning with the
# audit's stated female central tendency of 1120-1210 Hz. Per the audit:
#
# - Adult males: VTL ~15.5-18.8 cm → dispersion ~930-1130 Hz, central
#   tendency ~990-1050 Hz
# - Adult females: VTL ~14.0-17.5 cm → dispersion ~1000-1250 Hz, central
#   tendency ~1120-1210 Hz
# - ~15% formant-frequency sex difference (Pisanski & Rendall 2011)
#
# The displayed floor stays at 990 Hz from V2 Phase 2; this issue
# (#75) widens the androgynous overlap zone from 1050-1150 to
# 1100-1175 to match the audit's overlap range.
FORMANT_DISPERSION_RANGES = MetricRanges(
    metric_name="Formant Dispersion",
    unit="Hz",
    masculine=Range("Masculine", 990, 1100),
    androgynous=Range("Androgynous", 1100, 1175),
    feminine=Range("Feminine", 1175, 1300),
)

# --- Spectral Tilt (H1-H2) ---
# Higher H1-H2 generally reflects a steeper source tilt and breathier quality.
# Conservative defaults center the overlap zone around the audit's cited
# ~3-6 dB sex difference for H1-H2.
SPECTRAL_TILT_RANGES = MetricRanges(
    metric_name="Spectral Tilt (H1-H2)",
    unit="dB",
    masculine=Range("Masculine", -6, 1),
    androgynous=Range("Androgynous", 1, 4),
    feminine=Range("Feminine", 4, 10),
)

# Ordered list of all classified metrics for iteration
ALL_RANGES = [
    PITCH_RANGES,
    FORMANT_DISPERSION_RANGES,
]
