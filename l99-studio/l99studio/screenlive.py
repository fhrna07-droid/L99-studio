"""Direct stats on the keyboard screen, over the screen's own USB serial port.

The stock L99 screen keeps the numbers its stats page shows in working memory
(RAM), and answers a small read/write protocol on its serial port
(EEEF:268A). Found with tools/screen_probe.py and tools/screen_tests.py:

    word 0x0101  weather icon     (keyboard's condition code)
    word 0x0103  outside temp     (signed byte: 253 = -3)
    word 0x0104  humidity         (%)
    word 0x0106  CPU load         (%)
    word 0x0108  GPU load         (%)

Frame (softce/aula-l99-research docs/protocol.md; CRC variant confirmed on a
real L99 with screen firmware V1.06):
    5A A5 <len = body+2> <body> <crc16/modbus over body, little-endian>
    read  body: 03 <addr BE16> <count BE16>   -> reply echoes body + words
    write body: 10 <addr BE16> <words BE16...>

Writes go to RAM only: nothing is written to flash, so there is no wear, and
unplugging resets everything. Each slot can show a value of your choice; the
labels printed on the screen ("CPU", "GPU", ...) stay the same.
"""

from __future__ import annotations

import fcntl
import os
import unicodedata
import sys
import termios
import threading
import time
from typing import Callable, Optional

# --------------------------------------------------------------------- slots
ADDR_CONDITION = 0x0101
SLOTS = {               # slot key -> (address, label on the screen, default source, lo, hi)
    "cpu": (0x0106, "CPU", "cpu_load", 0, 100),
    "gpu": (0x0108, "GPU", "gpu_load", 0, 100),
    "air": (0x0103, "Outside temperature", "air_temp", -128, 127),
    "humidity": (0x0104, "Humidity", "humidity", 0, 100),
}
SOURCES = {             # what a slot can show
    "cpu_load": "CPU load %",
    "cpu_temp": "CPU temperature °C",
    "gpu_load": "GPU load %",
    "gpu_temp": "GPU temperature °C",
    "ram": "Memory used %",
    "air_temp": "Outside temperature °C",
    "humidity": "Humidity %",
}
# About page text (Settings -> About): two values, 14 characters visible each.
ADDR_MODEL = 0x004A      # "AULA L99"
ADDR_VERSION = 0x008A    # "V1.06"
TEXT_WORDS = 8           # 16 bytes per line: 14 visible characters + room for the 0 terminator
VISIBLE = 14
WRITABLE = ({a for a, *_ in SLOTS.values()} | {ADDR_CONDITION}
            | set(range(ADDR_MODEL, ADDR_MODEL + TEXT_WORDS))
            | set(range(ADDR_VERSION, ADDR_VERSION + TEXT_WORDS)))


def default_slots() -> dict[str, str]:
    return {k: v[2] for k, v in SLOTS.items()}


def slot_values(slots: dict, stats: dict, weather: Optional[dict]) -> dict[str, Optional[int]]:
    """The number each slot should show right now (None = unknown)."""
    w = weather or {}
    pool = dict(stats)
    pool.update(air_temp=w.get("air_temp"), humidity=w.get("humidity"))
    out = {}
    for key, (_, _, default, lo, hi) in SLOTS.items():
        v = pool.get(slots.get(key, default))
        try:
            out[key] = max(lo, min(hi, int(round(v))))
        except (TypeError, ValueError):
            out[key] = None
    return out


# ------------------------------------------------------------------ protocol
def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def frame(body: bytes) -> bytes:
    return bytes([0x5A, 0xA5, len(body) + 2]) + body + crc16(body).to_bytes(2, "little")


