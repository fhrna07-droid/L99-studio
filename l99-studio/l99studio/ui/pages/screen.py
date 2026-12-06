from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QMessageBox, QProgressBar, QPushButton, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from ... import imaging
from ... import screen as scr
from ..widgets import Card, ScreenPreview, Segmented, hbox, label
from .base import Page

TARGETS = [("Photo frame", "photo-frame"), ("Background", "background"), ("Animated GIF", "gif")]
IMAGE_FILTER = "Images and animations (*.png *.jpg *.jpeg *.bmp *.webp *.gif *.apng *.tif *.tiff)"


class ScreenPage(Page):
    def __init__(self, app):
        super().__init__(app, "Screen", "Put your own pictures and GIFs on the keyboard screen.")
        self.path: str | None = None
        self.anim: imaging.Animation | None = None
        self.prepared = []  # PIL images ready to upload

        row = QHBoxLayout()
        row.setSpacing(22)

        # ---- left: preview
        left = QVBoxLayout()
        left.setSpacing(10)
        self.view = Segmented(["On keyboard", "Original"])
        self.view.changed.connect(lambda _: self.refresh_preview())
        self.preview = ScreenPreview(0.8)
        self.preview.setObjectName("dropZone")
        left.addWidget(self.view, 0, Qt.AlignmentFlag.AlignHCenter)
        left.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.info = label("", "hint", wrap=True)
        self.info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info.setMaximumWidth(self.preview.width())
        left.addWidget(self.info, 0, Qt.AlignmentFlag.AlignHCenter)
        left.addStretch(1)
        row.addLayout(left)

        # ---- right: options
        right = QVBoxLayout()
        right.setSpacing(14)
        pick = Card("Picture")
        choose = QPushButton("Choose a file…")
        choose.clicked.connect(self.choose)
        self.file_label = label("No file chosen. You can also drag one onto the preview.", "muted", wrap=True)
        pick.lay.addLayout(hbox(choose, None))
        pick.lay.addWidget(self.file_label)
        right.addWidget(pick)

        opts = Card("Options")
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.target = QComboBox()
        for name, _ in TARGETS:
            self.target.addItem(name)
        self.target.currentIndexChanged.connect(self.reprocess)
        self.fit_mode = Segmented(["Fill screen", "Fit whole picture"])
        self.fit_mode.changed.connect(lambda _: self.reprocess())
        form.addRow("Where", self.target)
        form.addRow("Size", self.fit_mode)
        opts.lay.addLayout(form)

        # GIF-only options
        self.gif_box = QWidget()
        g = QFormLayout(self.gif_box)
        g.setContentsMargins(0, 6, 0, 0)
        g.setSpacing(10)
        self.converter = QComboBox()
        self.converter.addItem("Keyboard tool (smoothest)", "tool")
        self.converter.addItem("L99 Studio (steady, no shimmer)", "studio")
        self.converter.currentIndexChanged.connect(self.reprocess)
        self.dither = QCheckBox("Dither (smooth shading)")
        self.dither.setChecked(True)
        self.dither.toggled.connect(self.reprocess)
        self.boost = QSlider(Qt.Orientation.Horizontal)
        self.boost.setRange(60, 200)
        self.boost.setValue(110)
        self.boost.sliderReleased.connect(self.reprocess)
        self.max_frames = QSpinBox()
        self.max_frames.setRange(1, 200)
        self.max_frames.setValue(40)
        self.max_frames.editingFinished.connect(self.reload)
        self.every = QSpinBox()
        self.every.setRange(1, 10)
        self.every.setValue(1)
        self.every.setPrefix("every ")
        self.every.setSuffix(". frame")
        self.every.editingFinished.connect(self.reload)
        self.delay = QSpinBox()
        self.delay.setRange(1, 5000)
        self.delay.setValue(50)
        self.delay.setToolTip("Passed to the screen tool as --gif-delay. All frames must use the same delay.\n"
                              "50 is the value from the tool's own examples; raise it to slow the animation.")
        g.addRow("Colours", self.converter)
        g.addRow(self.dither)
        g.addRow("Brightness", self.boost)
        g.addRow("Max frames", self.max_frames)
        g.addRow("Use", self.every)
        g.addRow("Frame delay", self.delay)
        g.addRow(label("The screen's GIF slot only takes a limited set of colours, so GIFs get converted. "
                       "“Keyboard tool” uses the tested converter from the Aula_L99_Linux project; "
                       "“L99 Studio” uses a steady dot pattern that doesn't flicker between frames, and "
                       "the “On keyboard” preview shows it exactly.", "hint", wrap=True))
        opts.lay.addWidget(self.gif_box)
        right.addWidget(opts)

        up = Card("Upload")
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.hide()
        self.upload_btn = QPushButton("Upload to keyboard")
        self.upload_btn.setObjectName("primary")
        self.upload_btn.setEnabled(False)
        self.upload_btn.clicked.connect(self.upload)
        up.lay.addWidget(label("Use the USB cable while uploading and don't unplug the keyboard until it "
                               "finishes. If the picture doesn't change, turn the keyboard screen off "
                               "and on again.", "hint", wrap=True))
        up.lay.addWidget(self.progress)
        up.lay.addLayout(hbox(self.upload_btn, None))
        right.addWidget(up)
        right.addStretch(1)
        row.addLayout(right, 1)
        self.body.addLayout(row)
        self.finish()

        self.setAcceptDrops(True)
        self.update_gif_box()

    # --------------------------------------------------------------- loading
    def target_key(self) -> str:
        return TARGETS[self.target.currentIndex()][1]

    def update_gif_box(self) -> None:
        self.gif_box.setVisible(self.target_key() == "gif")

    def choose(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Choose a picture or GIF", os.path.expanduser("~"), IMAGE_FILTER)
        if path:
            self.load(path)

    def load(self, path: str) -> None:
        try:
            n = imaging.frame_count(path)
        except Exception as e:  # noqa: BLE001 - Pillow raises many types
            self.app.toast(f"Can't open that file: {e}", "bad")
            return
        self.path = path
        if n > 1 and self.target_key() != "gif":
            self.target.blockSignals(True)
            self.target.setCurrentIndex(2)
            self.target.blockSignals(False)
        self.file_label.setText(f"{os.path.basename(path)}  ·  {n} frame{'s' if n != 1 else ''}")
        self.reload()

    def reload(self) -> None:
        if not self.path:
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            self.anim = imaging.load_animation(self.path, self.max_frames.value(), self.every.value())
        finally:
            QApplication.restoreOverrideCursor()
        self.reprocess()

    def reprocess(self, *_):
        self.update_gif_box()
        if not self.anim:
            return
        mode = "fill" if self.fit_mode.index() == 0 else "fit"
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            if self.target_key() == "gif" and self.converter.currentData() == "studio":
                self.prepared = imaging.prepare_gif(self.anim, mode, self.dither.isChecked(),
                                                    self.boost.value() / 100)
                self.info.setText(f"{len(self.prepared)} frames · 320×480 · converted by L99 Studio")
            elif self.target_key() == "gif":
                self.prepared = [imaging.fit(f, mode) for f in self.anim.frames]
                self.info.setText(f"{len(self.prepared)} frames · 320×480 · the keyboard tool converts "
                                  "colours while uploading")
            else:
                self.prepared = [imaging.fit(self.anim.frames[0], mode)]
                self.info.setText("320×480 · full colour")
        finally:
            QApplication.restoreOverrideCursor()
        self.upload_btn.setEnabled(not self.app.screen_busy)
        self.refresh_preview()

    def refresh_preview(self) -> None:
        if not self.anim:
            return
        if self.view.index() == 0:
            imgs = self.prepared
        else:
            mode = "fill" if self.fit_mode.index() == 0 else "fit"
            imgs = [imaging.fit(f, mode) for f in (self.anim.frames if self.target_key() == "gif"
                                                  else self.anim.frames[:1])]
        delays = self.anim.durations_ms if self.target_key() == "gif" else None
        self.preview.set_images(imgs, delays)

    # ---------------------------------------------------------------- upload
    def upload(self) -> None:
        if not self.prepared:
            return
        target = self.target_key()
        what = {"photo-frame": "the photo frame", "background": "the background",
                "gif": f"the animation slot ({len(self.prepared)} frames)"}[target]
        ok = QMessageBox.question(
            self, "Upload to keyboard?",
            f"This writes to {what} in the keyboard screen's memory.\n\n"
            "• Keep the USB cable plugged in until it says it's done.\n"
            "• If something goes wrong, the screen can freeze until the keyboard is restarted.\n\nContinue?")
        if ok != QMessageBox.StandardButton.Yes:
            return
        if not self.app.kb.conn.screen:
            self.app.toast("The screen isn't reachable. Connect the keyboard with the USB cable.", "bad", 6000)
            return
        if target == "gif":
            paths = imaging.export_frames(self.prepared)
            tool_dither = self.converter.currentData() == "tool"
            job = lambda: scr.upload_gif(paths, self.delay.value(), tool_dither)  # noqa: E731
        else:
            path = imaging.export_still(self.prepared[0])
            job = lambda: scr.upload_image(path, target)  # noqa: E731
        self.upload_btn.setEnabled(False)
        self.progress.show()
        self.app.np_budget.record()   # counts towards the daily screen-write total
        self.app.run_upload(job)

    def upload_finished(self, ok: bool, output: str) -> None:
        self.progress.hide()
        self.upload_btn.setEnabled(bool(self.prepared))
        if ok:
            self.app.toast("Uploaded. If the screen still shows the old picture, restart the screen.", "ok", 6000)
        else:
            self.app.show_error("Upload failed", output)

    # ------------------------------------------------------------ drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.preview.setProperty("active", True)

    def dragLeaveEvent(self, e):
        self.preview.setProperty("active", False)

    def dropEvent(self, e):
        self.preview.setProperty("active", False)
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.load(urls[0])
