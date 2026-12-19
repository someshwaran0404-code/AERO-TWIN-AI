#!/usr/bin/env sh
# Launch AERO-TWIN AI on Linux / macOS.
# Creates the virtual environment and installs dependencies on first run.
set -e
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -x ".venv/bin/python" ]; then
  echo "Creating the virtual environment and installing dependencies..."
  "$PY" -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python main.py
