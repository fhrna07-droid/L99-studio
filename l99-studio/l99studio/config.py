"""Settings stored as JSON in ~/.config/l99studio/config.json."""

from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "l99studio"
CONFIG_FILE = CONFIG_DIR / "config.json"

DEFAULTS: dict = {
    # Live stats + weather on the keyboard screen.
    "stats_enabled": True,
    "stats_interval_s": 5,
    "send_gpu": True,
    "weather_enabled": True,
    "weather_city": "Prague",
    "weather_lat": 50.0755,
    "weather_lon": 14.4378,
    "weather_interval_min": 20,
    # Lighting (what to restore after a live effect / visualiser stops).
    "lighting": {"mode": "effect", "effect": 1, "color": "#2f7bff", "speed": 3, "brightness": 5},
    "live": {"effect": "wave", "a": "#2f7bff", "b": "#ffffff", "speed": 1.0, "brightness": 1.0,
             "autostart": False},
    "keys": {},                 # per-key colours last applied to the keyboard, "id": "#rrggbb"
    "keys_draft": None,         # per-key colours being edited (not applied yet)
    # Keyboard settings as last applied.
    # Stats page slots and direct mode (see screenlive.py).
    "screen_direct": False,
    "about_np": False,          # song + artist on the screen's Settings -> About page     # write the stats page straight over the screen's USB
    "screen_slots": {"cpu": "cpu_load", "gpu": "gpu_load", "air": "air_temp", "humidity": "humidity"},
    "sleep_time": 2,
    "response_time": 3,
    # Touch-button deck.
    "deck_enabled": False,
    "deck_devices": [],
    "deck_buttons": {},
    # Music visualiser.
    "spectrum_source": "",
    # Now-playing card on the keyboard screen's photo frame.
    "np_auto": False,
    "np_min_gap_min": 3,        # at most one automatic upload every N minutes
    "np_daily_cap": 60,         # and at most this many screen writes per 24 h
    "screen_writes": [],        # timestamps of recent screen writes
    # Appearance.
    "theme": "light",           # light | dark | system
    "accent": "azure",          # see ui.theme.ACCENTS
    "density": "comfortable",   # comfortable | compact
    "animations": True,
    "start_page": 0,
    "home_tiles": ["cpu", "cpu_temp", "gpu", "gpu_temp"],
    "close_to_tray": True,
}


class Config:
    def __init__(self, path: Path = CONFIG_FILE):
        self.path = path
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as f:
                stored = json.load(f)
            if isinstance(stored, dict):
                for k, v in stored.items():
                    # Settings groups (like "live") get any keys added in newer versions.
                    if isinstance(DEFAULTS.get(k), dict) and isinstance(v, dict) and k != "keys" \
                            and not k.startswith("deck"):
                        merged = copy.deepcopy(DEFAULTS[k])
                        merged.update(v)
                        self.data[k] = merged
                    else:
                        self.data[k] = v
        except FileNotFoundError:
            pass
        except (OSError, json.JSONDecodeError) as e:
            print(f"[l99studio] could not read config ({e}); using defaults", file=sys.stderr)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        tmp.replace(self.path)

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key, value):
        self.data[key] = value

    def get(self, key, default=None):
        return self.data.get(key, default)
