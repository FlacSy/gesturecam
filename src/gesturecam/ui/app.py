"""Entry point of the desktop app: single instance, model download, tray, main window, local API."""

from __future__ import annotations

import getpass
import logging
import sys
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QProgressDialog, QSystemTrayIcon

from .. import __version__
from ..core import Core
from ..resources import asset
from ..vision import models
from . import style
from .bridge import Bridge
from .i18n import language, set_language, t
from .main_window import MainWindow

log = logging.getLogger(__name__)


def _instance_name() -> str:
    return f"gesturecam-{getpass.getuser()}"


def _notify_running_instance() -> bool:
    """True if another GestureCam is running; it is asked to show its window."""
    socket = QLocalSocket()
    socket.connectToServer(_instance_name())
    if not socket.waitForConnected(300):
        return False
    socket.write(b"show")
    socket.waitForBytesWritten(300)
    socket.disconnectFromServer()
    return True


class _Download(QObject):
    progress = Signal(float)
    finished = Signal(str)  # error message, "" on success

    def run(self, core: Core) -> None:
        def work() -> None:
            try:
                models.download(core.models_dir, progress=self.progress.emit)
                self.finished.emit("")
            except Exception as e:
                self.finished.emit(str(e))

        threading.Thread(target=work, name="models", daemon=True).start()


class Tray(QSystemTrayIcon):
    def __init__(self, core: Core, window: MainWindow) -> None:
        super().__init__(QIcon(str(asset("icon.png"))))
        self.core, self.window = core, window
        self.setToolTip("GestureCam")
        menu = QMenu()
        menu.addAction(t("Открыть", "Open"), self.show_window)
        menu.addSeparator()
        self.profiles = QActionGroup(menu)
        profiles = menu.addMenu(t("Профиль", "Profile"))
        self.profile_actions: dict[str, QAction] = {}
        for pid, profile in core.settings.profiles.items():
            action = profiles.addAction(f"{profile.icon}  {profile.title(language())}")
            action.setCheckable(True)
            action.triggered.connect(lambda _=False, p=pid: core.switch_profile(p))
            self.profiles.addAction(action)
            self.profile_actions[pid] = action
        self.reactions = menu.addAction(t("Реакции на жесты", "Gesture reactions"))
        self.reactions.setCheckable(True)
        self.reactions.triggered.connect(lambda v: core.update_profile(reactions=v))
        self.center_stage = menu.addAction("Center Stage")
        self.center_stage.setCheckable(True)
        self.center_stage.triggered.connect(lambda v: core.update_profile(center_stage=v))
        menu.addSeparator()
        self.power = menu.addAction("", self.toggle_power)
        menu.addSeparator()
        menu.addAction(t("Выход", "Quit"), QApplication.quit)
        menu.aboutToShow.connect(self.sync)
        self.setContextMenu(menu)
        self._menu = menu
        self.activated.connect(self._activated)
        window.hidden_to_tray.connect(self._hint_once)
        self._hinted = False
        self.sync()

    def sync(self) -> None:
        s = self.core.settings
        if action := self.profile_actions.get(s.active_profile):
            action.setChecked(True)
        self.reactions.setChecked(s.profile.reactions)
        self.center_stage.setChecked(s.profile.center_stage)
        running = self.core.pipeline.running
        self.power.setText(
            t("Выключить камеру", "Turn camera off") if running else t("Включить камеру", "Turn camera on")
        )

    def toggle_power(self) -> None:
        if self.core.pipeline.running:
            self.core.stop()
        else:
            self.core.start()

    def show_window(self) -> None:
        self.window.show()
        self.window.setWindowState(self.window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.window.raise_()
        self.window.activateWindow()

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.window.isVisible():
                self.window.hide()
            else:
                self.show_window()

    def _hint_once(self) -> None:
        if not self._hinted:
            self._hinted = True
            self.showMessage(
                "GestureCam",
                t(
                    "Работает в трее. Выход — через меню значка.",
                    "Still running in the tray. Quit from the icon menu.",
                ),
            )


def run(minimized: bool = False) -> int:
    QApplication.setApplicationName("GestureCam")
    QApplication.setApplicationVersion(__version__)
    QApplication.setDesktopFileName("gesturecam")
    app = QApplication(sys.argv)
    if _notify_running_instance():
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(_instance_name())  # stale socket after a crash
    server.listen(_instance_name())

    app.setStyleSheet(style.QSS)
    app.setWindowIcon(QIcon(str(asset("icon.png"))))
    core = Core()
    set_language(core.settings.language)
    bridge = Bridge(core)
    window = MainWindow(core, bridge)

    api = None
    if core.settings.api.enabled:
        from ..api.server import ApiServer

        api = ApiServer(core)
        api.start()

    tray: Tray | None = None
    if QSystemTrayIcon.isSystemTrayAvailable():
        tray = Tray(core, window)
        tray.show()
        core.subscribe(
            lambda name, _data: QTimer.singleShot(0, tray.sync) if name.startswith("profile") else None
        )
    else:
        window.keep_in_tray = False  # nowhere to hide: closing the window quits

    def show_window() -> None:
        if tray:
            tray.show_window()
        else:
            window.show()

    def on_connection() -> None:
        socket = server.nextPendingConnection()
        if socket:
            socket.waitForReadyRead(200)
            show_window()
            socket.deleteLater()

    server.newConnection.connect(on_connection)

    if not (minimized or core.settings.start_minimized) or tray is None:
        window.show()

    def start() -> None:
        core.start()
        if not core.settings.first_run_done:
            core.settings.first_run_done = True
            core.save()

    if models.missing(core.models_dir):
        dialog = QProgressDialog(
            t("Скачиваю модели распознавания (~10 МБ)…", "Downloading vision models (~10 MB)…"),
            "",
            0,
            100,
            window,
        )
        dialog.setWindowTitle("GestureCam")
        dialog.setCancelButton(None)
        dialog.setMinimumDuration(0)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        download = _Download()
        download.progress.connect(lambda p: dialog.setValue(int(p * 100)))

        def done(error: str) -> None:
            dialog.close()
            if error:
                QMessageBox.critical(
                    window,
                    "GestureCam",
                    t(
                        f"Не удалось скачать модели: {error}\nПроверь интернет и перезапусти приложение.",
                        f"Could not download the models: {error}\nCheck your connection and restart the app.",
                    ),
                )
                return
            start()

        download.finished.connect(done)
        dialog.show()
        download.run(core)
        window._download = download  # type: ignore[attr-defined]  # keep it alive
    else:
        QTimer.singleShot(0, start)

    def shutdown() -> None:
        window.keep_in_tray = False
        core.stop()
        core.save()
        if api:
            api.stop()
        server.close()

    app.aboutToQuit.connect(shutdown)
    app.setQuitOnLastWindowClosed(tray is None)
    return app.exec()
