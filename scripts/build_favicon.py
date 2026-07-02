"""Generate the app icon family from a single source design.

One mark, rendered everywhere: a dark rounded tile with a bold waveform
stroked in the masc->andro->fem gradient (``--masc`` blue, ``--andro``
yellow, ``--fem`` pink) — the same gender-spectrum axis the analyzer
measures, drawn as a continuous spectrum rather than discrete points.

Outputs (all written into ``src/vocal_analyzer/web/static``):

* ``favicon.svg`` — scalable primary icon (browser tabs prefer this).
* ``favicon.ico`` — multi-size PNG-compressed bundle (16/32/48/64/128/256).
* ``apple-touch-icon.png`` — 180px full-bleed square (iOS applies its own mask).
* ``icon-192.png`` / ``icon-512.png`` — PWA manifest icons (rounded tile).
* ``icon-maskable-512.png`` — full-bleed manifest icon with the wave pulled
  into the central safe zone, for launchers that apply their own mask.

Requires the ``rsvg-convert`` binary (``brew install librsvg``). The
generated assets are committed, so this script is only needed when the
design changes; it is not part of CI. The script's logic is deterministic
(no timestamps in the ICO), but the PNG bytes come from ``rsvg-convert`` /
libpng — regenerating with a different librsvg version may legitimately
change the committed binaries.

Run via ``make favicon`` (which invokes ``uv run python scripts/build_favicon.py``).
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import sys
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent.parent / "src" / "vocal_analyzer" / "web" / "static"

# Palette mirrors app.css :root tokens (--bg, --masc, --andro, --fem); keep
# in sync by hand — nothing enforces it automatically.
BACKGROUND = "#0F1117"
SPECTRUM = (("0", "#4A90D9"), ("0.5", "#E6C04A"), ("1", "#D94A8C"))

# Single waveform stroke: rise to one peak, fall through to one trough, level
# off. Bold and distinct so it survives a 16px browser tab.
WAVE_PATH = "M38 128 C64 128 72 78 104 78 C136 78 120 178 152 178 C184 178 192 128 218 128"
STROKE_WIDTH = 30

ICO_SIZES = (16, 32, 48, 64, 128, 256)
APPLE_TOUCH_SIZE = 180
PWA_SIZES = (192, 512)
MASKABLE_SIZE = 512
# Maskable icons must survive a circular crop of 40% radius. The wave's round
# line caps reach 105/128ths of the half-width from center (past the 102.4
# safe radius in the 256 viewBox), so shrink the stroke — not the tile — to
# 0.9 to pull them inside.
MASKABLE_CONTENT_SCALE = 0.9
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _svg_markup(corner_radius: int, content_scale: float = 1.0) -> str:
    """Return the icon as SVG markup with the given tile corner radius.

    ``content_scale`` shrinks the waveform (not the tile) around the icon
    center — used by the maskable variant to keep the stroke inside the
    launcher-crop safe zone.
    """
    stops = "".join(
        f'<stop offset="{offset}" stop-color="{color}"/>' for offset, color in SPECTRUM
    )
    transform = (
        ""
        if content_scale == 1.0
        else f' transform="translate(128 128) scale({content_scale}) translate(-128 -128)"'
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" '
        'role="img" aria-label="Vocal Analyzer">\n'
        "  <defs>\n"
        '    <linearGradient id="spectrum" x1="38" y1="0" x2="218" y2="0" '
        f'gradientUnits="userSpaceOnUse">{stops}</linearGradient>\n'
        "  </defs>\n"
        f'  <rect width="256" height="256" rx="{corner_radius}" fill="{BACKGROUND}"/>\n'
        f'  <path d="{WAVE_PATH}" fill="none" stroke="url(#spectrum)" '
        f'stroke-width="{STROKE_WIDTH}" stroke-linecap="round" stroke-linejoin="round"'
        f"{transform}/>\n"
        "</svg>\n"
    )


def _render_png(svg: str, size: int) -> bytes:
    """Rasterize SVG markup to a square PNG of the given pixel size."""
    try:
        result = subprocess.run(
            ["rsvg-convert", "-w", str(size), "-h", str(size)],
            input=svg.encode(),
            capture_output=True,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode(errors="replace").strip()
        raise SystemExit(f"rsvg-convert failed to render {size}px: {detail}") from exc
    # check=True only guards the exit code; a zero-exit-but-empty render would
    # otherwise be written out as a corrupt but "successful" committed asset.
    if not result.stdout.startswith(PNG_MAGIC):
        raise SystemExit(f"rsvg-convert produced no PNG data at {size}px.")
    return result.stdout


def _pack_ico(frames: list[tuple[int, bytes]]) -> bytes:
    """Pack ``(size, png_bytes)`` frames into a PNG-compressed ICO container."""
    header = struct.pack("<HHH", 0, 1, len(frames))
    directory = bytearray()
    payload = bytearray()
    offset = len(header) + 16 * len(frames)
    for size, png in frames:
        directory += struct.pack(
            "<BBBBHHII",
            size % 256,  # 0 encodes a 256px dimension
            size % 256,
            0,  # palette colour count (0 for non-paletted)
            0,  # reserved
            1,  # colour planes
            32,  # bits per pixel
            len(png),
            offset,
        )
        payload += png
        offset += len(png)
    return bytes(header) + bytes(directory) + bytes(payload)


def main() -> None:
    if shutil.which("rsvg-convert") is None:
        sys.stderr.write(
            "rsvg-convert is required to build the favicon. Install librsvg:\n"
            "    brew install librsvg\n"
        )
        raise SystemExit(1)

    svg = _svg_markup(corner_radius=56)
    (STATIC_DIR / "favicon.svg").write_text(svg, encoding="utf-8")

    frames = [(size, _render_png(svg, size)) for size in ICO_SIZES]
    (STATIC_DIR / "favicon.ico").write_bytes(_pack_ico(frames))

    # Full-bleed square: iOS rounds the corners itself, so transparent rounded
    # corners would let the wallpaper bleed through.
    apple = _render_png(_svg_markup(corner_radius=0), APPLE_TOUCH_SIZE)
    (STATIC_DIR / "apple-touch-icon.png").write_bytes(apple)

    for size in PWA_SIZES:
        (STATIC_DIR / f"icon-{size}.png").write_bytes(_render_png(svg, size))

    maskable_svg = _svg_markup(corner_radius=0, content_scale=MASKABLE_CONTENT_SCALE)
    (STATIC_DIR / f"icon-maskable-{MASKABLE_SIZE}.png").write_bytes(
        _render_png(maskable_svg, MASKABLE_SIZE)
    )

    print(
        f"Wrote favicon.svg, favicon.ico ({len(frames)} sizes), apple-touch-icon.png, "
        f"icon-{{{', '.join(str(s) for s in PWA_SIZES)}}}.png, "
        f"icon-maskable-{MASKABLE_SIZE}.png"
    )


if __name__ == "__main__":
    main()
