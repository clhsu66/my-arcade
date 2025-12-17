import random
from dataclasses import dataclass
from enum import Enum, auto
import arcade

# ---------------- Config ----------------
WIDTH, HEIGHT = 900, 600
BG = arcade.color.BLACK

PLAYER_COLOR = arcade.color.CYAN
ALIEN_COLOR = arcade.color.SPRING_BUD
ALIEN_COLOR_2 = arcade.color.LIGHT_GREEN
BULLET_COLOR = arcade.color.WHITE
UI_COLOR = arcade.color.LIGHT_GRAY

PLAYER_W, PLAYER_H = 60, 14
PLAYER_SPEED = 360.0
PLAYER_COOLDOWN = 0.30

BULLET_SPEED = 520.0
BULLET_RADIUS = 4

ALIEN_ROWS = 5
ALIENS_PER_ROW = 10
ALIEN_W, ALIEN_H = 44, 20
ALIEN_H_SPACING = 50
ALIEN_W_SPACING = 70
ALIEN_START_Y = HEIGHT - 120
ALIEN_SPEED = 60.0       # horizontal base speed
ALIEN_DROP = 24          # drop when hitting walls
ALIEN_SPEED_RAMP = 1.6   # speeds up as aliens die a bit

# ------------- Helpers -------------
def draw_filled_rect(x: float, y: float, w: float, h: float, color):
    """Arcade 3.x-safe 'filled rectangle' using a thick horizontal line."""
    arcade.draw_line(x - w/2, y, x + w/2, y, color, line_width=h)

def circle_vs_rect(cx, cy, r, rx, ry, rw, rh) -> bool:
    """Circle vs axis-aligned rectangle (centered rect)."""
    halfw, halfh = rw/2, rh/2
    clamped_x = max(rx - halfw, min(cx, rx + halfw))
    clamped_y = max(ry - halfh, min(cy, ry + halfh))
    dx, dy = cx - clamped_x, cy - clamped_y
    return (dx*dx + dy*dy) <= (r*r)

# ------------- Data -------------
@dataclass
class Bullet:
    x: float
    y: float
    vy: float
    r: float = BULLET_RADIUS

    def update(self, dt: float):
        self.y += self.vy * dt

    def draw(self):
        arcade.draw_circle_filled(self.x, self.y, self.r, BULLET_COLOR)

@dataclass
class Alien:
    x: float
    y: float
    w: float = ALIEN_W
    h: float = ALIEN_H
    alive: bool = True
    toggle: bool = False  # tiny blink anim

    def draw(self):
        col = ALIEN_COLOR if not self.toggle else ALIEN_COLOR_2
        draw_filled_rect(self.x, self.y, self.w, self.h, col)
        # small antenna dots
        arcade.draw_circle_filled(self.x - self.w*0.25, self.y + self.h*0.5, 3, col)
        arcade.draw_circle_filled(self.x + self.w*0.25, self.y + self.h*0.5, 3, col)

class State(Enum):
    MENU = auto()
    PLAY = auto()
    WIN = auto()
    GAME_OVER = auto()
    PAUSED = auto()

