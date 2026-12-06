"""Main window: wires the keyboard service, background readers and pages together."""

from __future__ import annotations

import argparse
import itertools
import signal
import sys
import threading
import time
import urllib.request

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QMainWindow, QMenu, QMessageBox,
                               QSystemTrayIcon, QWidget)

from .. import APP_NAME, __version__, media, weather
from .. import keyboard as K
from .. import lighting as L
from .. import nowplaying, screenlive, spectrum
from .. import imaging
from .. import screen as scr
from ..config import Config
from ..deck import Deck
from ..stats import StatsReader
from . import theme
from .pages.deck import DeckPage
from .pages.device import DevicePage
from .pages.home import HomePage
from .pages.lighting import LightingPage
from .pages.music import MusicPage
from .pages.screen import ScreenPage
from .pages.settings import PAGES, SettingsPage
from .widgets import ANIMATIONS, AnimatedStack, Sidebar, Toast


class Bridge(QObject):
    """Signals hand results from background threads to the UI thread."""
    connection = Signal(object)
    stream_state = Signal(str, bool, str)
    job_done = Signal(int, bool, object)
    stats_ready = Signal(dict)
    weather_ready = Signal(dict)
    weather_found = Signal(object)
    media_ready = Signal(object)
    art_ready = Signal(bytes)
    monitor_sent = Signal(bool, str)
    deck_status = Signal(str, bool)
    deck_press = Signal(str)
    deck_learned = Signal(str)
    upload_done = Signal(bool, str)
    direct_status = Signal(bool, str)


def make_icon(accent: str) -> QIcon:
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(accent))
    p.drawRoundedRect(QRectF(8, 8, 112, 112), 28, 28)
    p.setBrush(QColor(255, 255, 255, 235))
    for r in range(3):                      # three rows of little keys
        for c in range(5 - (r == 2) * 2):
            x = 26 + c * 16 + (r == 2) * 16
            p.drawRoundedRect(QRectF(x, 40 + r * 17, 12, 12), 3, 3)
    p.drawRoundedRect(QRectF(42, 91, 44, 9), 3, 3)
    p.end()
    return QIcon(pm)


class Poller(threading.Thread):
    """PC stats every second, music every 2 s, weather every N minutes."""

    def __init__(self, app: "MainWindow"):
        super().__init__(name="l99-poller", daemon=True)
        self.app = app
        self.stop_event = threading.Event()
        self.weather_due = 0.0
        self.art_url = None
        self.latest_stats: dict = {}
        self.latest_weather: dict | None = None

    def run(self) -> None:
        tick = 0
        while not self.stop_event.is_set():
            cfg, b = self.app.config, self.app.bridge
            try:
                self.latest_stats = self.app.stats.read(with_gpu=bool(cfg["send_gpu"]))
                b.stats_ready.emit(self.latest_stats)
            except Exception as e:  # noqa: BLE001
                print(f"[poller] stats: {e}", file=sys.stderr)
            if tick % 2 == 0:
                m = media.now_playing()
                b.media_ready.emit(m)
                url = (m or {}).get("art") or None
                if url != self.art_url:
                    self.art_url = url
                    b.art_ready.emit(self._fetch_art(url))
            if cfg["weather_enabled"] and time.time() >= self.weather_due:
                try:
                    self.latest_weather = weather.fetch(cfg["weather_lat"], cfg["weather_lon"])
                    b.weather_ready.emit(self.latest_weather)
                    self.weather_due = time.time() + 60 * float(cfg["weather_interval_min"])
                except Exception as e:  # noqa: BLE001
                    print(f"[poller] weather: {e}", file=sys.stderr)
                    self.weather_due = time.time() + 120
            tick += 1
            self.stop_event.wait(1.0)

    @staticmethod
    def _fetch_art(url) -> bytes:
        if not url:
            return b""
        try:
            if url.startswith("file://"):
                with open(urllib.request.url2pathname(url[7:]), "rb") as f:
                    return f.read()
            if url.startswith(("http://", "https://")):
                req = urllib.request.Request(url, headers={"User-Agent": "L99Studio"})
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.read(4_000_000)
        except Exception:  # noqa: BLE001
            pass
        return b""


