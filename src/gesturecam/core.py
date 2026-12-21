"""The application without a UI: settings, packs, audio and the video pipeline, plus an event bus.

The Qt window, the tray and the local API all talk to one ``Core``; nothing else owns state.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import config
from .audio.engine import AudioEngine
from .packs.loader import Binding, PackManager
from .packs.my_sounds import MySounds
from .pipeline import Pipeline, resolve_bindings
from .resources import builtin_packs_dir

log = logging.getLogger(__name__)

Listener = Callable[[str, dict[str, Any]], None]


class Core:
    def __init__(self, settings: config.Settings | None = None, settings_path: Path | None = None) -> None:
        self.settings_path = settings_path
        self.settings = settings or config.load(settings_path)
        data = config.data_dir()
        self.models_dir = data / "models"
        self.packs = PackManager(builtin_packs_dir(), data / "packs")
        self.my_sounds = MySounds(data / "packs")
        self.reload_packs()
        self.audio = AudioEngine(self.settings.audio)
        self.pipeline = Pipeline(self.settings, self.packs, self.models_dir, self.audio.play)
        self.pipeline.on_gesture = lambda g: self.emit("gesture", {"gesture": g})
        self._listeners: list[Listener] = []
        self._lock = threading.Lock()

    # ------------------------------------------------------------------------------------------ events

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return unsubscribe

    def emit(self, event: str, data: dict[str, Any] | None = None) -> None:
        """Listeners run on the emitting thread; UI code must hop to its own thread."""
        with self._lock:
            listeners = list(self._listeners)
        for listener in listeners:
            try:
                listener(event, data or {})
            except Exception:
                log.exception("event listener failed for %s", event)

    # ------------------------------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        if self.settings.audio.to_call or self.settings.audio.monitor:
            self.audio.start()
        self.pipeline.start()
        self.emit("started")

    def stop(self) -> None:
        self.pipeline.stop()
        self.audio.stop()
        self.emit("stopped")

    def restart(self) -> None:
        """Apply settings that need the camera or the virtual devices reopened."""
        was_running = self.pipeline.running
        self.pipeline.stop()
        if was_running:
            self.pipeline.start()
        self.emit("restarted")

    def configure_audio(self, **changes: Any) -> None:
        self.audio.configure(**changes)
        wanted = self.audio.settings.to_call or self.audio.settings.monitor
        if wanted and not self.audio.running and self.pipeline.running:
            self.audio.start()
        elif not wanted and self.audio.running:
            self.audio.stop()
        self.save()
        self.emit("audio")

    def save(self) -> None:
        self.settings.audio = self.audio.settings
        config.save(self.settings, self.settings_path)

    # ------------------------------------------------------------------------------------------ actions

    def reload_packs(self) -> None:
        self.packs.load(self.settings.disabled_packs, self.settings.trusted_packs)

    def switch_profile(self, profile_id: str) -> None:
        if profile_id not in self.settings.profiles:
            raise KeyError(profile_id)
        self.settings.active_profile = profile_id
        self.pipeline.settings_changed()
        self.save()
        self.emit("profile", {"profile": profile_id})

    def update_profile(self, **changes: Any) -> None:
        """Change switches of the active profile (``center_stage=True`` …)."""
        profile = self.settings.profile
        for key, value in changes.items():
            if not hasattr(profile, key) or key in ("name", "bindings"):
                raise KeyError(key)
            setattr(profile, key, value)
        self.pipeline.settings_changed()
        self.save()
        self.emit("profile_changed", {"profile": self.settings.active_profile, **changes})

    def trigger(self, effect_id: str, params: dict[str, Any] | None = None) -> None:
        if self.packs.effects.get(effect_id) is None:
            raise KeyError(effect_id)
        self.pipeline.trigger(effect_id, params)
        self.emit("effect", {"effect": effect_id})

    def play(self, sound_id: str) -> None:
        if sound_id not in self.packs.sounds:
            raise KeyError(sound_id)
        self.pipeline.sound(sound_id)
        self.emit("sound", {"sound": sound_id})

    def add_sound(self, path: Path, name: str | None = None, icon: str = "🎵") -> str:
        sound_id = self.my_sounds.add(path, name, icon)
        self.reload_packs()
        self.emit("sounds", {"added": sound_id})
        return sound_id

    def update_sound(self, sound_id: str, name: str | None = None, icon: str | None = None) -> None:
        self.my_sounds.update(sound_id, name, icon)
        self.reload_packs()
        self.emit("sounds", {"updated": sound_id})

    def remove_sound(self, sound_id: str) -> None:
        self.my_sounds.remove(sound_id)
        for profile in self.settings.profiles.values():  # drop the sound from gesture bindings
            for gesture, binding in list((profile.bindings or {}).items()):
                if binding.sound == sound_id:
                    profile.bindings[gesture] = replace(binding, sound=None)  # type: ignore[index]
        self.save()
        self.reload_packs()
        self.emit("sounds", {"removed": sound_id})

    def bindings(self) -> dict[str, Binding]:
        return resolve_bindings(self.settings.profile, self.packs)

    def fire(self, gesture: str) -> None:
        self.pipeline.fire(gesture)

    def status(self) -> dict[str, Any]:
        s = self.pipeline.stats
        return {
            "running": self.pipeline.running,
            "error": self.pipeline.error,
            "profile": self.settings.active_profile,
            "fps": round(s.fps, 1),
            "camera_fps": round(s.camera_fps, 1),
            "render_ms": round(s.render_ms, 2),
            "analysis_ms": round(s.analysis_ms, 2),
            "quality": s.quality,
            "camera": s.camera,
            "virtual_camera": s.virtual_camera,
            "audio": self.audio.status(),
        }
