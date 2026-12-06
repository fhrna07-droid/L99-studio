"""A "now playing" card for the keyboard screen's photo frame.

The L99 screen has no live text display that the PC can drive: its built-in
pages only take numbers, and pictures are written into the screen's flash.
So the card is drawn here as a 320x480 picture (album art, title, artist) and
uploaded to the photo-frame slot when the song changes.

Two limits come from the hardware, and the app respects both:
  * flash wears out with repeated writes, so automatic uploads are spaced out
    and capped per day (see WriteBudget);
  * the panel doesn't always redraw straight after an upload; switching to
    another page on the screen and back, or restarting the screen, shows it.
"""

from __future__ import annotations

import io
import subprocess
import time
from functools import lru_cache
from typing import Optional

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

W, H = 320, 480
ART = 232            # album-art size on the card


# ------------------------------------------------------------------- fonts
@lru_cache(maxsize=None)
def _font_file(pattern: str) -> Optional[str]:
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", pattern],
                             capture_output=True, text=True, timeout=3).stdout.strip()
        return out or None
    except (OSError, subprocess.TimeoutExpired):
        return None


@lru_cache(maxsize=None)
def font(size: int, bold: bool = False, text_hint: str = "") -> ImageFont.ImageFont:
    """A system sans font. text_hint lets fontconfig pick one that has the
    characters (Japanese, Cyrillic, ...)."""
    pattern = "sans:bold" if bold else "sans"
    if text_hint and any(ord(ch) > 0x2FF for ch in text_hint):
        cs = " ".join(f"{ord(ch):x}" for ch in sorted(set(text_hint)) if ord(ch) > 0x2FF)[:400]
        pattern += f":charset={cs}"
    path = _font_file(pattern)
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def _width(draw: ImageDraw.ImageDraw, text: str, f) -> float:
    return draw.textlength(text, font=f)


def _fit_lines(draw, text: str, f, max_w: int, max_lines: int) -> list[str]:
    """Word-wrap to max_lines lines, ending with … when it doesn't fit."""
    words = text.split()
    if not words:
        return []
    lines, cur = [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if _width(draw, trial, f) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
        cur = w
        while _width(draw, cur, f) > max_w and len(cur) > 1:   # one very long word
            lines.append(_ellipsize(draw, cur, f, max_w))
            cur = ""
            break
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(draw, lines[-1] + " …", f, max_w, force=True)
    return lines


def _ellipsize(draw, text: str, f, max_w: int, force: bool = False) -> str:
    if not force and _width(draw, text, f) <= max_w:
        return text
    text = text.rstrip(" …")
    while text and _width(draw, text + "…", f) > max_w:
        text = text[:-1]
    return text.rstrip() + "…"


# ------------------------------------------------------------------- colours
def _rgb(hex_: str) -> tuple[int, int, int]:
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _dominant(img: Image.Image) -> tuple[int, int, int]:
    """A lively colour from the album art, for the accent line."""
    small = img.convert("RGB").resize((24, 24))
    best, score = (90, 140, 255), -1.0
    for r, g, b in small.getdata():
        mx, mn = max(r, g, b), min(r, g, b)
        s = (mx - mn) / 255 * (mx / 255)
        if s > score:
            best, score = (r, g, b), s
    if score < 0.15:          # greyscale cover: keep it neutral but bright
        return (230, 230, 235)
    f = 255 / max(best)       # full brightness reads better on the panel
    return tuple(min(255, int(c * f)) for c in best)


def _round_mask(size: int, radius: int) -> Image.Image:
    m = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), radius * 4, fill=255)
    return m.resize((size, size), Image.LANCZOS)


