"""Art: a picture from the media folder, filling the screen."""

from __future__ import annotations

from PIL import Image, ImageOps

from .common import dither_levels


def render_art(path: str, width: int, height: int) -> Image.Image:
    """Scale to cover the whole screen (cropping the edges), then dither to 16 greys."""
    with Image.open(path) as src:
        src.seek(0)  # first frame of an animation
        img = ImageOps.exif_transpose(src).convert("L")
    img = ImageOps.fit(img, (width, height), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
    return dither_levels(img)
