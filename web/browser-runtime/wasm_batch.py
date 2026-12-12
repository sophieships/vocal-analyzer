"""Pyodide facade over the current job's disposable VocalCore instance."""

from __future__ import annotations

import re
from typing import Any

import numpy as np


def _call(method: str, *args: Any) -> Any:
    from pyodide.ffi import JsException, JsProxy, jsnull, to_js

    # Resolve on each call so the module cache never retains a finished job.
    from __main__ import _saved_core

    try:
        result = getattr(_saved_core, method)(*(to_js(arg) for arg in args))
    except JsException as error:
        if error.name != "RangeError":
            raise
        raise ValueError(error.message) from error

    def native(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: native(v) for k, v in value.items()}
        return None if value is jsnull else value

    return native(result.to_py() if isinstance(result, JsProxy) else result)


def _fields(method: str, *args: Any) -> dict[str, Any]:
    return {
        re.sub(r"[A-Z]", lambda m: "_" + m[0].lower(), key): value
        for key, value in (_call(method, *args) or {}).items()
    }


def burg_formants(samples, rate, ceiling, count):
    return np.asarray(_call("burgFormants", samples, rate, ceiling, count)).reshape(-1, 11)


def pitch_track(*args):
    return np.asarray(_call("pitchTrack", *args)).reshape(-1, 2)


def extract_cpps(*args):
    return _call("extractCpps", *args)


def hnr_db(samples, rate, *, min_pitch):
    return _call("hnrDb", samples, rate, min_pitch)


def intensity(samples, rate, *, min_pitch):
    return _fields("intensity", samples, rate, min_pitch)


def ltas(*args):
    return _fields("ltas", *args) or None


def harmonics(samples, rate, pitch, formants, bandwidths):
    return _call(
        "harmonics",
        samples,
        rate,
        pitch,
        np.asarray(formants, dtype=float),
        np.asarray(bandwidths, dtype=float),
    )


def perturbation(*args):
    return _call("perturbation", *args)


def sibilant_batch(*args):
    return _call("sibilantBatch", *args)


def resonance_scale_batch(*args):
    return _call("resonanceScaleBatch", *args)


def preprocess_saved_audio(*args):
    return np.asarray(_call("preprocessSavedAudio", *args))


def saved_measure(*args):
    return np.asarray(_call("savedMeasure", *args))


def score_ceiling(*args):
    return np.asarray(_call("scoreCeiling", *args))
