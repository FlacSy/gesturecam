"""Main window: profiles on top, preview with quick switches on the left, tabs on the right."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QIcon, QImage
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import Core
from ..resources import asset
from ..vision.gestures import BY_ID
from . import widgets as W
from .bridge import Bridge
from .i18n import language, t
from .pages import EffectsPage, GesturesPage, SoundsPage
from .preview import Preview
from .settings_page import SettingsPage

BACKGROUNDS = (
    ("camera", ("Камера", "Camera")),
    ("blur", ("Размытие", "Blur")),
    ("image", ("Картинка", "Image")),
)


class MainWindow(QMainWindow):
    hidden_to_tray = Signal()

    def __init__(self, core: Core, bridge: Bridge) -> None:
        super().__init__()
        self.core, self.bridge = core, bridge
        self.keep_in_tray = True
        self.setWindowTitle("GestureCam")
        self.setWindowIcon(QIcon(str(asset("icon.png"))))
        self.resize(1280, 760)
        self.setMinimumSize(980, 620)

        # ---------------------------------------------------------------------------------- header
        header = QWidget()
        head = QHBoxLayout(header)
        head.setContentsMargins(16, 12, 16, 4)
        head.addWidget(W.label("GestureCam", "title"))
        head.addSpacing(16)
        self.profile_group = QButtonGroup(self)
        self.profile_group.setExclusive(True)
        self.profile_buttons: dict[str, QPushButton] = {}
        for pid, profile in core.settings.profiles.items():
            b = W.button(f"{profile.icon}  {profile.title(language())}", name="chip")
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, p=pid: self._switch_profile(p))
            self.profile_group.addButton(b)
            self.profile_buttons[pid] = b
            head.addWidget(b)
        head.addStretch(1)
        self.power = W.button("", self._toggle_power, name="primary")
        self.power.setMinimumWidth(130)
        head.addWidget(self.power)

        # ---------------------------------------------------------------------------------- left
        self.preview = Preview()
        self.preview.mirror = core.settings.mirror_preview
        self.banner = W.label("", "banner", wrap=True)
        self.banner.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.banner.hide()
        self.status = W.label("", "muted")

        self.chips: dict[str, QPushButton] = {}
        chips = QHBoxLayout()
        chips.setSpacing(6)
        for key, text, tip in (
            ("reactions", t("✋ Реакции", "✋ Reactions"), t("Эффекты по жестам", "Gesture effects")),
            ("sounds", t("🔊 Звуки", "🔊 Sounds"), t("Звуки по жестам", "Gesture sounds")),
            ("center_stage", "🎯 Center Stage", t("Камера следит за лицом", "Keeps your face framed")),
            (
                "effects_behind",
                t("🧍 За спиной", "🧍 Behind me"),
                t("Эффекты проходят за тобой", "Effects pass behind you"),
            ),
        ):
            b = W.button(text, name="chip", tip=tip)
            b.setCheckable(True)
            b.clicked.connect(lambda checked, k=key: self.core.update_profile(**{k: checked}))
            self.chips[key] = b
            chips.addWidget(b)
        chips.addStretch(1)
        self.bg_buttons: dict[str, QPushButton] = {}
        bg_group = QButtonGroup(self)
        for i, (key, (ru, en)) in enumerate(BACKGROUNDS):
            b = W.button(t(ru, en), name=("segmentFirst", "segment", "segmentLast")[i])
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self._set_background(k))
            bg_group.addButton(b)
            self.bg_buttons[key] = b
            chips.addWidget(b)
        chips.setSpacing(6)

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(16, 8, 8, 16)
        lv.setSpacing(10)
        lv.addWidget(self.preview, 1)
        lv.addWidget(self.banner)
        lv.addLayout(chips)
        lv.addWidget(self.status)

        # ---------------------------------------------------------------------------------- right
        self.tabs = QTabWidget()
        self.tabs.setObjectName("panel")
        self.gestures = GesturesPage(core)
        self.tabs.addTab(self.gestures, t("Жесты", "Gestures"))
        self.tabs.addTab(EffectsPage(core), t("Эффекты", "Effects"))
        self.tabs.addTab(SoundsPage(core), t("Саундпад", "Soundpad"))
        self.tabs.addTab(SettingsPage(core), t("Настройки", "Settings"))
        self.tabs.setMinimumWidth(380)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(self.tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([860, 420])
        splitter.setChildrenCollapsible(False)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(header)
        root.addWidget(splitter, 1)
        self.setCentralWidget(central)

        bridge.frame.connect(self._frame)
        bridge.notified.connect(self._event)
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()
        self.sync_profile()
        self.refresh()

    # ------------------------------------------------------------------------------------------ updates

    def _frame(self, image: QImage) -> None:
        self.preview.show_frame(image)
        self.bridge.frame_shown()

    def _event(self, name: str, data: dict[str, Any]) -> None:
        if name == "gesture":
            gesture = BY_ID.get(data.get("gesture", ""))
            if gesture:
                self.preview.show_toast(f"{gesture.icon}  {gesture.title(language())}")
        elif name in ("profile", "profile_changed"):
            self.sync_profile()
            if name == "profile":
                self.gestures.reload()
        elif name == "sounds":
            self.gestures.reload()
        elif name == "mirror":
            self.preview.mirror = bool(data.get("mirror"))
        elif name in ("started", "stopped", "restarted"):
            self.refresh()

    def sync_profile(self) -> None:
        s = self.core.settings
        if b := self.profile_buttons.get(s.active_profile):
            b.setChecked(True)
        p = s.profile
        for key, chip in self.chips.items():
            chip.setChecked(bool(getattr(p, key)))
        if b := self.bg_buttons.get(p.background):
            b.setChecked(True)

    def refresh(self) -> None:
        running = self.core.pipeline.running
        self.power.setText(t("■  Выключить", "■  Turn off") if running else t("▶  Включить", "▶  Turn on"))
        status = self.core.status()
        if running:
            parts = [
                f"{status['fps']:.0f} fps",
                f"{status['render_ms']:.0f} {t('мс', 'ms')}",
                status["quality"],
            ]
            if status["virtual_camera"]:
                parts.append(t("камера: GestureCam", "camera: GestureCam"))
            parts.append(t("звук: ", "audio: ") + str(status["audio"]))
            self.status.setText("  ·  ".join(parts))
        else:
            self.status.setText(t("Выключено", "Off"))
            if self.preview.image is not None:
                self.preview.clear()
        error = status["error"]
        self.banner.setVisible(bool(error))
        if error:
            self.banner.setText(f"⚠  {error}")

    # ------------------------------------------------------------------------------------------ actions

    def _switch_profile(self, profile_id: str) -> None:
        self.core.switch_profile(profile_id)

    def _toggle_power(self) -> None:
        if self.core.pipeline.running:
            self.core.stop()
            self.preview.clear(t("Камера выключена", "Camera is off"))
        else:
            self.core.start()
        QTimer.singleShot(300, self.refresh)

    def _set_background(self, key: str) -> None:
        profile = self.core.settings.profile
        if key == "image" and (not profile.background_image or not Path(profile.background_image).exists()):
            path, _ = QFileDialog.getOpenFileName(
                self,
                t("Картинка для фона", "Background image"),
                str(Path.home()),
                "Images (*.png *.jpg *.jpeg *.webp)",
            )
            if not path:
                self.sync_profile()
                return
            self.core.update_profile(background_image=path)
        self.core.update_profile(background=key)

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.keep_in_tray:
            event.ignore()
            self.hide()
            self.hidden_to_tray.emit()
        else:
            event.accept()

    def showEvent(self, event) -> None:
        self.bridge.wants_frames = True
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self.bridge.wants_frames = False  # no preview work while hidden
        super().hideEvent(event)
