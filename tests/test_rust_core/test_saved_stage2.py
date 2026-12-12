"""Replay the actual saved-analysis requests through both bindings."""

import base64
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core as core

from tests.helpers.streaming_audio import vowel_like_harmonic
from tests.test_rust_core.replay import REPO
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.timeline import extract_timeline_from_workspace
from vocal_analyzer.perception.features import (
    FEATURE_METHOD_FIELDS,
    FEATURE_NAMES,
    export_feature_vector,
)
from vocal_analyzer.perception.pvqd_voice_quality import (
    PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE,
    load_pvqd_voice_quality_artifact,
)

MODEL = REPO / "src/vocal_analyzer/perception" / PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE
WASM = Path(os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm"))
NODE = """
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { loadVocalCore } from './web/vocal-core/vocal-core.ts';
const mod = new WebAssembly.Module(readFileSync(process.argv[1]));
const clean = {count: 0, bytes: 0};
const instantiate = WebAssembly.instantiate;
let trapped = false;
WebAssembly.instantiate = async (...args) => {
  const { exports } = await instantiate(...args);
  return { exports: { ...exports, saved_stage2_run() {
    throw new WebAssembly.RuntimeError("injected trap");
  }}};
};
const fault = await loadVocalCore(mod, {onProfileTrap() { trapped = true; }});
WebAssembly.instantiate = instantiate;
assert.throws(() => fault.savedStage2Json('{}', new Float64Array(500)), WebAssembly.RuntimeError);
assert.ok(trapped);
assert.deepEqual(fault.liveAllocations(), clean);

const core = await loadVocalCore(mod);
const rows = JSON.parse(readFileSync(0, "utf8"));
const results = rows.map(([request, data]) => {
  const bytes = Buffer.from(data, 'base64');
  const samples = new Float64Array(bytes.buffer, bytes.byteOffset, bytes.byteLength / 8);
  try { return core.savedStage2Json(request, samples); }
  catch (e) { assert.ok(e instanceof RangeError); return e.message; }
  finally { assert.deepEqual(core.liveAllocations(), clean); }
});
process.stdout.write(JSON.stringify(results));
"""


@pytest.fixture
def replay(monkeypatch):
    requests, native = [], []
    run = core.saved_stage2_json

    def capture(request, samples=None):
        pcm = np.asarray([] if samples is None else samples, dtype="<f8")
        requests.append((request, base64.b64encode(pcm.tobytes()).decode()))
        try:
            response = run(request, samples)
        except ValueError as error:
            native.append(str(error))
            raise
        native.append(response)
        return response

    monkeypatch.setattr(core, "saved_stage2_json", capture)
    yield requests
    # Compare round-tripping decimal strings, including the sign of zero and all nulls.
    wasm = subprocess.run(
        ["node", "--input-type=module", "-e", NODE, WASM],
        cwd=REPO,
        input=json.dumps(requests),
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    assert json.loads(wasm.stdout) == native


@pytest.mark.requires_node
@pytest.mark.parametrize(
    "case", ["speech", "vowel", "high", "breathy", "rough", "clipped", "noisy"]
)
def test_stage2_recordings(replay, case):
    if case == "speech":
        sound = parselmouth.Sound(str(REPO / "web/app/sample/sample.wav"))
    else:
        x, rate = vowel_like_harmonic(duration_s=1.5, f0_hz=330 if case == "high" else 180)
        if case == "rough":
            x = x + 0.1 * np.sin(2 * np.pi * 92 * np.arange(len(x)) / rate)
        if case == "clipped":
            x = np.clip(x * 6, -1, 1)
        if case in ("breathy", "noisy"):
            noise = np.random.default_rng(7).normal(0, 0.04, len(x))
            x = x + noise
            if case == "noisy":
                x = np.concatenate((noise[:8000], x, noise[-8000:]))
        sound = parselmouth.Sound(x, rate)
    workspace = prepare_analysis_workspace(sound, config=AnalysisConfig())
    result = analyze_workspace(workspace)
    timeline = extract_timeline_from_workspace(workspace)
    assert timeline.pitch_contour and timeline.intensity_contour and timeline.formant_tracks
    assert timeline.waveform_samples and result.harmonicity.mean_hnr_db is not None
    if case in ("noisy", "clipped"):
        reason = "low_snr" if case == "noisy" else "clipping_detected"
        assert reason in result.metric_evidence["voice_quality"].reasons
        assert result.metric_evidence["voice_quality_perception"].reasons == ("low_signal_quality",)
    vector = export_feature_vector(result)
    if prediction := result.voice_quality_perception:
        artifact = load_pvqd_voice_quality_artifact()
        expected = np.clip(artifact.model.predict(vector.as_array())[0], 0, 100)
        scores = [
            prediction.severity,
            prediction.roughness,
            prediction.breathiness,
            prediction.strain,
        ]
        assert np.asarray(scores).tobytes() == expected.tobytes()
    assert {json.loads(req)["action"] for req, _ in replay} >= {
        "features",
        "perception",
        "harmonics",
        "bandwidth",
        "complements",
        "sibilants",
        "scale_grid",
        "timeline",
        "evidence",
        "warnings",
        "failures",
        "coherence",
        "harmonicity",
        "intensity",
    }


def _run(action, **fields):
    return json.loads(core.saved_stage2_json(json.dumps({"action": action, **fields})))


def test_packaged_pvqd_models_are_byte_identical():
    assert (REPO / "rust/crates/vocal-core/assets" / MODEL.name).read_bytes() == MODEL.read_bytes()


@pytest.mark.requires_node
def test_model_pins_and_eligibility(replay):
    artifact = json.loads(MODEL.read_text())
    assert _run("pvqd_contract")["artifact"] == artifact
    assert artifact["model"]["feature_names"] == list(FEATURE_NAMES)
    pins = artifact["method_versions"]
    assert len(pins) == 37 and set(pins) == set(FEATURE_METHOD_FIELDS)
    a = json.loads((REPO / "tests/fixtures/perception_analysis_result.json").read_text())
    a["analysis_method_version"] = pins
    a["formants"].update(reduced_order_search_ran=False, f4_refit_adopted=False)
    # Original scalar outputs for the public sample, before moving inference.
    values = [
        187.8,
        184.2,
        140.1,
        286.3,
        24.0,
        146.2,
        0.606,
        2.15,
        154.6,
        170.5,
        200.5,
        233.3,
        30.0,
        0.128,
        17.8,
        8.41,
        12.45,
        17.34,
        7.23,
        1.708,
        6.299,
        -18.18,
        24.28,
        -7.48,
        547.0,
        1748.3,
        2970.1,
        4066.0,
        1177.9,
        14.86,
        60.27131782945736,
        569.0,
        1839.2,
        2807.5,
        2.5193798449612403,
        5.0,
        0.29696153846153844,
        -42.46,
    ]
    score = _run("perception", analysis=a, values=values)
    assert score["evidence_status"] == "externally_validated"
    assert score["uncertainty_mae"] == artifact["uncertainty_mae"]
    assert [score[k] for k in ("severity", "roughness", "breathiness", "strain")] == [
        22.358451774470694,
        5.846635095810644,
        14.08856302887521,
        15.85002210835631,
    ]
    for field in pins:
        a["analysis_method_version"] = {**pins, field: "other"}
        assert _run("perception", analysis=a)["reasons"] == ["incompatible_model"]
    a["analysis_method_version"] = pins
    for missing in (7, 8):
        row = [None] * missing + values[missing:]
        result = _run("perception", analysis=a, values=row)
        if missing == 7:
            assert result["evidence_status"] == "experimental"
        else:
            assert result["reasons"] == ["insufficient_features"]
    a["voice_quality"]["cpps_db"] = None
    assert _run("perception", analysis=a)["reasons"] == ["insufficient_features"]


@pytest.mark.requires_node
def test_errors_release_buffers_and_allow_another_request(replay):
    for invalid in ("{", "null", '{"action":"timeline","rate":16000,"pitch":[[]]}'):
        with pytest.raises(ValueError, match=r".+"):
            core.saved_stage2_json(invalid, np.ones(123))
    assert _run("candidate", label="S1", phone=True)
    assert not _run("candidate", label="Shush")
    assert _run("sibilants", method="word_gated", rate=16000, phones=True) == "phone_gated"
    assert _run("sibilants", method="word_gated", rate=16000) == "transcript_unavailable"


@pytest.mark.requires_node
def test_timeline_boundaries_and_warning_order(replay):
    request = {
        "action": "timeline",
        "duration": 1,
        "rate": 16000,
        "pitch": [[0.1, 123.25], [0.12, 0]],
        "formants": [[0.12, 501.25, None, 2980], [0.120001, 600, 1400, 2800]],
        "first": 0.125,
        "step": 0.01,
        "intensity": [None, 42.25],
    }
    short = json.loads(core.saved_stage2_json(json.dumps(request), [-0.1234567, 0.5]))
    assert short["waveform_samples"] == [-0.123457, 0.5]
    assert short["pitch_contour"] == [[0.1, 123.2], [0.12, None]]
    assert short["formant_tracks"] == [[0.12, 501.2, None, 2980], [0.12, None, None, None]]
    assert short["intensity_contour"] == [[0.135, 42.2]]
    samples = np.zeros(8001)
    samples[[1, 7999, 8000]] = [-0.4, 0.2, 1]
    long = json.loads(core.saved_stage2_json(json.dumps(request), samples))
    assert long["waveform_sample_rate"] == 8000
    assert long["waveform_samples"] == [0.4, *([0.0] * 3998), 0.2]
    assert _run(
        "warnings", sample_rate_hz=8000, estimated_snr_db=28.5, clipping_fraction=0.001
    ) == [
        "Sample rate is below 16 kHz, so resonance, voice quality H1* and sibilants were not "
        "measured: the recording lacks the high frequencies they need.",
        "Recording appears noisy (signal-to-noise ratio about 28 dB). Pitch is the most reliable "
        "number here. Read resonance with caution; voice-quality numbers, including HNR, are the "
        "most likely to be off.",
        "Recording appears clipped (0.1% of samples at the maximum level). Pitch may still be "
        "usable; read resonance and voice-quality numbers, including HNR, with caution.",
    ]


@pytest.mark.requires_node
def test_ridge_cancellation_halfway_ties_and_clamping(replay):
    artifact = _run("pvqd_contract")["artifact"]
    model = artifact["model"]
    a = json.loads((REPO / "tests/fixtures/perception_analysis_result.json").read_text())
    a["analysis_method_version"] = artifact["method_versions"]
    for weights, terms in zip(
        model["coefficients"],
        ([1e16, 1, -1e16], [1, 2**-53, 2**-90], [-2], [120]),
        strict=True,
    ):
        weights[:] = [*terms, *([0] * (len(weights) - len(terms)))]
    model["intercepts"] = [0.5, 0, 0, 0]
    result = _run("perception", analysis=a, values=[1] * len(FEATURE_NAMES), artifact=artifact)
    assert result["severity"] == 1.5
    assert result["roughness"] == 1.0000000000000002
    assert result["breathiness"] == 0
    assert result["strain"] == 100
