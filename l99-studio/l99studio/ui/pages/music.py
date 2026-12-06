from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QVBoxLayout, QWidget)

from ... import media, nowplaying, spectrum
from .. import theme
from ..widgets import Bar, Card, ScreenPreview, hbox, label
from .base import Page


class SourceBox(QComboBox):
    """Refreshes the list each time it opens, so newly playing apps show up."""

    def __init__(self, refresh):
        super().__init__()
        self._refresh = refresh

    def showPopup(self):
        self._refresh()
        super().showPopup()


def media_icon(kind: str, color: str, size: int = 22) -> QIcon:
    """Draws the media symbols, so they never depend on emoji fonts."""
    pm = QPixmap(size * 2, size * 2)          # drawn at 2x for sharp edges on HiDPI
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    c = QColor(color)
    p.setBrush(c)
    p.setPen(Qt.PenStyle.NoPen)
    s = size * 2
    def tri(x0, x1, y0, y1, right=True):
        path = QPainterPath()
        if right:
            path.moveTo(x0, y0); path.lineTo(x1, (y0 + y1) / 2); path.lineTo(x0, y1)
        else:
            path.moveTo(x1, y0); path.lineTo(x0, (y0 + y1) / 2); path.lineTo(x1, y1)
        path.closeSubpath()
        p.drawPath(path)
    if kind == "play":
        tri(s * 0.34, s * 0.78, s * 0.22, s * 0.78)
    elif kind == "pause":
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.22, s * 0.15, s * 0.56), s * 0.03, s * 0.03)
        p.drawRoundedRect(QRectF(s * 0.57, s * 0.22, s * 0.15, s * 0.56), s * 0.03, s * 0.03)
    elif kind == "next":
        tri(s * 0.22, s * 0.62, s * 0.26, s * 0.74)
        p.drawRect(QRectF(s * 0.64, s * 0.26, s * 0.1, s * 0.48))
    elif kind == "previous":
        tri(s * 0.38, s * 0.78, s * 0.26, s * 0.74, right=False)
        p.drawRect(QRectF(s * 0.26, s * 0.26, s * 0.1, s * 0.48))
    elif kind in ("vol-down", "vol-up"):
        body = QPainterPath()                  # speaker
        body.moveTo(s * 0.16, s * 0.38); body.lineTo(s * 0.3, s * 0.38); body.lineTo(s * 0.48, s * 0.22)
        body.lineTo(s * 0.48, s * 0.78); body.lineTo(s * 0.3, s * 0.62); body.lineTo(s * 0.16, s * 0.62)
        body.closeSubpath()
        p.drawPath(body)
        pen = QPen(c, s * 0.06)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        waves = (0.12,) if kind == "vol-down" else (0.12, 0.24)
        for w in waves:
            r = QRectF(s * (0.5 - w), s * (0.5 - w * 1.6), s * w * 2 + s * 0.12, s * w * 3.2)
            p.drawArc(r, -50 * 16, 100 * 16)
    p.end()
    icon = QIcon(pm)
    return icon


class SpectrumBars(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(90)
        self.levels: list[int] = []

    def set_levels(self, levels) -> None:
        self.levels = list(levels)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = 17
        gap = 5
        w = (self.width() - gap * (n - 1)) / n
        for i in range(n):
            v = self.levels[i] / 100 if i < len(self.levels) else 0.0
            h = max(4.0, v * (self.height() - 4))
            c = QColor(theme.mix(theme.ACCENT, "#bfe0ff", i / n))
            if not self.levels:
                c = QColor(theme.P.border)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(i * (w + gap), self.height() - h, w, h), 3, 3)


