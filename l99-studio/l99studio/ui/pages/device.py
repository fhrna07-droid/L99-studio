from __future__ import annotations

import threading

from PySide6.QtWidgets import QCheckBox, QComboBox, QFormLayout, QLineEdit, QPushButton, QSpinBox

from ... import keyboard as K
from ... import screenlive
from ... import weather
from ..widgets import Card, StatusDot, hbox, label
from .base import Page

SLEEP_LABELS = {0: "Never", 1: "After 1 minute", 2: "After 5 minutes", 3: "After 30 minutes"}


class DevicePage(Page):
    def __init__(self, app):
        super().__init__(app, "Keyboard", "Connection, power and response settings, clock and screen data.")
        cfg = app.config

        # ---- connection
        conn = Card("Connection")
        self.c_mode = StatusDot("Looking for the L99…")
        self.c_screen = StatusDot("Screen")
        self.c_detail = label("", "hint", wrap=True)
        conn.lay.addWidget(self.c_mode)
        conn.lay.addWidget(self.c_screen)
        conn.lay.addWidget(self.c_detail)
        self.body.addWidget(conn)

        # ---- matrix of what works where
        caps = Card("What works in each mode")
        rows = [("Lighting effects, per-key colours", "✓", "Not yet¹"),
                ("Live effects, visualiser", "✓", "Not yet¹"),
                ("Sleep and response settings", "✓", "Not yet¹"),
                ("Clock", "✓", "✓"),
                ("Stats and weather on the screen", "✓", "Not yet¹"),
                ("Pictures and GIFs on the screen", "✓", "Cable only²"),
                ("Touch buttons (Deck)", "✓", "Untested")]
        grid = QFormLayout()
        grid.setSpacing(6)
        grid.addRow(label("", "muted"), hbox(label("USB cable", "cardTitle"), None, label("2.4 GHz dongle", "cardTitle")))
        for name, a, b in rows:
            grid.addRow(label(name), hbox(label(a), None, label(b, "muted")))
        caps.lay.addLayout(grid)
        caps.lay.addWidget(label(
            "¹ The dongle's commands for these haven't been decoded by the community yet, so L99 Studio "
            "doesn't guess. Set things up on the cable: lighting and settings stay saved on the keyboard "
            "when you switch to wireless.\n² The screen is its own USB device on the cable.", "hint", wrap=True))
        self.body.addWidget(caps)

        # ---- settings
        sett = Card("Power and response")
        f = QFormLayout()
        f.setSpacing(12)
        self.sleep = QComboBox()
        for v, t in SLEEP_LABELS.items():
            self.sleep.addItem(t, v)
        self.sleep.setCurrentIndex(self.sleep.findData(int(cfg["sleep_time"])))
        self.resp = QComboBox()
        for lvl, delays in K.RESPONSE_TIME_DELAYS_MS.items():
            wired, wl, bt = delays
            self.resp.addItem(f"Level {lvl}  ·  cable ~{wired[0]}–{wired[1]} ms, 2.4 GHz ~{wl[0]}–{wl[1]} ms", lvl)
        self.resp.setCurrentIndex(self.resp.findData(int(cfg["response_time"])))
        f.addRow("Sleep lighting", self.sleep)
        f.addRow("Response time", self.resp)
        sett.lay.addLayout(f)
        apply = QPushButton("Apply to keyboard")
        apply.setObjectName("primary")
        apply.clicked.connect(self.apply_settings)
        sett.lay.addLayout(hbox(label("Lower response levels react faster; higher ones filter more key chatter.",
                                      "hint", wrap=True), None, apply))
        self.body.addWidget(sett)

        # ---- clock + screen data
        live = Card("Clock and screen data")
        self.live = QCheckBox("Keep the clock, CPU/GPU stats and weather on the keyboard screen up to date")
        self.live.setChecked(bool(cfg["stats_enabled"]))
        self.live.toggled.connect(app.set_live_enabled)
        self.live.toggled.connect(lambda _: self.on_direct_status(*self.app.direct_state))
        self.interval = QSpinBox()
        self.interval.setRange(2, 120)
        self.interval.setSuffix(" s")
        self.interval.setValue(int(cfg["stats_interval_s"]))
        self.interval.valueChanged.connect(lambda v: self.set("stats_interval_s", v))
        self.gpu = QCheckBox("Include the GPU")
        self.gpu.setChecked(bool(cfg["send_gpu"]))
        self.gpu.toggled.connect(lambda v: self.set("send_gpu", v))
        self.w_on = QCheckBox("Include the weather")
        self.w_on.setChecked(bool(cfg["weather_enabled"]))
        self.w_on.toggled.connect(self.weather_toggled)
        self.city = QLineEdit(cfg["weather_city"])
        find = QPushButton("Find")
        find.clicked.connect(self.find_city)
        self.city.returnPressed.connect(self.find_city)
        self.city_info = label(f"{cfg['weather_lat']:.3f}, {cfg['weather_lon']:.3f}", "hint")
        sync = QPushButton("Set clock now")
        sync.clicked.connect(self.sync_clock)
        lf = QFormLayout()
        lf.setSpacing(10)
        lf.addRow("", self.live)
        lf.addRow("Every", self.interval)
        lf.addRow("", self.gpu)
        lf.addRow("", self.w_on)
        lf.addRow("City", hbox(self.city, find))
        lf.addRow("", self.city_info)
        live.lay.addLayout(lf)
        live.lay.addLayout(hbox(label(f"GPU found: {app.stats.gpu.name}  ·  weather by Open-Meteo", "hint"),
                                None, sync))
        self.body.addWidget(live)

        # ---- stats page slots + direct mode
        slots = Card("Keyboard stats page")
        slots.lay.addWidget(label(
            "The screen's stats page has four numbers. Pick what each one shows. The labels on the "
            "screen stay the same (\u201cCPU\u201d, \u201cGPU\u201d, …), but the numbers are yours.",
            "hint", wrap=True))
        sf = QFormLayout()
        sf.setSpacing(10)
        self.slot_boxes = {}
        chosen = {**screenlive.default_slots(), **(cfg["screen_slots"] or {})}
        for key, (_addr, name, _default, _lo, _hi) in screenlive.SLOTS.items():
            box = QComboBox()
            for src, text in screenlive.SOURCES.items():
                box.addItem(text, src)
            box.setCurrentIndex(max(0, box.findData(chosen[key])))
            box.currentIndexChanged.connect(self.slots_changed)
            self.slot_boxes[key] = box
            sf.addRow(f"\u201c{name}\u201d shows", box)
        slots.lay.addLayout(sf)
        self.direct = QCheckBox("Update the stats page directly over the screen's USB, every second "
                                "(USB cable; nothing is saved on the keyboard)")
        self.direct.setChecked(bool(cfg["screen_direct"]))
        self.direct.toggled.connect(self.direct_toggled)
        self.direct_dot = StatusDot("Direct updates off")
        slots.lay.addWidget(self.direct)
        slots.lay.addWidget(self.direct_dot)
        slots.lay.addWidget(label(
            "Without direct updates, the numbers still change, just every few seconds through the keyboard. "
            "Direct updates need \u201cKeep the clock … up to date\u201d above to be on.", "hint", wrap=True))
        self.body.addWidget(slots)
        self.finish()

        app.bridge.connection.connect(self.on_connection)
        app.bridge.weather_found.connect(self.on_city_found)
        app.bridge.direct_status.connect(self.on_direct_status)
        self.on_direct_status(*app.direct_state)

    def slots_changed(self) -> None:
        self.set("screen_slots", {k: b.currentData() for k, b in self.slot_boxes.items()})
        self.app._last_send = 0          # send the new choice straight away

    def direct_toggled(self, on: bool) -> None:
        self.set("screen_direct", on)
        self.app.update_direct()
        self.on_direct_status(True, "")

    def on_direct_status(self, ok: bool, msg: str) -> None:
        if not self.app.config["screen_direct"]:
            self.direct_dot.set("idle", "Direct updates off")
        elif not self.app.config["stats_enabled"]:
            self.direct_dot.set("idle", "Turn on \u201cKeep the clock … up to date\u201d to use direct updates")
        else:
            self.direct_dot.set("ok" if ok and msg else ("warn" if not ok else "idle"),
                                msg or "Starting…")

    def set(self, key, value) -> None:
        self.app.config[key] = value
        self.app.config.save()

    def on_connection(self, c) -> None:
        if c.kind == "none":
            self.c_mode.set("bad", "L99 not found. Plug it in with the USB cable or insert the 2.4 GHz dongle.")
        elif c.problem:
            self.c_mode.set("warn", f"Found on the {c.label}, but: {c.problem}")
        else:
            self.c_mode.set("ok" if c.cable else "warn", f"Connected by {c.label}" +
                            ("" if c.cable else ". Only the clock works over the dongle so far."))
        self.c_screen.set("ok" if c.screen else "idle",
                          f"Screen ready ({c.screen})" if c.screen else "Screen not reachable (needs the USB cable)")
        self.c_detail.setText(f"Keyboard device: {c.path}" if c.path else "")

    def apply_settings(self) -> None:
        s, r = self.sleep.currentData(), self.resp.currentData()

        def done(ok, res):
            if ok:
                self.app.config.data.update(sleep_time=s, response_time=r)
                self.app.config.save()
                self.app.toast("Settings saved on the keyboard")
            else:
                self.app.toast(res, "bad", 6000)

        self.app.run_kb("settings", lambda link: link.set_settings(s, r), done)

    def sync_clock(self) -> None:
        self.app.run_kb("clock", lambda link: link.set_clock(),
                        lambda ok, res: self.app.toast("Clock set" if ok else res, "ok" if ok else "bad"))

    def weather_toggled(self, v: bool) -> None:
        self.set("weather_enabled", v)
        if v:
            self.app.refresh_weather()

    def find_city(self) -> None:
        name = self.city.text().strip()
        if not name:
            return
        self.city_info.setText("Searching…")

        def job():
            try:
                self.app.bridge.weather_found.emit(weather.geocode(name) or ("", 0.0, 0.0))
            except Exception as e:  # noqa: BLE001
                self.app.bridge.weather_found.emit((f"error: {e}", 0.0, 0.0))

        threading.Thread(target=job, daemon=True).start()

    def on_city_found(self, res) -> None:
        name, lat, lon = res
        if not name or name.startswith("error"):
            self.city_info.setText(name or "City not found")
            return
        self.city.setText(name.split(",")[0])
        self.city_info.setText(f"{name}  ·  {lat:.3f}, {lon:.3f}")
        self.app.config.data.update(weather_city=name.split(",")[0], weather_lat=lat, weather_lon=lon)
        self.app.config.save()
        self.app.refresh_weather()
