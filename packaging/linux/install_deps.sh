#!/usr/bin/env bash
# Install the pinned Linux build dependencies into the active Python environment.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
python -m pip install --upgrade pip
python -m pip install -r "$HERE/requirements-linux.txt"
python -m pip install --no-deps mediapipe==1.5.0
