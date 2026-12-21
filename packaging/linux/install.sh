#!/usr/bin/env bash
# Installs GestureCam from this checkout for the current user (Ubuntu/Debian):
#   * Python environment in .venv and the `gesturecam` command in ~/.local/bin
#   * v4l2loopback virtual camera "GestureCam", loaded now and on every boot
#   * app menu entry
# Safe to run again after `git pull`.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$HOME/.local/bin"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
MODPROBE_CONF=/etc/modprobe.d/gesturecam-v4l2loopback.conf
LOAD_CONF=/etc/modules-load.d/gesturecam.conf
OPTIONS="video_nr=42 card_label=GestureCam exclusive_caps=1"

step() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
note() { printf '    %s\n' "$*"; }

step "System packages"
sudo apt-get update -qq
sudo apt-get install -y -qq pulseaudio-utils v4l-utils curl git >/dev/null
note "pactl, v4l2-ctl: ok"

step "Python environment"
export PATH="$BIN:$PATH"
if ! command -v uv >/dev/null; then
    curl -LsSf https://astral.sh/uv/install.sh | sh
fi
cd "$REPO"
[ -x .venv/bin/python ] || uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -q -e .
mkdir -p "$BIN"
ln -sf "$REPO/.venv/bin/gesturecam" "$BIN/gesturecam"
note "gesturecam -> $BIN/gesturecam"

step "Virtual camera (v4l2loopback)"
if ! modinfo v4l2loopback >/dev/null 2>&1; then
    note "module not installed, trying the distribution package"
    if ! sudo apt-get install -y -qq v4l2loopback-dkms >/dev/null 2>&1 || ! modinfo v4l2loopback >/dev/null 2>&1; then
        note "package failed for kernel $(uname -r), building from source"
        sudo apt-get remove -y -qq --purge v4l2loopback-dkms >/dev/null 2>&1 || true
        sudo apt-get install -y -qq build-essential "linux-headers-$(uname -r)" >/dev/null
        src="$(mktemp -d)"
        git clone -q --depth 1 https://github.com/umlaeute/v4l2loopback "$src"
        make -s -C "$src"
        sudo make -s -C "$src" install
        sudo depmod -a
        rm -rf "$src"
    fi
fi
# other v4l2loopback options (e.g. from an older GestureCam build) would override ours
for f in /etc/modprobe.d/*.conf; do
    [ "$f" = "$MODPROBE_CONF" ] && continue
    if grep -qs "^options v4l2loopback" "$f"; then
        sudo mv "$f" "$f.disabled-by-gesturecam"
        note "disabled conflicting $f"
    fi
done
echo "options v4l2loopback $OPTIONS" | sudo tee "$MODPROBE_CONF" >/dev/null
echo "v4l2loopback" | sudo tee "$LOAD_CONF" >/dev/null
if grep -qs "^GestureCam$" /sys/class/video4linux/video42/name; then
    note "already loaded as /dev/video42"
else
    if lsmod | grep -q "^v4l2loopback"; then
        sudo modprobe -r v4l2loopback || {
            note "the old virtual camera is in use: close apps using it, then run this script again"
            exit 1
        }
    fi
    sudo modprobe v4l2loopback
    note "loaded: /dev/video42 \"GestureCam\" (also on every boot)"
fi

step "App menu"
mkdir -p "$APPS"
cat >"$APPS/gesturecam.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=GestureCam
Comment=Gesture reactions, Center Stage and soundpad for your webcam
Exec=$REPO/.venv/bin/gesturecam
Icon=$REPO/src/gesturecam/assets/icon.png
Categories=AudioVideo;Video;
StartupWMClass=gesturecam
Terminal=false
DESKTOP
update-desktop-database "$APPS" >/dev/null 2>&1 || true
note "GestureCam is in the app menu"

step "Done"
note "Start it from the app menu or run: gesturecam"
case ":$PATH:" in *":$BIN:"*) ;; *) note "open a new terminal so that ~/.local/bin is on PATH";; esac
