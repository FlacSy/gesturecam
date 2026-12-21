"""Video preview with letterboxing, optional mirroring and a short "toast" for fired gestures."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QLabel, QWidget

from . import style
from .i18n import t


class Preview(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.image: QImage | None = None
        self.mirror = True
        self.placeholder = t("Камера выключена", "Camera is off")
        self.setMinimumSize(480, 270)
        self.toast = QLabel(self)
        self.toast.setObjectName("toast")
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True, interval=1400)
        self._toast_timer.timeout.connect(self.toast.hide)

    def show_frame(self, image: QImage) -> None:
        self.image = image
        self.update()

    def clear(self, message: str | None = None) -> None:
        self.image = None
        if message is not None:
            self.placeholder = message
        self.update()

    def show_toast(self, text: str) -> None:
        self.toast.setText(text)
        self.toast.adjustSize()
        self.toast.move((self.width() - self.toast.width()) // 2, 16)
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        area = QRectF(self.rect())
        if self.image is None:
            p.fillRect(area, QColor(style.PANEL))
            p.setPen(QColor(style.MUTED))
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, self.placeholder)
            return
        iw, ih = self.image.width(), self.image.height()
        scale = min(area.width() / iw, area.height() / ih)
        w, h = iw * scale, ih * scale
        target = QRectF((area.width() - w) / 2, (area.height() - h) / 2, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(target, 12, 12)
        p.setClipPath(clip)
        if self.mirror:
            p.translate(target.center())
            p.scale(-1, 1)
            p.translate(-target.center())
        p.drawImage(target, self.image)
