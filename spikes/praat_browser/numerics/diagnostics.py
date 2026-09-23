"""Export raw Praat intermediates for a frame-window arithmetic investigation."""

import json
import math

import parselmouth
from parselmouth import praat


def run_diagnostics(path):
    s = parselmouth.Sound(path)
    rs = s.resample(10000, 50)
    f = s.to_formant_burg(maximum_formant=5000)
    times = [f.get_time_from_frame_number(i + 1) for i in range(f.n_frames)]
    power = praat.call(praat.call(s, "To PowerCepstrogram", 60, 0.002, 5000, 50), "To Matrix")
    return {
        "resampled": {
            "dx": rs.dx,
            "x1": rs.x1,
            "nx": rs.n_samples,
            "values": rs.values[0].tolist(),
        },
        "formant": {
            "dx": f.dx,
            "x1": f.x1,
            "times": times,
            "times_hex": [t.hex() for t in times],
            "indices": [rs.get_frame_number_from_time(t) for t in times],
            "samples_python": [math.floor((t - rs.x1) / rs.dx + 1) for t in times],
            "times_python": [f.x1 + i * f.dx for i in range(f.n_frames)],
            "times_fma": [math.fma(i, f.dx, f.x1) for i in range(f.n_frames)],
            "values": [[f.get_value_at_time(n, t) for n in [1, 2, 3]] for t in times],
        },
        "cepstrogram": {
            "dx": power.dx,
            "x1": power.x1,
            "nx": power.nx,
            "values": power.values.tolist(),
        },
    }


def run_suite(directory):
    from pathlib import Path

    return run_diagnostics(str(Path(directory) / "cmu-slt-a0001.wav"))


if __name__ == "__main__":
    import sys

    print(json.dumps(run_diagnostics(sys.argv[1])))
