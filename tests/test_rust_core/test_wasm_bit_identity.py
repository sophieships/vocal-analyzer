"""The WebAssembly build of the Rust core computes the same bits as the native build.

Both builds use only basic IEEE float64 operations, which every target rounds alike,
and the ``libm`` crate's transcendental functions, which are plain Rust; Rust never
fuses a multiply and an add on its own. The WebAssembly side runs in node through
``web/vocal-core/vocal-core.ts``, the loader the browser uses.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from tests.test_rust_core.replay import REPO, ReplayStream, replay_streams, rust_decimate

pytestmark = pytest.mark.xdist_group("rust-core-wasm")

STREAMS = replay_streams()
RUNNER = Path(__file__).with_name("wasm_decimate.ts")
WASM = Path(
    os.environ.get(
        "VOCAL_CORE_WASM",
        REPO / "rust/target/wasm32-unknown-unknown/release/vocal_core_wasm.wasm",
    )
)


@pytest.fixture(scope="module")
def wasm_outputs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, np.ndarray]:
    node = shutil.which("node")
    if node is None or not WASM.is_file():
        missing = "node" if node is None else f"{WASM} (make rust-wasm)"
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail(f"VOCAL_REQUIRE_RUST_CORE=1, but {missing} is missing.", pytrace=False)
        pytest.skip(f"{missing} is missing")
    directory = tmp_path_factory.mktemp("wasm-decimate")
    manifest = []
    for index, stream in enumerate(STREAMS):
        input_path = directory / f"{index}.in.f32"
        stream.samples.astype("<f4").tofile(input_path)
        manifest.append(
            {
                "input": str(input_path),
                "output": str(directory / f"{index}.out.f32"),
                "sourceRateHz": stream.sample_rate_hz,
                "chunkSizes": list(stream.chunk_sizes),
            }
        )
    manifest_path = directory / "manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    subprocess.run(
        [node, str(RUNNER), str(WASM), str(manifest_path)], check=True, cwd=REPO, timeout=300
    )
    return {
        stream.name: np.fromfile(directory / f"{index}.out.f32", dtype="<f4")
        for index, stream in enumerate(STREAMS)
    }


@pytest.mark.parametrize("stream", STREAMS, ids=[stream.name for stream in STREAMS])
def test_webassembly_decimator_output_is_bit_identical_to_native(
    stream: ReplayStream, wasm_outputs: dict[str, np.ndarray]
) -> None:
    native = np.concatenate(rust_decimate(stream))
    assert wasm_outputs[stream.name].tobytes() == native.astype("<f4").tobytes()
