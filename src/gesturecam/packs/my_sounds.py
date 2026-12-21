"""The user's own soundpad sounds, kept as an ordinary pack ("my") in the user packs folder.

Files are copied in, so the soundpad keeps working if the originals move. Being a normal pack means the sounds
show up everywhere sounds do (soundpad, gesture bindings, API) with no special cases.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
from pathlib import Path

from .loader import MANIFEST

PACK_ID = "my"
EXTENSIONS = (".wav", ".mp3", ".ogg", ".flac", ".opus")
MAX_BYTES = 30 * 1024 * 1024
MAX_SECONDS = 120.0


class SoundError(Exception):
    pass


class MySounds:
    def __init__(self, user_packs_dir: Path) -> None:
        self.dir = user_packs_dir / PACK_ID

    # ------------------------------------------------------------------------------------------ manifest

    def _read(self) -> dict:
        try:
            return json.loads((self.dir / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {
                "format": 1,
                "id": PACK_ID,
                "version": "1.0.0",
                "name": {"ru": "Мои звуки", "uk": "Мої звуки", "en": "My sounds", "pl": "Moje dźwięki"},
                "author": "",
                "sounds": [],
            }

    def _write(self, data: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f"{MANIFEST}.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.dir / MANIFEST)

    # ------------------------------------------------------------------------------------------ actions

    def add(self, source: Path, name: str | None = None, icon: str = "🎵") -> str:
        """Copy an audio file into the pack; returns the full sound id ("my.<id>")."""
        if source.suffix.lower() not in EXTENSIONS:
            raise SoundError(f"unsupported format {source.suffix or '(none)'}; use {', '.join(EXTENSIONS)}")
        if source.stat().st_size > MAX_BYTES:
            raise SoundError(f"file is larger than {MAX_BYTES // (1024 * 1024)} MB")
        _check_audio(source)

        data = self._read()
        sound_id = _slug(source.stem) + "_" + uuid.uuid4().hex[:6]
        target = self.dir / "sounds" / f"{sound_id}{source.suffix.lower()}"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        title = (name or source.stem).strip()[:40] or sound_id
        data["sounds"].append(
            {
                "id": sound_id,
                "file": f"sounds/{target.name}",
                "icon": icon,
                "name": {"ru": title, "en": title},
            }
        )
        self._write(data)
        return f"{PACK_ID}.{sound_id}"

    def update(self, full_id: str, name: str | None = None, icon: str | None = None) -> None:
        data = self._read()
        item = self._find(data, full_id)
        if name is not None and name.strip():
            item["name"] = {"ru": name.strip()[:40], "en": name.strip()[:40]}
        if icon is not None and icon.strip():
            item["icon"] = icon.strip()
        self._write(data)

    def remove(self, full_id: str) -> None:
        data = self._read()
        item = self._find(data, full_id)
        data["sounds"].remove(item)
        (self.dir / item["file"]).unlink(missing_ok=True)
        self._write(data)

    @staticmethod
    def owns(full_id: str) -> bool:
        return full_id.startswith(f"{PACK_ID}.")

    @staticmethod
    def _find(data: dict, full_id: str) -> dict:
        local = full_id.removeprefix(f"{PACK_ID}.")
        for item in data["sounds"]:
            if item["id"] == local:
                return item
        raise SoundError(f"no such sound: {full_id}")


def _slug(text: str) -> str:
    slug = re.sub(r"\W+", "_", text.lower(), flags=re.ASCII).strip("_")
    return (slug or "sound")[:24]


def _check_audio(path: Path) -> None:
    import soundfile as sf

    try:
        info = sf.info(str(path))
    except Exception as e:  # libsndfile raises its own error types
        raise SoundError(f"cannot read audio: {e}") from e
    if info.frames <= 0:
        raise SoundError("the file has no audio")
    if info.duration > MAX_SECONDS:
        raise SoundError(f"sound is longer than {MAX_SECONDS:.0f} s")
