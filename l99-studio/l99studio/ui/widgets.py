"""Reusable widgets: animated page stack, sidebar, cards, tiles, screen preview, toast."""

from __future__ import annotations

from typing import Optional

from PIL import Image
from PySide6.QtCore import (QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation,
                            QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from . import theme

ANIMATIONS = {"on": True}


def pil_to_pixmap(img: Image.Image) -> QPixmap:
    img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def label(text: str = "", obj: Optional[str] = None, wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if obj:
        lb.setObjectName(obj)
    lb.setWordWrap(wrap)
    return lb


# --------------------------------------------------------------------------- stack
class AnimatedStack(QStackedWidget):
    """Pages fade in and glide a few pixels when you switch between them."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anim: Optional[QParallelAnimationGroup] = None

    def slide_to(self, index: int) -> None:
        cur = self.currentIndex()
        if index == cur:
            return
        if self._anim:
            self._anim.stop()
            self._finish()
        self.setCurrentIndex(index)
        if not ANIMATIONS["on"]:
            return
        page = self.widget(index)
        direction = 1 if index > cur else -1
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(240)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        end = page.pos()
        move = QPropertyAnimation(page, b"pos", self)
        move.setDuration(320)
        move.setStartValue(end + QPoint(0, 22 * direction))
        move.setEndValue(end)
        move.setEasingCurve(QEasingCurve.Type.OutCubic)
        group = QParallelAnimationGroup(self)
        group.addAnimation(fade)
        group.addAnimation(move)
        group.finished.connect(self._finish)
        self._anim_page = page
        self._anim = group
        group.start()

    def _finish(self) -> None:
        page = getattr(self, "_anim_page", None)
        if page is not None:
            page.setGraphicsEffect(None)
            page.setGeometry(self.contentsRect())
        self._anim = None


# ------------------------------------------------------------------------- sidebar
class Sidebar(QFrame):
    changed = Signal(int)

    def __init__(self, items: list[tuple[str, str]], title: str, subtitle: str):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(220)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 20, 14, 16)
        lay.setSpacing(4)
        dot = QFrame()
        dot.setObjectName("brandDot")
        dot.setFixedSize(10, 10)
        lay.addLayout(hbox(dot, label(title, "brand"), None, spacing=8))
        lay.addWidget(label(subtitle, "brandSub"))
        lay.addSpacing(18)

        self.indicator = QFrame(self)
        self.indicator.setObjectName("navIndicator")
        self.indicator.lower()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: list[QPushButton] = []
        for i, (icon, text) in enumerate(items):
            b = QPushButton(f"{icon}   {text}")
            b.setObjectName("navButton")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b, i)
            self.buttons.append(b)
            lay.addWidget(b)
        lay.addStretch(1)
        self.footer = label("", "hint", wrap=True)
        lay.addWidget(self.footer)
        self.group.idClicked.connect(self._clicked)
        self._anim = QPropertyAnimation(self.indicator, b"geometry", self)
        self._anim.setDuration(280)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.buttons[0].setChecked(True)
        QTimer.singleShot(0, lambda: self._move(0, animate=False))

    def _clicked(self, idx: int) -> None:
        self._move(idx, animate=True)
        self.changed.emit(idx)

    def select(self, idx: int) -> None:
        self.buttons[idx].setChecked(True)
        self._clicked(idx)

    def _move(self, idx: int, animate: bool) -> None:
        target: QRect = self.buttons[idx].geometry()
        if animate and ANIMATIONS["on"]:
            self._anim.stop()
            self._anim.setStartValue(self.indicator.geometry())
            self._anim.setEndValue(target)
            self._anim.start()
        else:
            self.indicator.setGeometry(target)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QTimer.singleShot(0, lambda: self._move(max(0, self.group.checkedId()), animate=False))


# --------------------------------------------------------------------------- cards
class Card(QFrame):
    def __init__(self, title: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(18, 16, 18, 16)
        self.lay.setSpacing(8)
        if title:
            self.lay.addWidget(label(title.upper(), "cardTitle"))


class Bar(QWidget):
    """Thin progress bar that glides to new values."""

    def __init__(self, accent: str = ""):
        super().__init__()
        self.setFixedHeight(6)
        self._v = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(600)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set)

    def _set(self, v):
        self._v = float(v)
        self.update()

    def set_value(self, v: float) -> None:
        v = max(0.0, min(100.0, v))
        if ANIMATIONS["on"]:
            self._anim.stop()
            self._anim.setStartValue(self._v)
            self._anim.setEndValue(v)
            self._anim.start()
        else:
            self._set(v)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.P.border))
        p.drawRoundedRect(r, 3, 3)
        if self._v > 0:
            w = r.width() * self._v / 100
            p.setBrush(QColor(theme.ACCENT))
            p.drawRoundedRect(QRectF(0, 0, max(w, 6), r.height()), 3, 3)


class StatTile(Card):
    def __init__(self, title: str, unit: str, accent: str = "", max_value: float = 100):
        super().__init__(title)
        self.unit, self.max_value = unit, max_value
        self.value = label("–", "bigValue")
        self.bar = Bar()
        self.lay.addWidget(self.value)
        self.lay.addWidget(self.bar)

    def set(self, v: Optional[float]) -> None:
        if v is None:
            self.value.setText("–")
            self.bar.set_value(0)
        else:
            self.value.setText(f"{v:.0f}{self.unit}")
            self.bar.set_value(v / self.max_value * 100)


class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, options: list[str]):
        super().__init__()
        self.setObjectName("segment")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(3, 3, 3, 3)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        for i, o in enumerate(options):
            b = QPushButton(o)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.group.button(0).setChecked(True)
        self.group.idClicked.connect(self.changed.emit)

    def index(self) -> int:
        return self.group.checkedId()

    def set_index(self, i: int) -> None:
        self.group.button(i).setChecked(True)


class StatusDot(QWidget):
    def __init__(self, text: str = ""):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        self.text = label(text, "muted")
        lay.addWidget(self.dot)
        lay.addWidget(self.text, 1)
        self.set("idle", text)

    def set(self, state: str, text: str) -> None:
        color = {"ok": theme.P.good, "warn": theme.P.warn, "bad": theme.P.bad}.get(state, theme.P.muted)
        self.dot.setStyleSheet(f"background:{color}; border-radius:5px;")
        self.text.setText(text)


# ------------------------------------------------------------------ screen preview
class ScreenPreview(QWidget):
    """Draws a picture (or animation) inside a rounded keyboard-screen frame."""

    def __init__(self, scale: float = 0.75):
        super().__init__()
        self.sw, self.sh = int(320 * scale), int(480 * scale)
        self.setFixedSize(self.sw + 24, self.sh + 24)
        self.frames: list[QPixmap] = []
        self.delays: list[int] = []
        self.i = 0
        self.placeholder = "Drop a picture or GIF here"
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._next)

    def set_images(self, images: list[Image.Image], delays_ms: Optional[list[int]] = None) -> None:
        self.timer.stop()
        self.frames = [pil_to_pixmap(im) for im in images]
        self.delays = delays_ms or [100] * len(self.frames)
        self.i = 0
        if len(self.frames) > 1:
            self.timer.start(max(20, self.delays[0]))
        self.update()

    def clear(self) -> None:
        self.timer.stop()
        self.frames = []
        self.update()

    def _next(self) -> None:
        if not self.frames:
            return
        self.i = (self.i + 1) % len(self.frames)
        self.timer.setInterval(max(20, self.delays[self.i % len(self.delays)]))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        outer = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setPen(QPen(QColor(theme.P.border), 1.5))
        p.setBrush(QColor("#0b1222"))
        p.drawRoundedRect(outer, 18, 18)
        inner = QRectF(12, 12, self.sw, self.sh)
        path = QPainterPath()
        path.addRoundedRect(inner, 8, 8)
        p.setClipPath(path)
        p.fillRect(inner, QColor("#000"))
        if self.frames:
            p.drawPixmap(inner.toRect(), self.frames[self.i])
        else:
            p.setPen(QColor(theme.P.muted))
            p.drawText(inner, int(Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value), self.placeholder)


# --------------------------------------------------------------------------- toast
class Toast(QFrame):
    """Small message that slides up from the bottom of the window and fades away."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("toast")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        self.icon = QLabel()
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(460)
        lay.addWidget(self.icon)
        lay.addWidget(self.text, 1)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum)
        self.hide()
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(self._fade_out)
        self.anim = QParallelAnimationGroup(self)

    def show_message(self, text: str, kind: str = "ok", ms: int = 3500) -> None:
        icon, color = {"ok": ("✓", theme.P.good), "bad": ("✕", theme.P.bad),
                       "warn": ("!", theme.P.warn)}.get(kind, ("•", theme.P.muted))
        self.icon.setText(icon)
        self.icon.setStyleSheet(f"color:{color}; font-size:16px; font-weight:700;")
        self.text.setText(text)
        self.adjustSize()
        par = self.parentWidget()
        x = (par.width() - self.width()) // 2 + 110  # centre over the content area
        end = QPoint(x, par.height() - self.height() - 24)
        self.anim.stop()
        self.anim.clear()
        self.show()
        self.raise_()
        move = QPropertyAnimation(self, b"pos")
        move.setDuration(300 if ANIMATIONS["on"] else 0)
        move.setStartValue(end + QPoint(0, 20))
        move.setEndValue(end)
        move.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade = QPropertyAnimation(self.effect, b"opacity")
        fade.setDuration(300 if ANIMATIONS["on"] else 0)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        self.anim.addAnimation(move)
        self.anim.addAnimation(fade)
        self.anim.start()
        self.hide_timer.start(ms)

    def _fade_out(self) -> None:
        self.anim.stop()
        self.anim.clear()
        fade = QPropertyAnimation(self.effect, b"opacity")
        fade.setDuration(400 if ANIMATIONS["on"] else 0)
        fade.setStartValue(self.effect.opacity())
        fade.setEndValue(0.0)
        fade.finished.connect(self.hide)
        self.anim.addAnimation(fade)
        self.anim.start()


def hbox(*widgets, spacing: int = 10, stretch_last: bool = False) -> QHBoxLayout:
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    for w in widgets:
        if w is None:
            lay.addStretch(1)
        elif isinstance(w, QWidget):
            lay.addWidget(w)
        else:
            lay.addLayout(w)
    if stretch_last:
        lay.addStretch(1)
    return lay


def page_header(title: str, subtitle: str) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setSpacing(2)
    lay.addWidget(label(title, "pageTitle"))
    lay.addWidget(label(subtitle, "pageSub", wrap=True))
    return lay
