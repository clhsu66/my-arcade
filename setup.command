#!/bin/bash

# Resolve the directory where this script lives (the repo root)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

echo "=== My Arcade setup ==="
echo "Project directory: $SCRIPT_DIR"
echo

# Create virtual environment if it doesn't exist
if [ ! -d ".venv" ]; then
  echo "Creating Python virtual environment (.venv)..."
  python3 -m venv .venv || {
    echo "Failed to create virtual environment. Make sure python3 is installed."
    read -rp "Press Enter to exit..."
    exit 1
  }
else
  echo "Virtual environment (.venv) already exists."
fi

echo
echo "Installing/Updating required Python packages inside .venv..."
"$SCRIPT_DIR/.venv/bin/python" -m pip install --upgrade pip >/dev/null 2>&1
"$SCRIPT_DIR/.venv/bin/python" -m pip install arcade || {
  echo
  echo "Failed to install the 'arcade' package inside the virtual environment."
  echo "You can open a Terminal in this folder and run:"
  echo "  .venv/bin/python -m pip install arcade"
  read -rp "Press Enter to exit..."
  exit 1
}

echo
echo "Setup complete!"
echo "Next steps:"
echo "  1) Double-click 'start_games.command' to open the web menu."
echo "  2) Click any game in your browser to launch it."
echo
read -rp "Press Enter to close this window..."

