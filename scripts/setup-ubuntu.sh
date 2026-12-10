#!/usr/bin/env bash
set -euo pipefail

if [[ ! -f pyproject.toml || ! -f uv.lock ]]; then
    printf '%s\n' 'Run this from the Take Notes checkout or a uv project that already has Take Notes installed.' >&2
    exit 1
fi

if ! command -v uv >/dev/null || ! command -v apt-get >/dev/null; then
    printf '%s\n' 'This setup needs uv and apt-get.' >&2
    exit 1
fi

sudo apt-get update
sudo apt-get install -y libpulse0 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1
uv sync --locked

QT_QPA_PLATFORM=offscreen uv run --locked python - <<'PY'
from ctypes import CDLL

CDLL("libpulse.so.0")

from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QApplication

app = QApplication([])
video = QVideoWidget()
print("Take Notes can load the graphical review window's dependencies.")
PY
