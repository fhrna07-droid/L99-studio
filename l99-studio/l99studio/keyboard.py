"""Everything that talks to the keyboard, in one background thread.

Uses the bundled, hardware-confirmed protocol code from gavindi/Aula_L99_Linux
(l99studio/vendor). One thread owns the keyboard, so two writes never overlap:

  * one-shot jobs (effect, per-key colours, settings, clock/stats, read-back)
  * an optional continuous stream (live lighting animation or the audio
    visualiser). Jobs are slotted in between stream frames on the same handle.

Connection modes
  cable  0C45:800A  everything works (confirmed on hardware)
  dongle 05AC:024F  only the clock is confirmed; everything else is refused
                    with a clear message instead of sending unverified packets
"""

from __future__ import annotations

import os
import queue
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Optional

from . import vendor  # noqa: F401  (puts the bundled packages on sys.path)
from aula_l99_hacky import protocol as P  # noqa: E402
from aula_l99_hacky.device import HidrawTransport, enumerate_hidraw  # noqa: E402

Rgb = tuple[int, int, int]
GAP = P.PACKET_GAP_SECONDS

CABLE_ONLY = "This needs the USB cable. Over the 2.4 GHz dongle only the clock has been confirmed so far."


class KeyboardError(Exception):
    pass


@dataclass(frozen=True)
class Connection:
    kind: str             # "none" | "cable" | "dongle"
    path: str = ""
    screen: str = ""      # /dev/ttyACM* of the touchscreen, "" if not present
    problem: str = ""     # e.g. missing permissions

    @property
    def cable(self) -> bool:
        return self.kind == "cable"

    @property
    def label(self) -> str:
        return {"cable": "USB cable", "dongle": "2.4 GHz dongle"}.get(self.kind, "Not connected")


def find_screen_port() -> str:
    try:
        from aula_l99_screen.device import enumerate_serial
        for d in enumerate_serial():
            if d.is_screen:
                return d.path
    except Exception:  # noqa: BLE001
        pass
    return ""


def detect() -> Connection:
    try:
        devices = enumerate_hidraw()
    except OSError:
        devices = []
    screen = find_screen_port()
    for kind, test in (("cable", lambda d: d.is_cable), ("dongle", lambda d: d.is_dongle)):
        for d in devices:
            if test(d) and d.interface_number == 3:
                problem = "" if os.access(d.path, os.R_OK | os.W_OK) else \
                    f"No permission for {d.path}. Run setup/install-permissions.sh and reboot."
                return Connection(kind, d.path, screen, problem)
    return Connection("none", "", screen)


