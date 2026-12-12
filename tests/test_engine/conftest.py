"""Engine test fixtures."""

import numpy as np
import pytest

from tests.test_engine import formant_helpers
from vocal_analyzer.engine.saved import measure


@pytest.fixture
def fake_burg(monkeypatch):
    fits = {}

    def score(sound, order, ceiling, times):
        fit = sound.fit(maximum_formant=ceiling, max_number_of_formants=order)
        fits[sound, order, ceiling] = fit
        roughness, medians, widths = formant_helpers._score_formant_track(fit, times)
        rows = np.full((len(times), 10), np.nan)
        for index in range(4, min(order, 5) + 1) if order in (4, 5) else ():
            for i, t in enumerate(times):
                value = fit.get_value_at_time(index, t)
                if 0 < value <= ceiling:
                    rows[i, index - 1] = value
                    rows[i, index + 4] = fit.get_bandwidth_at_time(index, t)
        return [roughness, *medians, *widths, *measure("score", rows)[7:]]

    def burg(sound, *, maximum_formant, max_number_of_formants):
        key = sound, max_number_of_formants, maximum_formant
        if key in fits:
            return fits[key]
        return sound.fit(
            maximum_formant=maximum_formant, max_number_of_formants=max_number_of_formants
        )

    monkeypatch.setattr("vocal_analyzer.engine.formant_scoring.score_ceiling", score)
    monkeypatch.setattr("vocal_analyzer.engine.formant_analysis.burg", burg)
