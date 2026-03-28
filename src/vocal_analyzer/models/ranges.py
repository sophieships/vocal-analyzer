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
        """Return 0.0–1.0 position across the full range span.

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
# Male typical: 85–155 Hz (avg ~120 Hz)
# Female typical: 185–255 Hz (avg ~210 Hz)
# Androgynous perception: ~155–185 Hz
PITCH_RANGES = MetricRanges(
    metric_name="Fundamental Frequency (F0)",
    unit="Hz",
    masculine=Range("Masculine", 85, 155),
    androgynous=Range("Androgynous", 155, 185),
    feminine=Range("Feminine", 185, 255),
)

# --- Formant Frequencies ---
# These are whole-recording medians and inherently approximate.
# Formant values depend heavily on which vowels are being spoken.
# These ranges represent general tendencies across typical speech.

# F1 (tongue height / jaw opening)
# Male typical: ~350–600 Hz, Female typical: ~400–700 Hz
F1_RANGES = MetricRanges(
    metric_name="First Formant (F1)",
    unit="Hz",
    masculine=Range("Masculine", 300, 500),
    androgynous=Range("Androgynous", 500, 600),
    feminine=Range("Feminine", 600, 800),
)

# F2 (tongue front-back position / vocal tract length)
# This is the most important formant for gender perception.
# Male typical: ~1000–1700 Hz, Female typical: ~1200–2000 Hz
F2_RANGES = MetricRanges(
    metric_name="Second Formant (F2)",
    unit="Hz",
    masculine=Range("Masculine", 1000, 1500),
    androgynous=Range("Androgynous", 1500, 1700),
    feminine=Range("Feminine", 1700, 2300),
)

# F3 (speaker individuality / vocal tract shape)
# Male typical: ~2400–2800 Hz, Female typical: ~2800–3300 Hz
F3_RANGES = MetricRanges(
    metric_name="Third Formant (F3)",
    unit="Hz",
    masculine=Range("Masculine", 2400, 2700),
    androgynous=Range("Androgynous", 2700, 2900),
    feminine=Range("Feminine", 2900, 3400),
)

# --- Harmonics-to-Noise Ratio (HNR) ---
# Higher HNR = cleaner, less breathy voice.
# Female voices tend toward higher HNR (breathier quality is more complex —
# some breathiness is perceived as feminine, but HNR itself tends higher).
# Male typical: ~10–20 dB, Female typical: ~20–30+ dB
HNR_RANGES = MetricRanges(
    metric_name="Harmonics-to-Noise Ratio",
    unit="dB",
    masculine=Range("Masculine", 10, 20),
    androgynous=Range("Androgynous", 20, 26),
    feminine=Range("Feminine", 26, 35),
)

# Pitch variability (standard deviation of F0)
# Feminine speech tends to have more intonation variation.
# Male typical: ~15–30 Hz std dev, Female typical: ~30–55 Hz
PITCH_VARIABILITY_RANGES = MetricRanges(
    metric_name="Pitch Variability (F0 Std Dev)",
    unit="Hz",
    masculine=Range("Masculine", 10, 25),
    androgynous=Range("Androgynous", 25, 35),
    feminine=Range("Feminine", 35, 60),
)

# Ordered list of all metrics for iteration
ALL_RANGES = [
    PITCH_RANGES,
    PITCH_VARIABILITY_RANGES,
    F1_RANGES,
    F2_RANGES,
    F3_RANGES,
    HNR_RANGES,
]
