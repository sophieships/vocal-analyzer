import json
import math
from pathlib import Path

import numpy as np
import parselmouth

from vocal_analyzer.engine.analyzer import AnalysisConfig, prepare_analysis_workspace
from vocal_analyzer.engine.voicing import is_near_voiced_time


def run_suite(directory, progress=None):
    w = prepare_analysis_workspace(
        parselmouth.Sound(str(Path(directory) / "cmu-slt-a0001.wav")),
        config=AnalysisConfig(adaptive_pitch=False),
    )
    f = w.formant_analysis.formant
    t = f.get_time_from_frame_number(397)
    v = w.voiced_info.voiced_times
    near = float(v[np.argmin(abs(v - t))])
    return dict(
        frame=396,
        t=t,
        t_hex=t.hex(),
        nearest=near,
        nearest_hex=near.hex(),
        distance=abs(t - near),
        distance_hex=abs(t - near).hex(),
        tolerance_hex=(0.02).hex(),
        gated_in=is_near_voiced_time(t, v),
        fma=math.fma(396, f.dx, f.x1),
        separate=f.x1 + 396 * f.dx,
        x1=f.x1,
        dx=f.dx,
    )


if __name__ == "__main__":
    import sys

    print(json.dumps(run_suite(sys.argv[1])))
