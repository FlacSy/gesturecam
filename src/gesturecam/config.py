"""User settings and profiles, stored as JSON in the platform config directory.

Loading is forgiving: unknown keys are ignored and missing ones get defaults, so old and new versions of the
app can share a settings file. ``VERSION`` bumps go with a step in ``_migrate``.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import sys
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from .audio.engine import AudioSettings
from .packs.loader import Binding

log = logging.getLogger(__name__)
VERSION = 1


def config_dir() -> Path:
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", Path.home())) / "GestureCam"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "gesturecam"


def data_dir() -> Path:
    if sys.platform.startswith("win"):
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "GestureCam"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "gesturecam"


@dataclass
class Profile:
    """A set of switches + gesture bindings you can flip between (work call, stream, friends)."""

    name: dict[str, str]
    icon: str = "🙂"
    reactions: bool = True  # gestures trigger effects/sounds
    sounds: bool = True  # gesture bindings may play sounds
    background: str = "camera"  # camera | blur | image
    background_image: str = ""
    center_stage: bool = False
    effects_behind: bool = True
    bindings: dict[str, Binding] | None = None  # None: use the defaults suggested by packs

    def title(self, lang: str = "ru") -> str:
        return self.name.get(lang) or self.name.get("en") or "?"


def default_profiles() -> dict[str, Profile]:
    return {
        "work": Profile(
            {"ru": "Работа", "uk": "Робота", "en": "Work", "pl": "Praca"},
            "💼",
            reactions=False,
            sounds=False,
            background="blur",
            center_stage=True,
        ),
        "friends": Profile(
            {"ru": "С друзьями", "uk": "З друзями", "en": "Friends", "pl": "Ze znajomymi"}, "🎉"
        ),
        "stream": Profile(
            {"ru": "Стрим", "uk": "Стрім", "en": "Stream", "pl": "Stream"}, "🎮", center_stage=True
        ),
    }


@dataclass
class ApiSettings:
    enabled: bool = True
    port: int = 8642
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))


@dataclass
class Settings:
    version: int = VERSION
    language: str = "ru"
    camera: str = ""  # source: /dev/videoN, DirectShow index or URL ("" = first found)
    camera_controls: dict[str, int] = field(default_factory=dict)  # V4L2 controls re-applied on open (Linux)
    capture_size: tuple[int, int] = (1920, 1080)
    output_size: tuple[int, int] = (1280, 720)
    fps: int = 30
    quality: str = "auto"  # auto | low | medium | high
    virtual_camera: bool = True
    mirror_preview: bool = True
    hold_frames: int = 5  # gesture sensitivity
    max_zoom: float = 2.0
    bloom: float = 1.0
    auto_brightness: bool = True  # lift dark frames in software
    brightness: float = 1.0  # manual gain on top
    video_denoise: float = 0.6  # temporal noise reduction of the camera image, 0..1
    autostart: bool = False
    active_profile: str = "friends"
    profiles: dict[str, Profile] = field(default_factory=default_profiles)
    audio: AudioSettings = field(default_factory=AudioSettings)
    api: ApiSettings = field(default_factory=ApiSettings)
    disabled_packs: list[str] = field(default_factory=list)
    trusted_packs: list[str] = field(default_factory=list)
    start_minimized: bool = False
    first_run_done: bool = False

    @property
    def profile(self) -> Profile:
        return self.profiles.get(self.active_profile) or next(iter(self.profiles.values()))


# ---------------------------------------------------------------------------------------- (de)serialisation


def _to_json(obj: Any) -> Any:
    if isinstance(obj, Binding):
        return obj.to_json()
    if hasattr(obj, "__dataclass_fields__"):
        return {f.name: _to_json(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, dict):
        return {k: _to_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json(v) for v in obj]
    return obj


def _fill(cls, data: dict[str, Any]):
    """Build a dataclass from JSON, ignoring unknown keys (missing ones keep their defaults)."""
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in data.items() if k in names})


def _profile(data: dict[str, Any]) -> Profile:
    p = _fill(Profile, {"name": {"en": "Profile"}, **data})
    if isinstance(p.bindings, dict):
        p.bindings = {g: Binding.from_json(b) for g, b in p.bindings.items()}
    return p


def _migrate(data: dict[str, Any]) -> dict[str, Any]:
    version = int(data.get("version", 0))
    # future: if version < 2: ...
    data["version"] = max(version, VERSION)
    return data


def from_json(data: dict[str, Any]) -> Settings:
    data = _migrate(dict(data))
    s = _fill(Settings, {k: v for k, v in data.items() if k not in ("profiles", "audio", "api")})
    s.capture_size = tuple(s.capture_size)  # JSON has lists
    s.output_size = tuple(s.output_size)
    if isinstance(data.get("audio"), dict):
        s.audio = _fill(AudioSettings, data["audio"])
    if isinstance(data.get("api"), dict):
        s.api = _fill(ApiSettings, data["api"])
    if isinstance(data.get("profiles"), dict) and data["profiles"]:
        s.profiles = {k: _profile(v) for k, v in data["profiles"].items() if isinstance(v, dict)}
    return s


def load(path: Path | None = None) -> Settings:
    """Read the settings file.

    A missing, broken or pre-release file is replaced by defaults, written straight away so that every process
    (app, CLI) agrees on generated values such as the API token.
    """
    path = path or config_dir() / "settings.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "version" not in data:
            raise ValueError("not a GestureCam settings file (or one from a pre-release build)")
        return from_json(data)
    except FileNotFoundError:
        pass
    except (OSError, ValueError, TypeError) as e:
        log.warning("settings file %s set aside: %s", path, e)
        path.replace(path.with_suffix(".old.json"))
    settings = Settings()
    try:
        save(settings, path)
    except OSError as e:
        log.warning("cannot write %s: %s", path, e)
    return settings


def save(settings: Settings, path: Path | None = None) -> None:
    path = path or config_dir() / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_to_json(settings), ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
