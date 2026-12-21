"""Compare the native report with the bytes handed back by the bundled worker."""

import json
import subprocess

import numpy as np
import parselmouth
import pytest

from tests.helpers.streaming_audio import vowel_like_harmonic
from tests.test_web.test_browser_entry_provenance import CONFIG, UNHASHED, _browser_entry

NODE = """
const { readFileSync } = require('node:fs');
const { instantiate } = require('./tests/test_web/browser-saved-fixture.ts');
const { savedAnalysis } = require('./web/app/worker/saved-analysis.ts');
const { reportTransport } = require('./web/app/worker/report-transport.ts');
const request = JSON.parse(readFileSync(0));
const samples = new Float32Array(Uint8Array.from(readFileSync(process.argv[1])).buffer);
(async () => {
  const pcm = { samples, sampleRate: Number(process.argv[2]) };
  const { report } = await savedAnalysis(request, pcm, instantiate, () => {});
  process.stdout.write(await reportTransport('saved', report).reportBlob.text());
})();
"""


@pytest.mark.live_python
@pytest.mark.requires_node
@pytest.mark.parametrize(
    "case",
    [
        "speech",
        "vowel",
        "high",
        "clipped",
        "noise",
        "noisy_clipped",
        "edited",
        "speaker",
        "reading",
        "resampled",
    ],
)
def test_saved_report_matches_native(case, tmp_path):
    request = dict(settings={}, config=CONFIG, preferences={}, provenance=UNHASHED)
    x, rate = vowel_like_harmonic(
        f0_hz=330 if case == "high" else 180, sample_rate_hz=48000 if case == "resampled" else 16000
    )
    if case == "resampled":
        # A rail plateau and unvoiced frication cross the source block boundary.
        x = np.tile(x, 6)
        edge = 1 << 18
        noise = np.random.default_rng(5).normal(0, 0.03, 16001)
        x[edge - 8000 : edge + 8000] = np.diff(noise)
        x[edge - 1 : edge + 1] = 1
    if case == "speech":
        x = parselmouth.Sound("web/app/sample/sample.wav").values[0][:80000]
        request["preferences"] = {"target_overrides": {"pitch": {"low": 170.5, "high": 240}}}
    if case in ("clipped", "noisy_clipped"):
        x = np.clip(x * 6, -1, 1)
    if case in ("noise", "noisy_clipped"):
        noise = np.random.default_rng(7).normal(0, 0.04, len(x))
        if case == "noise":
            x = x + noise
        x = np.concatenate((noise[:8000], x, noise[-8000:]))
    if case == "edited":
        request["editedTranscript"] = {
            "schema": 1,
            "edited_at": "2026-10-31T09:00:00+00:00",
            "whisper_words": [{"text": "hello", "start": 0, "end": 0.8}],
            "words": [
                {"text": "hi", "start": 0, "end": 0.229, "changed": True},
                {"text": "there", "start": 0.229, "end": 0.8, "changed": True},
            ],
            "consumed_by": None,
        }
    if case == "reading":
        request["settings"] = {"passage_text": "hi there"}
    if case == "speaker":
        request["settings"] = {"speaker_reference": "reference"}
        rng = np.random.default_rng(9)
        for key in ("speakerEmbedding", "referenceEmbedding"):
            request[key] = [rng.normal(size=256).tolist(), "wespeaker_voxceleb_resnet34", "LM"]
    pcm = x.astype("<f4")
    path = tmp_path / "source.f32"
    pcm.tofile(path)
    inputs = json.dumps(request)
    native = json.loads(
        _browser_entry().analyze_json(
            inputs, pcm.astype(float), rate, lambda _: None, lambda: False
        )
    )["report"]
    result = subprocess.run(
        ["node", "--require", "tsx/cjs", "-e", NODE, str(path), str(rate)],
        input=inputs,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    browser = json.loads(result.stdout)
    for report in (native, browser):
        del report["analysis"]["timestamp"]
        del report["provenance"]["runtime"]
    if case == "noise":
        assert "low_snr" in native["metric_evidence"]["voice_quality"]["reasons"]
    if case == "noisy_clipped":
        pitch = next(m for m in browser["metrics"] if m["key"] == "f0")
        assert pitch["value"] == pytest.approx(180, abs=1)
        assert pitch["extras"]["confidence"] == "low"
        assert pitch["extras"]["confidence_reasons"] == ["low_snr", "clipping_detected"]
    assert browser == native