class MainWindow(QMainWindow):
    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.config = Config()
        self.bridge = Bridge()
        self.stats = StatsReader()
        self.kb = K.KeyboardService(on_connection=self.bridge.connection.emit,
                                    on_stream_state=self.bridge.stream_state.emit)
        self.deck = Deck(lambda: self.config["deck_buttons"],
                         on_press=self.bridge.deck_press.emit, on_status=self.bridge.deck_status.emit)
        self.capture: spectrum.Capture | None = None
        self.screen_busy = False
        self._callbacks: dict[int, object] = {}
        self._tokens = itertools.count(1)
        self._deck_temp = False
        self._last_send = 0.0
        self._send_failures = 0
        self._quitting = False
        self._autostarted = False
        self._upload_cb = None
        # now-playing card on the keyboard screen
        self.np_budget = nowplaying.WriteBudget(self.config)
        self.np_media: dict | None = None
        self.np_art = b""
        self.np_sent_key = None
        self.np_timer = QTimer(self)
        self.np_timer.setSingleShot(True)
        self.np_timer.timeout.connect(self._np_auto_fire)
        # direct stats on the screen (RAM writes over the screen's own USB port)
        self.screen_lock = threading.Lock()
        self.direct_state = (True, "")
        self.direct = screenlive.ScreenWriter(
            get_values=self._direct_values,
            get_text=self._about_text,
            get_port=lambda: self.kb.conn.screen if self.kb.conn.cable else "",
            paused=lambda: self.screen_busy,
            on_status=self.bridge.direct_status.emit,
            lock=self.screen_lock)
        self.bridge.direct_status.connect(self._on_direct_status)
        self.apply_theme(initial=True)

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(make_icon(theme.ACCENT))
        self.resize(1240, 860)
        self.setMinimumSize(1040, 680)

        root = QWidget()
        root.setObjectName("root")
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        icons = ["⌂", "✦", "⌨", "▣", "⊞", "♫", "⚙"]
        self.sidebar = Sidebar(list(zip(icons, PAGES)), APP_NAME, "for AULA L99")
        self.sidebar.footer.setText(f"v{__version__}")
        self.stack = AnimatedStack()
        self.home = HomePage(self)
        self.lighting = LightingPage(self)
        self.device = DevicePage(self)
        self.screen_page = ScreenPage(self)
        self.deck_page = DeckPage(self)
        self.music = MusicPage(self)
        self.settings = SettingsPage(self)
        self.pages = [self.home, self.lighting, self.device, self.screen_page, self.deck_page,
                      self.music, self.settings]
        for p in self.pages:
            self.stack.addWidget(p)
        self.sidebar.changed.connect(self._show_page)
        lay.addWidget(self.sidebar)
        lay.addWidget(self.stack, 1)
        self.setCentralWidget(root)
        self._toast = Toast(root)

        self.bridge.job_done.connect(self._on_job_done)
        self.bridge.upload_done.connect(self._on_upload_done)
        self.bridge.monitor_sent.connect(self._on_monitor_sent)
        self.bridge.connection.connect(self._on_connection)
        self.bridge.media_ready.connect(self._np_on_media)
        self.bridge.art_ready.connect(self._np_on_art)

        self.kb.start()
        self.poller = Poller(self)
        self.poller.start()
        self.direct.start()
        self.update_direct()
        self.send_timer = QTimer(self)
        self.send_timer.timeout.connect(self._maybe_send)
        self.send_timer.start(1000)
        self._setup_tray()
        if self.config["deck_enabled"]:
            QTimer.singleShot(400, self.start_deck)
        start = int(self.config["start_page"])
        if 0 < start < len(self.pages):
            QTimer.singleShot(0, lambda: self.sidebar.select(start))
        QTimer.singleShot(50, self.home.on_show)

    # ------------------------------------------------------------- navigation
    def _show_page(self, i: int) -> None:
        self.stack.slide_to(i)
        self.pages[i].on_show()

    def go_to(self, name: str) -> None:
        if name in PAGES:
            self.sidebar.select(PAGES.index(name))

    # ------------------------------------------------------------------ look
    def apply_theme(self, initial: bool = False) -> None:
        dark = False
        try:
            dark = self.qapp.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except AttributeError:
            pass
        theme.configure(self.config["theme"], self.config["accent"], self.config["density"], dark)
        ANIMATIONS["on"] = bool(self.config["animations"])
        self.qapp.setStyleSheet(theme.stylesheet())
        if not initial:
            self.setWindowIcon(make_icon(theme.ACCENT))
            if self.tray:
                self.tray.setIcon(make_icon(theme.ACCENT))
            for w in self.qapp.allWidgets():
                w.update()
            self.music.paint_media_icons()      # icons are drawn in the theme's text colour

    def toast(self, text: str, kind: str = "ok", ms: int = 3500) -> None:
        self._toast.show_message(text, kind, ms)

    def show_error(self, title: str, details: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(title)
        last = (details or "No output").strip().splitlines()
        box.setText(f"{title}.\n\n{last[-1] if last else ''}")
        box.setDetailedText(details or "No output")
        box.exec()

    # -------------------------------------------------------------- keyboard
    def run_kb(self, name: str, fn, done=None) -> None:
        """Queue a keyboard job; `done(ok, result)` runs on the UI thread."""
        token = next(self._tokens)
        if done:
            self._callbacks[token] = done
        self.kb.submit(name, fn, lambda ok, res: self.bridge.job_done.emit(token, ok, res))

    def _on_job_done(self, token: int, ok: bool, res) -> None:
        cb = self._callbacks.pop(token, None)
        if cb:
            cb(ok, res)

    def _on_connection(self, c) -> None:
        if c.cable and not c.problem and not self._autostarted and self.config["live"].get("autostart"):
            self._autostarted = True
            self.start_live(self.config["live"])
        # The deck couldn't start if the keyboard was unplugged when the app opened.
        if c.cable and not c.problem and self.config["deck_enabled"] and not self.deck.running:
            QTimer.singleShot(1500, self.start_deck)   # give the input devices a moment to appear
        self._last_send = 0

    def apply_saved_lighting(self) -> None:
        lit = self.config["lighting"]
        if lit.get("mode") == "perkey":
            colors = {int(k): L.hex_to_rgb(v) for k, v in self.config["keys"].items()}
            fn = lambda link: link.set_key_colors(colors)  # noqa: E731
        else:
            level, rgb = L.effect_output(int(lit.get("effect", 1)), L.hex_to_rgb(lit.get("color", "#2f7bff")),
                                         L.effect_percent(lit))
            fn = lambda link: link.set_effect(int(lit.get("effect", 1)), rgb,  # noqa: E731
                                              int(lit.get("speed", 3)), level)
        self.run_kb("restore", fn)

    def start_live(self, p: dict) -> None:
        if not self.kb.conn.cable:
            self.toast(K.CABLE_ONLY, "warn", 6000)
            return
        self._stop_capture()
        a, b = L.hex_to_rgb(p["a"]), L.hex_to_rgb(p["b"])
        name, speed, bright = p["effect"], float(p["speed"]), float(p["brightness"])
        def frame(t):
            colors = L.live_frame(name, t, a, b, speed, brightness=bright)
            # An all-black frame makes the keyboard flash its saved lighting for a moment
            # (seen at the dark point of "breathe"). Keep the darkest frame just above black.
            if not any(any(c) for c in colors.values()):
                colors = {k: (1, 1, 1) for k in colors}
            return K.build_stream_frame(colors)

        self.kb.set_stream(K.Stream("lighting", K.STREAM_FRAME_SECONDS, frame))

    def start_visualiser(self, target: str) -> None:
        if not self.kb.conn.cable:
            self.toast(K.CABLE_ONLY, "warn", 6000)
            return
        self._stop_capture()
        cap = spectrum.Capture(target)
        cap.start()
        self.capture = cap

        def stop(link):  # the panel holds the last frame; send silence so the bars drop
            link.stream_frame(K.build_audio_frame([0] * 17))

        self.kb.set_stream(K.Stream("spectrum", K.AUDIO_FRAME_SECONDS,
                                    lambda t: K.build_audio_frame(list(cap.levels)), on_stop=stop))

    def _stop_capture(self) -> None:
        if self.capture:
            self.capture.stop()
            self.capture = None

    def stop_stream(self, restore: bool = True) -> None:
        was = self.kb.stream_kind
        self.kb.set_stream(None)
        self._stop_capture()
        if was and restore:
            self.apply_saved_lighting()

    # ---------------------------------------------------------- screen data
    def set_live_enabled(self, on: bool) -> None:
        self.config["stats_enabled"] = on
        self.config.save()
        self.update_direct()
        self._send_failures = 0
        self._last_send = 0
        self.bridge.monitor_sent.emit(True, "")

    # ------------------------------------------------------- direct stats mode
    def update_direct(self) -> None:
        self.direct.set_modes(
            stats=bool(self.config["stats_enabled"]) and bool(self.config["screen_direct"]),
            text=bool(self.config["about_np"]))

    def _about_text(self):
        m = self.np_media
        if not m or not m.get("title"):
            return None
        return m["title"], m.get("artist") or m.get("player") or "" 

    def _weather_now(self):
        return self.poller.latest_weather if self.config["weather_enabled"] else None

    def _direct_values(self) -> dict:
        w = self._weather_now()
        stats = dict(self.poller.latest_stats)
        if not self.config["send_gpu"]:
            stats.pop("gpu_load", None)
            stats.pop("gpu_temp", None)
        vals = screenlive.slot_values(self.config["screen_slots"], stats, w)
        vals["condition"] = weather.wmo_to_condition(w["wmo"]) if w else None
        return vals

    def _on_direct_status(self, ok: bool, msg: str) -> None:
        self.direct_state = (ok, msg)

    def refresh_weather(self) -> None:
        self.poller.weather_due = 0

    def _maybe_send(self) -> None:
        c = self.kb.conn
        if (not self.config["stats_enabled"] or c.kind == "none" or c.problem or self.kb.busy()
                or self.screen_busy):          # the keyboard forwards stats to the screen: not mid-upload
            return
        base = float(self.config["stats_interval_s"]) if c.cable else 600.0  # dongle: clock only
        interval = base * min(2 ** self._send_failures, 12)
        if time.time() - self._last_send < interval:
            return
        self._last_send = time.time()
        w = self._weather_now()
        stats = dict(self.poller.latest_stats)
        if not self.config["send_gpu"]:
            stats.pop("gpu_load", None)
            stats.pop("gpu_temp", None)
        # The stats page only shows four numbers; send each slot what you picked for it,
        # so the keyboard path and direct mode always agree.
        vals = screenlive.slot_values(self.config["screen_slots"], stats, w)
        stats["cpu_load"], stats["gpu_load"] = vals["cpu"], vals["gpu"]
        w2 = dict(w or {})
        w2["air_temp"], w2["humidity"] = vals["air"], vals["humidity"]
        data = K.monitor_data(stats, w2, weather.wmo_to_condition(w["wmo"]) if w else None)
        self.kb.submit("monitor", lambda link: link.set_clock(data),
                       lambda ok, res: self.bridge.monitor_sent.emit(ok, "sent" if ok else str(res)))

    def _on_monitor_sent(self, ok: bool, msg: str) -> None:
        if msg:
            self._send_failures = 0 if ok else min(self._send_failures + 1, 4)

    # ---------------------------------------------------------------- uploads
    def run_upload(self, job, on_done=None) -> None:
        """Run a screen upload in the background. on_done(ok, output) runs on the UI
        thread; without it the Screen page gets the result."""
        self.screen_busy = True
        self._upload_cb = on_done
        self.kb.pause(True)   # no keyboard traffic while the screen uploads

        def worker():
            with self.screen_lock:     # never at the same time as a direct stats write
                self.direct.release()  # close our handle on the port before the uploader opens it
                time.sleep(0.3)        # let the screen finish anything it was handling
                r = job()
            self.bridge.upload_done.emit(r.ok, r.output)

        threading.Thread(target=worker, daemon=True, name="l99-upload").start()

    def _on_upload_done(self, ok: bool, output: str) -> None:
        self.screen_busy = False
        self.kb.pause(False)
        cb, self._upload_cb = self._upload_cb, None
        (cb or self.screen_page.upload_finished)(ok, output)

    # ------------------------------------------------- now playing on the screen
    @staticmethod
    def _np_key(m) -> tuple | None:
        if not m or not m.get("title"):
            return None
        return (m.get("title"), m.get("artist"), m.get("album"))

    def _np_on_media(self, m) -> None:
        self.np_media = m
        if not self.config["np_auto"]:
            return
        key = self._np_key(m)
        if key is None or m.get("status") != "Playing" or key == self.np_sent_key:
            return
        if not self.np_timer.isActive():
            # Wait a few seconds so skipping through songs doesn't write every one,
            # and so the album art has arrived.
            self.np_timer.start(8000)

    def _np_on_art(self, data: bytes) -> None:
        self.np_art = data or b""

    def _np_auto_fire(self) -> None:
        m = self.np_media
        key = self._np_key(m)
        if self.config["about_np"]:
            return          # the live About-page text already shows the song; no flash writes needed
        if (not self.config["np_auto"] or key is None or key == self.np_sent_key
                or m.get("status") != "Playing" or self.screen_busy or not self.kb.conn.screen):
            return
        ok, why = self.np_budget.allowed(60 * float(self.config["np_min_gap_min"]),
                                         int(self.config["np_daily_cap"]))
        if not ok:
            self.music.np_status(why)
            return
        self.send_now_playing(manual=False)

    def send_now_playing(self, manual: bool = True) -> bool:
        """Draw the card for the current song and write it to the photo frame."""
        if self.screen_busy:
            if manual:
                self.toast("Another screen upload is still running.", "warn")
            return False
        if not self.kb.conn.screen:
            if manual:
                self.toast("The screen isn't reachable. Connect the keyboard with the USB cable.", "bad", 6000)
            return False
        if manual and self.np_budget.today() >= int(self.config["np_daily_cap"]):
            self.toast("Today's screen-write limit is reached (Settings on the Music page).", "warn", 6000)
            return False
        m = dict(self.np_media or {})
        art = self.np_art
        accent = theme.ACCENT
        key = self._np_key(m)
        self.np_sent_key = key
        self.np_budget.record()

        def job():
            img = nowplaying.render(m, art, accent)
            return scr.upload_image(imaging.export_still(img), "photo-frame")

        def done(ok: bool, output: str) -> None:
            if ok:
                self.music.np_status("Sent to the photo frame. If it doesn't change, switch the screen "
                                     "to another page and back.")
                if manual:
                    self.toast("Now playing sent to the keyboard's photo frame.", "ok")
            else:
                self.np_sent_key = None   # try again on the next chance
                self.music.np_status("Upload failed.")
                if manual:
                    self.show_error("Upload failed", output)
            self.music.np_refresh_count()

        self.music.np_status("Uploading…")
        self.run_upload(job, done)
        return True

    # ------------------------------------------------------------------- deck
    def set_deck_enabled(self, on: bool) -> None:
        self.config["deck_enabled"] = on
        self.config.save()
        if on:
            self.start_deck()
        else:
            self.deck.stop()
            self.bridge.deck_status.emit("Touch deck off", True)
        self._update_tray_menu()

    def start_deck(self, temporary: bool = False) -> None:
        self._deck_temp = temporary and not self.config["deck_enabled"]
        self.deck.start(self.config["deck_devices"])

    def stop_temporary_deck(self) -> None:
        if self._deck_temp and not self.config["deck_enabled"]:
            self.deck.stop()
            self.bridge.deck_status.emit("Touch deck off", True)
        self._deck_temp = False

    # ------------------------------------------------------------------- tray
    def _setup_tray(self) -> None:
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(theme.ACCENT), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        show = QAction("Open L99 Studio", menu)
        show.triggered.connect(self.bring_up)
        self.deck_action = QAction("Touch deck", menu)
        self.deck_action.setCheckable(True)
        self.deck_action.toggled.connect(lambda v: self.deck_page.enable.setChecked(v))
        stop = QAction("Stop live effect / visualiser", menu)
        stop.triggered.connect(lambda: self.stop_stream(restore=True))
        quit_ = QAction("Quit", menu)
        quit_.triggered.connect(self.quit)
        for a in (show, self.deck_action, stop):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(quit_)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.bring_up() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self._tray_menu = menu
        self._update_tray_menu()
        self.tray.show()

    def _update_tray_menu(self) -> None:
        if getattr(self, "tray", None):
            self.deck_action.blockSignals(True)
            self.deck_action.setChecked(bool(self.config["deck_enabled"]))
            self.deck_action.blockSignals(False)

    def bring_up(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if not self._quitting and self.tray and self.config["close_to_tray"]:
            e.ignore()
            self.hide()
            self.tray.showMessage(APP_NAME, "Still running in the tray.",
                                  QSystemTrayIcon.MessageIcon.Information, 2500)
            return
        self._cleanup()
        e.accept()
        self.qapp.quit()

    def quit(self) -> None:
        if self.screen_busy and QMessageBox.question(
                self, "Upload in progress",
                "A screen upload is still running. Quitting now can freeze the keyboard screen. Quit anyway?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self._quitting = True
        self.close()

    def _cleanup(self) -> None:
        self.config.save()
        was = self.kb.stream_kind
        if was:
            self.stop_stream(restore=True)
            time.sleep(0.4)
        self.poller.stop_event.set()
        self.direct.shutdown()
        self.deck.stop()
        self.kb.shutdown()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="l99studio")
    ap.add_argument("--hidden", action="store_true", help="start in the system tray")
    args = ap.parse_args(argv)
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    qapp = QApplication(sys.argv[:1])
    qapp.setApplicationName(APP_NAME)
    qapp.setDesktopFileName("l99studio")
    qapp.setQuitOnLastWindowClosed(False)
    win = MainWindow(qapp)
    if not (args.hidden and win.tray):
        win.show()
    return qapp.exec()
