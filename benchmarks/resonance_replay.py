"""Check the research baselines on synthetic vowels and the bundled speech sample."""

import json
import subprocess

import numpy as np
import parselmouth
import vocal_analyzer_core

from benchmarks.contrast_replay import EXAMPLES, _tube_pairs, evaluate
from vocal_analyzer.benchmark_reader.paths import REPO_ROOT
from vocal_analyzer.engine.pitch import extract_pitch_frame_track


def main() -> None:
    pairs = list(_tube_pairs((110,)))
    controls = evaluate(iter(pairs))
    trials = evaluate(iter(pairs), ablate=True)
    for name, counts in controls.items():
        if trials[f"{name}/baseline"] != counts:
            raise ValueError(f"Vowel replay diverged from the bindings for {name}")

    sound = parselmouth.Sound(str(REPO_ROOT / "web/app/sample/sample.wav"))
    track = extract_pitch_frame_track(sound, time_step=0.01)
    pcm = sound.values[0]
    rate = int(sound.sampling_frequency)
    times, pitch = track.times_s, track.frequencies_hz
    speech = json.loads(
        subprocess.check_output(
            [EXAMPLES / "speech_scale", str(rate), str(len(times))],
            input=np.concatenate((times, pitch, pcm)).astype("<f8").tobytes(),
        )
    )
    if speech["baseline"] != vocal_analyzer_core.resonance_scale_batch(pcm, rate, times, pitch):
        raise ValueError("Saved speech replay diverged from the installed binding")
    print(json.dumps({"vowels": trials, "speech": speech}, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
