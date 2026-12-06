"""Now playing + media controls through playerctl (MPRIS: Spotify, browsers, VLC...)."""

from __future__ import annotations

import shutil
import subprocess
from typing import Optional

FMT = "{{status}}\t{{artist}}\t{{title}}\t{{album}}\t{{mpris:artUrl}}\t{{position}}\t{{mpris:length}}\t{{playerName}}"


def available() -> bool:
    return shutil.which("playerctl") is not None


# The player shown last, so the media buttons control the same one.
_current_player = ""


def now_playing() -> Optional[dict]:
    """What's playing. With several players open (e.g. Spotify plus a paused
    browser tab), the one that is actually playing wins; otherwise the first."""
    global _current_player
    if not available():
        return None
    try:
        out = subprocess.run(["playerctl", "--all-players", "metadata", "--format", FMT],
                             capture_output=True, text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not out:
        _current_player = ""
        return None

    def num(x):
        try:
            return int(x)
        except ValueError:
            return 0

    found = []
    for line in out.splitlines():
        parts = (line.split("\t") + [""] * 8)[:8]
        status, artist, title, album, art, pos, length, player = parts
        found.append({"status": status, "artist": artist, "title": title, "album": album,
                      "art": art, "position_us": num(pos), "length_us": num(length), "player": player})
    rank = {"Playing": 0, "Paused": 1}
    found.sort(key=lambda m: (rank.get(m["status"], 2), not m["title"]))
    best = found[0]
    _current_player = best["player"]
    return best


def control(action: str) -> None:
    """play-pause, next, previous, vol-up, vol-down, mute."""
    if action in ("play-pause", "next", "previous", "stop"):
        target = ["--player", _current_player] if _current_player else []
        _spawn(["playerctl", *target, action])
    elif action in ("vol-up", "vol-down", "mute"):
        if shutil.which("wpctl"):
            arg = {"vol-up": ["set-volume", "-l", "1.5", "@DEFAULT_AUDIO_SINK@", "5%+"],
                   "vol-down": ["set-volume", "@DEFAULT_AUDIO_SINK@", "5%-"],
                   "mute": ["set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"]}[action]
            _spawn(["wpctl", *arg])
        elif shutil.which("pactl"):
            arg = {"vol-up": ["set-sink-volume", "@DEFAULT_SINK@", "+5%"],
                   "vol-down": ["set-sink-volume", "@DEFAULT_SINK@", "-5%"],
                   "mute": ["set-sink-mute", "@DEFAULT_SINK@", "toggle"]}[action]
            _spawn(["pactl", *arg])


def _spawn(cmd: list[str]) -> None:
    try:
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass
