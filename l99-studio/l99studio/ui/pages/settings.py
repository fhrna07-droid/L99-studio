from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QComboBox, QFormLayout, QListWidget, QListWidgetItem, \
    QPushButton

from ... import __version__
from ... import deck as deckmod
from .. import theme
from ..widgets import Card, Segmented, hbox, label
from .base import Page

HOME_TILES = {"cpu": "CPU load", "cpu_temp": "CPU temperature", "gpu": "GPU load",
              "gpu_temp": "GPU temperature", "ram": "Memory"}
PAGES = ["Home", "Lighting", "Keyboard", "Screen", "Deck", "Music", "Settings"]


class SettingsPage(Page):
    def __init__(self, app):
        super().__init__(app, "Settings", "Make L99 Studio look and behave the way you like.")
        cfg = app.config

        # ---- appearance
        look = Card("Appearance")
        self.mode = Segmented(["Light", "Dark", "Follow system"])
        self.mode.set_index({"light": 0, "dark": 1, "system": 2}.get(cfg["theme"], 0))
        self.mode.changed.connect(lambda i: self.set_look(theme=["light", "dark", "system"][i]))
        self.accents = QButtonGroup(self)
        sw = []
        for key, (name, hx) in theme.ACCENTS.items():
            b = QPushButton()
            b.setObjectName("swatch")
            b.setCheckable(True)
            b.setFixedSize(32, 32)
            b.setToolTip(name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"#swatch {{ background: {hx}; border-radius: 16px; }}"
                            f"#swatch:checked {{ border: 3px solid {theme.P.text}; }}")
            b.setProperty("key", key)
            b.setChecked(key == cfg["accent"])
            self.accents.addButton(b)
            sw.append(b)
        self.accents.buttonClicked.connect(lambda b: self.set_look(accent=b.property("key")))
        self.density = Segmented(["Comfortable", "Compact"])
        self.density.set_index(1 if cfg["density"] == "compact" else 0)
        self.density.changed.connect(lambda i: self.set_look(density=["comfortable", "compact"][i]))
        self.anim = QCheckBox("Smooth animations")
        self.anim.setChecked(bool(cfg["animations"]))
        self.anim.toggled.connect(lambda v: self.set_look(animations=v))
        f = QFormLayout()
        f.setSpacing(14)
        f.addRow("Theme", hbox(self.mode, None))
        f.addRow("Accent", hbox(*sw, None, spacing=10))
        f.addRow("Spacing", hbox(self.density, None))
        f.addRow("", self.anim)
        look.lay.addLayout(f)
        self.body.addWidget(look)

        # ---- layout
        lay = Card("Layout")
        self.start = QComboBox()
        self.start.addItems(PAGES)
        self.start.setCurrentIndex(int(cfg["start_page"]))
        self.start.currentIndexChanged.connect(lambda i: self.set("start_page", i))
        lf = QFormLayout()
        lf.setSpacing(12)
        lf.addRow("Open on", self.start)
        tiles = []
        self.tile_boxes = {}
        for key, name in HOME_TILES.items():
            cb = QCheckBox(name)
            cb.setChecked(key in cfg["home_tiles"])
            cb.toggled.connect(self.tiles_changed)
            self.tile_boxes[key] = cb
            tiles.append(cb)
        lf.addRow("Home tiles", hbox(*tiles, None, spacing=14))
        lay.lay.addLayout(lf)
        self.body.addWidget(lay)

        # ---- behaviour
        beh = Card("Behaviour")
        self.tray = QCheckBox("Keep running in the tray when the window is closed "
                              "(live effects, stats and touch buttons keep working)")
        self.tray.setChecked(bool(cfg["close_to_tray"]))
        self.tray.toggled.connect(lambda v: self.set("close_to_tray", v))
        beh.lay.addWidget(self.tray)
        self.body.addWidget(beh)

        # ---- deck devices
        d = Card("Touch deck devices")
        d.lay.addWidget(label("Leave everything unticked to find the L99 automatically on the cable (★). "
                              "Using the 2.4 GHz dongle? Tick its keyboard entries.", "hint", wrap=True))
        self.devices = QListWidget()
        self.devices.setMaximumHeight(150)
        self.devices.itemChanged.connect(self.devices_changed)
        refresh = QPushButton("Refresh list")
        refresh.clicked.connect(self.load_devices)
        d.lay.addWidget(self.devices)
        d.lay.addLayout(hbox(refresh, None))
        self.body.addWidget(d)

        about = Card("About")
        about.lay.addWidget(label(
            f"L99 Studio {__version__}. Free software under the GNU GPL v2.\n"
            "Keyboard and screen protocol code by the Aula_L99_Linux project (github.com/gavindi/Aula_L99_Linux), "
            "bundled unchanged. Not affiliated with AULA.", "hint", wrap=True))
        self.body.addWidget(about)
        self.finish()
        self.load_devices()

    def set(self, key, value) -> None:
        self.app.config[key] = value
        self.app.config.save()

    def set_look(self, **kw) -> None:
        self.app.config.data.update(kw)
        self.app.config.save()
        self.app.apply_theme()

    def tiles_changed(self) -> None:
        self.set("home_tiles", [k for k, cb in self.tile_boxes.items() if cb.isChecked()])
        self.app.home.update_tiles()

    def load_devices(self) -> None:
        self.devices.blockSignals(True)
        self.devices.clear()
        chosen = set(self.app.config["deck_devices"])
        devs = deckmod.list_devices()
        if not deckmod.available():
            self.devices.addItem("python-evdev not installed")
        elif not devs:
            self.devices.addItem("No input devices readable. Run setup/install-permissions.sh, then reboot.")
        for dev in devs:
            if not dev.has_keypad:
                continue
            it = QListWidgetItem(dev.label())
            it.setData(Qt.ItemDataRole.UserRole, dev.ident)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            picked = dev.ident in chosen or dev.path in chosen   # older versions saved paths
            it.setCheckState(Qt.CheckState.Checked if picked else Qt.CheckState.Unchecked)
            self.devices.addItem(it)
        self.devices.blockSignals(False)

    def devices_changed(self, _item) -> None:
        paths = []
        for i in range(self.devices.count()):
            it = self.devices.item(i)
            if it.data(Qt.ItemDataRole.UserRole) and it.checkState() == Qt.CheckState.Checked:
                paths.append(it.data(Qt.ItemDataRole.UserRole))
        self.set("deck_devices", paths)
        if self.app.deck.running:
            self.app.start_deck()
