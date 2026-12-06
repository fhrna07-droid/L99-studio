"""Drawn L99 with lit keys: a live preview, and a canvas you paint per-key colours on."""

from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .. import lighting as L
from . import theme

Rgb = tuple[int, int, int]


def _lum(c: Rgb) -> float:
    return (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) / 255


class KeyboardView(QWidget):
    """Paints the keyboard. In paint mode, click or drag across keys to colour them."""

    key_painted = Signal(int)          # key id under the cursor while painting
    hovered = Signal(str)

    def __init__(self, interactive: bool = False, compact: bool = False):
        super().__init__()
        self.interactive = interactive
        self.colors: dict[int, Rgb] = {}
        self.selection: set[int] = set()
        self._hover: Optional[int] = None
        self._painting = False
        self._rects: dict[int, QRectF] = {}
        self.animator: Optional[Callable[[float], dict[int, Rgb]]] = None
        self._t = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        # hover: each key eases between flat (0) and lifted (1)
        self._lift: dict[int, float] = {}
        self._pressed: Optional[int] = None
        self._lift_timer = QTimer(self)
        self._lift_timer.setInterval(16)
        self._lift_timer.timeout.connect(self._lift_step)
        self.setMouseTracking(True)
        self.setMinimumHeight(150 if compact else 230)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.margin = 16 if compact else 22

    def heightForWidth(self, w: int) -> int:
        inner = w - 2 * self.margin
        return int(inner * L.LAYOUT_H / L.LAYOUT_W) + 2 * self.margin

    def hasHeightForWidth(self) -> bool:
        return True

    # ------------------------------------------------------------- content
    def set_colors(self, colors: dict[int, Rgb]) -> None:
        self.colors = dict(colors)
        self.update()

    def set_animator(self, fn: Optional[Callable[[float], dict[int, Rgb]]]) -> None:
        """fn(t) -> colours; the preview animates at ~30 fps while visible."""
        self.animator = fn
        if fn:
            self._t = 0.0
            if not self._timer.isActive() and self.isVisible():
                self._timer.start(33)
        else:
            self._timer.stop()
        self.update()

    # The preview only animates while it can be seen (not on other pages or in the tray).
    def showEvent(self, e):
        super().showEvent(e)
        if self.animator and not self._timer.isActive():
            self._timer.start(33)

    def hideEvent(self, e):
        super().hideEvent(e)
        self._timer.stop()
        self._lift_timer.stop()
        self._lift.clear()
        self._hover = None

    def _lift_step(self) -> None:
        moving = False
        for kid in set(self._lift) | ({self._hover} if self._hover is not None else set()):
            target = 1.0 if kid == self._hover else 0.0
            cur = self._lift.get(kid, 0.0)
            nxt = cur + (target - cur) * 0.28           # ease out
            if abs(target - nxt) < 0.02:
                nxt = target
            else:
                moving = True
            if nxt <= 0.0:
                self._lift.pop(kid, None)
            else:
                self._lift[kid] = nxt
        if not moving:
            self._lift_timer.stop()
        if not self.animator or not self._timer.isActive():
            self.update()

    def _kick_lift(self) -> None:
        if not self._lift_timer.isActive():
            self._lift_timer.start()

    def _tick(self) -> None:
        if not self.isVisible() or not self.animator:
            return
        self._t += 0.033
        self.colors = self.animator(self._t)
        self.update()

    # ------------------------------------------------------------- painting
    def _layout(self) -> tuple[float, float, float]:
        avail_w = self.width() - 2 * self.margin
        avail_h = self.height() - 2 * self.margin
        s = min(avail_w / L.LAYOUT_W, avail_h / L.LAYOUT_H)
        ox = (self.width() - L.LAYOUT_W * s) / 2
        oy = (self.height() - L.LAYOUT_H * s) / 2
        return s, ox, oy

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = theme.P
        s, ox, oy = self._layout()
        pad = 14 * s + 6
        body = QRectF(ox - pad, oy - pad, L.LAYOUT_W * s + 2 * pad, L.LAYOUT_H * s + 2 * pad)
        # soft shadow + case
        for i, a in ((10, 10), (5, 16)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 30, 80, a))
            p.drawRoundedRect(body.adjusted(-i / 2, i / 2, i / 2, i), 22, 22)
        g = QLinearGradient(body.topLeft(), body.bottomLeft())
        g.setColorAt(0, QColor(theme.mix(pal.case, "#ffffff", 0.35 if pal.name == "light" else 0.06)))
        g.setColorAt(1, QColor(pal.case))
        p.setBrush(g)
        p.setPen(QPen(QColor(pal.border), 1))
        p.drawRoundedRect(body, 20, 20)

        font = QFont(self.font())
        font.setPixelSize(max(7, int(9.5 * s)))
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        self._rects.clear()
        cap = QColor(pal.keycap)
        dark = pal.name == "dark"
        for k in L.KEYS:
            base = QRectF(ox + k.x * s, oy + k.y * s, k.w * s, k.h * s).adjusted(1, 1, -1, -1)
            self._rects[k.id] = base                    # hit-testing uses the resting position
            lift = self._lift.get(k.id, 0.0)
            pressed = self._pressed == k.id
            radius = 6 * s
            # lifted keys rise and grow a little; a pressed key sinks
            dy = -2.6 * s * lift + (1.4 * s if pressed else 0.0)
            grow = 1.2 * s * lift
            r = base.adjusted(-grow, -grow + dy, grow, grow + dy)

            c = self.colors.get(k.id)
            lit = bool(c) and c != (0, 0, 0)
            if lit:
                led = QColor(*c)
                glow = QRadialGradient(r.center(), max(r.width(), r.height()) * (0.9 + 0.25 * lift))
                gc = QColor(led)
                gc.setAlpha(min(255, int((110 if dark else 70) * (1 + 0.6 * lift))))
                glow.setColorAt(0, gc)
                gc.setAlpha(0)
                glow.setColorAt(1, gc)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(r.adjusted(-5 * s, -5 * s, 5 * s, 5 * s), radius * 2, radius * 2)
                fill = QColor(theme.mix(pal.keycap, "#{:02x}{:02x}{:02x}".format(*c), 0.72))
                text = QColor("#0f1d33") if _lum(c) > 0.62 else QColor("#ffffff")
            else:
                fill = QColor(pal.keycap)
                text = QColor(pal.muted)
            if lift:
                fill = fill.lighter(100 + int(14 * lift))

            # shadow under the cap: deeper as the key lifts
            p.setPen(Qt.PenStyle.NoPen)
            for spread, alpha in ((2.2, 26), (1.0, 40)):
                sh = QColor(0, 0, 0, int((alpha + 50 * lift) * (1.5 if dark else 1.0)))
                p.setBrush(sh)
                off = (1.6 + 3.2 * lift) * s * (0.4 if pressed else 1.0)
                p.drawRoundedRect(base.adjusted(-spread * s * lift, off, spread * s * lift, off + spread * s),
                                  radius + 1, radius + 1)

            # cap body: lighter top edge, darker skirt at the bottom
            body = QLinearGradient(r.topLeft(), r.bottomLeft())
            body.setColorAt(0.0, fill.lighter(118))
            body.setColorAt(0.55, fill)
            body.setColorAt(1.0, fill.darker(128 if not pressed else 112))
            border = QColor(pal.border)
            if k.id in self.selection:
                border = QColor(theme.ACCENT)
            p.setPen(QPen(border, 2 if k.id in self.selection else 1))
            p.setBrush(body)
            p.drawRoundedRect(r, radius, radius)

            # top face (the dish you'd press), slightly inset toward the top
            if r.width() > 10 * s and r.height() > 10 * s:
                inset_x = min(r.width(), r.height()) * 0.14
                face = r.adjusted(inset_x, r.height() * 0.08, -inset_x, -r.height() * 0.2)
                fg = QLinearGradient(face.topLeft(), face.bottomLeft())
                fg.setColorAt(0.0, fill.lighter(108 + int(8 * lift)))
                fg.setColorAt(1.0, fill.lighter(100))
                hl = QColor(255, 255, 255, 50 + int(40 * lift) if dark else 120 + int(60 * lift))
                p.setPen(QPen(hl, 0.8))
                p.setBrush(fg)
                p.drawRoundedRect(face, radius * 0.7, radius * 0.7)
            else:
                face = r

            # hover ring that fades in with the lift
            if lift:
                ring = QColor(theme.ACCENT)
                ring.setAlpha(int(230 * lift))
                p.setPen(QPen(ring, 1.6))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(r.adjusted(-1.5, -1.5, 1.5, 1.5), radius + 1.5, radius + 1.5)

            if k.label and r.width() > 14:
                p.setPen(text)
                p.drawText(face.adjusted(2, 1, -2, -1), int(Qt.AlignmentFlag.AlignCenter.value), k.label)

    # ---------------------------------------------------------------- mouse
    def _key_at(self, pos: QPointF) -> Optional[int]:
        for kid, r in self._rects.items():
            if r.contains(pos):
                return kid
        return None

    def mousePressEvent(self, e):
        if not self.interactive or e.button() != Qt.MouseButton.LeftButton:
            return
        self._painting = True
        k = self._key_at(e.position())
        self._pressed = k
        self.update()
        if k is not None:
            self.key_painted.emit(k)

    def mouseMoveEvent(self, e):
        k = self._key_at(e.position())
        if k != self._hover:
            self._hover = k
            self.hovered.emit(L.KEY_BY_ID[k].name if k is not None else "")
            self._kick_lift()
        if self._painting and k is not None:
            if self._pressed != k:
                self._pressed = k
                self.update()
            self.key_painted.emit(k)

    def mouseReleaseEvent(self, e):
        self._painting = False
        self._pressed = None
        self.update()

    def leaveEvent(self, e):
        self._hover = None
        self._pressed = None
        self._kick_lift()


