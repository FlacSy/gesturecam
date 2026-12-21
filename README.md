# GestureCam

Gesture reactions for your webcam on Linux and Windows. Show 👍, ✌️ or a heart with your hands and
GestureCam plays an effect in your video: 3D balloons, fireworks, emoji, laser eyes. You can also play a sound
into your microphone. It works in any app that has a camera picker: Zoom, Meet, Discord, Telegram, OBS.

> Status: early development.

## Features

- **Reactions to 24 gestures.** Effects are rendered on the GPU with lighting and bloom. They can appear
  behind you, so your head and hands stay in front.
- **Sound effects.** Bind a sound to a gesture and it goes out through the virtual microphone.
  Built-in noise suppression (RNNoise) cleans your voice before the sounds are mixed in.
- **Center Stage.** Smooth automatic framing that follows your face, using the full camera resolution.
- **Background.** Blur or replace it.
- **Profiles.** Switch between "Work", "Friends" and "Stream" setups.
- **Content packs.** Effects, sounds and default bindings ship as packs, and you can install your own.
- **Local API.** HTTP and WebSocket on 127.0.0.1 for stream decks, bots and scripts.
- **Quality presets.** On older GPUs the quality steps down automatically.

## Install

### Linux (Ubuntu / Debian)

```bash
git clone https://github.com/FlacSy/gesturecam
cd gesturecam
./packaging/linux/install.sh
```

The script installs everything once:

- a Python environment and the `gesturecam` command;
- the `v4l2loopback` virtual camera "GestureCam", loaded now and on every boot (it is built from source if the
  distribution package does not support your kernel);
- an entry in the app menu.

To update later, run `git pull` and the script again. The virtual microphone ("GestureCam Mic") is created by the
app through PipeWire/PulseAudio.

### Windows

- Virtual camera: install [OBS Studio](https://obsproject.com) and press "Start Virtual Camera" once.
- Virtual microphone: install [VB-Cable](https://vb-audio.com/Cable/).
- Then `pip install -e .` in a Python 3.12 environment and run `gesturecam`.

## Usage

Start **GestureCam** from the app menu (or run `gesturecam`). The vision models download on first start. In your
call app, pick **GestureCam** as the camera and **GestureCam Mic** as the microphone. Closing the window keeps the
app running in the tray.

`gesturecam run` starts it without a window (API and virtual camera only).

Control a running instance from another terminal:

```bash
gesturecam status
gesturecam trigger core.hearts
gesturecam trigger core.emoji --param emoji=🔥
gesturecam fire thumbs_up       # act as if the gesture was shown
gesturecam sound sounds.airhorn
gesturecam profile work
gesturecam set center_stage on
gesturecam camera auto_exposure=1 exposure_time_absolute=300   # saved, re-applied on every start
```

## API

The API listens on `http://127.0.0.1:8642/api/v1`. Every request needs `Authorization: Bearer <token>`.
The token is stored in `~/.config/gesturecam/settings.json` (on Windows, `%APPDATA%\GestureCam`).

| Method | Route       | Body / result                                                  |
|--------|-------------|----------------------------------------------------------------|
| GET    | `/status`   | fps, quality, camera, errors                                   |
| GET    | `/effects`  | available effects and their parameters                         |
| GET    | `/gestures` | gestures with their current bindings                           |
| GET    | `/sounds`   | available sounds                                               |
| GET    | `/profiles` | profiles and the active one                                    |
| POST   | `/trigger`  | `{"effect": "core.emoji", "params": {"emoji": "🔥"}}`          |
| POST   | `/fire`     | `{"gesture": "thumbs_up"}`                                     |
| POST   | `/sound`    | `{"sound": "sounds.ding"}`                                     |
| POST   | `/profile`  | `{"profile": "work"}`                                          |
| POST   | `/toggles`  | `{"center_stage": true, "background": "blur"}`                 |
| WS     | `/events`   | stream of `{"event": "gesture", "data": {...}}` (use `?token=`) |

## Development

```bash
ruff check src tests && ruff format --check src tests
mypy src
pytest                          # GPU tests run on any OpenGL 3.3 driver, including llvmpipe
```

The project layout:

| Path                   | Contents                                                       |
|------------------------|----------------------------------------------------------------|
| `src/gesturecam/render`  | moderngl renderer and GLSL shaders                           |
| `src/gesturecam/effects` | effect engine and built-in effects                           |
| `src/gesturecam/vision`  | camera, MediaPipe wrappers, gestures, Center Stage           |
| `src/gesturecam/audio`   | mixer, noise suppression, virtual microphone                 |
| `src/gesturecam/packs`   | pack loader                                                  |
| `packs/`                 | built-in content packs                                       |

## License

MIT, see [LICENSE](LICENSE). It includes Noto Color Emoji (SIL Open Font License) and uses Google MediaPipe models
(Apache 2.0).
