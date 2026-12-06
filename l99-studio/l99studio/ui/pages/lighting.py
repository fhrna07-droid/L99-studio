from __future__ import annotations

import math

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFormLayout, QGridLayout,
                               QInputDialog, QLabel, QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget)

from ... import lighting as L
from ..keyboard_view import ColorButton, KeyboardView, SwatchRow
from ..widgets import AnimatedStack, Card, Segmented, hbox, label
from .base import Page

# How each built-in effect is previewed on screen (the keyboard renders the real thing).
PREVIEW = {0x01: "static", 0x07: "breathe", 0x08: "rainbow", 0x06: "rainbow", 0x05: "wave", 0x04: "starlight",
           0x09: "ripple", 0x0A: "wave", 0x0B: "rainbow", 0x0C: "scanner", 0x0F: "ripple", 0x10: "wave",
           0x11: "breathe", 0x12: "wave", 0x13: "scanner", 0x0D: "ripple", 0x0E: "starlight",
           0x02: "starlight", 0x03: "static", 0x14: "off"}


def slider(lo: int, hi: int, value: int) -> QSlider:
    s = QSlider(Qt.Orientation.Horizontal)
    s.setRange(lo, hi)
    s.setValue(value)
    s.setPageStep(1)
    return s


def with_value(s: QSlider, fmt) -> QWidget:
    """The slider plus a small readout of its value, e.g. "1.5×" or "Level 3 of 5"."""
    out = QLabel(fmt(s.value()))
    out.setObjectName("muted")
    out.setMinimumWidth(78)
    s.valueChanged.connect(lambda v: out.setText(fmt(v)))
    return hbox(s, out)


# Live-effect sliders move in clear stops. Speed is spaced evenly on a log scale, so the
# slow end gets as many stops as the fast end; 1x sits in the middle.
SPEED_STOPS = [0.05, 0.08, 0.12, 0.18, 0.25, 0.35, 0.5, 0.65, 0.8, 1.0,
               1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0, 5.0, 6.5, 8.0]
BRIGHT_STOPS = [1, 2, 3, 5, 8, 10, 15, 20, 25, 30, 40, 50, 60, 70, 80, 90, 100]
SPEED_MIN, SPEED_MAX = SPEED_STOPS[0], SPEED_STOPS[-1]


def _nearest(stops: list, value: float) -> int:
    return min(range(len(stops)), key=lambda i: abs(math.log(stops[i]) - math.log(max(1e-3, float(value)))))


def speed_to_pos(speed: float) -> int:
    return _nearest(SPEED_STOPS, speed)


def pos_to_speed(pos: int) -> float:
    return SPEED_STOPS[max(0, min(len(SPEED_STOPS) - 1, int(pos)))]


def speed_text(pos: int) -> str:
    v = pos_to_speed(pos)
    return f"{v:.2f}×" if v < 1 else f"{v:g}×"


def bright_to_pos(fraction: float) -> int:
    return _nearest(BRIGHT_STOPS, float(fraction) * 100)


def pos_to_bright(pos: int) -> int:
    return BRIGHT_STOPS[max(0, min(len(BRIGHT_STOPS) - 1, int(pos)))]