# --------------------------------------------------------------- colour picker
BLUES = ["#ffffff", "#e6f0ff", "#bcd6ff", "#8ab8ff", "#4aa3ff", "#2f7bff", "#1d5fd1", "#2747d6",
         "#13318f", "#0b1f4d", "#00d1ff", "#000000"]

# The full palette: a rainbow row, then lighter tones, whites and off.
PALETTE = [
    "#ff1a1a", "#ff5a00", "#ff9500", "#ffd400", "#b6ff00", "#2ee62e", "#00e6a0", "#00d1ff",
    "#2f7bff", "#3d3dff", "#8a2be2", "#c000ff", "#ff00c8", "#ff2d6f",
    "#ff8a8a", "#ffb37a", "#ffe08a", "#d9ff8a", "#9dffa8", "#8affe0", "#8ae9ff",
    "#a8c8ff", "#c4a8ff", "#ffa8ec", "#ffffff", "#fff1d6", "#ffc27a", "#000000",
]


class ColorButton(QPushButton):
    """A swatch that opens a colour dialog."""

    changed = Signal(tuple)

    def __init__(self, color: Rgb = (47, 123, 255), title: str = "Choose a colour"):
        super().__init__()
        self.setObjectName("swatch")
        self.setFixedSize(38, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title = title
        self.color = color
        self.clicked.connect(self._pick)
        self._apply()

    def set_color(self, c: Rgb, emit: bool = False) -> None:
        self.color = tuple(c)
        self._apply()
        if emit:
            self.changed.emit(self.color)

    def _apply(self) -> None:
        self.setStyleSheet("#swatch {{ background: rgb({},{},{}); }}".format(*self.color))
        self.setToolTip(L.rgb_to_hex(self.color))

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(*self.color), self, self.title)
        if c.isValid():
            self.set_color((c.red(), c.green(), c.blue()), emit=True)


class SwatchRow(QWidget):
    """Quick colour palette (two rows); emits the chosen colour."""

    picked = Signal(tuple)

    def __init__(self, colors: list[str] = PALETTE, per_row: int = 14):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        lay = None
        for n, hx in enumerate(colors):
            if n % per_row == 0:
                if lay is not None:
                    lay.addStretch(1)
                lay = QHBoxLayout()
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(6)
                outer.addLayout(lay)
            b = QPushButton()
            b.setObjectName("swatch")
            b.setFixedSize(24, 24)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(hx)
            b.setStyleSheet(f"#swatch {{ background: {hx}; }}")
            b.clicked.connect(lambda _=False, h=hx: self.picked.emit(L.hex_to_rgb(h)))
            lay.addWidget(b)
        if lay is not None:
            lay.addStretch(1)
