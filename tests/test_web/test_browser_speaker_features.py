"""Check the browser's WeSpeaker model input against the installed recipe."""

import subprocess

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.neural.speaker_embedding import compute_speaker_features


@pytest.mark.requires_node
@pytest.mark.live_python
@pytest.mark.parametrize("rate", [16000, 22050, 32000, 44100, 48000, 96000])
def test_browser_speaker_features_match_installed(rate):
    samples = np.random.default_rng(18).normal(0, 0.15, rate // 4 + 11).astype("f4")
    expected = compute_speaker_features(parselmouth.Sound(samples, rate))[0]
    raw = subprocess.check_output(
        [
            "node_modules/.bin/tsx",
            "-e",
            """
            import {speakerFeatures} from './web/app/worker/speaker-features';
            import {loadVocalCore} from './web/vocal-core/vocal-core';
            import {readFileSync} from 'node:fs';
            const bytes = readFileSync(0);
            const pcm = new Float32Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 4);
            const wasm = readFileSync('web/vocal-core/vocal_core_wasm.wasm');
            loadVocalCore(new WebAssembly.Module(wasm)).then(core => {
              const {features} = speakerFeatures(core, pcm, Number(process.argv[1]));
              process.stdout.write(Buffer.from(features.buffer));
            });
            """,
            str(rate),
        ],
        input=samples.tobytes(),
    )
    actual = np.frombuffer(raw, dtype="f4").reshape(-1, 80)
    np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=0)
