"""Command line: start the app (GUI or headless) or control a running instance through the local API."""

from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
import urllib.error
import urllib.request
from typing import Any

from . import __version__, config


def _call(method: str, route: str, body: dict[str, Any] | None = None) -> Any:
    settings = config.load()
    request = urllib.request.Request(
        f"http://127.0.0.1:{settings.api.port}/api/v1/{route}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {settings.api.token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read() or b"null")
    except urllib.error.HTTPError as e:
        detail = json.loads(e.read() or b"{}").get("error", e.reason)
        sys.exit(f"error: {detail}")
    except urllib.error.URLError:
        sys.exit("GestureCam is not running (or its API is turned off in Settings).")


def _params(pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep:
            sys.exit(f"--param expects key=value, got {pair!r}")
        try:
            out[key] = json.loads(value)
        except json.JSONDecodeError:
            out[key] = value
    return out


def _run_headless() -> int:
    from .api.server import ApiServer
    from .core import Core
    from .vision import models

    core = Core()
    if missing := models.missing(core.models_dir):
        print(f"downloading {len(missing)} model(s)…")
        models.download(core.models_dir)
    api = ApiServer(core) if core.settings.api.enabled else None
    if api:
        api.start()
    core.start()
    done = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: done.set())
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    print("GestureCam is running headless, Ctrl+C to stop.", flush=True)
    failed = False
    while not done.wait(2):
        if not core.pipeline.running:
            print(f"stopped: {core.pipeline.error}", file=sys.stderr)
            failed = True  # non-zero exit lets the systemd service restart us (camera unplugged, …)
            break
    core.stop()
    if api:
        api.stop()
    return 1 if failed else 0


def _camera(pairs: list[str]) -> None:
    """Show or change saved V4L2 controls; changes apply right away and on every start."""
    from .vision import controls

    settings = config.load()
    if not pairs:
        saved = ", ".join(f"{k}={v}" for k, v in settings.camera_controls.items()) or "none"
        print(f"saved controls: {saved}")
        print("example: gesturecam camera auto_exposure=1 exposure_time_absolute=300 gamma=220")
        print("         gesturecam camera reset")
        return
    if pairs == ["reset"]:
        settings.camera_controls = {}
    else:
        for pair in pairs:
            key, sep, value = pair.partition("=")
            if not sep or not value.lstrip("-").isdigit():
                sys.exit(f"expected control=number, got {pair!r}")
            settings.camera_controls.pop(key, None)  # re-insert so the new value keeps the given order
            settings.camera_controls[key] = int(value)
    config.save(settings)
    if pairs != ["reset"] and (refused := controls.apply(settings.camera or "0", settings.camera_controls)):
        print(f"saved, but the camera refused: {', '.join(refused)}", file=sys.stderr)


def _devices() -> None:
    from .vision.camera import list_cameras

    for cam in list_cameras():
        print(f"{cam.source}\t{cam.label}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="gesturecam", description="Gesture reactions for your webcam.")
    parser.add_argument("--version", action="version", version=f"GestureCam {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--minimized", action="store_true", help="start in the tray")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="run without a window (API and virtual camera only)")
    sub.add_parser("devices", help="list cameras")
    p = sub.add_parser(
        "camera", help="saved camera controls, e.g. `camera auto_exposure=1 gamma=220`, `camera reset`"
    )
    p.add_argument("controls", nargs="*")
    sub.add_parser("models", help="download the vision models")
    sub.add_parser("status", help="state of the running instance")
    p = sub.add_parser("trigger", help="play an effect, e.g. core.emoji --param emoji=🔥")
    p.add_argument("effect")
    p.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    p = sub.add_parser("fire", help="act as if a gesture was shown")
    p.add_argument("gesture")
    p = sub.add_parser("sound", help="play a sound, e.g. sounds.ding")
    p.add_argument("sound")
    p = sub.add_parser("profile", help="switch profile (work, friends, stream, …)")
    p.add_argument("profile")
    p = sub.add_parser(
        "set", help="switch of the active profile, e.g. `set center_stage on`, `set background blur`"
    )
    p.add_argument("key", choices=["reactions", "sounds", "center_stage", "effects_behind", "background"])
    p.add_argument("value")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    for noisy in ("matplotlib", "PIL", "asyncio"):  # third-party debug chatter
        logging.getLogger(noisy).setLevel(logging.WARNING)

    match args.command:
        case None:
            try:
                from .ui.app import run
            except ImportError as e:
                sys.exit(f"the window is not available ({e}); use `gesturecam run`")
            sys.exit(run(minimized=args.minimized))
        case "run":
            sys.exit(_run_headless())
        case "camera":
            _camera(args.controls)
        case "devices":
            _devices()
        case "models":
            from .vision import models

            models.download(config.data_dir() / "models")
        case "status":
            print(json.dumps(_call("GET", "status"), indent=2, ensure_ascii=False))
        case "trigger":
            _call("POST", "trigger", {"effect": args.effect, "params": _params(args.param)})
        case "fire":
            _call("POST", "fire", {"gesture": args.gesture})
        case "sound":
            _call("POST", "sound", {"sound": args.sound})
        case "profile":
            _call("POST", "profile", {"profile": args.profile})
        case "set":
            value: Any = args.value
            if args.key != "background":
                if value.lower() not in ("on", "off", "true", "false", "1", "0"):
                    sys.exit(f"{args.key} expects on or off")
                value = value.lower() in ("on", "true", "1")
            _call("POST", "toggles", {args.key: value})


if __name__ == "__main__":
    main()
