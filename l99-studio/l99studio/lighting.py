"""Key layout, built-in effects, live (PC-driven) animations and lighting profiles."""

from __future__ import annotations

import colorsys
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .config import CONFIG_DIR

Rgb = tuple[int, int, int]
DATA = Path(__file__).resolve().parent / "data"
PROFILE_DIR = CONFIG_DIR / "profiles"


# ------------------------------------------------------------------- layout
@dataclass(frozen=True)
class Key:
    id: int
    name: str
    label: str
    x: int
    y: int
    w: int
    h: int
    group: str

    @property
    def cx(self) -> float:
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        return self.y + self.h / 2


def _load_layout():
    d = json.loads((DATA / "l99_layout.json").read_text())
    return d["width"], d["height"], [Key(**k) for k in d["keys"]]


LAYOUT_W, LAYOUT_H, KEYS = _load_layout()
KEY_BY_ID = {k.id: k for k in KEYS}
GROUPS = {
    "all": "All keys", "letters": "Letters", "wasd": "WASD", "arrows": "Arrows",
    "numbers": "Number row", "function": "F-keys", "modifiers": "Modifiers", "nav": "Navigation",
}


def keys_in(group: str) -> list[int]:
    if group == "all":
        return [k.id for k in KEYS]
    if group == "letters":
        return [k.id for k in KEYS if k.group in ("letters", "wasd")]
    return [k.id for k in KEYS if k.group == group]


def norm_pos(key_id: int) -> tuple[float, float]:
    k = KEY_BY_ID[key_id]
    return k.cx / LAYOUT_W, k.cy / LAYOUT_H


# ------------------------------------------------------------ built-in effects
@dataclass(frozen=True)
class Effect:
    id: int
    name: str
    hint: str
    uses_color: bool = True
    confirmed: bool = False


BUILTIN_EFFECTS = [
    Effect(0x01, "Static", "One steady colour", True, True),
    Effect(0x07, "Breathe", "Fades in and out", True, True),
    Effect(0x08, "Spectrum", "Cycles through every colour", False, True),
    Effect(0x06, "Colourful", "Multicolour pattern", False, True),
    Effect(0x05, "Flutter", "Soft moving light", True, True),
    Effect(0x04, "Glitter", "Random sparkles", True, True),
    Effect(0x02, "Light on press", "Keys light up when pressed"),
    Effect(0x03, "Fade on press", "Keys go dark when pressed"),
    Effect(0x09, "Outward", "Spreads from the centre"),
    Effect(0x0A, "Scroll", "Scrolling stripes"),
    Effect(0x0B, "Roll", "Rolling colours"),
    Effect(0x0C, "Rotate", "Rotating sweep"),
    Effect(0x0D, "Explode", "Bursts from pressed keys"),
    Effect(0x0E, "Launch", "Shoots up from pressed keys"),
    Effect(0x0F, "Ripples", "Ripples from pressed keys"),
    Effect(0x10, "Flow", "Flowing wave"),
    Effect(0x11, "Pulse", "Pulsing light"),
    Effect(0x12, "Tilt", "Tilting gradient"),
    Effect(0x13, "Shuttle", "Light running back and forth"),
    Effect(0x14, "Off", "Lighting off", False),
]


EFFECT_BY_ID = {e.id: e for e in BUILTIN_EFFECTS}


def effect_percent(lit: dict) -> int:
    """Brightness of a saved built-in effect, 1..100 %. Older settings only had level 1..5."""
    if "dim" in lit:
        return max(1, min(100, int(lit["dim"])))
    return max(1, min(5, int(lit.get("brightness", 5)))) * 20


