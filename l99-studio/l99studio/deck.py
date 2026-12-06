"""Stream-Deck mode for the L99 screen's built-in Mini Numpad page.

The screen's numpad page sends ordinary numpad key presses through the keyboard.
On Linux we can tell exactly which device a key came from, so:

  1. we "grab" the L99's input devices (nobody else sees their keys),
  2. keys you mapped to actions are swallowed and run the action instead,
  3. every other key is passed straight through a virtual keyboard (uinput),
     so normal typing keeps working.

The L99 is a 75% board with no physical numpad, so numpad keys from it can only
come from the touchscreen. Other keyboards are never touched.

Needs: python-evdev, read access to /dev/input/event*, write access to /dev/uinput
(see setup/install-permissions.sh).
"""

from __future__ import annotations

import os
import select
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

try:
    import evdev
    from evdev import UInput, ecodes
except ImportError:  # handled in the UI
    evdev = None
    UInput = None
    ecodes = None

from . import media

L99_VENDOR, L99_PRODUCT = 0x0C45, 0x800A

ACTION_TYPES = {
    "command": "Run a command",
    "open": "Open app / file / website",
    "media": "Media control",
    "hotkey": "Press a key combo",
}
MEDIA_ACTIONS = ["play-pause", "next", "previous", "stop", "vol-up", "vol-down", "mute"]


def available() -> bool:
    return evdev is not None


def key_name(code: int) -> str:
    n = ecodes.KEY.get(code, f"KEY_{code}") if ecodes else str(code)
    return n[0] if isinstance(n, (list, tuple)) else n


def pretty_key(name: str) -> str:
    return (name.replace("KEY_KP", "Num ").replace("KEY_", "")
            .replace("ENTER", "Enter").replace("ASTERISK", "*").replace("MINUS", "−")
            .replace("PLUS", "+").replace("SLASH", "/").replace("DOT", ".").replace("Num NUMLOCK", "NumLock"))


@dataclass
class DeviceInfo:
    path: str
    name: str
    vendor: int
    product: int
    has_keypad: bool
    phys: str = ""

    @property
    def ident(self) -> str:
        """Stays the same across reboots and replugging, unlike /dev/input/eventN."""
        return f"{self.vendor:04x}:{self.product:04x}|{self.name}|{self.phys.split('/')[-1]}"

    @property
    def is_l99(self) -> bool:
        return (self.vendor, self.product) == (L99_VENDOR, L99_PRODUCT)

    def label(self) -> str:
        tag = "  ★ L99" if self.is_l99 else ""
        return f"{self.name}  [{self.vendor:04x}:{self.product:04x}]  {self.path}{tag}"


def list_devices() -> list[DeviceInfo]:
    if not available():
        return []
    out = []
    for path in evdev.list_devices():
        try:
            d = evdev.InputDevice(path)
            keys = d.capabilities().get(ecodes.EV_KEY, [])
            has_kp = any(key_name(k).startswith("KEY_KP") for k in keys)
            out.append(DeviceInfo(path, d.name, d.info.vendor, d.info.product, has_kp, d.phys or ""))
            d.close()
        except OSError:
            continue
    return out


def auto_devices() -> list[str]:
    """L99 event devices that can send numpad keys."""
    return [d.path for d in list_devices() if d.is_l99 and d.has_keypad]


def resolve(chosen: list[str]) -> list[str]:
    """Turn saved device choices into current /dev/input paths. Choices are saved as
    stable identities (see DeviceInfo.ident); event numbers change between boots, so an
    old saved path could otherwise point at a different device. Old-style saved paths
    are only kept if the device there is still the same kind of keyboard."""
    devs = list_devices()
    out = []
    for c in chosen:
        if c.startswith("/dev/"):
            out += [d.path for d in devs if d.path == c and d.has_keypad]
        else:
            out += [d.path for d in devs if d.ident == c]
    return out


