from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QPushButton, QVBoxLayout

from ... import media
from ..keyboard_view import KeyboardView
from ..widgets import Card, StatTile, StatusDot, hbox, label
from .base import Page
from .lighting import current_preview

TILES = {"cpu": ("CPU load", "%", 100, "cpu_load"), "cpu_temp": ("CPU temp", "°", 100, "cpu_temp"),
         "gpu": ("GPU load", "%", 100, "gpu_load"), "gpu_temp": ("GPU temp", "°", 100, "gpu_temp"),
         "ram": ("Memory", "%", 100, "ram")}


class HomePage(Page):
    def __init__(self, app):
        super().__init__(app, "Welcome back", "Your AULA L99 at a glance.")

        # ---- hero
        hero = QFrame()
        hero.setObjectName("heroCard")
        h = QHBoxLayout(hero)
        h.setContentsMargins(26, 22, 26, 22)
        h.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(8)
        left.addWidget(label("AULA L99", "heroTitle"))
        self.conn_pill = label("Looking for your keyboard…", "pillWhite")
        self.screen_pill = label("Screen", "pillWhite")
        left.addLayout(hbox(self.conn_pill, None))
        left.addLayout(hbox(self.screen_pill, None))
        self.hero_sub = label("", "heroSub", wrap=True)
        left.addWidget(self.hero_sub)
        left.addStretch(1)
        go = QPushButton("Change lighting  →")
        go.setCursor(Qt.CursorShape.PointingHandCursor)
        go.setStyleSheet("QPushButton { background: white; color: #1d4fd1; border: none; border-radius: 10px;"
                         " padding: 9px 16px; font-weight: 700; } QPushButton:hover { background: #eaf2ff; }")
        go.clicked.connect(lambda: app.go_to("Lighting"))
        left.addLayout(hbox(go, None))
        h.addLayout(left, 2)
        self.kbd = KeyboardView(compact=True)
        h.addWidget(self.kbd, 5)
        self.body.addWidget(hero)

        # ---- status line
        status = Card()
        self.live_dot = StatusDot("Live data off")
        self.deck_dot = StatusDot("Touch deck off")
        status.lay.addLayout(hbox(self.live_dot, self.deck_dot, spacing=30))
        self.body.addWidget(status)

        # ---- stat tiles
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.tiles = {k: StatTile(t, u, max_value=m) for k, (t, u, m, _) in TILES.items()}
        self.body.addLayout(self.grid)
        self.update_tiles()

        # ---- weather + music
        row = QHBoxLayout()
        row.setSpacing(14)
        self.weather = Card("Weather")
        self.w_temp = label("–", "bigValue")
        self.w_text = label("Loading…", "midValue")
        self.w_more = label("", "muted")
        for w in (self.w_temp, self.w_text, self.w_more):
            self.weather.lay.addWidget(w)
        row.addWidget(self.weather, 1)
        self.music = Card("Now playing")
        self.m_title = label("Nothing playing", "midValue", wrap=True)
        self.m_artist = label("", "muted")
        self.m_btn = QPushButton("⏯")
        self.m_btn.setObjectName("round")
        self.m_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.m_btn.clicked.connect(lambda: media.control("play-pause"))
        self.music.lay.addWidget(self.m_title)
        self.music.lay.addWidget(self.m_artist)
        self.music.lay.addLayout(hbox(self.m_btn, None))
        row.addWidget(self.music, 1)
        self.body.addLayout(row)
        self.finish()

        b = app.bridge
        b.connection.connect(self.on_connection)
        b.stats_ready.connect(self.on_stats)
        b.weather_ready.connect(self.on_weather)
        b.media_ready.connect(self.on_media)
        b.monitor_sent.connect(self.on_sent)
        b.deck_status.connect(self.on_deck)
        b.stream_state.connect(lambda *_: self.on_show())
        self.on_sent(True, "")

    def update_tiles(self) -> None:
        while self.grid.count():
            self.grid.takeAt(0)
        for t in self.tiles.values():
            t.hide()
        for i, key in enumerate(k for k in self.app.config["home_tiles"] if k in self.tiles):
            self.tiles[key].show()
            self.grid.addWidget(self.tiles[key], 0, i)

    def on_show(self) -> None:
        if not self.app.config["weather_enabled"]:
            self.w_temp.setText("–")
            self.w_text.setText("Weather off")
            self.w_more.setText("Turn it on on the Keyboard page.")
        elif self.w_text.text() == "Weather off":
            self.w_text.setText("Loading…")
            self.w_more.setText("")
        anim, colors = current_preview(self.app)
        self.kbd.set_animator(anim)
        if not anim:
            self.kbd.set_colors(colors)

    def on_connection(self, c) -> None:
        if c.kind == "none":
            self.conn_pill.setText("●  Not connected")
            self.hero_sub.setText("Plug in the USB cable (or the 2.4 GHz dongle) and L99 Studio connects automatically.")
        else:
            self.conn_pill.setText(f"●  Connected · {c.label}")
            self.hero_sub.setText(c.problem or ("Everything is available." if c.cable else
                                                "Wireless: the clock works; plug in the cable to change lighting."))
        self.screen_pill.setText("▣  Screen ready" if c.screen else "▣  Screen needs the cable")

    def on_stats(self, d: dict) -> None:
        for key, (_, _, _, field) in TILES.items():
            self.tiles[key].set(d.get(field))

    def on_weather(self, w: dict) -> None:
        self.w_temp.setText(f"{w['air_temp']:.0f}°")
        self.w_text.setText(w["text"])
        self.w_more.setText(f"↑ {w['day_high']:.0f}°   ↓ {w['night_low']:.0f}°   💧 {w['humidity']:.0f}%   ·   "
                            f"{self.app.config['weather_city']}")

    def on_media(self, m) -> None:
        if not m or not m.get("title"):
            self.m_title.setText("Nothing playing" if media.available() else "Install playerctl to see music")
            self.m_artist.setText("")
            return
        self.m_title.setText(m["title"])
        self.m_artist.setText(m["artist"] or m["player"])
        self.m_btn.setText("⏸" if m["status"] == "Playing" else "▶")

    def on_sent(self, ok: bool, msg: str) -> None:
        if not self.app.config["stats_enabled"]:
            self.live_dot.set("idle", "Screen data off")
        elif ok and msg == "sent":
            self.live_dot.set("ok", f"Screen data sent at {time.strftime('%H:%M:%S')}")
        elif ok:
            self.live_dot.set("warn", "Screen data waiting for the keyboard…")
        else:
            self.live_dot.set("bad", f"Screen data: {msg}")

    def on_deck(self, msg: str, ok: bool) -> None:
        running = self.app.deck.running
        self.deck_dot.set("ok" if (ok and running) else ("bad" if not ok else "idle"),
                          msg if running or not ok else "Touch deck off")
