from __future__ import annotations

from PySide6.QtCore import QEasingCurve, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout)

from ... import deck as deckmod
from .. import theme
from ..widgets import ANIMATIONS, Card, StatusDot, hbox, label
from .base import Page

KEYPAD_KEYS = ["KEY_KP7", "KEY_KP8", "KEY_KP9", "KEY_KP4", "KEY_KP5", "KEY_KP6",
               "KEY_KP1", "KEY_KP2", "KEY_KP3", "KEY_KP0", "KEY_KPDOT", "KEY_KPENTER",
               "KEY_KPPLUS", "KEY_KPMINUS", "KEY_KPASTERISK", "KEY_KPSLASH", "KEY_NUMLOCK"]

PLACEHOLDERS = {
    "command": "e.g.  steam   or   ~/scripts/stream-start.sh",
    "open": "e.g.  discord   or   https://youtube.com   or   ~/Music",
    "hotkey": "e.g.  ctrl+shift+m   or   super+e",
}


class DeckTile(QFrame):
    clicked = Signal(str)

    def __init__(self, key: str, action: dict, accent: str):
        super().__init__()
        self.key = key
        self.accent = QColor(accent)
        self.setObjectName("card")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(96)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.addWidget(label(deckmod.pretty_key(key), "cardTitle"))
        lay.addWidget(label(action.get("label") or "Untitled", "midValue"))
        kind = deckmod.ACTION_TYPES.get(action.get("type"), "")
        lay.addWidget(label(f"{kind}: {action.get('value', '')}", "hint", wrap=True))
        self._flash = QVariantAnimation(self)
        self._flash.setDuration(700)
        self._flash.setStartValue(110)
        self._flash.setEndValue(0)
        self._flash.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._flash.valueChanged.connect(self._paint_flash)
        self._flash.finished.connect(lambda: self.setStyleSheet(""))

    def flash(self) -> None:
        if ANIMATIONS["on"]:
            self._flash.stop()
            self._flash.start()

    def _paint_flash(self, a) -> None:
        c = self.accent
        self.setStyleSheet(f"#card {{ background: rgba({c.red()},{c.green()},{c.blue()},{int(a)});"
                           f" border-color: {c.name()}; }}")

    def mouseReleaseEvent(self, e):
        self.clicked.emit(self.key)


class ButtonDialog(QDialog):
    def __init__(self, page: "DeckPage", key: str | None, action: dict | None):
        super().__init__(page)
        self.page, self.app = page, page.app
        self.setWindowTitle("Touch button")
        self.setMinimumWidth(460)
        self.result_key, self.result_action, self.deleted = key, None, False
        action = action or {"label": "", "type": "open", "value": ""}

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Touch button", "pageTitle"))

        form = QFormLayout()
        form.setSpacing(10)
        self.key_combo = QComboBox()
        for k in KEYPAD_KEYS:
            self.key_combo.addItem(deckmod.pretty_key(k), k)
        if key:
            if key not in KEYPAD_KEYS:
                self.key_combo.addItem(deckmod.pretty_key(key), key)
            self.key_combo.setCurrentIndex(self.key_combo.findData(key))
        self.detect = QPushButton("Detect…")
        self.detect.setToolTip("Tap the button on the keyboard screen's numpad page")
        self.detect.clicked.connect(self.start_detect)
        form.addRow("Screen button", hbox(self.key_combo, self.detect))
        self.detect_hint = label("", "hint", wrap=True)
        form.addRow("", self.detect_hint)

        self.name = QLineEdit(action.get("label", ""))
        self.name.setPlaceholderText("e.g. Discord")
        form.addRow("Name", self.name)
        self.kind = QComboBox()
        for k, v in deckmod.ACTION_TYPES.items():
            self.kind.addItem(v, k)
        self.kind.setCurrentIndex(max(0, self.kind.findData(action.get("type"))))
        form.addRow("When tapped", self.kind)

        self.value_stack = QStackedWidget()
        self.value_edit = QLineEdit(action.get("value", "") if action.get("type") != "media" else "")
        self.media_combo = QComboBox()
        for m in deckmod.MEDIA_ACTIONS:
            self.media_combo.addItem(m.replace("-", " ").capitalize(), m)
        if action.get("type") == "media":
            self.media_combo.setCurrentIndex(max(0, self.media_combo.findData(action.get("value"))))
        self.value_stack.addWidget(self.value_edit)
        self.value_stack.addWidget(self.media_combo)
        form.addRow("Do", self.value_stack)
        lay.addLayout(form)
        self.kind.currentIndexChanged.connect(self.update_kind)
        self.update_kind()

        self.test = QPushButton("Test")
        self.test.clicked.connect(self.run_test)
        delete = QPushButton("Delete")
        delete.setObjectName("danger")
        delete.setVisible(key is not None)
        delete.clicked.connect(self.do_delete)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self.do_save)
        lay.addLayout(hbox(self.test, delete, None, cancel, save))
        self.app.bridge.deck_learned.connect(self.on_learned)

    def update_kind(self) -> None:
        kind = self.kind.currentData()
        self.value_stack.setCurrentIndex(1 if kind == "media" else 0)
        self.value_edit.setPlaceholderText(PLACEHOLDERS.get(kind, ""))
        self.test.setEnabled(kind != "hotkey")

    def action(self) -> dict:
        kind = self.kind.currentData()
        value = self.media_combo.currentData() if kind == "media" else self.value_edit.text().strip()
        return {"label": self.name.text().strip(), "type": kind, "value": value}

    def start_detect(self) -> None:
        if not deckmod.available():
            self.detect_hint.setText("python-evdev isn't installed, so detection can't work. Pick the key from the list.")
            return
        if not self.app.deck.running:
            self.app.start_deck(temporary=True)
        if not self.app.deck.running:
            self.detect_hint.setText("Couldn't listen to the keyboard. See the status on the Deck page.")
            return
        self.detect_hint.setText("Now tap a button on the keyboard screen (Mini Numpad page)…")
        self.app.deck.learn(lambda name: self.app.bridge.deck_learned.emit(name))

    def on_learned(self, name: str) -> None:
        idx = self.key_combo.findData(name)
        if idx < 0:
            self.key_combo.addItem(deckmod.pretty_key(name), name)
            idx = self.key_combo.count() - 1
        self.key_combo.setCurrentIndex(idx)
        self.detect_hint.setText(f"Got it: {deckmod.pretty_key(name)}")

    def run_test(self) -> None:
        deckmod.run_action(self.action())

    def do_save(self) -> None:
        a = self.action()
        if not a["value"]:
            self.detect_hint.setText("Fill in what the button should do.")
            return
        if not a["label"]:
            a["label"] = a["value"].split("/")[-1][:24]
        self.result_key, self.result_action = self.key_combo.currentData(), a
        self.accept()

    def do_delete(self) -> None:
        self.deleted = True
        self.accept()

    def done(self, r):
        self.app.deck.learn(None)
        try:
            self.app.bridge.deck_learned.disconnect(self.on_learned)
        except (RuntimeError, TypeError):
            pass
        self.app.stop_temporary_deck()
        super().done(r)


