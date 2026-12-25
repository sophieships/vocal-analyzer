"""Reference-band definitions for acoustic cues, based on published data.

These ranges are **reference overlays** used to contextualize acoustic cues,
not clinically validated predictors of listener judgment. Acoustic measures
are correlates of gender perception, not determinants of it; self-perception
and listener perception are separate dimensions (Diamant & Amir 2021).

Range boundaries are approximate and derived from multiple studies. They
describe general central tendencies in published corpora, not hard cutoffs.
Individual variation is significant, and language, age, and speaking style
all influence perception.

Key sources:
- Leung et al. (2018): F0 accounts for ~42% of gender perception variance
- Gelfer & Bennett (2013), Holmberg et al. (2010):
  F0 boundary calibration
- Pisanski & Rendall (2011): Listeners prioritize formants over F0 when rating
  size, masculinity/femininity, and attractiveness in cue-conflict trials
- Reby & McComb (2003): formant-dispersion regression method
- Klatt & Klatt (1990): Spectral tilt (H1-H2) gender differences

Validation depth (in decreasing order):
- Pitch has the strongest direct perceptual validation of the cues in this
  module, and is used as a reference overlay on that basis.
- Formant dispersion is treated as a whole-recording **resonance proxy**.
  It tracks apparent vocal-tract size and is useful for trend tracking,
  but has weaker direct perceptual validation than speaking F0. The
  dispersion bands are continuity-oriented heuristics, not clinical
  cutoffs.
- Spectral-tilt ranges are not overlaid on any display — voice quality is
  presented descriptively. They stay defined because the F0/tilt coherence
  metric (``engine.coherence``) reads them as a reference band via each
  profile's ``metric_targets``.
- Pitch expressiveness uses one shared 3-6 ST continuity target for every
  reference profile. It is editable and useful for goal tracking, but it is
  deliberately not a gender-classification range.

Goal profiles (``models.profiles``) wrap these bands: each profile's
``metric_targets`` holds ``MetricRanges``, and ``show_classification``
turns classification off.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Range:
    """A labeled numeric range."""

    label: str
    low: float
    high: float


@dataclass(frozen=True)
class MetricRanges:
    """Reference bands for a single acoustic metric.

    The three ranges may overlap (the androgynous pitch range sits across
    the masculine and feminine edges). Classification uses the androgynous
    range as the middle bin: below it is masculine, inside it androgynous,
    at or above its top feminine. These bands are reference overlays used
    for descriptive interpretation, not clinical classification of the
    speaker.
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
                contract.
        """
        if value is None:
            raise TypeError(
                f"{self.metric_name}.classify() requires a numeric value, "
                "not None. Guard upstream — missing measurements should "
                "be rendered as 'unavailable', not classified."
            )
        if value < self.androgynous.low:
            return "masculine"
        elif value < self.androgynous.high:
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
# Both are adult speaking-pitch production ranges. The androgynous range is
# this app's convention, with no listener test behind it. Clinical sources
# differ: 145-165 Hz is where men's and women's averages overlap (Davies &
# Goldberg 2006), and 150-185 Hz has been called gender ambiguous (Leyns et
# al. 2021). The band overlaps both production ranges. Profile target bands
# are set separately in ``vocal-core``.
PITCH_RANGES = MetricRanges(
    metric_name="Fundamental Frequency (F0)",
    unit="Hz",
    masculine=Range("Masculine", 90, 155),
    androgynous=Range("Androgynous", 145, 175),
    feminine=Range("Feminine", 165, 255),
)

# --- Formant Dispersion / resonance proxy ---
# Whole-recording dispersion provides a vowel-independent size/resonance
# proxy. Lower dispersion corresponds to a longer apparent vocal tract;
# higher dispersion corresponds to a shorter apparent vocal tract.
#
# These bands are CONTINUITY-ORIENTED HEURISTICS, not clinically
# validated perceptual cutoffs. Formant dispersion has weaker direct
# perceptual validation than speaking F0, so treat this overlay as a
# trend-tracking reference rather than a definitive perceptual result.
#
# Boundaries follow the 2026 scientific audit (§10) — "Option B":
# round numbers centered on the audit's stated overlap
# region (~1050-1170 Hz), with the feminine onset at 1175 Hz aligning
# with the audit's stated female central tendency of 1120-1210 Hz.
# Per the audit:
#
# - Adult males: VTL ~15.5-18.8 cm → dispersion ~930-1130 Hz, central
#   tendency ~990-1050 Hz
# - Adult females: VTL ~14.0-17.5 cm → dispersion ~1000-1250 Hz, central
#   tendency ~1120-1210 Hz
# - The ~15% adult formant-spacing gap between those central tendencies is
#   this project's continuity-oriented heuristic (aligned with published adult
#   vowel measurements such as Hillenbrand et al. 1995), not a figure from
#   Pisanski & Rendall (2011), which measured 5-6% perceptual JNDs and
#   cue-conflict prioritization of formants over F0.
#
# The displayed floor stays at 990 Hz from V2 Phase 2; Option B
# widened the androgynous overlap zone from 1050-1150 to 1100-1175 to
# match the audit's overlap range.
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

# --- Pitch expressiveness (F0 standard deviation in semitones) ---
# Conversational speech varies substantially with language, task, affect, and
# speaking style. The app therefore uses a deliberately broad 3-6 ST target as
# a CONTINUITY-ORIENTED HEURISTIC, not a normative or gender-perceptual cutoff.
# All three named fields carry the same band so the existing profile model can
# target it consistently while ``classify_metrics`` keeps expressiveness out of
# masculine/androgynous/feminine classification.
# One shared instance, not three equal literals: the identity makes it
# structurally impossible for the profiles to drift apart on a metric that is
# deliberately not gender-coded.
_EXPRESSIVENESS_CONTINUITY = Range("Continuity target", 3.0, 6.0)

EXPRESSIVENESS_RANGES = MetricRanges(
    metric_name="Pitch Expressiveness",
    unit="ST",
    masculine=_EXPRESSIVENESS_CONTINUITY,
    androgynous=_EXPRESSIVENESS_CONTINUITY,
    feminine=_EXPRESSIVENESS_CONTINUITY,
)

# Ordered list of all classified metrics for iteration
ALL_RANGES = [
    PITCH_RANGES,
    FORMANT_DISPERSION_RANGES,
]
