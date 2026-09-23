"""Diagnose native/WASM sample-window selection; this is not a release tolerance gate."""

import argparse
import json
import math
from pathlib import Path

import numpy as np

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("native", type=Path)
parser.add_argument("browser", type=Path)
args = parser.parse_args()
native = json.loads(args.native.read_text())
browser = json.loads(args.browser.read_text())["result"]
fn, fb = native["formant"], browser["formant"]
assert all(t == math.fma(i, fn["dx"], fn["x1"]) for i, t in enumerate(fn["times"]))
assert all(t == fb["x1"] + i * fb["dx"] for i, t in enumerate(fb["times"]))
r = native["resampled"]
duration = r["nx"] * r["dx"]
nframes = len(fn["times"])
assert fn["x1"] == r["x1"] + 0.5 * math.fma(-(nframes - 1), fn["dx"], duration - r["dx"])
assert fb["x1"] == r["x1"] + 0.5 * (duration - r["dx"] - (nframes - 1) * fn["dx"])
shift = np.array(fn["samples_python"]) != np.array(fb["samples_python"])
formant_delta = np.max(abs(np.array(fn["values"]) - np.array(fb["values"])), axis=1)
# Diagnostic separation of roundoff-sized differences from shifted-window output.
assert set(np.flatnonzero(shift)) == set(np.flatnonzero(formant_delta > 1e-6))
c = native["cepstrogram"]
assert (c["x1"], c["dx"], c["nx"]) == tuple(browser["cepstrogram"][k] for k in ("x1", "dx", "nx"))
ctn = [math.fma(i, c["dx"], c["x1"]) for i in range(c["nx"])]
ctb = [c["x1"] + i * c["dx"] for i in range(c["nx"])]


def sample_indices(times):
    return np.array([math.floor(((t - 0.05 - r["x1"]) / r["dx"] + 1) + 0.5) for t in times])


cepstral_shift = sample_indices(ctn) != sample_indices(ctb)
cvn, cvb = np.array(c["values"]), np.array(browser["cepstrogram"]["values"])
relative = np.max(abs(cvn - cvb), axis=0) / np.max(abs(cvn), axis=0)
assert set(np.flatnonzero(cepstral_shift)) == set(np.flatnonzero(relative > 1e-6))
result = {
    "formant": {
        "frame_count": nframes,
        "native_x1": fn["x1"],
        "browser_x1": fb["x1"],
        "native_all_frame_times_match_fma": True,
        "browser_all_frame_times_match_separate_operations": True,
        "predicted_one_sample_shifts": int(shift.sum()),
        "all_substantive_raw_drift_frames_match_predicted_shift": True,
        "max_raw_hz_delta_shifted_frames": float(formant_delta[shift].max()),
        "max_raw_hz_delta_unshifted_frames": float(formant_delta[~shift].max()),
        "shifted_frame_indices_zero_based": np.flatnonzero(shift).tolist(),
    },
    "cepstrogram": {
        "frame_count": c["nx"],
        "predicted_one_sample_shifts": int(cepstral_shift.sum()),
        "all_substantive_column_drift_matches_predicted_shift": True,
        "max_relative_column_delta_shifted_frames": float(relative[cepstral_shift].max()),
        "max_relative_column_delta_unshifted_frames": float(relative[~cepstral_shift].max()),
    },
    "resampled_audio_max_absolute_delta": float(
        np.max(abs(np.array(r["values"]) - np.array(browser["resampled"]["values"])))
    ),
}
print(json.dumps(result, indent=2))
