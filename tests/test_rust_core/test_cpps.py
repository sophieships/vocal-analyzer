"""Black-box CPPS agreement and native/WebAssembly parity on mono PCM."""

from __future__ import annotations

import json
import struct
import subprocess
from pathlib import Path

import numpy as np
import parselmouth
import pytest
import vocal_analyzer_core

from tests.test_rust_core.replay import REPO
from tests.test_rust_core.test_wasm_bit_identity import WASM, _node
from vocal_analyzer.engine.voice_quality import extract_cpps

SAMPLE = REPO / "web/app/sample/sample.wav"


@pytest.mark.parametrize("rate", [8000, 10000, 16000, 25000, 44100, 48000])
def test_speech_matches_saved_reference(rate: int) -> None:
    sound = parselmouth.Sound(str(SAMPLE)).convert_to_mono()
    if rate != 16000:
        sound = parselmouth.Sound(sound.values[0][:16001], 16000).resample(rate, 50)
    expected = extract_cpps(sound)
    assert expected is not None
    assert vocal_analyzer_core.extract_cpps(sound.values[0], rate) == pytest.approx(
        expected, abs=0.05
    )


@pytest.mark.parametrize("rate", [16000, 44100])
def test_padding_across_filter_blocks_matches_whole_recording(rate: int) -> None:
    sample = parselmouth.Sound(str(SAMPLE))
    speech = parselmouth.Sound(sample.values[0][:64000], 16000)
    if rate != 16000:
        speech = speech.resample(rate, 50)
    # Pad to an odd 10 kHz sample count (9.0005 s) so window edges have no half-sample ties.
    pcm = np.pad(speech.values[0], (0, 5 * rate + round(0.0005 * rate)))
    sound = parselmouth.Sound(pcm, rate)
    expected = extract_cpps(sound)
    assert expected is not None
    actual = vocal_analyzer_core.extract_cpps(pcm, rate)
    # Praat filters the entire recording at once. Bypass the Rust filter
    # with that resample to isolate the effect of splitting the transform.
    whole = sound.resample(10000, 50)
    assert actual == pytest.approx(
        vocal_analyzer_core.extract_cpps(whole.values[0], 10000), abs=0.02
    )
    assert actual == pytest.approx(expected, abs=0.05)


def test_short_window_keeps_the_reference_time_origin() -> None:
    pcm = parselmouth.Sound(str(SAMPLE)).values[0][:800]
    expected = extract_cpps(parselmouth.Sound(pcm, 16000))
    assert expected is not None
    assert vocal_analyzer_core.extract_cpps(pcm, 16000) == expected


@pytest.mark.requires_node
@pytest.mark.xdist_group("rust-core-wasm")
def test_cpps_wasm_bits_and_allocations(tmp_path: Path) -> None:
    samples = parselmouth.Sound(str(SAMPLE)).convert_to_mono().values[0][:65000]
    cases = [
        (16000, samples[:800]),
        (44100, samples[:12000]),
        (16000, np.pad(samples[:64000], (0, 80000))),
        (8000, samples[:800]),
        (10000, np.zeros(1500)),
        (16000, samples[:12]),
        (16000, np.full(900, np.nan)),
        (16000, samples),
    ]
    paths = []
    expected = []
    for index, (rate, pcm) in enumerate(cases):
        path = tmp_path / f"{index}.f64"
        pcm.astype("<f8").tofile(path)
        paths.append((rate, str(path)))
        db = vocal_analyzer_core.extract_cpps(pcm, rate)
        expected.append(None if db is None else struct.pack("<d", db).hex())

    script = tmp_path / "cpps.mjs"
    script.write_text(
        f"""
import assert from 'node:assert/strict';
import {{ readFileSync }} from 'node:fs';
import {{ loadVocalCore }} from '{(REPO / "web/vocal-core/vocal-core.ts").as_uri()}';

const core = await loadVocalCore(await WebAssembly.compile(readFileSync(process.argv[2])));
assert.throws(() => core.extractCpps({{ length: 0x10000000 }}, 16000), {{
  name: 'RangeError', message: 'Cannot allocate CPPS input.'
}});
assert.deepEqual(core.liveAllocations(), {{ count: 0, bytes: 0 }});
const results = JSON.parse(readFileSync(0, 'utf8')).map(([rate, path]) => {{
  const raw = readFileSync(path);
  const pcm = new Float64Array(raw.buffer, raw.byteOffset, raw.byteLength / 8);
  const db = core.extractCpps(pcm, rate);
  assert.deepEqual(core.liveAllocations(), {{ count: 0, bytes: 0 }});
  if (db === null) return null;
  const bytes = Buffer.alloc(8);
  bytes.writeDoubleLE(db);
  return bytes.toString('hex');
}});
process.stdout.write(JSON.stringify(results));
""",
        encoding="utf-8",
    )
    result = subprocess.run(
        [_node(), str(script), str(WASM)],
        input=json.dumps(paths),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    assert json.loads(result.stdout) == expected