# ---------------------------------------------------------------------- card
def render(info: dict, art: bytes = b"", accent: str = "#2f7bff") -> Image.Image:
    """info: {"title", "artist", "album", "player"}; art: image file bytes (may be empty)."""
    cover = None
    if art:
        try:
            cover = ImageOps.exif_transpose(Image.open(io.BytesIO(art))).convert("RGB")
        except Exception:  # noqa: BLE001 - any broken image just means "no art"
            cover = None

    if cover is not None:
        tint = _dominant(cover)
        bg = ImageOps.fit(cover, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(28))
        bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.62)
    else:
        tint = _rgb(accent)
        bg = Image.new("RGB", (W, H))
        top, bottom = tint, (8, 10, 16)
        px = bg.load()
        for y in range(H):
            t = min(1.0, y / (H * 0.75))
            c = tuple(int(top[i] * (1 - t) * 0.55 + bottom[i] * (t + (1 - t) * 0.45)) for i in range(3))
            for x in range(W):
                px[x, y] = c

    card = bg.convert("RGBA")
    ax, ay = (W - ART) // 2, 34

    # soft shadow under the art
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((ax + 4, ay + 10, ax + ART + 4, ay + ART + 10), 18,
                                             fill=(0, 0, 0, 170))
    card.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(12)))

    if cover is not None:
        sq = ImageOps.fit(cover, (ART, ART), Image.LANCZOS).convert("RGBA")
    else:
        sq = Image.new("RGBA", (ART, ART), tint + (255,))
        d = ImageDraw.Draw(sq)
        d.rectangle((0, 0, ART, ART), fill=tuple(int(c * 0.35) for c in tint) + (255,))
        nf = font(120, True, "♫")
        d.text((ART / 2, ART / 2), "♫", font=nf, fill=tint + (255,), anchor="mm")
    sq.putalpha(_round_mask(ART, 18))
    card.alpha_composite(sq, (ax, ay))

    d = ImageDraw.Draw(card)
    margin, max_w = 22, W - 44
    y = ay + ART + 26

    title = (info.get("title") or "Nothing playing").strip()
    artist = (info.get("artist") or "").strip()
    album = (info.get("album") or "").strip()
    player = (info.get("player") or "").strip()

    tf = font(27, True, title)
    for line in _fit_lines(d, title, tf, max_w, 2):
        d.text((margin, y), line, font=tf, fill=(255, 255, 255))
        y += 34
    y += 4
    if artist:
        af = font(20, False, artist)
        d.text((margin, y), _ellipsize(d, artist, af, max_w), font=af, fill=tint)
        y += 28
    if album:
        bf = font(16, False, album)
        d.text((margin, y), _ellipsize(d, album, bf, max_w), font=bf, fill=(190, 194, 204))
        y += 24

    # footer: accent line + where it's playing
    d.rounded_rectangle((margin, H - 34, margin + 46, H - 30), 2, fill=tint)
    if player:
        pf = font(13, False, player)
        d.text((W - margin, H - 32), _ellipsize(d, player.capitalize(), pf, 200), font=pf,
               fill=(150, 156, 170), anchor="rm")
    return card.convert("RGB")


# ---------------------------------------------------------------- write budget
class WriteBudget:
    """Keeps automatic screen uploads spaced out and capped per day.

    The log (timestamps of every screen write, manual ones included) lives in
    the config so the cap survives restarts.
    """

    def __init__(self, config, key: str = "screen_writes"):
        self.config, self.key = config, key

    def _log(self) -> list[float]:
        cutoff = time.time() - 86400
        log = [t for t in (self.config.get(self.key) or []) if isinstance(t, (int, float)) and t > cutoff]
        self.config[self.key] = log
        return log

    def today(self) -> int:
        return len(self._log())

    def allowed(self, min_gap_s: float, daily_cap: int) -> tuple[bool, str]:
        log = self._log()
        if len(log) >= daily_cap:
            return False, f"Daily limit of {daily_cap} screen writes reached"
        if log and time.time() - log[-1] < min_gap_s:
            wait = int(min_gap_s - (time.time() - log[-1]))
            return False, f"Next automatic update allowed in {wait // 60}:{wait % 60:02d}"
        return True, ""

    def record(self) -> None:
        log = self._log()
        log.append(time.time())
        self.config[self.key] = log
        self.config.save()
