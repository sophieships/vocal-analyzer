"""Execute the same binding and command probes in native Python and Pyodide."""

import gc
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import parselmouth
from parselmouth import praat

from vocal_analyzer.engine.pitch import extract_pitch_frame_track
from vocal_analyzer.engine.voice_quality import extract_cpps
from vocal_analyzer.engine.voice_quality_perturbation import (
    extract_ltas_measures,
    extract_perturbation_measures,
)


def run_operations(fixture):
    sound = parselmouth.Sound(str(fixture))
    results = {}

    def check(name, operation):
        try:
            results[name] = {"status": "passed", "result": operation()}
        except Exception as error:
            results[name] = {
                "status": "failed",
                "error_type": type(error).__name__,
                "error": str(error),
            }

    def array_ownership():
        samples = sound.values.copy()
        owner = parselmouth.Sound(samples, sound.sampling_frequency)
        samples[:] = 0
        assert np.array_equal(owner.values, sound.values)
        view = owner.values
        del owner
        gc.collect()
        assert np.array_equal(view, sound.values)
        return {"dtype": str(view.dtype), "samples": view.size, "retains_owner": True}

    def resample():
        stereo = parselmouth.Sound(
            np.vstack([sound.values, sound.values * 0.5]), sound.sampling_frequency
        )
        mono = stereo.convert_to_mono()
        assert np.allclose(mono.values, sound.values * 0.75, rtol=0, atol=1e-15)
        converted = mono.resample(22050, 50)
        assert converted.sampling_frequency == 22050
        assert abs(converted.duration - sound.duration) <= 1 / 22050
        return {"sample_rate_hz": converted.sampling_frequency, "samples": converted.n_samples}

    def dispatch():
        intensity = sound.to_intensity(75, None, True)
        called = praat.call(sound, "To Intensity", 75, 0, "yes")
        assert np.allclose(intensity.values, called.values, rtol=0, atol=1e-12)
        formants = sound.to_formant_burg(0.01, 5, 5500, 0.025, 50)
        called_formants = praat.call(sound, "To Formant (burg)", 0.01, 5, 5500, 0.025, 50)
        value = formants.get_value_at_time(1, 0.5)
        via_command = praat.call(called_formants, "Get value at time", 1, 0.5, "Hertz", "Linear")
        assert math.isfinite(value) and abs(value - via_command) < 1e-10
        return {"intensity_frames": intensity.n_frames, "f1_hz": value}

    def spectral_commands():
        cpps = extract_cpps(sound)
        perturbation = extract_perturbation_measures(
            sound, extract_pitch_frame_track(sound, adaptive=False)
        )
        ltas = extract_ltas_measures(sound)
        assert cpps is not None and math.isfinite(cpps)
        assert perturbation is not None and ltas is not None
        assert math.isfinite(perturbation.jitter_local_percent)
        assert math.isfinite(perturbation.shimmer_local_percent)
        silence = parselmouth.Sound(np.zeros(16000), 16000)
        assert extract_perturbation_measures(silence, extract_pitch_frame_track(silence)) is None
        spectrum = sound.to_spectrum()
        assert np.isfinite(spectrum.values).all()
        return {
            "cpps_db": cpps,
            "jitter_percent": perturbation.jitter_local_percent,
            "shimmer_percent": perturbation.shimmer_local_percent,
            "spectrum_bins": spectrum.values.shape[1],
        }

    def file_roundtrips():
        decoded = {}
        with TemporaryDirectory() as directory:
            for format_name in ("WAV", "AIFF", "FLAC"):
                path = Path(directory) / f"sound.{format_name.lower()}"
                sound.save(str(path), format_name)
                copy = parselmouth.Sound(str(path))
                assert copy.values.shape == sound.values.shape
                assert copy.sampling_frequency == sound.sampling_frequency
                assert np.max(np.abs(copy.values - sound.values)) <= 1 / 32768
                decoded[format_name] = {"samples": copy.n_samples, "channels": copy.n_channels}
        return decoded

    def exceptions():
        errors = []
        with TemporaryDirectory() as directory:
            malformed = Path(directory) / "invalid.wav"
            malformed.write_bytes(b"this is not an audio file")
            for operation in (
                lambda: praat.call(sound, "Command that does not exist"),
                lambda: parselmouth.Sound(str(malformed)),
            ):
                try:
                    operation()
                except parselmouth.PraatError as error:
                    errors.append(type(error).__name__)
        assert len(errors) == 2
        assert sound.to_pitch_ac().n_frames > 0
        return {"expected_errors": errors, "recovered": True}

    for name, operation in (
        ("array_ownership", array_ownership),
        ("stereo_resample", resample),
        ("direct_and_command_dispatch", dispatch),
        ("spectral_and_multi_object", spectral_commands),
        ("file_roundtrips", file_roundtrips),
        ("exceptions_and_recovery", exceptions),
    ):
        check(name, operation)
    return results


if __name__ == "__main__":
    import sys

    result = run_operations(sys.argv[1])
    print(json.dumps(result, indent=2, allow_nan=False))
    if any(item["status"] != "passed" for item in result.values()):
        raise SystemExit(1)
