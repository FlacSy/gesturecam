"""Settings tab: camera (incl. hardware controls), video, microphone, app, API and packs."""

from __future__ import annotations

import secrets
from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..audio.backends import list_inputs
from ..core import Core
from ..packs.loader import PackError
from ..vision import controls
from ..vision.camera import list_cameras
from . import autostart
from . import widgets as W
from .i18n import LANGUAGES, language, t

CAPTURE_MODES = [
    ("1920×1080 · 30 fps", ((1920, 1080), 30)),
    ("1280×720 · 30 fps", ((1280, 720), 30)),
    ("1280×720 · 60 fps", ((1280, 720), 60)),
    ("640×480 · 30 fps", ((640, 480), 30)),
]
OUTPUT_SIZES = [("1280×720", (1280, 720)), ("1920×1080", (1920, 1080)), ("960×540", (960, 540))]

# friendlier names for the common UVC controls; anything else shows its driver name
CONTROL_NAMES = {
    "auto_exposure": ("Экспозиция", "Exposure mode"),
    "exposure_time_absolute": ("Выдержка", "Exposure time"),
    "brightness": ("Яркость", "Brightness"),
    "contrast": ("Контраст", "Contrast"),
    "saturation": ("Насыщенность", "Saturation"),
    "gamma": ("Гамма", "Gamma"),
    "gain": ("Усиление", "Gain"),
    "sharpness": ("Резкость", "Sharpness"),
    "hue": ("Оттенок", "Hue"),
    "white_balance_automatic": ("Автобаланс белого", "Auto white balance"),
    "white_balance_temperature": ("Баланс белого", "White balance"),
    "backlight_compensation": ("Компенсация засветки", "Backlight compensation"),
    "power_line_frequency": ("Частота сети (мерцание ламп)", "Power line frequency"),
    "focus_automatic_continuous": ("Автофокус", "Autofocus"),
    "focus_absolute": ("Фокус", "Focus"),
    "zoom_absolute": ("Зум камеры", "Camera zoom"),
}


class CameraControls(QWidget):
    """Sliders for whatever the driver exposes. Changes apply at once and are saved for next time."""

    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self._pending: dict[str, int] = {}
        self._timer = QTimer(self, singleShot=True, interval=120)
        self._timer.timeout.connect(self._flush)
        self.reload()

    @property
    def source(self) -> str:
        return self.core.settings.camera or "0"

    def reload(self) -> None:
        W.clear_layout(self.lay)
        found = controls.list_controls(self.source)
        if not found:
            text = (
                t(
                    "Установи v4l-utils, чтобы настраивать камеру: sudo apt install v4l-utils",
                    "Install v4l-utils to adjust the camera: sudo apt install v4l-utils",
                )
                if not controls.available()
                else t("Камера не даёт настроек.", "This camera has no settings.")
            )
            self.lay.addWidget(W.label(text, "muted", wrap=True))
            return
        for c in found:
            ru, en = CONTROL_NAMES.get(c.name, (c.name, c.name))
            title = t(ru, en)
            if c.kind == "bool":
                widget: QWidget = W.switch(title, bool(c.value), partial(self._set_flag, c.name))
                self.lay.addWidget(widget)
            elif c.kind == "menu":
                items: list[tuple[str, object]] = [(text, value) for value, text in c.menu.items()]
                widget = W.combo(items, c.value, partial(self._set_choice, c.name))
                self.lay.addWidget(W.field(title, widget))
            else:
                widget = W.Slider(
                    c.minimum,
                    c.maximum,
                    c.value,
                    partial(self._set_number, c.name),
                    step=c.step,
                    fmt=lambda v: f"{v:.0f}",
                    delay_ms=60,
                )
                self.lay.addWidget(W.field(title, widget))
            widget.setEnabled(not c.inactive)
        hint = t(
            "Если в темноте мало кадров: «Экспозиция» → Manual, «Выдержка» 300 и меньше.",
            "Low fps in the dark? Set Exposure mode to Manual and exposure time to 300 or less.",
        )
        self.lay.addWidget(W.label(hint, "muted", wrap=True))
        self.lay.addWidget(W.button(t("Сбросить настройки камеры", "Reset camera settings"), self._reset))

    def _set_flag(self, name: str, value: bool) -> None:
        self._set(name, int(value))

    def _set_choice(self, name: str, value: object) -> None:
        self._set(name, int(value))  # type: ignore[call-overload]  # menu values are ints

    def _set_number(self, name: str, value: float) -> None:
        self._set(name, round(value))

    def _set(self, name: str, value: int) -> None:
        self._pending[name] = value
        self._timer.start()

    def _flush(self) -> None:
        pending, self._pending = self._pending, {}
        saved = self.core.settings.camera_controls
        for name, value in pending.items():
            saved.pop(name, None)
            saved[name] = value
        controls.apply(self.source, pending)
        self.core.save()
        if any(n.startswith(("auto_", "exposure_auto")) or n.endswith("_automatic") for n in pending):
            QTimer.singleShot(200, self.reload)  # manual controls become (in)active

    def _reset(self) -> None:
        defaults = {c.name: c.default for c in controls.list_controls(self.source)}
        controls.apply(self.source, defaults)
        self.core.settings.camera_controls = {}
        self.core.save()
        self.reload()


