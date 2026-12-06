from __future__ import annotations

from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from ..widgets import page_header


class Page(QScrollArea):
    """Scrollable page with a title, subtitle and a vertical content layout."""

    def __init__(self, app, title: str, subtitle: str):
        super().__init__()
        self.app = app
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(36, 30, 36, 30)
        self.body.setSpacing(18)
        self.body.addLayout(page_header(title, subtitle))
        self.setWidget(inner)

    def finish(self) -> None:
        self.body.addStretch(1)

    def on_show(self) -> None:
        """Called when the page becomes visible."""
