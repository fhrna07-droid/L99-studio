"""Image and GIF preparation for the 320x480 L99 screen.

The screen tool only accepts GIF frames in "safe colours": every pixel's
max(R, G, B) must be exactly 0 or 255. Ordinary GIFs get refused. This module
converts any picture into safe colours by keeping each pixel's hue at full
brightness and turning darkness into an ordered (Bayer) dot pattern, so normal
GIFs can be uploaded. Ordered dithering is used because it stays still between
frames, so animations don't shimmer.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps, ImageSequence

SCREEN_W, SCREEN_H = 320, 480

_BAYER8 = np.array([
    [0, 32, 8, 40, 2, 34, 10, 42],
    [48, 16, 56, 24, 50, 18, 58, 26],
    [12, 44, 4, 36, 14, 46, 6, 38],
    [60, 28, 52, 20, 62, 30, 54, 22],
    [3, 35, 11, 43, 1, 33, 9, 41],
    [51, 19, 59, 27, 49, 17, 57, 25],
    [15, 47, 7, 39, 13, 45, 5, 37],
    [63, 31, 55, 23, 61, 29, 53, 21],
], dtype=np.float32)
_BAYER8 = (_BAYER8 + 0.5) / 64.0  # thresholds in (0, 1)


def fit(img: Image.Image, mode: str = "fill", bg=(0, 0, 0)) -> Image.Image:
    """Resize to 320x480. 'fill' crops to cover the screen, 'fit' letterboxes."""
    img = ImageOps.exif_transpose(img).convert("RGBA")
    if mode == "fill":
        out = ImageOps.fit(img, (SCREEN_W, SCREEN_H), Image.LANCZOS)
    else:
        out = ImageOps.contain(img, (SCREEN_W, SCREEN_H), Image.LANCZOS)
    canvas = Image.new("RGBA", (SCREEN_W, SCREEN_H), bg + (255,))
    canvas.alpha_composite(out, ((SCREEN_W - out.width) // 2, (SCREEN_H - out.height) // 2))
    return canvas.convert("RGB")


def to_safe_colors(img: Image.Image, dither: bool = True, boost: float = 1.0) -> Image.Image:
    """Return a copy where every pixel has max(R,G,B) of exactly 0 or 255."""
    a = np.asarray(img.convert("RGB"), dtype=np.float32)
    m = a.max(axis=2)
    lit_value = np.clip(m / 255.0 * boost, 0, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        hue = np.where(m[..., None] > 0, a * (255.0 / m[..., None]), 0)
    hue = np.clip(np.rint(hue), 0, 255).astype(np.uint8)
    if dither:
        h, w = m.shape
        thr = np.tile(_BAYER8, (h // 8 + 1, w // 8 + 1))[:h, :w]
        on = lit_value > thr
    else:
        on = lit_value >= 0.5
    on &= m > 0
    out = np.where(on[..., None], hue, 0).astype(np.uint8)
    # The brightest channel must be exactly 255 for every lit pixel.
    mx = out.max(axis=2)
    bad = (mx != 0) & (mx != 255)
    if bad.any():  # only possible through rounding; force the max channel to 255
        idx = out.argmax(axis=2)
        rows, cols = np.nonzero(bad)
        out[rows, cols, idx[rows, cols]] = 255
    return Image.fromarray(out, "RGB")


def is_safe(img: Image.Image) -> bool:
    mx = np.asarray(img.convert("RGB")).max(axis=2)
    return bool(np.all((mx == 0) | (mx == 255)))


@dataclass
class Animation:
    frames: list[Image.Image] = field(default_factory=list)
    durations_ms: list[int] = field(default_factory=list)

    @property
    def avg_ms(self) -> int:
        return int(sum(self.durations_ms) / len(self.durations_ms)) if self.durations_ms else 100


def load_animation(path: str, max_frames: int = 60, every_nth: int = 1) -> Animation:
    """Read an animated GIF/WebP/APNG (or a still image as one frame)."""
    anim = Animation()
    with Image.open(path) as im:
        for i, frame in enumerate(ImageSequence.Iterator(im)):
            if i % max(1, every_nth):
                continue
            anim.frames.append(frame.convert("RGBA").copy())
            anim.durations_ms.append(int(frame.info.get("duration", 100) or 100) * max(1, every_nth))
            if len(anim.frames) >= max_frames:
                break
    return anim


def frame_count(path: str) -> int:
    with Image.open(path) as im:
        return getattr(im, "n_frames", 1)


def prepare_gif(anim: Animation, mode: str = "fill", dither: bool = True,
                boost: float = 1.0) -> list[Image.Image]:
    return [to_safe_colors(fit(f, mode), dither, boost) for f in anim.frames]


def prepare_still(path: str, mode: str = "fill") -> Image.Image:
    with Image.open(path) as im:
        return fit(im, mode)


def export_frames(frames: list[Image.Image]) -> list[str]:
    """Write frames as PNG files into a fresh temp folder; returns their paths."""
    d = Path(tempfile.mkdtemp(prefix="l99studio-"))
    paths = []
    for i, f in enumerate(frames):
        p = d / f"frame_{i:03d}.png"
        f.save(p)
        paths.append(str(p))
    return paths


def export_still(img: Image.Image) -> str:
    d = Path(tempfile.mkdtemp(prefix="l99studio-"))
    p = d / "image.png"
    img.save(p)
    return str(p)
