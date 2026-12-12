"""Stored analysis sessions: the history.json schema version and the headline keys."""

from typing import Final

# Bumped when the on-disk shape of history.json rows changes in a way that
# requires migration. Reads hard-fail on any other version; run
# `vocal-analyzer migrate` to upgrade local developer data.
SCHEMA_VERSION = "2"

# The metrics a session listing carries as headlines, in display order. Every
# surface that lists or trends sessions (Home, Studio history and Compare, the
# browser catalog) reads this set.
SESSION_HEADLINE_KEYS: Final = (
    "f0",
    "formant_dispersion",
    "pitch_expressiveness",
    "resonance_scale",
)

# Only these recording conditions belong in the listing. Paths and dates stay in the report.
CAPTURE_FIELDS: Final = (
    "sample_rate",
    "setup_fingerprint",
    "effective_bandwidth_hz",
    "noise_floor_dbfs",
    "estimated_snr_db",
    "spl_stability_db",
)
