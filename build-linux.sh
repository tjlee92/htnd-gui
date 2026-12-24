#!/bin/sh
# Builds the Linux version, dist/HTND-gui-v<version>-linux-<amd64|aarch64>.tar.gz, with Docker.
#
#   sh build-linux.sh            for amd64 (ordinary PCs and servers)
#   sh build-linux.sh aarch64    for aarch64 (ARM: Raspberry Pi 4 and 5 with a 64-bit system, ARM servers)
#
# amd64 is built on Ubuntu 22.04, old on purpose: the result then runs on Ubuntu 22.04, Debian 12, Mint 21,
# Fedora 36 and newer. It can't go older: PySide6 6.12 needs glibc 2.34.
# aarch64 is built on Ubuntu 24.04, because PySide6 6.12 for ARM needs glibc 2.39. It runs on Ubuntu 24.04,
# Debian 13, Fedora 40 and newer. It does NOT run on Raspberry Pi OS "Bookworm" (Debian 12).
# The aarch64 build runs in an emulated ARM machine, so it is slow (some tens of minutes).
#
# If Ubuntu's main server can't be reached, use one of its official mirrors instead:
#
#   UBUNTU_MIRROR=http://mirrors.edge.kernel.org/ubuntu sh build-linux.sh
#
# Runs the tests first, as an ordinary user (as root, the "this file cannot be replaced" test would not mean
# anything). Needs Docker. Works from Linux or from Windows (Git Bash or WSL) with Docker Desktop.
set -eu
cd "$(dirname "$0")"
here="$(pwd -W 2>/dev/null || pwd)"  # Git Bash on Windows needs the Windows form of the path.
export MSYS_NO_PATHCONV=1
arch="${1:-amd64}"
case "$arch" in
  amd64) platform=linux/amd64; image=ubuntu:22.04 ;;
  aarch64) platform=linux/arm64; image=ubuntu:24.04 ;;
  *) echo "Unknown kind of processor: $arch (use amd64 or aarch64)" >&2; exit 1 ;;
esac
version="$(sed -n 's/^__version__ = "\(.*\)".*/\1/p' src/htnd_gui/__init__.py | tr -d '\r')"
name="HTND-gui-v$version-linux-$arch.tar.gz"

docker run --rm --platform "$platform" -e NAME="$name" -e MIRROR="${UBUNTU_MIRROR:-}" -v "$here:/src" -w /build "$image" sh -euc '
  export DEBIAN_FRONTEND=noninteractive
  if [ -n "$MIRROR" ]; then
    sed -i "s|http://archive.ubuntu.com/ubuntu|$MIRROR|g; s|http://security.ubuntu.com/ubuntu|$MIRROR|g; s|http://ports.ubuntu.com/ubuntu-ports|$MIRROR|g" /etc/apt/sources.list /etc/apt/sources.list.d/* 2>/dev/null || true
  fi
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends software-properties-common gpg-agent ca-certificates >/dev/null
  add-apt-repository -y ppa:deadsnakes/ppa >/dev/null
  apt-get install -y -qq --no-install-recommends python3.13 python3.13-venv libpython3.13 binutils \
    libgl1 libegl1 libxkbcommon0 libfontconfig1 libdbus-1-3 libglib2.0-0 \
    libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-image0 libxcb-render-util0 libxcb-shape0 \
    libxcb-xkb1 libxkbcommon-x11-0 >/dev/null
  # The libxcb-* and libxkbcommon-x11 lines are for Qt'"'"'s X11 support. Installed here, they are bundled into
  # the app, so users don'"'"'t need to install libxcb-cursor0 themselves (many desktops lack it).
  python3.13 -m venv /venv
  export PATH="/venv/bin:$PATH"
  cp -r /src/src /src/tests /src/packaging /src/requirements.txt /src/requirements-dev.txt \
    /src/LICENSE /src/THIRD-PARTY-NOTICES.md /src/README.md .
  python -m pip install -q -r requirements.txt -r requirements-dev.txt
  useradd -m tester && chown -R tester /build
  su tester -c "PATH=$PATH PYTHONPATH=src QT_QPA_PLATFORM=offscreen python -m pytest -q tests"
  QT_QPA_PLATFORM=offscreen python packaging/make_icon.py >/dev/null
  python -m PyInstaller --noconfirm --clean --distpath out --workpath work packaging/htnd-gui.spec >/dev/null
  mkdir -p pack/HTND-gui
  cp out/HTND-gui LICENSE THIRD-PARTY-NOTICES.md pack/HTND-gui/
  cp packaging/htnd-gui.png pack/HTND-gui/HTND-gui.png
  cp packaging/linux/install.sh packaging/linux/HTND-gui.sh packaging/linux/HTND-gui.desktop pack/HTND-gui/
  chmod 644 pack/HTND-gui/LICENSE pack/HTND-gui/THIRD-PARTY-NOTICES.md pack/HTND-gui/HTND-gui.png
  chmod 755 pack/HTND-gui/HTND-gui pack/HTND-gui/install.sh pack/HTND-gui/HTND-gui.sh pack/HTND-gui/HTND-gui.desktop
  mkdir -p /src/dist
  tar -C pack -czf "/src/dist/$NAME" HTND-gui
  chown "$(stat -c %u:%g /src)" /src/dist "/src/dist/$NAME"
'
echo "Built dist/$name"
