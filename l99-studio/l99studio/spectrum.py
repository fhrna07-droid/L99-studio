"""Audio capture for the keyboard screen's visualiser (PipeWire, which Bazzite uses)."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
from typing import Optional

from . import vendor  # noqa: F401
import audio_spectrum as A  # noqa: E402

CHUNK_BYTES = A.CHUNK_SAMPLES * A.SAMPLE_WIDTH


DEFAULT = "default"      # "everything you hear": whatever output is the system default


def _pw_dump() -> list:
    try:
        out = subprocess.run(["pw-dump"], capture_output=True, text=True, timeout=5).stdout
        data = json.loads(out or "[]")
        return data if isinstance(data, list) else []
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []


def _default_sink_name(dump: list) -> str:
    for obj in dump:
        if obj.get("type") != "PipeWire:Interface:Metadata":
            continue
        if (obj.get("props") or {}).get("metadata.name") != "default":
            continue
        for entry in obj.get("metadata") or []:
            if entry.get("key") in ("default.audio.sink", "default.configured.audio.sink"):
                v = entry.get("value")
                if isinstance(v, str):
                    try:
                        v = json.loads(v)
                    except ValueError:
                        v = {"name": v}
                if isinstance(v, dict) and v.get("name"):
                    return v["name"]
    return ""


def choices() -> list[dict]:
    """Friendly list for the visualiser. Each entry:
        {"key": stable id to save, "label": what to show, "section": "", "apps" or "outputs",
         "target": pw-record target right now}
    Keys are names, not PipeWire's ever-changing serial numbers, so a saved choice
    keeps working after a reboot or when an app starts playing again."""
    dump = _pw_dump()
    sinks, apps, seen = [], [], set()
    default_name = _default_sink_name(dump)
    default_target = ""
    for node in dump:
        if node.get("type") != "PipeWire:Interface:Node":
            continue
        props = (node.get("info") or {}).get("props") or {}
        serial = props.get("object.serial")
        if serial is None:
            continue
        cls = props.get("media.class")
        if cls == "Audio/Sink":
            name = props.get("node.name") or str(serial)
            label = props.get("node.description") or props.get("node.nick") or name
            sinks.append({"key": "sink:" + name, "label": label, "section": "outputs", "target": str(serial)})
            if name == default_name:
                default_target = str(serial)
        elif cls == "Stream/Output/Audio":
            app = (props.get("application.name") or props.get("node.name") or "").strip()
            if not app or app.lower() in seen:
                continue
            seen.add(app.lower())
            nice = app if any(ch.isupper() for ch in app) else app.title()   # "spotify" -> "Spotify"
            apps.append({"key": "app:" + app, "label": nice, "section": "apps", "target": str(serial)})
    if not default_target and sinks:
        default_target = sinks[0]["target"]
    first = [{"key": DEFAULT, "label": "Everything you hear", "section": "", "target": default_target}]
    return first + sorted(apps, key=lambda c: c["label"].lower()) + sinks


def resolve(key: str) -> tuple[str, str]:
    """(pw-record target, friendly label) for a saved choice; target "" if it isn't available now."""
    for c in choices():
        if c["key"] == (key or DEFAULT):
            return c["target"], c["label"]
    if (key or "").startswith("app:"):
        return "", key[4:]
    return "", key or "Everything you hear"


def sources() -> list[tuple[str, str]]:
    """Older interface: (label, target) pairs."""
    return [(c["label"], c["target"]) for c in choices() if c["target"]]


def available() -> bool:
    return shutil.which("pw-record") is not None


class Capture:
    """Runs pw-record and keeps the latest 17 band levels (0..100)."""

    def __init__(self, target: str):
        self.target = target
        self.levels: list[int] = [0] * A.SPECTRUM_BAND_COUNT
        self.error = ""
        self._proc: Optional[subprocess.Popen] = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="l99-audio")
        self._stop = False

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop = True
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def _run(self) -> None:
        try:
            self._proc = subprocess.Popen(A.pw_record_command(self.target),
                                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.error = f"Couldn't start pw-record: {e}"
            return
        while not self._stop:
            data = self._proc.stdout.read(CHUNK_BYTES)
            if not data:
                self.error = self.error or "Audio capture ended."
                break
            if len(data) < CHUNK_BYTES:
                data += b"\x00" * (CHUNK_BYTES - len(data))
            try:
                self.levels = A.levels_from_pcm(data)
            except Exception as e:  # noqa: BLE001
                self.error = str(e)
                break
        if self._proc.poll() is None:
            self._proc.terminate()