# --------------------------------------------------------------------------- link
class Link:
    """An open handle to the keyboard, handed to jobs and streams."""

    def __init__(self, transport: HidrawTransport, conn: Connection):
        self.t, self.conn = transport, conn

    def require_cable(self) -> None:
        if not self.conn.cable:
            raise KeyboardError(CABLE_ONLY)

    def _cable(self, tx: P.Transaction) -> Optional[bytes]:
        self.t.set_feature(bytes([P.REPORT_ID]) + tx.outgoing)
        time.sleep(GAP)
        if not tx.expect_reply:
            return None
        reply = self.t.get_feature(P.REPORT_ID, P.PACKET_SIZE + 1)[1:]
        time.sleep(GAP)
        return reply

    @staticmethod
    def acked(tx: P.Transaction, reply: bytes) -> bool:
        return (reply[0] == P.CMD_PREFIX and reply[1] == tx.outgoing[1]
                and bool(reply[P.ACK_OFFSET] & P.ACK_FLAG))

    def run(self, transactions: list[P.Transaction], strict: bool = True) -> int:
        """Send a cable transaction list with ack checks and retries. Returns failures."""
        self.require_cable()
        failures = 0
        for tx in transactions:
            attempts = P.SESSION_OPEN_RETRIES if tx.retry_until_ack else 1
            reply = None
            for attempt in range(1, attempts + 1):
                try:
                    reply = self._cable(tx)
                except OSError:
                    if attempt == attempts:
                        raise
                    time.sleep(P.RETRY_DELAY_SECONDS)
                    continue
                if reply is None or self.acked(tx, reply):
                    break
                if attempt < attempts:
                    time.sleep(P.RETRY_DELAY_SECONDS)
            if reply is not None and not self.acked(tx, reply):
                failures += 1
        if failures and strict:
            raise KeyboardError(f"The keyboard didn't confirm {failures} step(s). "
                                "Is the AULA app or another tool using it at the same time?")
        return failures

    def stream_frame(self, transactions: list[P.Transaction]) -> None:
        """Fast path for animation frames: no retries."""
        for tx in transactions:
            self._cable(tx)

    def dongle(self, tx: P.Transaction) -> bytes:
        out = tx.outgoing.ljust(P.DONGLE_PACKET_SIZE, b"\x00")
        self.t.write(bytes([P.REPORT_ID]) + out)
        return self.t.read_report(max_length=P.DONGLE_PACKET_SIZE)

    # ------------------------------------------------------------- operations
    def set_effect(self, effect_id: int, rgb: Rgb, speed: int, brightness: int) -> None:
        self.run(P.build_effect_transfer(effect_id, rgb=rgb, speed=speed, brightness=brightness))

    def set_key_colors(self, colors: dict[int, Rgb]) -> None:
        full = {k: colors.get(k, (0, 0, 0)) for k in P.KEY_IDS}
        # Custom (per-key) mode first, like the vendor app; otherwise a running
        # built-in effect can ignore the colour table.
        self.run(P.build_effect_transfer(P.EFFECT_CUSTOM, rgb=(255, 255, 255),
                                         speed=P.EFFECT_SPEED_DEFAULT,
                                         brightness=P.EFFECT_BRIGHTNESS_MAX)
                 + P.build_color_transfer(full))

    def read_key_colors(self) -> dict[int, Rgb]:
        self.require_cable()
        for tx in P.build_color_query_commands():
            reply = None
            for _ in range(P.SESSION_OPEN_RETRIES):
                reply = self._cable(tx)
                if reply is None or self.acked(tx, reply):
                    break
                time.sleep(P.RETRY_DELAY_SECONDS)
            if reply is not None and not self.acked(tx, reply):
                raise KeyboardError("The keyboard didn't answer the colour query.")
        blocks = []
        for _ in range(P.COLOR_BLOCK_COUNT):
            blocks.append(self.t.get_feature(P.REPORT_ID, P.PACKET_SIZE + 1)[1:])
            time.sleep(GAP)
        return P.parse_color_blocks(blocks)

    def set_settings(self, sleep_time: int, response_time: int) -> None:
        self.run(P.build_settings_transfer(sleep_time, response_time))

    def set_clock(self, monitor: Optional[P.MonitorData] = None, view: int = 1) -> None:
        now = datetime.now()
        if self.conn.cable:
            self.run(P.build_rtc_transfer(now, monitor, view))
            return
        # Dongle: handshake + clock. The dongle's stats/weather offsets are
        # unverified, so only the clock is sent.
        self.t.drain()
        for tx in P.build_dongle_handshake():
            self.dongle(tx)
        self.dongle(P.Transaction("rtc-set", P.build_dongle_rtc_packet(now, None), True, P.RTC_SET_ACK))


# ------------------------------------------------------------------------ stream
@dataclass
class Stream:
    """A continuous feed. frame(t) returns the transactions for one frame."""
    kind: str                                   # "lighting" | "spectrum"
    period: float
    frame: Callable[[float], list]
    on_stop: Optional[Callable[[Link], None]] = None
    started: float = field(default_factory=time.monotonic)


@dataclass
class _Job:
    name: str
    fn: Callable[[Link], Any]
    done: Optional[Callable[[bool, Any], None]]


