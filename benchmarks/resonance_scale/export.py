"""Write a trained resonance scale template set as the engine's packaged artifact.

Templates are rounded to 0.01 dB; the artifact states the grid, which the engine checks
on load, and the training provenance.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from vocal_analyzer.engine.resonance_scale import (
    TEMPLATES_RESOURCE,
    TEMPLATES_SCHEMA_VERSION,
    grid_description,
    templates_from_artifact,
)

PACKAGED_PATH = Path("src/vocal_analyzer/engine") / TEMPLATES_RESOURCE


def artifact_text(templates: np.ndarray, provenance: dict[str, object]) -> str:
    """The artifact as JSON text, one template per line."""
    payload = {
        "schema_version": TEMPLATES_SCHEMA_VERSION,
        "grid": grid_description(),
        "provenance": provenance | {"template_count": int(templates.shape[0])},
        "templates_db": [[round(float(v), 2) for v in row] for row in templates],
    }
    templates_from_artifact(payload)
    head = json.dumps({k: v for k, v in payload.items() if k != "templates_db"}, indent=2)
    rows = ",\n    ".join(json.dumps(row) for row in payload["templates_db"])
    return f'{head[:-2]},\n  "templates_db": [\n    {rows}\n  ]\n}}\n'
