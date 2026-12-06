"""Reads CPU / GPU load and temperatures on Linux."""

from __future__ import annotations

import glob
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

import psutil

CPU_SENSORS = ("k10temp", "zenpower", "coretemp", "cpu_thermal", "acpitz")
CPU_LABELS = ("Tctl", "Tdie", "Package id 0", "CPU")


def cpu_load() -> float:
    return psutil.cpu_percent(interval=None)


def cpu_temp() -> Optional[float]:
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return None
    for chip in CPU_SENSORS:
        entries = temps.get(chip)
        if not entries:
            continue
        for label in CPU_LABELS:
            for e in entries:
                if e.label == label and e.current:
                    return e.current
        return entries[0].current
    return None


def _read(path: str) -> Optional[str]:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


class GpuReader:
    """NVIDIA through nvidia-smi, AMD (and some Intel) through sysfs."""

    def __init__(self):
        self.kind = None
        self.amd_dev = None
        self._cache: tuple[float, tuple] = (0.0, (None, None))
        if shutil.which("nvidia-smi"):
            self.kind = "nvidia"
        else:
            for dev in sorted(glob.glob("/sys/class/drm/card[0-9]*/device")):
                if Path(dev, "gpu_busy_percent").exists():
                    self.kind, self.amd_dev = "amd", dev
                    break

    @property
    def name(self) -> str:
        return {"nvidia": "NVIDIA", "amd": "AMD"}.get(self.kind, "not found")

    def read(self) -> tuple[Optional[float], Optional[float]]:
        # nvidia-smi is a whole program start; every 3 s is plenty.
        if self.kind == "nvidia" and time.monotonic() - self._cache[0] < 3.0:
            return self._cache[1]
        value = self._read()
        self._cache = (time.monotonic(), value)
        return value

    def _read(self) -> tuple[Optional[float], Optional[float]]:
        if self.kind == "nvidia":
            try:
                out = subprocess.run(
                    ["nvidia-smi", "--query-gpu=utilization.gpu,temperature.gpu",
                     "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5).stdout
                load, temp = out.splitlines()[0].split(",")
                return float(load), float(temp)
            except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
                return None, None
        if self.kind == "amd":
            load = _read(f"{self.amd_dev}/gpu_busy_percent")
            temp = None
            for hw in glob.glob(f"{self.amd_dev}/hwmon/hwmon*"):
                t = _read(f"{hw}/temp1_input")  # "edge" temperature, millidegrees
                if t:
                    temp = int(t) / 1000
                    break
            return (float(load) if load else None), temp
        return None, None


class StatsReader:
    def __init__(self):
        self.gpu = GpuReader()
        psutil.cpu_percent(interval=None)  # first call primes the counter

    def read(self, with_gpu: bool = True) -> dict:
        d = {"cpu_load": cpu_load(), "cpu_temp": cpu_temp(),
             "ram": psutil.virtual_memory().percent}
        if with_gpu:
            d["gpu_load"], d["gpu_temp"] = self.gpu.read()
        return d
