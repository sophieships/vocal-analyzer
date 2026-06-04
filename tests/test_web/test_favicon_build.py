"""Contracts for the favicon generator and the assets it commits.

These cover the parts of ``scripts/build_favicon.py`` that need no
``rsvg-convert``: the hand-rolled ICO struct packing and the SVG markup
template. ``test_static_assets.py`` separately covers that the assets are
served and structurally valid.
"""

from __future__ import annotations

import struct
from pathlib import Path

from scripts.build_favicon import APPLE_TOUCH_SIZE, _pack_ico, _svg_markup

STATIC_DIR = Path("src/vocal_analyzer/web/static")


def test_pack_ico_lays_out_frames_and_encodes_256_as_zero() -> None:
    frames = [(16, b"first-frame-bytes"), (256, b"second-frame-longer-bytes")]
    blob = _pack_ico(frames)

    reserved, image_type, count = struct.unpack_from("<HHH", blob, 0)
    assert (reserved, image_type, count) == (0, 1, len(frames))

    directory_end = 6 + 16 * len(frames)
    for index, (size, payload) in enumerate(frames):
        entry = 6 + 16 * index
        width = blob[entry]
        height = blob[entry + 1]
        bit_count = struct.unpack_from("<H", blob, entry + 6)[0]
        image_size = struct.unpack_from("<I", blob, entry + 8)[0]
        image_offset = struct.unpack_from("<I", blob, entry + 12)[0]

        # 256 must be encoded as a zero byte in the directory entry.
        assert (width, height) == (size % 256, size % 256)
        assert bit_count == 32
        assert image_size == len(payload)
        assert blob[image_offset : image_offset + image_size] == payload

    # Payloads are laid out contiguously, in order, right after the directory —
    # this is the offset arithmetic most likely to break under a refactor.
    first_offset = struct.unpack_from("<I", blob, 6 + 12)[0]
    second_offset = struct.unpack_from("<I", blob, 6 + 16 + 12)[0]
    assert first_offset == directory_end
    assert second_offset == directory_end + len(frames[0][1])


def test_svg_markup_matches_committed_favicon() -> None:
    # Pure-text determinism guard (no rsvg/libpng involved): catches a hand
    # edit of favicon.svg or a tweak to WAVE_PATH/SPECTRUM/STROKE_WIDTH that
    # was not regenerated. Deliberately not a PNG/ICO byte comparison — those
    # depend on the local librsvg version and would be flaky across machines.
    committed = (STATIC_DIR / "favicon.svg").read_text(encoding="utf-8")
    assert _svg_markup(corner_radius=56) == committed


def test_apple_touch_icon_is_opaque_square() -> None:
    data = (STATIC_DIR / "apple-touch-icon.png").read_bytes()

    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack_from(">II", data, 16)
    color_type = data[25]

    assert width == height == APPLE_TOUCH_SIZE
    # iOS masks the corners itself, so the icon must be a full-bleed opaque
    # square; a transparent (alpha) icon would leak the wallpaper. Color types
    # 4 and 6 are the ones that carry an alpha channel.
    assert color_type not in (4, 6)
