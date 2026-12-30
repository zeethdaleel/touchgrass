#!/usr/bin/env bash
# Build the Linux AppImage inside a clean Ubuntu 22.04 container: the same steps locally and in CI.
#
#   packaging/linux/docker_build.sh            # writes dist/TouchGrass-<version>-linux-x86_64.AppImage
#
# Ubuntu 22.04 (glibc 2.35) is the oldest base the bundled libraries allow, so the AppImage runs on that
# release and anything newer. Needs Docker and the two models in models/ (python scripts/download_model.py).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
IMAGE="ubuntu:22.04"
UV_VERSION="0.13.12"
UV_SHA256="0bc2e0afabc7791518b20545e54bc5dec8c401b4063ce4b5060133a73210f8ee"
PYTHON_VERSION="3.12"
mkdir -p "$ROOT/dist" "$ROOT/build/appimagetool"

docker run --rm \
  -e UV_VERSION="$UV_VERSION" -e UV_SHA256="$UV_SHA256" -e PYTHON_VERSION="$PYTHON_VERSION" \
  -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
  -v "$ROOT:/src:ro" -v "$ROOT/dist:/out" -v "$ROOT/build/appimagetool:/cache" \
  "$IMAGE" bash -euo pipefail -c '
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    # Build tools, and the system libraries Qt (xcb), MediaPipe (EGL/GLES) and fonts link against, so that
    # PyInstaller can find and bundle what is not part of a normal desktop.
    apt-get install -y -qq --no-install-recommends ca-certificates curl binutils file \
      libgl1 libegl1 libgles2 libglib2.0-0 libfontconfig1 libfreetype6 libdbus-1-3 \
      libxkbcommon0 libxkbcommon-x11-0 libx11-xcb1 libxcb1 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 \
      libxcb-randr0 libxcb-render-util0 libxcb-shape0 libxcb-sync1 libxcb-xfixes0 libxcb-xinerama0 \
      libxcb-xkb1 libxcb-shm0 libxcb-render0 libxcb-util1 libsm6 libice6 libxext6 libxrender1 >/dev/null
    curl -fsSL -o /tmp/uv.tgz "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-x86_64-unknown-linux-gnu.tar.gz"
    echo "$UV_SHA256  /tmp/uv.tgz" | sha256sum -c --quiet -
    tar -xzf /tmp/uv.tgz -C /usr/local/bin --strip-components=1
    mkdir /work && tar -C /src --exclude=./.venv --exclude=./dist --exclude=./build --exclude=./code.zip --exclude=__pycache__ -cf - . | tar -C /work -xf -
    cd /work
    uv venv -q --python "$PYTHON_VERSION" /venv
    . /venv/bin/activate
    uv pip install -q pip
    bash packaging/linux/install_deps.sh >/dev/null
    python packaging/verify_environment.py --target linux-x86_64
    python -m PyInstaller packaging/touchgrass.spec --noconfirm --clean --log-level WARN
    QT_QPA_PLATFORM=offscreen python packaging/verify_bundle.py dist/TouchGrass --layout folder
    VERSION="$(PYTHONPATH=src python -c "from version import __version__; print(__version__)")"
    OUT="/out/TouchGrass-$VERSION-linux-x86_64.AppImage"
    APPIMAGETOOL_CACHE=/cache bash packaging/linux/build_appimage.sh dist/TouchGrass "$OUT"
    chown "$HOST_UID:$HOST_GID" "$OUT"; chown -R "$HOST_UID:$HOST_GID" /cache
  '
