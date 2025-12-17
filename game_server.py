from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import subprocess
import threading
import importlib.util

BASE_DIR = Path(__file__).resolve().parent
VENV_PY = BASE_DIR / ".venv" / "bin" / "python"


GAMES = [
    ("pong", "Pong"),
    ("pong1", "Pong (variant 1)"),
    ("arcade-ball", "Arcade Ball"),
    ("asteroids_classic", "Asteroids Classic"),
    ("centipede_classic", "Centipede Classic"),
    ("missile_command", "Missile Command"),
    ("pacman_classic", "Pacman Classic"),
    ("robotron_2084", "Robotron 2084"),
    ("space_invaders_basic", "Space Invaders - Basic"),
    ("space_invaders_classic", "Space Invaders - Classic"),
    ("space_invaders_deluxe_vector", "Space Invaders - Deluxe Vector"),
    ("space_invaders_sprites", "Space Invaders - Sprites"),
    ("space_invaders_ufo_deluxe", "Space Invaders - UFO Deluxe"),
    ("space_invaders_ufo_types", "Space Invaders - UFO Types"),
    ("space_invaders_waves", "Space Invaders - Waves"),
]

GAME_SCRIPTS = {key: f"{key}.py" for key, _ in GAMES}


def has_arcade() -> bool:
    """Return True if the arcade package is importable."""
    return importlib.util.find_spec("arcade") is not None


def build_index_page() -> str:
    items = []
    for key, label in GAMES:
        items.append(f'<li><a class="button" href="/run?game={key}" target="_blank">{label}</a></li>')
    games_html = "\n".join(items)

    warning_html = ""
    if not has_arcade():
        warning_html = (
            "<p style='color: red; font-weight: bold;'>"
            "Warning: Python package 'arcade' is not installed. Games may not run. "
            "Install it in a Terminal with: <code>python3 -m pip install arcade</code>."
            "</p>"
        )

    html = f"""<!doctype html>
<html>
<head>
  <meta charset='utf-8'>
  <title>My Arcade</title>
  <style>
    body {{ font-family: -apple-system, system-ui, sans-serif; margin: 2rem; }}
    h1 {{ margin-bottom: 0.2rem; }}
    ul {{ list-style: none; padding-left: 0; }}
    li {{ margin: 0.3rem 0; }}
    a.button {{
      display: inline-block;
      padding: 0.4rem 0.8rem;
      border-radius: 4px;
      background: #007bff;
      color: white;
      text-decoration: none;
    }}
    a.button:hover {{ background: #0056b3; }}
    .footer {{ margin-top: 2rem; font-size: 0.9rem; color: #555; }}
  </style>
</head>
<body>
  <h1>My Arcade</h1>
  <p>Click a game to launch it. A separate window should open for each game.</p>
  {warning_html}
  <ul>
    {games_html}
  </ul>
  <div class="footer">
    <p>To stop the web server later, you can close it from Activity Monitor or a Terminal (for example with <code>pkill -f game_server.py</code>).</p>
  </div>
</body>
</html>"""
    return html



class GameHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # type: ignore[override]
        parsed = urlparse(self.path)

        if parsed.path in ("/", "/index.html"):
            html = build_index_page().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if parsed.path == "/run":
            params = parse_qs(parsed.query)
            game = params.get("game", [""])[0]
            script = GAME_SCRIPTS.get(game)
            if not script:
                self.send_error(404, "Unknown game")
                return

            try:
                python_exe = str(VENV_PY) if VENV_PY.exists() else "python3"
                subprocess.Popen([python_exe, script], cwd=str(BASE_DIR))
                msg = f"Launched game: {game}. You can close this tab or go back.".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(msg)))
                self.end_headers()
                self.wfile.write(msg)
            except Exception as exc:  # pragma: no cover - defensive
                error = f"Failed to launch game '{game}': {exc}".encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(error)))
                self.end_headers()
                self.wfile.write(error)
            return

        if parsed.path == "/shutdown":
            # Optional endpoint to shut the server down.
            body = b"Shutting down server. You can close this tab."
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return

        self.send_error(404, "Not found")

    def log_message(self, format: str, *args) -> None:  # type: ignore[override]
        # Keep the Terminal output quiet; comment out to see logs.
        return


def run_server(host: str = "127.0.0.1", port: int = 8000) -> None:
    server_address = (host, port)
    httpd = HTTPServer(server_address, GameHandler)
    print(f"Serving game menu on http://{host}:{port}/")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        print("Server shutting down...")
        httpd.server_close()


if __name__ == "__main__":
    run_server()
