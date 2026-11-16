"""Tests of the Rust estimator core (docs/adr/0012-rust-estimator-core.md).

They run the core through its Python binding, ``vocal_analyzer_core``, which
``make rust-develop`` installs. Without the binding this directory is not collected; the
CI job "Rust core" sets ``VOCAL_REQUIRE_RUST_CORE=1``, which makes a missing binding a
collection error instead, so CI cannot drop these tests silently.
"""

from __future__ import annotations

import importlib.util
import os

if importlib.util.find_spec("vocal_analyzer_core") is None:
    if os.environ.get("VOCAL_REQUIRE_RUST_CORE") == "1":
        raise RuntimeError(
            "VOCAL_REQUIRE_RUST_CORE=1, but vocal_analyzer_core is not installed; "
            "run make rust-develop."
        )
    collect_ignore_glob = ["test_*.py"]
