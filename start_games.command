#!/bin/bash

# Resolve the directory where this script lives (the repo root)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

# Stop any previously running game_server instances (optional, ignore errors)
pkill -f game_server.py 2>/dev/null || true

# Start the web server in the background using the virtualenv Python if present,
# otherwise fall back to system python3 (will only work if arcade is installed there).
PY_EXE="$SCRIPT_DIR/.venv/bin/python"
if [ ! -x "$PY_EXE" ]; then
  PY_EXE="python3"
fi

nohup "$PY_EXE" game_server.py >/tmp/my_game_server.log 2>&1 &

# Give it a moment to start, then open the browser menu
sleep 1
open "http://127.0.0.1:8000/"