def run_action(action: dict, inject: Optional[Callable[[list[str]], None]] = None) -> None:
    kind, value = action.get("type"), (action.get("value") or "").strip()
    if not value:
        return
    try:
        if kind == "command":
            subprocess.Popen(value, shell=True, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif kind == "open":
            subprocess.Popen(["xdg-open", value], start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif kind == "media":
            media.control(value)
        elif kind == "hotkey" and inject:
            inject(parse_combo(value))
    except OSError as e:
        print(f"[deck] action failed: {e}")


_ALIASES = {"ctrl": "LEFTCTRL", "control": "LEFTCTRL", "shift": "LEFTSHIFT", "alt": "LEFTALT",
            "super": "LEFTMETA", "win": "LEFTMETA", "meta": "LEFTMETA", "esc": "ESC",
            "enter": "ENTER", "return": "ENTER", "space": "SPACE", "tab": "TAB",
            "del": "DELETE", "delete": "DELETE", "backspace": "BACKSPACE",
            "up": "UP", "down": "DOWN", "left": "LEFT", "right": "RIGHT",
            "pgup": "PAGEUP", "pgdn": "PAGEDOWN", "home": "HOME", "end": "END",
            "print": "SYSRQ", "prtsc": "SYSRQ"}


def parse_combo(text: str) -> list[str]:
    """'ctrl+shift+m' -> ['KEY_LEFTCTRL', 'KEY_LEFTSHIFT', 'KEY_M']"""
    keys = []
    for part in text.replace(" ", "").split("+"):
        if not part:
            continue
        p = _ALIASES.get(part.lower(), part.upper())
        keys.append(p if p.startswith("KEY_") else f"KEY_{p}")
    return keys


class Deck:
    """Background thread that grabs the L99 devices and handles touch buttons."""

    def __init__(self, get_mapping: Callable[[], dict],
                 on_press: Optional[Callable[[str], None]] = None,
                 on_status: Optional[Callable[[str, bool], None]] = None):
        self.get_mapping = get_mapping          # -> {"KEY_KP1": {...action...}}
        self.on_press = on_press or (lambda k: None)
        self.on_status = on_status or (lambda msg, ok: None)
        self.device_paths: list[str] = []
        self.learn_callback: Optional[Callable[[str], None]] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_r, self._stop_w = None, None
        self._auto = True
        self._chosen: list[str] = []
        self.running = False

    # --------------------------------------------------------------- control
    def start(self, device_paths: Optional[list[str]] = None) -> None:
        if not available():
            self.on_status("python-evdev is not installed (pip install evdev-binary)", False)
            return
        self.stop()
        self._chosen = list(device_paths or [])
        self._auto = not self._chosen
        self.device_paths = resolve(self._chosen) if self._chosen else auto_devices()
        if not self.device_paths:
            self.on_status("L99 not found. Plug it in by cable, or pick its device in Settings.", False)
            return
        self._stop_r, self._stop_w = os.pipe()
        self.running = True
        self._thread = threading.Thread(target=self._loop, name="l99-deck", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.running = False   # also ends the "waiting for the keyboard" loop
        if self._thread and self._thread.is_alive():
            os.write(self._stop_w, b"x")
            self._thread.join(timeout=2)
        for fd in (self._stop_r, self._stop_w):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
        self._stop_r = self._stop_w = None
        self._thread = None
        self.running = False

    def learn(self, callback: Optional[Callable[[str], None]]) -> None:
        """Next key press from the L99 is reported to callback (and swallowed)."""
        self.learn_callback = callback

    # ------------------------------------------------------------------ loop
    def _open(self):
        devs = []
        for p in self.device_paths:
            try:
                devs.append(evdev.InputDevice(p))
            except OSError as e:
                self.on_status(f"Cannot open {p}: {e}. Did you run setup/install-permissions.sh?", False)
                for d in devs:
                    d.close()
                return None, None
        try:
            ui = UInput.from_device(*devs, name="L99 Studio passthrough")
        except Exception as e:  # noqa: BLE001 - uinput errors vary by kernel/permissions
            self.on_status(f"Cannot create virtual keyboard (/dev/uinput): {e}", False)
            for d in devs:
                d.close()
            return None, None
        # Only grab once the passthrough exists, so typing never gets blocked.
        grabbed = []
        try:
            for d in devs:
                d.grab()
                grabbed.append(d)
        except OSError as e:
            for d in grabbed:
                d.ungrab()
            ui.close()
            for d in devs:
                d.close()
            self.on_status(f"Cannot grab device: {e}", False)
            return None, None
        return devs, ui

    def _inject(self, ui, keys: list[str]) -> None:
        codes = [ecodes.ecodes[k] for k in keys if k in ecodes.ecodes]
        for c in codes:
            ui.write(ecodes.EV_KEY, c, 1)
        ui.syn()
        for c in reversed(codes):
            ui.write(ecodes.EV_KEY, c, 0)
        ui.syn()

    def _loop(self) -> None:
        while self.running:
            devs, ui = self._open()
            if not devs:
                self.running = False
                return
            self.on_status(f"Deck active on {len(devs)} device(s)", True)
            swallowed: set[int] = set()
            lost = False
            try:
                fds = {d.fd: d for d in devs}
                while True:
                    r, _, _ = select.select([*fds, self._stop_r], [], [])
                    if self._stop_r in r:
                        self.running = False
                        break
                    for fd in r:
                        dev = fds[fd]
                        for ev in dev.read():
                            if ev.type != ecodes.EV_KEY:
                                ui.write_event(ev)
                                continue
                            name = key_name(ev.code)
                            if ev.value == 1 and self.learn_callback:
                                cb, self.learn_callback = self.learn_callback, None
                                swallowed.add(ev.code)
                                cb(name)
                                continue
                            if ev.code in swallowed:          # release/repeat of swallowed key
                                if ev.value == 0:
                                    swallowed.discard(ev.code)
                                continue
                            action = self.get_mapping().get(name)
                            if action:
                                if ev.value == 1:
                                    swallowed.add(ev.code)
                                    self.on_press(name)
                                    run_action(action, lambda keys: self._inject(ui, keys))
                                continue
                            ui.write_event(ev)
            except OSError:
                lost = True  # unplugged or switched mode
            finally:
                for d in devs:
                    try:
                        d.ungrab()
                    except OSError:
                        pass
                    d.close()
                ui.close()
            if lost and self.running:
                self.on_status("Keyboard disconnected; waiting for it to come back…", False)
                for _ in range(30):
                    if not self.running:
                        return
                    time.sleep(1)
                    paths = auto_devices() if self._auto else resolve(self._chosen)
                    if paths:
                        self.device_paths = paths
                        break
        self.on_status("Deck stopped", True)
