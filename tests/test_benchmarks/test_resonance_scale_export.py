"""Writing a trained template set as the engine's resonance scale artifact."""

import json

import numpy as np
import pytest

from benchmarks.resonance_scale.export import artifact_text
from vocal_analyzer.engine.resonance_scale import templates_from_artifact

PROVENANCE = {"corpus": "made-up speech", "speakers": 2}


def test_artifact_rounds_templates_to_hundredths_and_reads_back() -> None:
    templates = np.full((2, 330), -12.3456)
    templates[1] = 7.004

    data = json.loads(artifact_text(templates, PROVENANCE))

    read = templates_from_artifact(data)
    assert read.shape == (2, 330)
    assert read[0, 0] == pytest.approx(-12.35)
    assert read[1, 329] == pytest.approx(7.0)
    assert data["provenance"] == {"corpus": "made-up speech", "speakers": 2, "template_count": 2}


def test_templates_on_another_grid_are_refused() -> None:
    with pytest.raises(ValueError, match="finite"):
        artifact_text(np.zeros((2, 300)), PROVENANCE)


def test_an_artifact_whose_grid_differs_is_refused() -> None:
    data = json.loads(artifact_text(np.zeros((1, 330)), PROVENANCE))
    data["grid"]["bins_per_octave"] = 24

    with pytest.raises(ValueError, match="different grid"):
        templates_from_artifact(data)
