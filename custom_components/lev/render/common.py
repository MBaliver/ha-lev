"""Drawing helpers and the e-ink output formats.

Every screen ends up as a 16-level grey "P" image whose palette index is the grey
level (0 = black, 15 = white): that is what the panel can show, so the preview in
Home Assistant is exactly what the Lev draws.
"""

from __future__ import annotations

from functools import lru_cache
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
WEIGHTS = {
    "regular": "NotoSans-Regular.ttf",
    "medium": "NotoSans-Medium.ttf",
    "bold": "NotoSans-Bold.ttf",
    "black": "NotoSans-Black.ttf",
}
BLACK = 0
DARK = 0x33
WHITE = 255
LEVELS = 16

GREY_PALETTE = [v for i in range(LEVELS) for v in (i * 17,) * 3]


@lru_cache(maxsize=64)
def font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    """Return Noto Sans in one of WEIGHTS."""
    return ImageFont.truetype(str(FONT_DIR / WEIGHTS[weight]), max(size, 1))


@lru_cache(maxsize=32)
def icon_font(size: int) -> ImageFont.FreeTypeFont:
    """Return the Material Design Icons font."""
    return ImageFont.truetype(str(FONT_DIR / "materialdesignicons.ttf"), max(size, 1))


@lru_cache(maxsize=1)
def _codepoints() -> dict[str, int]:
    with open(FONT_DIR / "mdi.json", encoding="utf-8") as fh:
        return json.load(fh)


def icon_char(name: str | None) -> str | None:
    """Map "mdi:weather-sunny" (or "weather-sunny") to its glyph, None if unknown."""
    if not name:
        return None
    code = _codepoints().get(name.removeprefix("mdi:"))
    return chr(code) if code else None


def draw_icon(
    draw: ImageDraw.ImageDraw, cx: float, cy: float, name: str | None, size: int, fill: int = BLACK
) -> bool:
    """Draw an icon centred on (cx, cy). Returns False when the icon is unknown."""
    char = icon_char(name) or icon_char("help-circle-outline")
    if char is None:
        return False
    f = icon_font(size)
    x0, y0, x1, y1 = f.getbbox(char)
    draw.text((cx - (x0 + x1) / 2, cy - (y0 + y1) / 2), char, font=f, fill=fill)
    return True


def text_width(s: str, f: ImageFont.FreeTypeFont, spacing: float = 0) -> float:
    """Advance width of s, with extra letter spacing."""
    if not spacing:
        return f.getlength(s)
    return sum(f.getlength(c) for c in s) + spacing * max(len(s) - 1, 0)


def fit_font(weight: str, size: int, min_size: int, s: str, max_width: float) -> ImageFont.FreeTypeFont:
    """The largest font from size down to min_size in which s fits max_width."""
    while size > min_size and font(weight, size).getlength(s) > max_width:
        size -= 2
    return font(weight, max(size, min_size))


def ellipsize(s: str, f: ImageFont.FreeTypeFont, max_width: float) -> str:
    """Shorten s with an ellipsis until it fits."""
    if f.getlength(s) <= max_width:
        return s
    while s and f.getlength(s + "…") > max_width:
        s = s[:-1]
    return s.rstrip() + "…"


def draw_text(
    draw: ImageDraw.ImageDraw,
    x: float,
    baseline: float,
    s: str,
    f: ImageFont.FreeTypeFont,
    *,
    fill: int = BLACK,
    align: str = "l",
    spacing: float = 0,
    max_width: float | None = None,
) -> float:
    """Draw s on a baseline, aligned l/m/r on x. Returns the width drawn."""
    if max_width is not None and not spacing:
        s = ellipsize(s, f, max_width)
    width = text_width(s, f, spacing)
    if align == "m":
        x -= width / 2
    elif align == "r":
        x -= width
    if not spacing:
        draw.text((x, baseline), s, font=f, fill=fill, anchor="ls")
        return width
    for c in s:
        draw.text((x, baseline), c, font=f, fill=fill, anchor="ls")
        x += f.getlength(c) + spacing
    return width


def to_levels(img: Image.Image) -> Image.Image:
    """Snap a greyscale drawing to the panel's 16 levels, without dithering (UI, text)."""
    grey = img.convert("L")
    lut = [round(v * (LEVELS - 1) / 255) for v in range(256)]
    out = Image.frombytes("P", grey.size, grey.point(lut).tobytes())
    out.putpalette(GREY_PALETTE)
    return out


def dither_levels(img: Image.Image) -> Image.Image:
    """Floyd-Steinberg a photo down to the panel's 16 levels (art)."""
    palette = Image.new("P", (1, 1))
    palette.putpalette(GREY_PALETTE + [0] * (768 - len(GREY_PALETTE)))
    out = img.convert("RGB").quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)
    out.putpalette(GREY_PALETTE)
    return out


_TRANSPOSE = {
    90: Image.Transpose.ROTATE_270,
    180: Image.Transpose.ROTATE_180,
    270: Image.Transpose.ROTATE_90,
}


def encode(img: Image.Image, fmt: str, rotate: int = 0) -> bytes:
    """Turn a 16-level image into framebuffer bytes.

    gray4: two pixels per byte, the left one in the high nibble, 0 = black.
    gray8: one byte per pixel, 0 = black, 255 = white.
    rotate: degrees clockwise, applied before packing.
    """
    if rotate in _TRANSPOSE:
        img = img.transpose(_TRANSPOSE[rotate])
    if fmt == "gray8":
        return img.convert("L").tobytes()
    return img.tobytes("raw", "P;4")


def to_png(img: Image.Image) -> bytes:
    """PNG of what the panel shows, for previews in Home Assistant."""
    buf = io.BytesIO()
    img.convert("L").save(buf, format="PNG", optimize=False, compress_level=6)
    return buf.getvalue()
