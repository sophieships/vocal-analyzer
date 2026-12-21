"""Encode resonance_scale_templates_v1.json into a compact lossless binary for vocal-core.

The JSON template matrix is [64, 330] values rounded to 0.01 dB (exact centi-dB integers).
Encoding each row as second-order deltas with zigzag + Golomb-Rice coding (k=3 for interior
deltas, k=8 for row[0], k=5 for row[1] - row[0]) shrinks the 142 KB JSON to ~13.6 KB with
zero loss, keeping the embedded artifact small in both the repository and vocal_core_wasm.wasm.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "src/vocal_analyzer/engine/artifacts/resonance_scale_templates_v1.json"
TARGET = REPO / "rust/crates/vocal-core/src/resonance_scale_templates_v1.bin"
HEADER = b"VRST"
VERSION = 1
RICE_K0 = 8
RICE_K1 = 5
RICE_K2 = 3


class _BitWriter:
    def __init__(self) -> None:
        self._bytes = bytearray()
        self._cur = 0
        self._nbits = 0

    def put_bit(self, bit: int) -> None:
        self._cur = (self._cur << 1) | (bit & 1)
        self._nbits += 1
        if self._nbits == 8:
            self._bytes.append(self._cur)
            self._cur = 0
            self._nbits = 0

    def put_bits(self, value: int, count: int) -> None:
        for shift in range(count - 1, -1, -1):
            self.put_bit((value >> shift) & 1)

    def put_rice(self, signed_val: int, k: int) -> None:
        zz = (signed_val << 1) if signed_val >= 0 else ((-signed_val << 1) - 1)
        q = zz >> k
        r = zz & ((1 << k) - 1)
        for _ in range(q):
            self.put_bit(1)
        self.put_bit(0)
        self.put_bits(r, k)

    def finish(self) -> bytes:
        if self._nbits:
            self._bytes.append(self._cur << (8 - self._nbits))
        return bytes(self._bytes)


def encode_templates(source: Path = SOURCE) -> bytes:
    data = json.loads(source.read_text(encoding="utf-8"))
    raw = np.asarray(data["templates_db"], dtype=np.float64)
    if raw.ndim != 2:
        raise ValueError(f"Expected 2D templates_db, got shape {raw.shape}")
    rows, cols = raw.shape
    centi = np.rint(raw * 100.0).astype(np.int32)
    if not np.allclose(centi / 100.0, raw, atol=1e-12):
        raise ValueError("Template values are not exact multiples of 0.01 dB")

    writer = _BitWriter()
    for row in centi:
        writer.put_rice(int(row[0]), RICE_K0)
        writer.put_rice(int(row[1] - row[0]), RICE_K1)
        for col in range(2, cols):
            d2 = int(row[col] - 2 * row[col - 1] + row[col - 2])
            writer.put_rice(d2, RICE_K2)

    header = (
        HEADER
        + bytes([VERSION, RICE_K0, RICE_K1, RICE_K2])
        + rows.to_bytes(2, "little")
        + cols.to_bytes(2, "little")
    )
    return header + writer.finish()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the binary is stale.")
    args = parser.parse_args(argv)
    payload = encode_templates()
    if args.check:
        if not TARGET.is_file() or TARGET.read_bytes() != payload:
            print(
                f"{TARGET.relative_to(REPO)} is stale; run "
                f"uv run python scripts/generate_resonance_scale_templates_rust.py",
                file=sys.stderr,
            )
            return 1
        return 0
    TARGET.write_bytes(payload)
    print(f"Wrote {len(payload)} bytes to {TARGET.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