def fmt_time(us: int) -> str:
    s = max(0, us // 1_000_000)
    return f"{s // 60}:{s % 60:02d}"


class MusicPage(Page):
    def __init__(self, app):
        super().__init__(app, "Music", "What's playing, with controls. Works with Spotify, browsers, VLC and more.")
        card = Card("Now playing")
        row = QHBoxLayout()
        row.setSpacing(20)
        self.art = QLabel()
        self.art.setFixedSize(150, 150)
        self.art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.art.setStyleSheet("background:#0b0d11; border-radius:12px; font-size:42px; color:#3a4150;")
        self.art.setText("♫")
        row.addWidget(self.art)

        info = QVBoxLayout()
        info.setSpacing(6)
        self.title = label("Nothing playing", "pageTitle", wrap=True)
        self.artist = label("", "midValue")
        self.album = label("", "muted")
        self.bar = Bar()
        self.time = label("", "hint")
        info.addWidget(self.title)
        info.addWidget(self.artist)
        info.addWidget(self.album)
        info.addStretch(1)
        info.addWidget(self.bar)
        info.addWidget(self.time)
        row.addLayout(info, 1)
        card.lay.addLayout(row)

        self._media_btns: list[tuple[QPushButton, str]] = []

        def btn(kind, action, obj="round", tip=""):
            b = QPushButton()
            b.setObjectName(obj)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setIconSize(QSize(26, 26) if obj == "roundBig" else QSize(20, 20))
            b.clicked.connect(lambda: media.control(action))
            self._media_btns.append((b, kind))
            return b

        self.play = btn("play", "play-pause", "roundBig", "Play / pause")
        self._play_kind = "play"
        card.lay.addSpacing(6)
        card.lay.addLayout(hbox(None, btn("vol-down", "vol-down", tip="Volume down"),
                                btn("previous", "previous", tip="Previous"), self.play,
                                btn("next", "next", tip="Next"), btn("vol-up", "vol-up", tip="Volume up"),
                                None, spacing=14))
        self.paint_media_icons()
        self.body.addWidget(card)

        if not media.available():
            warn = Card("Needs playerctl")
            warn.lay.addWidget(label("Install playerctl to see and control music. On Bazzite: "
                                     "rpm-ostree install playerctl, then reboot. (Other systems: "
                                     "dnf / apt / pacman install playerctl.)", "hint", wrap=True))
            self.body.addWidget(warn)

        viz = Card("Visualiser on the keyboard screen")
        viz.lay.addWidget(label(
            "Shows a live audio spectrum on the L99's screen (USB cable). Open the screen's music page "
            "on the keyboard to see it. \u201cEverything you hear\u201d works for almost everyone; pick an app "
            "to show only that app's sound. Apps appear in the list while they're playing.", "hint", wrap=True))
        self.source = SourceBox(self.load_sources)
        self.source.setMinimumWidth(280)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.load_sources)
        self.viz_btn = QPushButton("Start visualiser")
        self.viz_btn.setObjectName("primary")
        self.viz_btn.clicked.connect(self.toggle_viz)
        viz.lay.addLayout(hbox(self.source, refresh, None, self.viz_btn))
        self.bars = SpectrumBars()
        viz.lay.addWidget(self.bars)
        self.body.addWidget(viz)
        self.body.addWidget(self._build_about_card())
        self.body.addWidget(self._build_np_card())
        self.finish()
        self.load_sources()
        self.bar_timer = QTimer(self)
        self.bar_timer.timeout.connect(self.tick_bars)
        app.bridge.stream_state.connect(self.on_stream_state)

        self._art_url = None
        app.bridge.media_ready.connect(self.on_media)
        app.bridge.art_ready.connect(self.on_art)

    # --------------------------------------------- live text on the About page
    def _build_about_card(self) -> Card:
        card = Card("Song on the keyboard screen  ·  live")
        card.lay.addWidget(label(
            "Shows the song title (next to \u201cModel\u201d) and the artist (next to \u201cVersion\u201d) on the "
            "screen's Settings \u2192 About page, live, scrolling when it's longer than 14 characters. "
            "Nothing is saved on the keyboard: turning this off, quitting L99 Studio or unplugging the "
            "cable brings back \u201cAULA L99\u201d and the version. USB cable only; plain letters only, "
            "so accents are dropped.", "hint", wrap=True))
        self.about_on = QCheckBox("Show the song on Settings \u2192 About")
        self.about_on.setChecked(bool(self.app.config["about_np"]))
        self.about_on.toggled.connect(self._about_toggled)
        self.about_msg = label("", "hint", wrap=True)
        card.lay.addWidget(self.about_on)
        card.lay.addWidget(self.about_msg)
        self.app.bridge.direct_status.connect(lambda ok, msg: self._about_status())
        self._about_status()
        return card

    def _about_toggled(self, on: bool) -> None:
        self.app.config["about_np"] = on
        self.app.config.save()
        self.app.update_direct()
        self._about_status()

    def _about_status(self) -> None:
        ok, msg = self.app.direct_state
        if not self.app.config["about_np"]:
            self.about_msg.setText("")
        else:
            self.about_msg.setText(msg if (msg and (not ok or "About" in msg)) else "Starting…")

    # ------------------------------------------- now-playing card on the screen
    def _build_np_card(self) -> Card:
        cfg = self.app.config
        card = Card("Now playing on the keyboard screen  ·  experimental")
        row = QHBoxLayout()
        row.setSpacing(20)
        self.np_preview = ScreenPreview(0.45)
        self.np_preview.placeholder = "Play something to see the card"
        row.addWidget(self.np_preview, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(10)
        col.addWidget(label(
            "The screen can't show live text, so L99 Studio draws this card and saves it as the screen's "
            "photo frame. Open the photo-frame page on the keyboard to see it. The screen sometimes keeps "
            "the old picture until you switch to another page and back (or restart the screen).", "hint", wrap=True))
        col.addWidget(label(
            "Every update writes to the screen's memory, which wears out over many writes. Automatic "
            "updates are therefore spaced out and capped per day, and skipped while the live "
            "About-page text above is on (that shows the song without wearing anything).", "hint", wrap=True))
        self.np_send = QPushButton("Show on keyboard now")
        self.np_send.setObjectName("primary")
        self.np_send.clicked.connect(lambda: self.app.send_now_playing(manual=True))
        col.addLayout(hbox(self.np_send, None))
        self.np_auto = QCheckBox("Update automatically when the song changes")
        self.np_auto.setChecked(bool(cfg["np_auto"]))
        self.np_auto.toggled.connect(self._np_auto_toggled)
        col.addWidget(self.np_auto)
        self.np_gap = QSpinBox()
        self.np_gap.setRange(1, 120)
        self.np_gap.setSuffix(" min")
        self.np_gap.setValue(int(cfg["np_min_gap_min"]))
        self.np_gap.valueChanged.connect(lambda v: self._np_set("np_min_gap_min", v))
        self.np_cap = QSpinBox()
        self.np_cap.setRange(1, 500)
        self.np_cap.setValue(int(cfg["np_daily_cap"]))
        self.np_cap.valueChanged.connect(lambda v: self._np_set("np_daily_cap", v))
        col.addLayout(hbox(label("At most one every", "muted"), self.np_gap,
                           label("and", "muted"), self.np_cap, label("writes a day", "muted"), None))
        self.np_count = label("", "hint")
        self.np_msg = label("", "hint", wrap=True)
        col.addWidget(self.np_count)
        col.addWidget(self.np_msg)
        col.addStretch(1)
        row.addLayout(col, 1)
        card.lay.addLayout(row)
        self._np_key = None
        self._np_art = b""
        self.np_refresh_count()
        return card

    def _np_set(self, key: str, value) -> None:
        self.app.config[key] = value
        self.app.config.save()
        self.np_refresh_count()

    def _np_auto_toggled(self, on: bool) -> None:
        self._np_set("np_auto", on)
        if on:
            self.app.np_sent_key = None          # update for the song playing now
            self.app._np_on_media(self.app.np_media)

    def np_status(self, text: str) -> None:
        self.np_msg.setText(text)

    def np_refresh_count(self) -> None:
        n = self.app.np_budget.today()
        self.np_count.setText(f"Screen writes in the last 24 hours: {n} of {self.app.config['np_daily_cap']}")

    def _np_redraw(self) -> None:
        m = self.app.np_media
        if not m or not m.get("title"):
            self.np_preview.clear()
            return
        try:
            img = nowplaying.render(m, self._np_art, theme.ACCENT)
        except Exception as e:  # noqa: BLE001
            self.np_status(f"Couldn't draw the card: {e}")
            return
        self.np_preview.set_images([img])

    def load_sources(self) -> None:
        keep = self.source.currentData() or self.app.config["spectrum_source"] or spectrum.DEFAULT
        self.source.blockSignals(True)
        self.source.clear()
        if not spectrum.available():
            self.source.addItem("PipeWire tools (pw-record) not found")
            self.source.setEnabled(False)
            self.viz_btn.setEnabled(False)
            self.source.blockSignals(False)
            return
        items = spectrum.choices()
        section = None
        model = self.source.model()
        for c in items:
            if c["section"] != section:
                section = c["section"]
                if section:
                    self.source.addItem("Apps playing now" if section == "apps" else "Speakers and outputs")
                    model.item(self.source.count() - 1).setEnabled(False)   # a heading, not a choice
            indent = "    " if section else ""
            self.source.addItem(indent + c["label"], c["key"])
        if keep.startswith("app:") and self.source.findData(keep) < 0:
            # the saved app isn't playing right now; keep it selectable so the choice isn't lost
            self.source.addItem(f"    {keep[4:]} (not playing right now)", keep)
        i = self.source.findData(keep)
        self.source.setCurrentIndex(i if i >= 0 else max(0, self.source.findData(spectrum.DEFAULT)))
        self.source.blockSignals(False)

    def toggle_viz(self) -> None:
        if self.app.kb.stream_kind == "spectrum":
            self.app.stop_stream(restore=True)
            return
        key = self.source.currentData() or spectrum.DEFAULT
        target, name = spectrum.resolve(key)
        if not target:
            self.app.toast(f"{name} isn't playing anything right now. Start some sound, or pick "
                           "\u201cEverything you hear\u201d.", "warn", 6000)
            return
        self.app.config["spectrum_source"] = key
        self.app.config.save()
        self.app.start_visualiser(target)

    def on_stream_state(self, kind: str, on: bool, msg: str) -> None:
        running = self.app.kb.stream_kind == "spectrum"
        self.viz_btn.setText("Stop visualiser" if running else "Start visualiser")
        if running:
            self.bar_timer.start(50)
        else:
            self.bar_timer.stop()
            self.bars.set_levels([])
        if kind == "spectrum" and msg:
            self.app.toast(msg, "bad", 6000)

    def tick_bars(self) -> None:
        cap = self.app.capture
        if cap:
            self.bars.set_levels(cap.levels)
            if cap.error:
                self.app.toast(cap.error, "bad", 6000)
                self.app.stop_stream(restore=True)

    def paint_media_icons(self) -> None:
        """(Re)draw the button icons in the current theme's colours."""
        for b, kind in self._media_btns:
            if b is self.play:
                b.setIcon(media_icon(self._play_kind, "#ffffff", 26))
            else:
                b.setIcon(media_icon(kind, theme.P.text, 20))

    def on_media(self, m) -> None:
        key = (m or {}).get("title"), (m or {}).get("artist"), (m or {}).get("album")
        if key != self._np_key:
            self._np_key = key
            QTimer.singleShot(0, self._np_redraw)
        if not m or not m.get("title"):
            self.title.setText("Nothing playing")
            for w in (self.artist, self.album, self.time):
                w.setText("")
            self.bar.set_value(0)
            return
        self.title.setText(m["title"])
        self.artist.setText(m["artist"])
        self.album.setText(" · ".join(x for x in (m["album"], m["player"]) if x))
        kind = "pause" if m["status"] == "Playing" else "play"
        if kind != self._play_kind:
            self._play_kind = kind
            self.play.setIcon(media_icon(kind, "#ffffff", 26))
        if m["length_us"]:
            self.bar.set_value(m["position_us"] / m["length_us"] * 100)
            self.time.setText(f"{fmt_time(m['position_us'])} / {fmt_time(m['length_us'])}")
        else:
            self.time.setText("")
            self.bar.set_value(0)

    def on_art(self, data: bytes) -> None:
        self._np_art = data or b""
        QTimer.singleShot(0, self._np_redraw)
        pm = QPixmap()
        if data and pm.loadFromData(data):
            self.art.setPixmap(pm.scaled(150, 150, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                         Qt.TransformationMode.SmoothTransformation))
        else:
            self.art.setPixmap(QPixmap())
            self.art.setText("♫")
