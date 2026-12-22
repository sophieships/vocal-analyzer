"""Map metric keys to their sections of the user guide.

The web app's Explain sheets read these for their Read more links. Values have the shape
``<slug>[#<anchor>]``.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Final

_RAW: Final[dict[str, str]] = {
    "f0": "pitch#median-f0",
    "pitch_expressiveness": "pitch#expressiveness",
    "pitch_range": "pitch#pitch-range",
    "formant_dispersion": "resonance#formant-dispersion",
    "resonance_f1_f3": "resonance#resonance-f1f3",
    "resonance_scale": "resonance#resonance-scale",
    "hnr_db": "quality#hnr-clarity",
    "cpps_db": "quality#cpps",
    "voice_quality": "quality#voice-quality-h1",
    "voice_quality_perception": "quality#voice-quality-estimated",
    "sibilant_cog": "quality#sibilant-cog",
    "speaker_similarity": "quality#speaker-similarity",
}


METRIC_DOCS: Final[MappingProxyType[str, str]] = MappingProxyType(_RAW)


def docs_href(metric_key: str) -> str | None:
    """Return the absolute ``/docs/...`` URL for a metric key, or ``None``.

    The frontend omits the "Read more" link for a key without a page.
    """
    ref = METRIC_DOCS.get(metric_key)
    if ref is None:
        return None
    return f"/docs/{ref}"
