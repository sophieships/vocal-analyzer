"""Engine test fixtures."""

import pytest


@pytest.fixture
def fake_burg(monkeypatch):
    monkeypatch.setattr(
        "vocal_analyzer.engine.formant_analysis.burg", lambda sound, **kw: sound.fit(**kw)
    )
