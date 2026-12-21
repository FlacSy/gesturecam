from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtWidgets import QApplication

from gesturecam import config


@pytest.fixture
def window(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    from gesturecam.core import Core
    from gesturecam.ui.bridge import Bridge
    from gesturecam.ui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    core = Core(config.Settings(), settings_path=tmp_path / "settings.json")
    w = MainWindow(core, Bridge(core))
    w.show()
    app.processEvents()
    yield w
    w.keep_in_tray = False
    w.close()


def test_profile_buttons_switch_profile(window):
    window.profile_buttons["work"].click()
    assert window.core.settings.active_profile == "work"
    assert not window.chips["reactions"].isChecked()  # the work profile has reactions off


def test_quick_switch_updates_profile(window):
    window.chips["center_stage"].click()
    assert window.core.settings.profile.center_stage is True


def test_editing_a_gesture_saves_a_binding(window):
    from gesturecam.ui.pages import GestureRow

    row = next(r for r in window.gestures.findChildren(GestureRow) if r.gesture.id == "ok")
    index = row.effect.findData("core.fireworks")
    row.effect.setCurrentIndex(index)
    binding = window.core.settings.profile.bindings["ok"]
    assert binding.effect == "core.fireworks"
    saved = config.load(window.core.settings_path)
    assert saved.profile.bindings["ok"].effect == "core.fireworks"


def test_frames_reach_the_preview(window):
    import numpy as np

    window.bridge._on_frame(np.zeros((720, 1280, 3), np.uint8))
    QApplication.processEvents()
    assert window.preview.image is not None and window.preview.image.width() == 1280
