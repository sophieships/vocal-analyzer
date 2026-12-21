"""Use the shipped module locally and the explicit fresh build for Rust parity."""

import os
import shutil
from pathlib import Path

import pytest

from tests.test_rust_core.replay import REPO

WASM = Path(
    os.environ.get("VOCAL_CORE_WASM", REPO / "web/vocal-core/vocal_core_wasm.wasm")
).resolve()


def wasm_node() -> str:
    node = shutil.which("node")
    if node is None or not WASM.is_file():
        missing = "node" if node is None else str(WASM)
        if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
            pytest.fail(f"VOCAL_REQUIRE_RUST_CORE=1, but {missing} is missing.", pytrace=False)
        pytest.skip(f"{missing} is missing")
    return node
