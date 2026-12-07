#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY_CMD="$(command -v python3 || command -v python || true)"

if [ -z "$PY_CMD" ]; then
  echo "================================================"
  echo "  Python 3.10+ not found. Please install Python 3."
  echo "================================================"
  exit 1
fi

if ! "$PY_CMD" -B -c "import PIL, numpy, requests, imageio_ffmpeg" >/dev/null 2>&1; then
  echo "Missing Python dependencies. Installing requirements.txt..."
  "$PY_CMD" -m pip install -r "$DIR/requirements.txt"
fi

exec "$PY_CMD" -B "$DIR/scripts/studio.py" "$@"