class LightingPage(Page):
    def __init__(self, app):
        super().__init__(app, "Lighting", "Built-in effects, your own key colours, or live effects driven by your PC.")
        cfg = app.config

        # ---- keyboard preview + mode switch
        top = Card()
        self.mode = Segmented(["Effects", "Per-key", "Live"])
        self.mode.changed.connect(self.switch_mode)
        self.key_hint = label("", "hint")
        top.lay.addLayout(hbox(self.mode, None, self.key_hint))
        self.kbd = KeyboardView(interactive=False)
        self.kbd.key_painted.connect(self.paint_key)
        self.kbd.hovered.connect(lambda n: self.key_hint.setText(n))
        top.lay.addWidget(self.kbd)
        self.body.addWidget(top)

        self.panels = AnimatedStack()
        self.panels.addWidget(self._effects_panel())
        self.panels.addWidget(self._perkey_panel())
        self.panels.addWidget(self._live_panel())
        self.body.addWidget(self.panels)
        self.finish()

        draft = cfg["keys_draft"] if isinstance(cfg["keys_draft"], dict) else cfg["keys"]
        self.edit_colors: dict[int, tuple] = {int(k): L.hex_to_rgb(v) for k, v in draft.items()}
        # Restarting a running live effect on every slider step is wasteful; wait until it settles.
        self._live_restart = QTimer(self)
        self._live_restart.setSingleShot(True)
        self._live_restart.setInterval(300)
        self._live_restart.timeout.connect(self._restart_live)
        start = {"effect": 0, "perkey": 1}.get(cfg["lighting"].get("mode"), 0)
        self.mode.set_index(start)
        self.switch_mode(start)
        app.bridge.stream_state.connect(self.on_stream_state)

    # ================================================================ effects
    def _effects_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lit = self.app.config["lighting"]

        grid_card = Card("Effect")
        grid = QGridLayout()
        grid.setSpacing(10)
        self.effect_group = QButtonGroup(self)
        self.effect_group.setExclusive(True)
        for i, e in enumerate(L.BUILTIN_EFFECTS):
            b = QPushButton(f"{e.name}\n{e.hint}")
            b.setObjectName("effectCard")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip("Tested on real L99 keyboards" if e.confirmed else
                         "Should work, but not tested on a real L99 by the community yet")
            self.effect_group.addButton(b, e.id)
            grid.addWidget(b, i // 4, i % 4)
        btn = self.effect_group.button(int(lit.get("effect", 1)))
        (btn or self.effect_group.buttons()[0]).setChecked(True)
        self.effect_group.idClicked.connect(lambda _: self.preview_effect())
        grid_card.lay.addLayout(grid)
        lay.addWidget(grid_card)

        opts = Card("Settings")
        f = QFormLayout()
        f.setSpacing(12)
        self.e_color = ColorButton(L.hex_to_rgb(lit.get("color", "#2f7bff")))
        self.e_color.changed.connect(lambda _: self.preview_effect())
        sw = SwatchRow()
        sw.picked.connect(lambda c: (self.e_color.set_color(c), self.preview_effect()))
        self.e_speed = slider(1, 5, int(lit.get("speed", 3)))
        self.e_bright = slider(0, len(BRIGHT_STOPS) - 1, bright_to_pos(L.effect_percent(lit) / 100))
        self.e_speed.valueChanged.connect(lambda _: self.preview_effect())
        self.e_bright.valueChanged.connect(lambda _: self.preview_effect())
        f.addRow("Colour", hbox(self.e_color, sw))
        for s_ in (self.e_speed, self.e_bright):
            s_.setTickPosition(QSlider.TickPosition.TicksBelow)
            s_.setTickInterval(1)
        f.addRow("Speed", with_value(self.e_speed, lambda v: f"Level {v} of 5"))
        f.addRow("Brightness", with_value(self.e_bright, self._bright_text))
        self.effect_group.idClicked.connect(lambda _: self.e_bright.valueChanged.emit(self.e_bright.value()))
        opts.lay.addLayout(f)
        opts.lay.addWidget(label("The keyboard's firmware has 5 speeds. Brightness has fine steps for "
                                 "effects that use your colour (the colour itself is dimmed); effects with "
                                 "their own colours, like Spectrum, use the nearest of 5 levels. For much "
                                 "slower or faster lighting, use Live effects.", "hint", wrap=True))
        apply = QPushButton("Apply to keyboard")
        apply.setObjectName("primary")
        apply.clicked.connect(self.apply_effect)
        opts.lay.addLayout(hbox(label("Effects are saved on the keyboard and keep running without the app.",
                                      "hint", wrap=True), None, apply))
        lay.addWidget(opts)
        return w

    def _bright_text(self, pos: int) -> str:
        pct = pos_to_bright(pos)
        eid = self.effect_group.checkedId() if hasattr(self, "effect_group") else 1
        if L.effect_has_fine_brightness(eid):
            return f"{pct}%"
        return f"{pct}% (level {L.effect_output(eid, (0, 0, 0), pct)[0]})"

    def effect_params(self) -> dict:
        eid = self.effect_group.checkedId()
        pct = pos_to_bright(self.e_bright.value())
        level, _ = L.effect_output(eid, self.e_color.color, pct)
        return {"mode": "effect", "effect": eid, "color": L.rgb_to_hex(self.e_color.color),
                "speed": self.e_speed.value(), "brightness": level, "dim": pct}

    def preview_effect(self) -> None:
        if self.mode.index() != 0:
            return
        p = self.effect_params()
        kind = PREVIEW.get(p["effect"], "wave")
        level, c = L.effect_output(p["effect"], self.e_color.color, p["dim"])
        bright = level / 5
        speed = 0.4 + p["speed"] * 0.35
        if kind == "off":
            self.kbd.set_animator(None)
            self.kbd.set_colors({})
        elif kind == "static":
            self.kbd.set_animator(None)
            self.kbd.set_colors({k.id: L._scale(c, bright) for k in L.KEYS})
        else:
            self.kbd.set_animator(lambda t: L.live_frame(kind, t, c, (0, 0, 0), speed, brightness=bright))

    def apply_effect(self) -> None:
        p = self.effect_params()
        self.app.stop_stream(restore=False)

        def done(ok, res):
            if ok:
                self.app.config["lighting"] = p
                self.app.config.save()
                self.app.toast("Effect applied")
            else:
                self.app.toast(res, "bad", 6000)

        level, rgb = L.effect_output(p["effect"], L.hex_to_rgb(p["color"]), p["dim"])
        self.app.run_kb("effect", lambda link: link.set_effect(p["effect"], rgb, p["speed"], level), done)

    # ================================================================ per-key
    def _perkey_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        brush = Card("Brush")
        self.brush = ColorButton((47, 123, 255), "Brush colour")
        sw = SwatchRow()
        sw.picked.connect(lambda c: self.brush.set_color(c))
        brush.lay.addLayout(hbox(self.brush, sw))
        brush.lay.addWidget(label("Click or drag across keys to paint them.", "hint"))
        self.group = QComboBox()
        for k, v in L.GROUPS.items():
            self.group.addItem(v, k)
        fill = QPushButton("Fill")
        fill.clicked.connect(self.fill_group)
        clear = QPushButton("Clear all")
        clear.clicked.connect(lambda: self.set_edit({}))
        brush.lay.addLayout(hbox(label("Keys", "muted"), self.group, fill, None, clear))
        lay.addWidget(brush)

        presets = Card("Quick layouts")
        self.preset = QComboBox()
        for k, v in L.PRESETS.items():
            self.preset.addItem(v, k)
        self.preset_b = ColorButton((255, 255, 255), "Second colour")
        use = QPushButton("Use")
        use.clicked.connect(lambda: self.set_edit(L.preset_colors(self.preset.currentData(), self.brush.color,
                                                                   self.preset_b.color)))
        presets.lay.addLayout(hbox(self.preset, label("with brush +", "muted"), self.preset_b, use, None))
        lay.addWidget(presets)

        prof = Card("Profiles")
        self.profiles = QComboBox()
        self.profiles.setMinimumWidth(200)
        load = QPushButton("Load")
        load.clicked.connect(self.load_profile)
        save = QPushButton("Save as…")
        save.clicked.connect(self.save_profile)
        delete = QPushButton("Delete")
        delete.setObjectName("danger")
        delete.clicked.connect(self.delete_profile)
        prof.lay.addLayout(hbox(self.profiles, load, save, delete, None))
        lay.addWidget(prof)
        self.refresh_profiles()

        act = Card("Keyboard")
        read = QPushButton("Read from keyboard")
        read.clicked.connect(self.read_keyboard)
        apply = QPushButton("Apply to keyboard")
        apply.setObjectName("primary")
        apply.clicked.connect(self.apply_keys)
        act.lay.addLayout(hbox(read, None, apply))
        lay.addWidget(act)
        return w

    def set_edit(self, colors: dict) -> None:
        self.edit_colors = dict(colors)
        self.kbd.set_colors(self.edit_colors)
        self._save_draft()

    def _save_draft(self) -> None:
        # The draft is kept apart from "keys" (what's on the keyboard), so restoring the
        # lighting after a live effect never sends colours you haven't applied.
        self.app.config["keys_draft"] = {str(k): L.rgb_to_hex(v) for k, v in self.edit_colors.items()}

    def paint_key(self, kid: int) -> None:
        if self.edit_colors.get(kid) == self.brush.color:
            return
        self.edit_colors[kid] = self.brush.color
        self.kbd.set_colors(self.edit_colors)
        self._save_draft()

    def fill_group(self) -> None:
        c = dict(self.edit_colors)
        for kid in L.keys_in(self.group.currentData()):
            c[kid] = self.brush.color
        self.set_edit(c)

    def apply_keys(self) -> None:
        colors = dict(self.edit_colors)
        self.app.stop_stream(restore=False)

        def done(ok, res):
            if ok:
                self.app.config["keys"] = {str(k): L.rgb_to_hex(v) for k, v in colors.items()}
                self.app.config["lighting"] = {"mode": "perkey"}
                self.app.config.save()
                self.app.toast("Key colours applied")
            else:
                self.app.toast(res, "bad", 6000)

        self.app.run_kb("perkey", lambda link: link.set_key_colors(colors), done)

    def read_keyboard(self) -> None:
        def done(ok, res):
            if ok:
                self.set_edit({k: tuple(v) for k, v in res.items()})
                self.app.toast("Read the colours from the keyboard")
            else:
                self.app.toast(res, "bad", 6000)

        self.app.run_kb("read", lambda link: link.read_key_colors(), done)

    def refresh_profiles(self, select: str = "") -> None:
        self.profiles.clear()
        names = L.list_profiles()
        self.profiles.addItems(names or ["(no profiles yet)"])
        self.profiles.setEnabled(bool(names))
        if select in names:
            self.profiles.setCurrentText(select)

    def save_profile(self) -> None:
        name, ok = QInputDialog.getText(self, "Save profile", "Profile name:")
        if ok and name.strip():
            if L._safe(name) in L.list_profiles() and QMessageBox.question(
                    self, "Replace profile", f"A profile called “{L._safe(name)}” already exists. Replace it?"
            ) != QMessageBox.StandardButton.Yes:
                return
            saved = L.save_profile(name, {"keys": {str(k): L.rgb_to_hex(v) for k, v in self.edit_colors.items()}})
            self.refresh_profiles(saved)
            self.app.toast(f"Saved “{saved}”")

    def load_profile(self) -> None:
        if not self.profiles.isEnabled():
            return
        try:
            data = L.load_profile(self.profiles.currentText())
            self.set_edit({int(k): L.hex_to_rgb(v) for k, v in data.get("keys", {}).items()})
        except (OSError, ValueError) as e:
            self.app.toast(f"Couldn't load profile: {e}", "bad")

    def delete_profile(self) -> None:
        if not self.profiles.isEnabled():
            return
        name = self.profiles.currentText()
        if QMessageBox.question(self, "Delete profile", f"Delete “{name}”?") == QMessageBox.StandardButton.Yes:
            L.delete_profile(name)
            self.refresh_profiles()

    # =================================================================== live
    def _live_panel(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)
        lv = self.app.config["live"]

        pick = Card("Live effect")
        self.live_group = QButtonGroup(self)
        chips = []
        for i, (key, (name, _)) in enumerate(L.LIVE_EFFECTS.items()):
            b = QPushButton(name)
            b.setObjectName("chip")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setProperty("key", key)
            self.live_group.addButton(b, i)
            chips.append(b)
            if key == lv.get("effect"):
                b.setChecked(True)
        if not self.live_group.checkedButton():
            chips[0].setChecked(True)
        self.live_group.idClicked.connect(lambda _: self.preview_live())
        pick.lay.addLayout(hbox(*chips, None, spacing=8))
        lay.addWidget(pick)

        opts = Card("Look")
        f = QFormLayout()
        f.setSpacing(12)
        self.l_a = ColorButton(L.hex_to_rgb(lv.get("a", "#2f7bff")))
        self.l_b = ColorButton(L.hex_to_rgb(lv.get("b", "#ffffff")))
        self.l_speed = slider(0, len(SPEED_STOPS) - 1, speed_to_pos(lv.get("speed", 1.0)))
        self.l_bright = slider(0, len(BRIGHT_STOPS) - 1, bright_to_pos(lv.get("brightness", 1.0)))
        for s_ in (self.l_speed, self.l_bright):
            s_.setTickPosition(QSlider.TickPosition.TicksBelow)
            s_.setTickInterval(1)
        for wdg in (self.l_a, self.l_b):
            wdg.changed.connect(lambda _: self.preview_live())
        for s in (self.l_speed, self.l_bright):
            s.valueChanged.connect(lambda _: self.preview_live())
        f.addRow("Colours", hbox(self.l_a, self.l_b, None))
        f.addRow("Speed", with_value(self.l_speed, speed_text))
        f.addRow("Brightness", with_value(self.l_bright, lambda v: f"{pos_to_bright(v)}%"))
        opts.lay.addLayout(f)
        self.l_auto = QCheckBox("Start this effect when L99 Studio opens")
        self.l_auto.setChecked(bool(lv.get("autostart")))
        self.l_auto.toggled.connect(lambda v: self.save_live())
        opts.lay.addWidget(self.l_auto)
        self.l_btn = QPushButton("Start")
        self.l_btn.setObjectName("primary")
        self.l_btn.clicked.connect(self.toggle_live)
        opts.lay.addLayout(hbox(label("Live effects are drawn by your PC (USB cable only) and run while "
                                      "L99 Studio is open, also from the tray. Stopping brings back your "
                                      "saved lighting.", "hint", wrap=True), self.l_btn))
        lay.addWidget(opts)
        return w

    def live_params(self) -> dict:
        b = self.live_group.checkedButton()
        return {"effect": b.property("key") if b else "wave", "a": L.rgb_to_hex(self.l_a.color),
                "b": L.rgb_to_hex(self.l_b.color), "speed": pos_to_speed(self.l_speed.value()),
                "brightness": pos_to_bright(self.l_bright.value()) / 100, "autostart": self.l_auto.isChecked()}

    def save_live(self) -> None:
        self.app.config["live"] = self.live_params()
        self.app.config.save()

    def preview_live(self) -> None:
        p = self.live_params()
        a, b = L.hex_to_rgb(p["a"]), L.hex_to_rgb(p["b"])
        if self.mode.index() == 2:
            self.kbd.set_animator(lambda t: L.live_frame(p["effect"], t, a, b, p["speed"],
                                                         brightness=p["brightness"]))
        if self.app.kb.stream_kind == "lighting":
            self._live_restart.start()   # restart with the new look once the controls settle

    def _restart_live(self) -> None:
        if self.app.kb.stream_kind == "lighting":
            self.save_live()
            self.app.start_live(self.live_params())

    def toggle_live(self) -> None:
        if self.app.kb.stream_kind == "lighting":
            self.app.stop_stream(restore=True)
        else:
            self.save_live()
            self.app.start_live(self.live_params())

    def on_stream_state(self, kind: str, on: bool, msg: str) -> None:
        running = self.app.kb.stream_kind == "lighting"
        self.l_btn.setText("Stop" if running else "Start")
        if kind == "lighting" and msg:
            self.app.toast(msg, "bad", 6000)

    # ================================================================== mode
    def switch_mode(self, i: int) -> None:
        self.panels.slide_to(i)
        self.kbd.interactive = i == 1
        self.kbd.setCursor(Qt.CursorShape.CrossCursor if i == 1 else Qt.CursorShape.ArrowCursor)
        self.key_hint.setText("")
        if i == 0:
            self.preview_effect()
        elif i == 1:
            self.kbd.set_animator(None)
            self.kbd.set_colors(self.edit_colors)
        else:
            self.preview_live()

    def on_show(self) -> None:
        self.switch_mode(self.mode.index())


def current_preview(app):
    """(animator or None, colours) describing what the keyboard is showing now."""
    cfg = app.config
    if app.kb.stream_kind == "lighting":
        lv = cfg["live"]
        a, b = L.hex_to_rgb(lv["a"]), L.hex_to_rgb(lv["b"])
        return (lambda t: L.live_frame(lv["effect"], t, a, b, float(lv["speed"]),
                                       brightness=float(lv["brightness"]))), {}
    lit = cfg["lighting"]
    if lit.get("mode") == "perkey":
        return None, {int(k): L.hex_to_rgb(v) for k, v in cfg["keys"].items()}
    kind = PREVIEW.get(int(lit.get("effect", 1)), "wave")
    level, c = L.effect_output(int(lit.get("effect", 1)), L.hex_to_rgb(lit.get("color", "#2f7bff")),
                               L.effect_percent(lit))
    bright = level / 5
    speed = 0.4 + int(lit.get("speed", 3)) * 0.35
    if kind == "off":
        return None, {}
    if kind == "static":
        return None, {k.id: L._scale(c, bright) for k in L.KEYS}
    return (lambda t: L.live_frame(kind, t, c, (0, 0, 0), speed, brightness=bright)), {}