class DeckPage(Page):
    def __init__(self, app):
        super().__init__(app, "Deck", "Turn the screen's numpad page into Stream-Deck style buttons.")
        top = Card("Touch deck")
        self.enable = QCheckBox("Enable touch buttons")
        self.enable.setChecked(bool(app.config["deck_enabled"]))
        self.enable.toggled.connect(app.set_deck_enabled)
        self.status = StatusDot("Off")
        top.lay.addWidget(self.enable)
        top.lay.addWidget(self.status)
        top.lay.addWidget(label(
            "On the keyboard, open the screen's Mini Numpad page. Buttons you set up here run your action "
            "instead of typing a number. Buttons you haven't set up keep typing numbers as normal, and "
            "your other keyboards are never affected.", "hint", wrap=True))
        if not deckmod.available():
            top.lay.addWidget(label("python-evdev is missing. Install it with:  pip install evdev-binary", "hint", wrap=True))
        self.body.addWidget(top)

        head = QHBoxLayout()
        head.addWidget(label("Your buttons", "midValue"))
        head.addStretch(1)
        add = QPushButton("+  Add button")
        add.setObjectName("primary")
        add.clicked.connect(lambda: self.edit(None))
        head.addWidget(add)
        self.body.addLayout(head)

        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.body.addLayout(self.grid)
        self.empty = label("No buttons yet. Click “Add button”, then tap a button on the keyboard screen.",
                           "muted", wrap=True)
        self.body.addWidget(self.empty)
        self.finish()
        self.tiles: dict[str, DeckTile] = {}
        self.rebuild()
        app.bridge.deck_status.connect(self.on_status)
        app.bridge.deck_press.connect(self.on_press)

    def mapping(self) -> dict:
        return self.app.config["deck_buttons"]

    def rebuild(self) -> None:
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.tiles = {}
        order = {k: i for i, k in enumerate(KEYPAD_KEYS)}
        keys = sorted(self.mapping(), key=lambda k: order.get(k, 99))
        for i, k in enumerate(keys):
            t = DeckTile(k, self.mapping()[k], theme.ACCENT)
            t.clicked.connect(self.edit)
            self.tiles[k] = t
            self.grid.addWidget(t, i // 3, i % 3)
        self.empty.setVisible(not keys)

    def edit(self, key: str | None) -> None:
        dlg = ButtonDialog(self, key, self.mapping().get(key) if key else None)
        if dlg.exec() != QDialog.DialogCode.Accepted.value:
            return
        m = dict(self.mapping())
        if key:
            m.pop(key, None)
        if not dlg.deleted:
            m[dlg.result_key] = dlg.result_action
        self.app.config["deck_buttons"] = m
        self.app.config.save()
        self.rebuild()

    def on_status(self, msg: str, ok: bool) -> None:
        running = self.app.deck.running
        self.status.set("ok" if (ok and running) else ("bad" if not ok else "idle"), msg)

    def on_press(self, key: str) -> None:
        t = self.tiles.get(key)
        if t:
            t.flash()
