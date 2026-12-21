"""Shared native and Pyodide boundary for saved summaries and contours."""

import json
from typing import Any

import numpy as np

from vocal_analyzer.engine.saved import core


def stage2(action: str, samples: np.ndarray | None = None, **fields: object) -> Any:
    request = json.dumps({"action": action, **fields}, default=vars)
    return json.loads(core.saved_stage2_json(request, samples))
