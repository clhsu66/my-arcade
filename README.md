# My Arcade (Python + Arcade)

Local collection of classic-style arcade games written in Python using the [arcade](https://api.arcade.academy/) library (Pong, Space Invaders variants, Pacman, and more).

## Requirements

- macOS
- Python 3 (recommended: the system `python3` from Homebrew)

## First-time setup (no typing)

1. Download or clone this project so you have the `my_game` folder locally.
2. In Finder, open the `my_game` folder.
3. Double-click `setup.command`  
   - This creates a local virtual environment in `.venv` and installs the `arcade` library into it.

## Running the games (web menu)

1. In Finder, open the `my_game` folder.
2. Double-click `start_games.command`.
3. Your browser will open to `http://127.0.0.1:8000/` with a simple menu.
4. Click any game to launch it (a separate window will open for each game).

## Optional: terminal menu launcher

If you prefer a text menu in a Terminal window:

1. Run `setup.command` once (as above).
2. Double-click `play_games.command`.
3. Choose a game by number.

## Notes

- The `.venv` folder, build artifacts (`build/`, `dist/`), and `__pycache__` are intentionally ignored from version control.
- The project is designed to be self-contained; installing system-wide Python packages is not required.