# ------------- Game -------------
class SpaceInvadersBasic(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, "Space Invaders — Basic (Arcade 3.x)", resizable=True)
        self.background_color = BG

        # Player
        self.px = WIDTH/2
        self.py = 60
        self.left = False
        self.right = False
        self.cooldown = 0.0

        # Bullets
        self.bullets: list[Bullet] = []

        # Aliens
        self.aliens: list[Alien] = []
        self.alien_dx = ALIEN_SPEED

        # UI/state
        self.score = 0
        self.state = State.MENU

        self.text_title = arcade.Text("SPACE INVADERS", self.width/2, self.height*0.65,
                                      arcade.color.LIGHT_GREEN, 48, anchor_x="center")
        self.text_prompt = arcade.Text("SPACE to start • ←/→ or A/D to move • SPACE/Click to shoot • P pause",
                                       self.width/2, self.height*0.50, UI_COLOR, 14, anchor_x="center")
        self.text_over = arcade.Text("GAME OVER", self.width/2, self.height/2,
                                     arcade.color.RED, 56, anchor_x="center", anchor_y="center")
        self.text_win = arcade.Text("YOU WIN!", self.width/2, self.height/2,
                                    arcade.color.GOLD, 56, anchor_x="center", anchor_y="center")
        self.text_score = arcade.Text("SCORE: 0", 12, self.height-28, UI_COLOR, 16)

        # Sounds (optional; guarded)
        self.muted = False
        self.snd_shoot = self.snd_explode = None
        try:
            self.snd_shoot = arcade.load_sound(":resources:sounds/laser1.wav")
            self.snd_explode = arcade.load_sound(":resources:sounds/explosion1.wav")
        except Exception:
            pass

        self.reset_level()

    # ---------- Setup ----------
    def reset_level(self):
        self.bullets.clear()
        self.score = 0
        self._build_alien_grid()
        self.alien_dx = ALIEN_SPEED

    def _build_alien_grid(self):
        self.aliens.clear()
        total_w = (ALIENS_PER_ROW - 1) * ALIEN_W_SPACING
        start_x = self.width/2 - total_w/2
        y = ALIEN_START_Y
        for r in range(ALIEN_ROWS):
            x = start_x
            for _ in range(ALIENS_PER_ROW):
                self.aliens.append(Alien(x=x, y=y))
                x += ALIEN_W_SPACING
            y -= ALIEN_H_SPACING

    # ---------- Draw ----------
    def on_draw(self):
        self.clear()

        # Simple border (lines)
        arcade.draw_line(0, 0, self.width, 0, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(0, self.height, self.width, self.height, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(0, 0, 0, self.height, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(self.width, 0, self.width, self.height, arcade.color.DARK_GREEN, 3)

        # Player
        draw_filled_rect(self.px, self.py, PLAYER_W, PLAYER_H, PLAYER_COLOR)
        arcade.draw_circle_filled(self.px, self.py + PLAYER_H/2 + 4, 3, PLAYER_COLOR)

        # Aliens
        for a in self.aliens:
            if a.alive:
                a.draw()

        # Bullets
        for b in self.bullets:
            b.draw()

        # Score
        self.text_score.text = f"SCORE: {self.score}"
        self.text_score.y = self.height - 28
        self.text_score.draw()

        # Overlays
        if self.state == State.MENU:
            self.text_title.x, self.text_title.y = self.width/2, self.height*0.65
            self.text_prompt.x, self.text_prompt.y = self.width/2, self.height*0.50
            self.text_title.draw()
            self.text_prompt.draw()
        elif self.state == State.GAME_OVER:
            self.text_over.x, self.text_over.y = self.width/2, self.height/2
            self.text_over.draw()
        elif self.state == State.WIN:
            self.text_win.x, self.text_win.y = self.width/2, self.height/2
            self.text_win.draw()

    # ---------- Update ----------
    def on_update(self, dt: float):
        if self.state in (State.MENU, State.GAME_OVER, State.WIN, State.PAUSED):
            return

        # Move player
        dx = 0.0
        if self.left and not self.right:
            dx = -PLAYER_SPEED * dt
        elif self.right and not self.left:
            dx = PLAYER_SPEED * dt
        self.px = max(PLAYER_W/2, min(self.width - PLAYER_W/2, self.px + dx))

        # Fire cooldown
        self.cooldown = max(0.0, self.cooldown - dt)

        # Update bullets (player-only)
        for b in self.bullets:
            b.update(dt)
        self.bullets = [b for b in self.bullets if -10 <= b.y <= self.height + 10]

        # Aliens move as a group
        alive = [a for a in self.aliens if a.alive]
        if not alive:
            self.state = State.WIN
            return

        alive_ratio = len(alive) / (ALIEN_ROWS * ALIENS_PER_ROW)
        speed_mult = 1.0 + (1.0 - alive_ratio) * (ALIEN_SPEED_RAMP - 1.0)
        step = self.alien_dx * speed_mult * dt

        min_x = min(a.x - a.w/2 for a in alive)
        max_x = max(a.x + a.w/2 for a in alive)
        hit_wall = (min_x + step <= 10) or (max_x + step >= self.width - 10)

        if hit_wall:
            # Drop & reverse
            for a in alive:
                a.y -= ALIEN_DROP
                a.toggle = not a.toggle
            self.alien_dx = -self.alien_dx
        else:
            for a in alive:
                a.x += step

        # Lose if aliens reach player line
        if any(a.y - a.h/2 <= self.py + PLAYER_H/2 for a in alive):
            self.state = State.GAME_OVER
            return

        # Collisions: player bullets vs aliens
        next_bullets = []
        for b in self.bullets:
            hit = False
            for a in self.aliens:
                if a.alive and circle_vs_rect(b.x, b.y, b.r, a.x, a.y, a.w, a.h):
                    a.alive = False
                    self._play(self.snd_explode)
                    self.score += 10
                    hit = True
                    break
            if not hit:
                next_bullets.append(b)
        self.bullets = next_bullets

    # ---------- Input ----------
    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()
            return

        if self.state == State.MENU:
            if key == arcade.key.SPACE:
                self.state = State.PLAY
                self.reset_level()
            return

        if key == arcade.key.P:
            self.state = State.PAUSED if self.state == State.PLAY else State.PLAY
            return

        if self.state in (State.GAME_OVER, State.WIN):
            if key == arcade.key.SPACE:
                self.state = State.MENU
            return

        # In play:
        if key in (arcade.key.LEFT, arcade.key.A):
            self.left = True
        elif key in (arcade.key.RIGHT, arcade.key.D):
            self.right = True
        elif key == arcade.key.SPACE:
            self._shoot()

    def on_key_release(self, key, modifiers):
        if key in (arcade.key.LEFT, arcade.key.A):
            self.left = False
        elif key in (arcade.key.RIGHT, arcade.key.D):
            self.right = False

    # Mouse optional: move & click to shoot
    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        if self.state == State.PLAY:
            self.px = max(PLAYER_W/2, min(self.width - PLAYER_W/2, x))

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        if self.state == State.MENU and button == arcade.MOUSE_BUTTON_LEFT:
            self.state = State.PLAY
            self.reset_level()
            return
        if self.state == State.PLAY and button == arcade.MOUSE_BUTTON_LEFT:
            self._shoot()

    # ---------- Resize ----------
    def on_resize(self, width: float, height: float):
        super().on_resize(width, height)
        self.px = max(PLAYER_W/2, min(width - PLAYER_W/2, self.px))

    # ---------- Helpers ----------
    def _shoot(self):
        if self.cooldown > 0.0:
            return
        self.cooldown = PLAYER_COOLDOWN
        self.bullets.append(Bullet(x=self.px, y=self.py + PLAYER_H/2 + 12, vy=BULLET_SPEED))
        self._play(self.snd_shoot)

    def _play(self, sound):
        if not self.muted and sound:
            try:
                arcade.play_sound(sound)
            except Exception:
                pass

if __name__ == "__main__":
    SpaceInvadersBasic()
    arcade.run()