class ScreenRAM:
    """An open serial link to the screen, limited to reading anything and
    writing the stats words listed in WRITABLE."""

    def __init__(self, path: str):
        self.path = path
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            self.saved = termios.tcgetattr(self.fd)
            i, o, c, l, _isp, _osp, cc = termios.tcgetattr(self.fd)
            i &= ~(termios.IGNBRK | termios.BRKINT | termios.PARMRK | termios.ISTRIP | termios.INLCR
                   | termios.IGNCR | termios.ICRNL | termios.IXON)
            o &= ~termios.OPOST
            l &= ~(termios.ECHO | termios.ECHONL | termios.ICANON | termios.ISIG | termios.IEXTEN)
            c &= ~(termios.CSIZE | termios.PARENB)
            c |= termios.CS8
            cc[termios.VMIN], cc[termios.VTIME] = 0, 0
            termios.tcsetattr(self.fd, termios.TCSANOW, [i, o, c, l, termios.B115200, termios.B115200, cc])
        except termios.error:
            self.saved = None
        try:
            fcntl.ioctl(self.fd, termios.TIOCMBIC,
                        (termios.TIOCM_DTR | termios.TIOCM_RTS).to_bytes(4, sys.byteorder))
        except OSError:
            pass

    def close(self) -> None:
        # No restoring of the old port settings here: the port is shared with the picture
        # uploader, and changing its settings underneath a running upload corrupts it.
        if self.fd is None:
            return
        os.close(self.fd)
        self.fd = None

    def _ask(self, body: bytes, reply_len: int, timeout: float = 0.3) -> bytes:
        try:
            termios.tcflush(self.fd, termios.TCIFLUSH)
        except termios.error:
            pass
        os.write(self.fd, frame(body))
        out, end = b"", time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                chunk = os.read(self.fd, 256)
            except BlockingIOError:
                chunk = b""
            if chunk:
                out += chunk
                i = out.find(b"\x5a\xa5")
                if i >= 0 and len(out) - i >= reply_len:
                    break
            else:
                time.sleep(0.002)
        return out

    def read(self, addr: int, count: int) -> Optional[list[int]]:
        body = bytes([0x03]) + addr.to_bytes(2, "big") + count.to_bytes(2, "big")
        reply = self._ask(body, 3 + len(body) + 2 * count + 2)
        i = reply.find(b"\x5a\xa5" + bytes([len(body) + 2 * count + 2]) + body)
        if i < 0:
            return None
        data = reply[i + 3 + len(body): i + 3 + len(body) + 2 * count]
        if len(data) != 2 * count:
            return None
        return [int.from_bytes(data[k:k + 2], "big") for k in range(0, len(data), 2)]

    def write(self, addr: int, value: int) -> None:
        self.write_words(addr, [value])

    def write_words(self, addr: int, words: list[int]) -> None:
        if not words or len(words) > 8 or any(a not in WRITABLE for a in range(addr, addr + len(words))):
            raise ValueError(f"refusing to write {addr:#06x}+{len(words)}: not a stats or About word")
        body = bytes([0x10]) + addr.to_bytes(2, "big") + b"".join((w & 0xFFFF).to_bytes(2, "big") for w in words)
        self._ask(body, 3 + 3 + 2, timeout=0.15)   # the ACK isn't trusted; read() verifies


# ----------------------------------------------------------------- About text
_ASCII = str.maketrans({"–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...",
                        "×": "x", "ß": "ss", "æ": "ae", "Æ": "AE", "ø": "o", "Ø": "O", "ł": "l", "Ł": "L"})


def to_ascii(text: str) -> str:
    """The screen's font is plain ASCII: 'Radost Napětí' -> 'Radost Napeti'."""
    t = unicodedata.normalize("NFKD", (text or "").translate(_ASCII))
    t = "".join(ch for ch in t if 32 <= ord(ch) < 127)
    return " ".join(t.split())


def text_words(text: str) -> list[int]:
    data = text.encode("ascii", "replace")[:2 * TEXT_WORDS - 1].ljust(2 * TEXT_WORDS, b"\0")
    return [(data[i] << 8) | data[i + 1] for i in range(0, len(data), 2)]


def words_text(words: list[int]) -> str:
    data = b"".join(w.to_bytes(2, "big") for w in words)
    return data.split(b"\0", 1)[0].decode("ascii", "replace")


