"""Start with the system: an XDG autostart entry on Linux, the HKCU Run key on Windows."""

from __future__ import annotations

import contextlib
import os
import shlex
import sys
from pathlib import Path

APP_ID = "gesturecam"


def command(minimized: bool) -> list[str]:
    args = [sys.executable, "-m", "gesturecam"]
    return [*args, "--minimized"] if minimized else args


def _desktop_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "autostart" / f"{APP_ID}.desktop"


def is_enabled() -> bool:
    if sys.platform.startswith("win"):
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
            ) as key:
                winreg.QueryValueEx(key, "GestureCam")
                return True
        except OSError:
            return False
    return _desktop_file().exists()


def set_enabled(enabled: bool, minimized: bool = True) -> None:
    if sys.platform.startswith("win"):
        import subprocess
        import winreg

        path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(
                    key, "GestureCam", 0, winreg.REG_SZ, subprocess.list2cmdline(command(minimized))
                )
            else:
                with contextlib.suppress(FileNotFoundError):
                    winreg.DeleteValue(key, "GestureCam")
        return
    entry = _desktop_file()
    if not enabled:
        entry.unlink(missing_ok=True)
        return
    from ..resources import asset

    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=GestureCam\n"
        f"Exec={shlex.join(command(minimized))}\n"
        f"Icon={asset('icon.png')}\n"
        "X-GNOME-Autostart-enabled=true\n"
        "Terminal=false\n",
        encoding="utf-8",
    )