def effect_output(effect_id: int, color: Rgb, percent: int) -> tuple[int, Rgb]:
    """What to send the keyboard for a built-in effect at `percent` brightness:
    (firmware level 1..5, colour). The firmware only has 5 brightness levels, so effects
    that use your colour run at full level with the colour itself dimmed, which gives
    fine steps. Effects with their own colours (rainbow etc.) get the nearest level."""
    pct = max(1, min(100, int(percent)))
    e = EFFECT_BY_ID.get(int(effect_id))
    if e is None or e.uses_color:
        f = pct / 100
        dimmed = tuple(max(1, round(v * f)) if v else 0 for v in color)
        return 5, dimmed
    return max(1, min(5, -(-pct // 20))), tuple(color)


def effect_has_fine_brightness(effect_id: int) -> bool:
    e = EFFECT_BY_ID.get(int(effect_id))
    return e is None or e.uses_color


# ------------------------------------------------------- live (PC-driven) effects
def _scale(c: Rgb, f: float) -> Rgb:
    f = max(0.0, min(1.0, f))
    return (int(c[0] * f), int(c[1] * f), int(c[2] * f))


def _mix(a: Rgb, b: Rgb, t: float) -> Rgb:
    t = max(0.0, min(1.0, t))
    return (int(a[0] + (b[0] - a[0]) * t), int(a[1] + (b[1] - a[1]) * t), int(a[2] + (b[2] - a[2]) * t))


def _hue(h: float, s: float = 1.0, v: float = 1.0) -> Rgb:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, s, v)
    return int(r * 255), int(g * 255), int(b * 255)


def _noise(i: int) -> float:
    return (math.sin(i * 12.9898) * 43758.5453) % 1.0


# Each animation: (t seconds, key x 0..1, key y 0..1, key id, colour A, colour B, speed 0.2..3) -> rgb
Anim = Callable[[float, float, float, int, Rgb, Rgb, float], Rgb]


def a_wave(t, x, y, i, a, b, s):
    return _mix(a, b, 0.5 + 0.5 * math.sin((x * 2.2 - t * s * 0.9) * math.tau))


def a_breathe(t, x, y, i, a, b, s):
    return _mix(b, a, 0.5 + 0.5 * math.sin(t * s * 1.6))


def a_rainbow(t, x, y, i, a, b, s):
    return _hue(x * 0.8 + y * 0.15 - t * s * 0.25)


def a_ripple(t, x, y, i, a, b, s):
    d = math.hypot((x - 0.5) * 2.6, y - 0.5)
    return _mix(b, a, 0.5 + 0.5 * math.cos((d * 3.0 - t * s * 0.8) * math.tau))


def a_aurora(t, x, y, i, a, b, s):
    v = math.sin(x * 5 + t * s * 0.9) + math.sin(y * 4 - t * s * 0.6 + x * 2) + math.sin((x + y) * 3 + t * s * 0.4)
    return _mix(b, a, (v + 3) / 6)


def a_starlight(t, x, y, i, a, b, s):
    phase = _noise(i) * math.tau
    tw = max(0.0, math.sin(t * s * (0.8 + _noise(i + 7)) + phase)) ** 6
    return _mix(b, a, tw)


def a_scanner(t, x, y, i, a, b, s):
    pos = 0.5 + 0.5 * math.sin(t * s * 1.2)
    return _mix(b, a, max(0.0, 1 - abs(x - pos) * 6))


LIVE_EFFECTS: dict[str, tuple[str, Anim]] = {
    "wave": ("Wave", a_wave),
    "breathe": ("Breathe", a_breathe),
    "ripple": ("Ripple", a_ripple),
    "aurora": ("Aurora", a_aurora),
    "starlight": ("Starlight", a_starlight),
    "scanner": ("Scanner", a_scanner),
    "rainbow": ("Rainbow", a_rainbow),
}


def live_frame(name: str, t: float, a: Rgb, b: Rgb, speed: float,
               keys: set[int] | None = None, base: dict[int, Rgb] | None = None,
               brightness: float = 1.0) -> dict[int, Rgb]:
    """Colours of every key at time t. Keys outside `keys` keep their `base` colour."""
    fn = LIVE_EFFECTS[name][1]
    out = {}
    for k in KEYS:
        if keys is None or k.id in keys:
            x, y = k.cx / LAYOUT_W, k.cy / LAYOUT_H
            out[k.id] = _scale(fn(t, x, y, k.id, a, b, speed), brightness)
        else:
            out[k.id] = (base or {}).get(k.id, (0, 0, 0))
    return out


# --------------------------------------------------------------------- profiles
def hex_to_rgb(s: str) -> Rgb:
    s = s.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def rgb_to_hex(c: Rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*c)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9 _\-]", "", name).strip() or "Profile"


def list_profiles() -> list[str]:
    if not PROFILE_DIR.is_dir():
        return []
    return sorted(p.stem for p in PROFILE_DIR.glob("*.json"))


def save_profile(name: str, data: dict) -> str:
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    name = _safe(name)
    (PROFILE_DIR / f"{name}.json").write_text(json.dumps(data, indent=1))
    return name


def load_profile(name: str) -> dict:
    return json.loads((PROFILE_DIR / f"{_safe(name)}.json").read_text())


def delete_profile(name: str) -> None:
    try:
        (PROFILE_DIR / f"{_safe(name)}.json").unlink()
    except FileNotFoundError:
        pass


def preset_colors(name: str, a: Rgb, b: Rgb) -> dict[int, Rgb]:
    """Ready-made per-key layouts in the chosen colours."""
    if name == "gradient":
        return {k.id: _mix(a, b, k.cx / LAYOUT_W) for k in KEYS}
    if name == "vertical":
        return {k.id: _mix(a, b, k.cy / LAYOUT_H) for k in KEYS}
    if name == "gamer":
        hi = set(keys_in("wasd") + keys_in("arrows"))
        return {k.id: (a if k.id in hi else _scale(b, 0.35)) for k in KEYS}
    if name == "typist":
        hi = set(keys_in("letters"))
        return {k.id: (a if k.id in hi else b) for k in KEYS}
    if name == "frost":
        return {k.id: _mix((255, 255, 255), a, (_noise(k.id) * 0.6 + k.cx / LAYOUT_W * 0.4)) for k in KEYS}
    return {k.id: a for k in KEYS}


PRESETS = {"gradient": "Gradient →", "vertical": "Gradient ↓", "gamer": "Gamer (WASD + arrows)",
           "typist": "Typist (letters)", "frost": "Frost"}