class SettingsPage(QWidget):
    def __init__(self, core: Core) -> None:
        super().__init__()
        self.core = core
        s = core.settings
        content, lay = W.page()

        # ---------------------------------------------------------------------------------- camera
        lay.addWidget(W.section(t("Камера", "Camera")))
        cams = [(c.label, c.source) for c in list_cameras()] or [(t("Камера 0", "Camera 0"), "0")]
        current = s.camera or cams[0][1]
        if current not in [v for _, v in cams]:
            cams.append((current, current))
        lay.addWidget(W.field(t("Устройство", "Device"), W.combo(cams, current, self._set_camera)))
        lay.addWidget(
            W.field(
                t("Режим", "Mode"),
                W.combo(CAPTURE_MODES, (tuple(s.capture_size), s.fps), self._set_mode),
                t(
                    "Center Stage обрезает кадр, поэтому чем выше разрешение, тем чётче.",
                    "Center Stage crops the frame, so more resolution means a sharper zoom.",
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Автояркость (вытягивает тёмную картинку)", "Low-light boost"),
                s.auto_brightness,
                lambda v: self._set("auto_brightness", v),
            )
        )
        lay.addWidget(
            W.field(
                t("Яркость", "Brightness"),
                W.Slider(
                    0.5, 2.5, s.brightness, lambda v: self._set("brightness", v), fmt=lambda v: f"×{v:.2f}"
                ),
            )
        )
        lay.addWidget(
            W.field(
                t("Шумоподавление видео", "Video noise reduction"),
                W.Slider(
                    0.0,
                    1.0,
                    s.video_denoise,
                    lambda v: self._set("video_denoise", v),
                    fmt=lambda v: f"{v * 100:.0f}%",
                ),
                t(
                    "Убирает зерно в темноте, движения не смазывает.",
                    "Removes grain in low light, keeps motion sharp.",
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Зеркалить превью", "Mirror preview"),
                s.mirror_preview,
                self._set_mirror,
                t(
                    "Только в этом окне. Собеседники видят тебя как обычно.",
                    "This window only; others see you the normal way.",
                ),
            )
        )
        lay.addWidget(W.section(t("Настройки самой камеры", "Camera hardware")))
        self.camera_controls = CameraControls(core)
        lay.addWidget(self.camera_controls)

        # ---------------------------------------------------------------------------------- video
        lay.addWidget(W.section(t("Видео", "Video")))
        quality = [
            (t("Авто (подстраивается под видеокарту)", "Auto (adapts to your GPU)"), "auto"),
            (t("Высокое", "High"), "high"),
            (t("Среднее", "Medium"), "medium"),
            (t("Низкое (слабые видеокарты)", "Low (older GPUs)"), "low"),
        ]
        lay.addWidget(
            W.field(
                t("Качество эффектов", "Effect quality"),
                W.combo(quality, s.quality, lambda v: self._set("quality", v, restart=True)),
            )
        )
        lay.addWidget(
            W.field(
                t("Разрешение виртуальной камеры", "Virtual camera resolution"),
                W.combo(
                    OUTPUT_SIZES, tuple(s.output_size), lambda v: self._set("output_size", v, restart=True)
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Виртуальная камера «GestureCam»", "“GestureCam” virtual camera"),
                s.virtual_camera,
                lambda v: self._set("virtual_camera", v, restart=True),
            )
        )
        lay.addWidget(
            W.field(
                t("Чувствительность жестов", "Gesture sensitivity"),
                W.Slider(
                    2,
                    12,
                    s.hold_frames,
                    lambda v: self._set("hold_frames", round(v), restart=True),
                    step=1,
                    fmt=lambda v: f"{v / 30:.2f} {t('с', 's')}",
                ),
                t(
                    "Сколько держать жест, прежде чем он сработает.",
                    "How long to hold a gesture before it fires.",
                ),
            )
        )
        lay.addWidget(
            W.field(
                t("Center Stage: максимальное приближение", "Center Stage: maximum zoom"),
                W.Slider(
                    1.0,
                    3.0,
                    s.max_zoom,
                    lambda v: self._set("max_zoom", v, restart=True),
                    step=0.1,
                    fmt=lambda v: f"×{v:.1f}",
                ),
            )
        )
        lay.addWidget(
            W.field(
                t("Свечение эффектов", "Effect glow"),
                W.Slider(0.0, 2.0, s.bloom, lambda v: self._set("bloom", v), fmt=lambda v: f"{v * 100:.0f}%"),
            )
        )

        # ---------------------------------------------------------------------------------- audio
        a = core.audio.settings
        lay.addWidget(W.section(t("Микрофон", "Microphone")))
        mics: list[tuple[str, object]] = [(t("Системный по умолчанию", "System default"), None)]
        mics += list(list_inputs())
        lay.addWidget(
            W.field(
                t("Микрофон", "Microphone"),
                W.combo(mics, a.mic_device, lambda v: core.configure_audio(mic_device=v)),
            )
        )
        lay.addWidget(
            W.switch(
                t("Выводить в «GestureCam Mic» (для звонков)", "Send to “GestureCam Mic” (calls)"),
                a.to_call,
                lambda v: core.configure_audio(to_call=v),
                t(
                    "В Discord, Zoom, Telegram выбери микрофон «GestureCam Mic».",
                    "Pick “GestureCam Mic” as the microphone in Discord, Zoom, Telegram.",
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Слышать звуки саундпада самому", "Hear soundpad sounds yourself"),
                a.monitor,
                lambda v: core.configure_audio(monitor=v),
            )
        )
        lay.addWidget(
            W.field(
                t("Громкость микрофона", "Microphone level"),
                W.Slider(
                    0.0,
                    3.0,
                    a.mic_gain,
                    lambda v: core.configure_audio(mic_gain=v),
                    fmt=lambda v: f"{v * 100:.0f}%",
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Шумоподавление", "Noise suppression"),
                a.denoise,
                lambda v: core.configure_audio(denoise=v),
                t(
                    "Убирает шум только из голоса, звуки саундпада не глушит.",
                    "Cleans your voice only; soundpad sounds are not affected.",
                ),
            )
        )
        lay.addWidget(
            W.field(
                t("Сила шумоподавления", "Suppression strength"),
                W.Slider(
                    0.0,
                    1.0,
                    a.denoise_strength,
                    lambda v: core.configure_audio(denoise_strength=v),
                    fmt=lambda v: f"{v * 100:.0f}%",
                ),
            )
        )
        self.audio_status = W.label("", "muted", wrap=True)
        lay.addWidget(self.audio_status)

        # ---------------------------------------------------------------------------------- app
        lay.addWidget(W.section(t("Приложение", "App")))
        lay.addWidget(
            W.field(
                t("Язык (после перезапуска)", "Language (after restart)"),
                W.combo(
                    list(((v, k) for k, v in LANGUAGES.items())),
                    language(),
                    lambda v: self._set("language", v),
                ),
            )
        )
        lay.addWidget(
            W.switch(
                t("Запускать вместе с системой", "Start with the system"), s.autostart, self._set_autostart
            )
        )
        lay.addWidget(
            W.switch(
                t("Запускаться свёрнутым в трей", "Start minimised to the tray"),
                s.start_minimized,
                lambda v: self._set("start_minimized", v),
            )
        )

        # ---------------------------------------------------------------------------------- api
        lay.addWidget(W.section("API"))
        lay.addWidget(
            W.switch(
                t("Локальный API (Stream Deck, боты, скрипты)", "Local API (Stream Deck, bots, scripts)"),
                s.api.enabled,
                self._set_api_enabled,
                t(
                    "Только с этого компьютера. Применится после перезапуска.",
                    "This computer only. Applies after restart.",
                ),
            )
        )
        port = QSpinBox()
        port.setRange(1024, 65535)
        port.setValue(s.api.port)
        port.valueChanged.connect(self._set_api_port)
        lay.addWidget(W.field(t("Порт", "Port"), port))
        self.token = QLineEdit(s.api.token)
        self.token.setReadOnly(True)
        self.token.setEchoMode(QLineEdit.EchoMode.Password)
        show = W.button(
            "👁",
            lambda: self.token.setEchoMode(
                QLineEdit.EchoMode.Normal
                if self.token.echoMode() == QLineEdit.EchoMode.Password
                else QLineEdit.EchoMode.Password
            ),
        )
        copy = W.button(t("Копировать", "Copy"), lambda: QGuiApplication.clipboard().setText(s.api.token))
        new = W.button(t("Новый", "New"), self._new_token)
        lay.addWidget(W.field(t("Токен", "Token"), W.row(self.token, show, copy, new)))

        # ---------------------------------------------------------------------------------- packs
        lay.addWidget(W.section(t("Паки контента", "Content packs")))
        self.packs = QListWidget()
        self.packs.setMinimumHeight(120)
        self.packs.itemChanged.connect(self._pack_toggled)
        lay.addWidget(self.packs)
        lay.addWidget(
            W.row(
                W.label(
                    t("Изменения паков применятся после перезапуска.", "Pack changes apply after restart."),
                    "muted",
                    wrap=True,
                ),
                W.button(t("Установить пак…", "Install pack…"), self._install_pack),
            )
        )
        self._fill_packs()
        lay.addStretch(1)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(W.scroll(content))
        self._status_timer = QTimer(self, interval=1500)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start()
        self._refresh_status()

    # ------------------------------------------------------------------------------------------ handlers

    def _set(self, key: str, value: object, restart: bool = False) -> None:
        setattr(self.core.settings, key, value)
        self.core.save()
        if restart:
            self.core.restart()
        else:
            self.core.pipeline.settings_changed()

    def _set_camera(self, source: object) -> None:
        self._set("camera", str(source), restart=True)
        self.core.settings.camera_controls = {}  # controls belong to the previous camera
        self.core.save()
        self.camera_controls.reload()

    def _set_mode(self, mode: object) -> None:
        assert isinstance(mode, tuple)
        self.core.settings.capture_size, self.core.settings.fps = mode
        self.core.save()
        self.core.restart()

    def _set_mirror(self, value: bool) -> None:
        self._set("mirror_preview", value)
        self.core.emit("mirror", {"mirror": value})

    def _set_autostart(self, value: bool) -> None:
        try:
            autostart.set_enabled(value, minimized=self.core.settings.start_minimized)
        except OSError as e:
            QMessageBox.warning(self, "GestureCam", str(e))
            return
        self._set("autostart", value)

    def _set_api_enabled(self, value: bool) -> None:
        self.core.settings.api.enabled = value
        self.core.save()

    def _set_api_port(self, value: int) -> None:
        self.core.settings.api.port = value
        self.core.save()

    def _new_token(self) -> None:
        self.core.settings.api.token = secrets.token_urlsafe(24)
        self.token.setText(self.core.settings.api.token)
        self.core.save()

    def _fill_packs(self) -> None:
        self.packs.blockSignals(True)
        self.packs.clear()
        lang = language()
        for pack in self.core.packs.packs.values():
            item = QListWidgetItem(
                f"{pack.title(lang)}  ·  v{pack.version}" + (f"  ·  {pack.author}" if pack.author else "")
            )
            item.setData(Qt.ItemDataRole.UserRole, pack.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Unchecked
                if pack.id in self.core.settings.disabled_packs
                else Qt.CheckState.Checked
            )
            self.packs.addItem(item)
        for name, error in self.core.packs.errors.items():
            item = QListWidgetItem(f"⚠ {name}: {error}")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.packs.addItem(item)
        self.packs.blockSignals(False)

    def _pack_toggled(self, item: QListWidgetItem) -> None:
        pack_id = item.data(Qt.ItemDataRole.UserRole)
        disabled = self.core.settings.disabled_packs
        if item.checkState() == Qt.CheckState.Checked:
            if pack_id in disabled:
                disabled.remove(pack_id)
        elif pack_id not in disabled:
            disabled.append(pack_id)
        self.core.save()

    def _install_pack(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, t("Пак GestureCam", "GestureCam pack"), str(Path.home()), "GestureCam pack (*.gcpack *.zip)"
        )
        if not path:
            return
        try:
            pack = self.core.packs.install(Path(path))
        except (PackError, OSError, ValueError) as e:
            QMessageBox.warning(
                self, "GestureCam", t(f"Не удалось установить пак: {e}", f"Cannot install: {e}")
            )
            return
        if self.core.packs.has_code(pack):
            answer = QMessageBox.question(
                self,
                "GestureCam",
                t(
                    f"Пак «{pack.title('ru')}» содержит программный код. Он сможет делать на компьютере "
                    "всё то же, что и GestureCam. Доверять ему?",
                    f"“{pack.title('en')}” contains program code that can do anything GestureCam can. "
                    "Trust it?",
                ),
            )
            if answer == QMessageBox.StandardButton.Yes and pack.id not in self.core.settings.trusted_packs:
                self.core.settings.trusted_packs.append(pack.id)
        self.core.save()
        self.core.reload_packs()
        self._fill_packs()

    def _refresh_status(self) -> None:
        if not self.isVisible():
            return
        self.audio_status.setText(t("Звук: ", "Audio: ") + self.core.audio.status())