# ----------------------------------------------------------------------- service
class KeyboardService:
    def __init__(self, on_connection: Callable[[Connection], None],
                 on_stream_state: Callable[[str, bool, str], None] = lambda *a: None):
        self.on_connection = on_connection
        self.on_stream_state = on_stream_state
        self.conn = Connection("none")
        self._jobs: "queue.Queue[_Job]" = queue.Queue()
        self._stream: Optional[Stream] = None
        self._stream_lock = threading.Lock()
        self._stop = threading.Event()
        self._paused = threading.Event()   # set while the screen uploads
        self._thread = threading.Thread(target=self._loop, name="l99-keyboard", daemon=True)

    # ----------------------------------------------------------------- public
    def start(self) -> None:
        self._thread.start()

    def shutdown(self) -> None:
        self.set_stream(None)
        self._stop.set()
        self._thread.join(timeout=3)

    def submit(self, name: str, fn: Callable[[Link], Any],
               done: Optional[Callable[[bool, Any], None]] = None) -> None:
        self._jobs.put(_Job(name, fn, done))

    def set_stream(self, stream: Optional[Stream]) -> None:
        with self._stream_lock:
            self._stream = stream

    @property
    def stream_kind(self) -> str:
        s = self._stream
        return s.kind if s else ""

    def pause(self, on: bool) -> None:
        (self._paused.set if on else self._paused.clear)()

    def busy(self) -> bool:
        return not self._jobs.empty()

    # ------------------------------------------------------------------- loop
    def _refresh(self) -> Connection:
        c = detect()
        if c != self.conn:
            self.conn = c
            self.on_connection(c)
        return c

    def _fail_jobs(self, msg: str) -> None:
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                return
            if job.done:
                job.done(False, msg)

    def _run_job(self, job: _Job, link: Link) -> None:
        lost: Optional[BaseException] = None
        try:
            result, ok = job.fn(link), True
        except KeyboardError as e:
            ok, result = False, str(e)
        except PermissionError:
            ok, result = False, "No permission to use the keyboard. Run setup/install-permissions.sh and reboot."
        except (OSError, TimeoutError) as e:
            ok, result, lost = False, f"Lost contact with the keyboard ({e}).", e
        except Exception as e:  # noqa: BLE001
            ok, result = False, f"{type(e).__name__}: {e}"
        if job.done:
            try:
                job.done(ok, result)
            except Exception:  # noqa: BLE001
                pass
        if lost is not None:
            raise lost

    def _loop(self) -> None:
        last_detect = 0.0
        while not self._stop.is_set():
            if time.monotonic() - last_detect > 2.0:
                self._refresh()
                last_detect = time.monotonic()
            conn = self.conn
            paused = self._paused.is_set()      # a screen upload is running
            if paused and self._jobs.empty():
                time.sleep(0.2)
                continue
            if conn.kind == "none" or conn.problem:
                self._fail_jobs(conn.problem or "The keyboard isn't connected.")
                time.sleep(0.5)
                continue
            # While the screen uploads, commands like colour changes still go through;
            # only the continuous live stream waits.
            stream = None if paused else self._stream
            if stream and not conn.cable:
                self.on_stream_state(stream.kind, False, CABLE_ONLY)
                self.set_stream(None)
                continue
            try:
                if stream:
                    self._stream_session(conn)
                else:
                    try:
                        job = self._jobs.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    t = HidrawTransport(conn.path, timeout_seconds=1.0)
                    try:
                        t.__enter__()
                    except OSError as e:
                        if job.done:
                            job.done(False, f"Couldn't open the keyboard ({e}).")
                        raise
                    try:
                        link = Link(t, conn)
                        self._run_job(job, link)
                        # Run jobs queued meanwhile on the same handle.
                        while not self._jobs.empty() and not self._stream:
                            self._run_job(self._jobs.get_nowait(), link)
                    finally:
                        t.__exit__(None, None, None)
            except (OSError, TimeoutError):
                time.sleep(0.5)
                last_detect = 0.0   # re-detect now

    def _stream_session(self, conn: Connection) -> None:
        current = self._stream
        self.on_stream_state(current.kind, True, "")
        frames = 0
        try:
            with HidrawTransport(conn.path, timeout_seconds=1.0) as t:
                link = Link(t, conn)
                while not self._stop.is_set() and not self._paused.is_set():
                    if self._stream is not current:
                        break
                    while not self._jobs.empty():
                        self._run_job(self._jobs.get_nowait(), link)
                    began = time.monotonic()
                    link.stream_frame(current.frame(began - current.started))
                    frames += 1
                    rest = current.period - (time.monotonic() - began)
                    if rest > 0:
                        time.sleep(rest)
                if current.on_stop:
                    try:
                        current.on_stop(link)
                    except Exception:  # noqa: BLE001
                        pass
        except (OSError, TimeoutError) as e:
            self.on_stream_state(current.kind, False, f"Stream stopped: {e}")
            if self._stream is current:
                self.set_stream(None)
            raise
        self.on_stream_state(current.kind, False, "")


# --------------------------------------------------------------------- helpers
def monitor_data(stats: dict, weather: Optional[dict], condition: Optional[int]) -> P.MonitorData:
    def v(x, lo=-128, hi=255):
        try:
            return max(lo, min(hi, int(round(x))))
        except (TypeError, ValueError):
            return 0
    w = weather or {}
    return P.MonitorData(
        cpu_load=v(stats.get("cpu_load"), 0, 100), cpu_temp=v(stats.get("cpu_temp")),
        gpu_load=v(stats.get("gpu_load"), 0, 100), gpu_temp=v(stats.get("gpu_temp")),
        air_temp=v(w.get("air_temp")), day_high=v(w.get("day_high")), night_low=v(w.get("night_low")),
        condition=condition or 0, humidity=v(w.get("humidity"), 0, 100))


KEY_IDS = P.KEY_IDS
EFFECT_SPEED = (P.EFFECT_SPEED_MIN, P.EFFECT_SPEED_MAX)
EFFECT_BRIGHTNESS_MAX = P.EFFECT_BRIGHTNESS_MAX
SLEEP_TIME_MINUTES = P.SLEEP_TIME_MINUTES
RESPONSE_TIME_DELAYS_MS = P.RESPONSE_TIME_DELAYS_MS
STREAM_FRAME_SECONDS = P.STREAM_FRAME_SECONDS
AUDIO_FRAME_SECONDS = P.AUDIO_FRAME_SECONDS
build_stream_frame = P.build_stream_frame
build_audio_frame = P.build_audio_frame
WEATHER_CONDITIONS = P.WEATHER_CONDITIONS
