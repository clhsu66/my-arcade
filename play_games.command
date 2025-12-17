#!/bin/bash

# Resolve the directory where this script lives (the repo root)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR" || exit 1

while true; do
  echo "================ Game Launcher ================"
  echo "Select a game to launch:"
  echo " 1) Pong"
  echo " 2) Pong (variant 1)"
  echo " 3) Arcade Ball"
  echo " 4) Asteroids Classic"
  echo " 5) Centipede Classic"
  echo " 6) Missile Command"
  echo " 7) Pacman Classic"
  echo " 8) Robotron 2084"
  echo " 9) Space Invaders - Basic"
  echo "10) Space Invaders - Classic"
  echo "11) Space Invaders - Deluxe Vector"
  echo "12) Space Invaders - Sprites"
  echo "13) Space Invaders - UFO Deluxe"
  echo "14) Space Invaders - UFO Types"
  echo "15) Space Invaders - Waves"
  echo " q) Quit"
  echo "==============================================="
  read -rp "Enter choice: " choice

  case "$choice" in
    1)  .venv/bin/python pong.py; break ;;
    2)  .venv/bin/python pong1.py; break ;;
    3)  .venv/bin/python arcade-ball.py; break ;;
    4)  .venv/bin/python asteroids_classic.py; break ;;
    5)  .venv/bin/python centipede_classic.py; break ;;
    6)  .venv/bin/python missile_command.py; break ;;
    7)  .venv/bin/python pacman_classic.py; break ;;
    8)  .venv/bin/python robotron_2084.py; break ;;
    9)  .venv/bin/python space_invaders_basic.py; break ;;
    10) .venv/bin/python space_invaders_classic.py; break ;;
    11) .venv/bin/python space_invaders_deluxe_vector.py; break ;;
    12) .venv/bin/python space_invaders_sprites.py; break ;;
    13) .venv/bin/python space_invaders_ufo_deluxe.py; break ;;
    14) .venv/bin/python space_invaders_ufo_types.py; break ;;
    15) .venv/bin/python space_invaders_waves.py; break ;;
    q|Q) echo "Goodbye!"; exit 0 ;;
    *)  echo "Invalid choice, try again." ;;
  esac
done
