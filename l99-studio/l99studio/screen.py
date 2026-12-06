"""Touchscreen uploads, through the bundled screen tool (hardware-confirmed).

Runs as a separate process so a long upload never freezes the window, and so
an upload can't be mixed up with keyboard traffic.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

from .vendor import VENDOR_DIR

TARGETS = ("photo-frame", "background", "gif")


@dataclass
class UploadResult:
    ok: bool
    output: str


def _run(args: list[str], timeout: float = 900) -> UploadResult:
    env = dict(os.environ)
    env["PYTHONPATH"] = VENDOR_DIR + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "aula_l99_screen.cli", *args]
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return UploadResult(False, "The upload took too long and was stopped. Restart the keyboard screen.")
    except OSError as e:
        return UploadResult(False, str(e))
    out = (p.stdout + ("\n" + p.stderr if p.stderr.strip() else "")).strip()
    return UploadResult(p.returncode == 0, out)


def upload_image(path: str, target: str) -> UploadResult:
    if target not in ("photo-frame", "background"):
        return UploadResult(False, f"Unknown target {target}")
    return _run(["--upload", path, "--target", target])


def upload_gif(frames: list[str], delay: int, dither: bool) -> UploadResult:
    """dither=True lets the tool dither full-colour frames itself (confirmed on hardware);
    False means the frames were already converted to safe colours by L99 Studio."""
    args = ["--upload", *frames, "--target", "gif", "--gif-delay", str(int(delay))]
    if dither:
        args.append("--dither")
    return _run(args)
