"""Audio capture for the keyboard screen's visualiser (PipeWire, which Bazzite uses)."""

from __future__ import annotations

import shutil
import subprocess
import threading
from typing import Optional

from . import vendor  # noqa: F401
import audio_spectrum as A  # noqa: E402

CHUNK_BYTES = A.CHUNK_SAMPLES * A.SAMPLE_WIDTH


def sources() -> list[tuple[str, str]]:
    """(label, pw-record target) for every speaker/output and playing app."""
    try:
        devs = A.list_pipewire_devices()
    except OSError:
        devs = []
    return [(d.label, d.target) for d in devs if d.kind == "pipewire"]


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
