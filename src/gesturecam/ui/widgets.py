"""Small building blocks shared by the pages."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSlider,
    QVBoxLayout,
    QWidget,
)


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if name:
        w.setObjectName(name)
    w.setWordWrap(wrap)
    return w


def section(text: str) -> QLabel:
    return label(text.upper(), "section")


def button(
    text: str, on_click: Callable[[], object] | None = None, name: str = "", tip: str = ""
) -> QPushButton:
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    if tip:
        b.setToolTip(tip)
    if on_click is not None:
        b.clicked.connect(lambda: on_click())
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def switch(text: str, checked: bool, on_change: Callable[[bool], object], tip: str = "") -> QCheckBox:
    box = QCheckBox(text)
    box.setChecked(checked)
    if tip:
        box.setToolTip(tip)
    box.toggled.connect(on_change)
    return box


def combo(
    items: Sequence[tuple[str, object]], current: object, on_change: Callable[[object], object]
) -> QComboBox:
    """``items`` are (label, value); ``on_change`` gets the value."""
    box = QComboBox()
    for text, value in items:
        box.addItem(text, value)
    index = next((i for i, (_, v) in enumerate(items) if v == current), 0)
    box.setCurrentIndex(index)
    box.currentIndexChanged.connect(lambda i: on_change(box.itemData(i)))
    return box


class Slider(QWidget):
    """Horizontal slider over a float range with a value label; reports changes after a short pause."""

    def __init__(
        self,
        minimum: float,
        maximum: float,
        value: float,
        on_change: Callable[[float], object],
        step: float = 0.01,
        fmt: Callable[[float], str] = lambda v: f"{v:.2f}",
        delay_ms: int = 150,
    ) -> None:
        super().__init__()
        self.minimum, self.step, self.fmt = minimum, step, fmt
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, max(1, round((maximum - minimum) / step)))
        self.slider.setValue(round((value - minimum) / step))
        self.text = label(fmt(value), "muted")
        self.text.setMinimumWidth(46)
        self.text.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._timer = QTimer(self, singleShot=True, interval=delay_ms)
        self._timer.timeout.connect(lambda: on_change(self.value()))
        self.slider.valueChanged.connect(self._moved)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.slider, 1)
        row.addWidget(self.text)

    def value(self) -> float:
        return self.minimum + self.slider.value() * self.step

    def set_value(self, value: float) -> None:
        self.slider.blockSignals(True)
        self.slider.setValue(round((value - self.minimum) / self.step))
        self.slider.blockSignals(False)
        self.text.setText(self.fmt(value))

    def _moved(self) -> None:
        self.text.setText(self.fmt(self.value()))
        self._timer.start()


def scroll(content: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setObjectName("panel")
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(content)
    return area


def page() -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    w.setObjectName("panel")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 8, 16, 16)
    lay.setSpacing(8)
    return w, lay


def row(*widgets: QWidget, stretch_first: bool = True) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    for i, child in enumerate(widgets):
        lay.addWidget(child, 1 if (i == 0 and stretch_first) else 0)
    return w


def field(title: str, control: QWidget, hint: str = "") -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 2, 0, 2)
    lay.setSpacing(4)
    lay.addWidget(label(title))
    lay.addWidget(control)
    if hint:
        lay.addWidget(label(hint, "muted", wrap=True))
    return w


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        child = item.widget() if item else None
        if child is not None:
            child.deleteLater()
