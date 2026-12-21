"""Hardware camera controls (exposure, gamma, focus…) through ``v4l2-ctl`` on Linux.

Values chosen in the app are stored per camera and re-applied whenever the camera opens, because the driver
forgets them on replug or reboot. On other platforms the list is empty.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

log = logging.getLogger(__name__)

_LINE = re.compile(r"^\s*(\w+)\s+0x[0-9a-f]+\s+\((\w+)\)\s*:\s*(.*)$")
_MENU_ITEM = re.compile(r"^\s+(\d+):\s+(.+)$")
_KV = re.compile(r"(\w+)=(-?\d+)")

# auto controls that must be applied before (and override) the manual ones next to them
_FIRST = ("auto_exposure", "white_balance_automatic", "focus_automatic_continuous", "exposure_auto")


@dataclass
class Control:
    name: str
    kind: str  # "int" | "bool" | "menu"
    minimum: int = 0
    maximum: int = 1
    step: int = 1
    default: int = 0
    value: int = 0
    inactive: bool = False
    menu: dict[int, str] = field(default_factory=dict)


def device_path(source: str) -> str | None:
    if source.startswith("/dev/video"):
        return source
    if source.isdigit():
        return f"/dev/video{source}"
    return None


def available() -> bool:
    return sys.platform.startswith("linux") and shutil.which("v4l2-ctl") is not None


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["v4l2-ctl", *args], capture_output=True, text=True, timeout=5)


def parse(text: str) -> list[Control]:
    controls: list[Control] = []
    for line in text.splitlines():
        if m := _LINE.match(line):
            name, kind, rest = m.groups()
            if kind not in ("int", "bool", "menu"):
                continue
            values = {k: int(v) for k, v in _KV.findall(rest)}
            controls.append(
                Control(
                    name=name,
                    kind=kind,
                    minimum=values.get("min", 0),
                    maximum=values.get("max", 1),
                    step=values.get("step", 1) or 1,
                    default=values.get("default", 0),
                    value=values.get("value", 0),
                    inactive="inactive" in rest,
                )
            )
        elif controls and controls[-1].kind == "menu" and (m := _MENU_ITEM.match(line)):
            controls[-1].menu[int(m.group(1))] = m.group(2).strip()
    return controls


def list_controls(source: str) -> list[Control]:
    device = device_path(source)
    if device is None or not available():
        return []
    result = _run("-d", device, "--list-ctrls-menus")
    if result.returncode != 0:
        log.warning("v4l2-ctl: %s", result.stderr.strip())
        return []
    return parse(result.stdout)


def apply(source: str, values: dict[str, int]) -> list[str]:
    """Set controls; returns the names that the driver refused."""
    device = device_path(source)
    if device is None or not available() or not values:
        return []
    ordered = sorted(values.items(), key=lambda kv: kv[0] not in _FIRST)
    failed = []
    for name, value in ordered:
        if _run("-d", device, "-c", f"{name}={int(value)}").returncode != 0:
            failed.append(name)
    if failed:
        log.warning("camera refused %s", ", ".join(failed))
    return failed