class Marquee:
    """Scrolls text longer than VISIBLE characters, pausing at the start."""
    HOLD = 6                     # ticks to wait at the beginning

    def __init__(self):
        self.text, self.pos, self.wait = "", 0, self.HOLD

    def set(self, text: str) -> None:
        if text != self.text:
            self.text, self.pos, self.wait = text, 0, self.HOLD

    def frame(self) -> str:
        t = self.text
        if len(t) <= VISIBLE:
            return t
        loop = t + "   ·   ".replace("·", "*")
        out = (loop + loop)[self.pos:self.pos + VISIBLE]
        if self.wait:
            self.wait -= 1
        else:
            self.pos += 1
            if self.pos >= len(loop):
                self.pos, self.wait = 0, self.HOLD
        return out


# -------------------------------------------------------------------- writer
class ScreenWriter(threading.Thread):
    """Everything L99 Studio writes into the screen's working memory, on one thread:

      * stats mode: the four stats-page numbers + weather icon, every `interval` s
      * text mode:  song title / artist on Settings -> About, scrolling when long

    get_values() -> {"cpu": int|None, ..., "condition": int|None}
    get_text()   -> (line1, line2) or None when there's nothing to show
    get_port()   -> the screen's /dev/ttyACM path, or "" when it's not there
    paused()     -> True while a picture upload owns the serial port
    """

    TICK = 0.5           # scrolling speed: one character every half second

    def __init__(self, get_values: Callable[[], dict], get_port: Callable[[], str],
                 paused: Callable[[], bool], on_status: Callable[[bool, str], None],
                 lock: threading.Lock, interval: float = 1.0,
                 get_text: Callable[[], Optional[tuple[str, str]]] = lambda: None):
        super().__init__(name="l99-screen-writer", daemon=True)
        self.get_values, self.get_text, self.get_port, self.paused = get_values, get_text, get_port, paused
        self.on_status, self.lock, self.interval = on_status, lock, interval
        self.stats_on = False
        self.text_on = False
        self.wake = threading.Event()
        self.stop_event = threading.Event()
        self.ram: Optional[ScreenRAM] = None
        self._last: dict[int, int] = {}
        self._fails = 0
        self._state = None
        self._next_stats = 0.0
        self._lines = (Marquee(), Marquee())
        self._shown: dict[int, list[int]] = {}       # About lines currently on the screen
        self.originals = {ADDR_MODEL: "AULA L99", ADDR_VERSION: "V1.06"}
        self._originals_checked = False
        self._restore_pending = False

    # ------------------------------------------------------------ control
    def set_modes(self, stats: bool, text: bool) -> None:
        if self.text_on and not text:
            self._restore_pending = True
        self.stats_on, self.text_on = stats, text
        self.wake.set()

    @property
    def enabled(self):            # kept for older callers: reflects "anything on"
        return self.wake

    def _status(self, ok: bool, msg: str) -> None:
        if (ok, msg) != self._state:
            self._state = (ok, msg)
            self.on_status(ok, msg)

    def _close(self) -> None:
        if self.ram:
            try:
                self.ram.close()
            except OSError:
                pass
        self.ram, self._last = None, {}

    # --------------------------------------------------------------- loop
    def run(self) -> None:
        while not self.stop_event.is_set():
            busy = self.stats_on or self.text_on or self._restore_pending
            if not busy:
                self._close()
                self._status(True, "")
                self.wake.clear()
                self.wake.wait(1.0)
                continue
            port = self.get_port()
            if not port or self.paused():
                if self.lock.acquire(blocking=False):     # an upload holds the lock while it runs
                    try:
                        self._close()
                    finally:
                        self.lock.release()
                self._shown = {}
                self._status(False, "Waiting for the screen (USB cable)…" if not port else
                             "Paused while a picture uploads")
                self.stop_event.wait(1.0)
                continue
            began = time.monotonic()
            with self.lock:
                try:
                    if self.ram is None or self.ram.path != port:
                        self._close()
                        self.ram = ScreenRAM(port)
                    if self._restore_pending:
                        self._restore_text()
                        self._restore_pending = False
                    if self.text_on:
                        self._write_text()
                    if self.stats_on and began >= self._next_stats:
                        self._write_stats()
                        self._next_stats = began + self.interval
                    self._fails = 0
                    parts = (["stats page"] if self.stats_on else []) + (["About page"] if self.text_on else [])
                    self._status(True, "Updating the " + " and ".join(parts) + " directly" if parts else "")
                except (OSError, ValueError) as e:
                    self._fails += 1
                    self._close()
                    self._shown = {}
                    self._status(False, f"Screen didn't answer ({e})")
            wait = self.TICK if not self._fails else min(30.0, 2.0 * self._fails)
            self.stop_event.wait(max(0.05, wait - (time.monotonic() - began)))
        # leaving: put the About page back the way it was
        if self._shown and self.get_port() and not self.paused():
            with self.lock:
                try:
                    if self.ram is None:
                        self.ram = ScreenRAM(self.get_port())
                    self._restore_text()
                except (OSError, ValueError):
                    pass
        self._close()

    def _write_stats(self) -> None:
        v = self.get_values()
        todo = {}
        for key, (addr, *_rest) in SLOTS.items():
            if v.get(key) is not None:
                todo[addr] = v[key] & 0xFF       # signed temps travel as one byte, like the keyboard sends
        if v.get("condition") is not None:
            todo[ADDR_CONDITION] = int(v["condition"])
        for addr, value in todo.items():
            if self._last.get(addr) != value:
                self.ram.write(addr, value)
        # Verify with one read covering 0x0101..0x0108: when something was written, and
        # otherwise every 5th cycle (catches the keyboard overwriting a slot) - keeps traffic low.
        self._verify_n = getattr(self, "_verify_n", 0) + 1
        wrote = any(self._last.get(a) != v for a, v in todo.items())
        if not wrote and self._verify_n % 5:
            return
        got = self.ram.read(0x0101, 8)
        if got is None:
            raise OSError("no reply")
        current = {0x0101 + i: w for i, w in enumerate(got)}
        bad = [a for a, val in todo.items() if current.get(a) != val]
        for a in bad:                            # one retry, then report
            self.ram.write(a, todo[a])
        self._last = {a: val for a, val in todo.items() if a not in bad}
        if bad and self.ram.read(0x0101, 8) is None:
            raise OSError("no reply")

    def _check_originals(self) -> None:
        """Remember the real version text (it differs between firmware versions)
        before the first write, unless something already replaced it."""
        if self._originals_checked:
            return
        got = self.ram.read(ADDR_VERSION, TEXT_WORDS)
        if got is None:
            raise OSError("no reply")
        ver = words_text(got)
        if ver.startswith("V") and len(ver) <= 8 and all(c.isdigit() or c == "." for c in ver[1:]):
            self.originals[ADDR_VERSION] = ver
        self._originals_checked = True

    def _write_text(self) -> None:
        self._check_originals()
        lines = self.get_text()
        if not lines:
            if self._shown:
                self._restore_text()
            return
        for marquee, line in zip(self._lines, lines):
            marquee.set(to_ascii(line) or "?")
        for addr, marquee in zip((ADDR_MODEL, ADDR_VERSION), self._lines):
            words = text_words(marquee.frame())
            if self._shown.get(addr) != words:
                self.ram.write_words(addr, words)
                self._shown[addr] = words

    def _restore_text(self) -> None:
        for addr, text in self.originals.items():
            self.ram.write_words(addr, text_words(text))
        check = self.ram.read(ADDR_MODEL, 4)
        if check is None:
            raise OSError("no reply")
        self._shown = {}

    def release(self) -> None:
        """Let go of the serial port right now. Call with `lock` held (the upload does),
        so the uploader is the only program with the port open."""
        self._close()
        self._shown = {}

    def shutdown(self) -> None:
        self.stop_event.set()
        self.wake.set()
        if self.is_alive():
            self.join(timeout=3)


DirectWriter = ScreenWriter      # older name
