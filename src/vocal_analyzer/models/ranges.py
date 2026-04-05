"""Gender perception range definitions based on published acoustic phonetics data.

Range boundaries are approximate and derived from multiple studies. They represent
general tendencies in gender perception, not hard clinical cutoffs. Individual
variation is significant, and factors like language, age, and speaking style
all influence perception.

Key sources:
- Hillenbrand & Clark (2009): F0 and formant effects on gender perception
- Gelfer & Mikos (2005): Speaking fundamental frequency ranges
- Peterson & Barney (1952): Vowel formant frequencies
- Leung et al. (2018): Acoustic predictors of gender attribution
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
        """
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
# Male typical: ~85-150 Hz (avg ~120 Hz)
# Female typical: ~180-255 Hz (avg ~210 Hz)
# Androgynous perception: ~150-180 Hz
PITCH_RANGES = MetricRanges(
    metric_name="Fundamental Frequency (F0)",
    unit="Hz",
    masculine=Range("Masculine", 85, 150),
    androgynous=Range("Androgynous", 150, 180),
    feminine=Range("Feminine", 180, 255),
)

# --- Formant Frequencies ---
# These are whole-recording medians and inherently approximate.
# Formant values depend heavily on which vowels are being spoken.
# These ranges represent general tendencies across typical speech.

# F1 (tongue height / jaw opening)
# Male typical: ~350-600 Hz, Female typical: ~400-700 Hz
F1_RANGES = MetricRanges(
    metric_name="First Formant (F1)",
    unit="Hz",
    masculine=Range("Masculine", 300, 500),
    androgynous=Range("Androgynous", 500, 600),
    feminine=Range("Feminine", 600, 800),
)

# F2 (tongue front-back position / vocal tract shaping)
# Retained only for legacy/per-vowel descriptive labeling. Primary resonance
# classification now uses vowel-independent formant dispersion instead.
F2_RANGES = MetricRanges(
    metric_name="Second Formant (F2)",
    unit="Hz",
    masculine=Range("Masculine", 1000, 1500),
    androgynous=Range("Androgynous", 1500, 1700),
    feminine=Range("Feminine", 1700, 2300),
)

# F3 (speaker individuality / vocal tract shape)
# Male typical: ~2400-2800 Hz, Female typical: ~2800-3300 Hz
F3_RANGES = MetricRanges(
    metric_name="Third Formant (F3)",
    unit="Hz",
    masculine=Range("Masculine", 2400, 2700),
    androgynous=Range("Androgynous", 2700, 2900),
    feminine=Range("Feminine", 2900, 3400),
)

# --- Formant Dispersion / VTL proxy ---
# Whole-recording dispersion provides a vowel-independent resonance estimate.
# Lower dispersion corresponds to a longer vocal tract; higher dispersion
# corresponds to a shorter vocal tract.
# Conservative defaults from the scientific audit's cited typical values:
# male ~1000 Hz, female ~1200 Hz, with an overlap zone centered at 1050/1150 Hz.
FORMANT_DISPERSION_RANGES = MetricRanges(
    metric_name="Formant Dispersion",
    unit="Hz",
    masculine=Range("Masculine", 900, 1050),
    androgynous=Range("Androgynous", 1050, 1150),
    feminine=Range("Feminine", 1150, 1300),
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

# --- Harmonics-to-Noise Ratio (HNR) ---
# Retained for descriptive display and benchmark continuity only; not used
# for gender classification.
HNR_RANGES = MetricRanges(
    metric_name="Harmonics-to-Noise Ratio",
    unit="dB",
    masculine=Range("Masculine", 10, 20),
    androgynous=Range("Androgynous", 20, 26),
    feminine=Range("Feminine", 26, 35),
)

# Ordered list of all metrics for iteration
ALL_RANGES = [
    PITCH_RANGES,
    FORMANT_DISPERSION_RANGES,
    SPECTRAL_TILT_RANGES,
]
