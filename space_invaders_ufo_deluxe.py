import random
import time
import json
import math
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path
import arcade

# ==================== Config ====================
WIDTH, HEIGHT = 960, 640
BG = arcade.color.BLACK

# Gameplay
PLAYER_SPEED = 380.0
PLAYER_COOLDOWN = 0.22
BULLET_SPEED = 560.0
BULLET_RADIUS = 4

ALIEN_ROWS_BASE = 5
ALIENS_PER_ROW_BASE = 10
ALIEN_W, ALIEN_H = 44, 22
ALIEN_H_SPACING = 52
ALIEN_W_SPACING = 72
ALIEN_START_Y = HEIGHT - 130
ALIEN_SPEED_BASE = 66.0
ALIEN_SPEED_RAMP = 2.0
ALIEN_DROP = 24
ALIEN_FIRE_PER_SEC_BASE = 1.0

# Shields (destructible grid)
SHIELD_COUNT = 3
SHIELD_GRID_COLS = 10
SHIELD_GRID_ROWS = 5
SHIELD_CELL_W = 9
SHIELD_CELL_H = 6
SHIELD_Y = 150

# Scoring & lives
LIVES_START = 3
POINTS_BOTTOM = 10
POINTS_MIDDLE = 20
POINTS_TOP = 30

# UFO (bonus saucer)
UFO_MIN_DELAY = 6.0
UFO_MAX_DELAY = 15.0
UFO_SPEED = 170.0
UFO_POINTS_RANGE = (100, 300)

# Particles
PARTICLE_COUNT_HIT = (10, 18)
PARTICLE_LIFETIME = (0.25, 0.5)
PARTICLE_SPEED = (60, 240)

# Starfield
STAR_COUNT = 120
STAR_SPEED_MIN, STAR_SPEED_MAX = 15, 70
STAR_SIZE_MIN, STAR_SIZE_MAX = 1, 3

# High scores
HIGHSCORE_FILE = Path("highscores.json")
TOP_N = 5

# Colors
UI_COLOR = arcade.color.LIGHT_GRAY
PLAYER_COLOR = arcade.color.CYAN
SHIELD_COLOR = arcade.color.DARK_SLATE_GRAY
BULLET_COLOR = arcade.color.WHITE
ENEMY_BULLET_COLOR = arcade.color.PASTEL_RED
UFO_COLOR = arcade.color.RED_ORANGE
ALIEN_COLORS_TOP = (arcade.color.LIGHT_SALMON, arcade.color.SALMON_PINK)
ALIEN_COLORS_MID = (arcade.color.SPRING_BUD, arcade.color.LIGHT_GREEN)
ALIEN_COLORS_BOT = (arcade.color.CYAN, arcade.color.TEAL_BLUE)

# ==================== Helpers ====================
def draw_filled_rect(x: float, y: float, w: float, h: float, color):
    """Arcade 3.x-safe filled rectangle (thick line)."""
    arcade.draw_line(x - w/2, y, x + w/2, y, color, line_width=h)

def circle_vs_rect(cx, cy, r, rx, ry, rw, rh) -> bool:
    halfw, halfh = rw/2, rh/2
    clamped_x = max(rx - halfw, min(cx, rx + halfw))
    clamped_y = max(ry - halfh, min(cy, ry + halfh))
    dx, dy = cx - clamped_x, cy - clamped_y
    return (dx*dx + dy*dy) <= (r*r)

def try_load_texture(path: str):
    try:
        return arcade.load_texture(path)
    except Exception:
        return None

# ==================== Data ====================
@dataclass
class Bullet:
    x: float
    y: float
    vy: float
    r: float
    friendly: bool

    def update(self, dt: float):
        self.y += self.vy * dt

    def draw(self):
        col = BULLET_COLOR if self.friendly else ENEMY_BULLET_COLOR
        arcade.draw_circle_filled(self.x, self.y, self.r, col)

class AlienKind(Enum):
    BOTTOM = auto()  # 10 pts
    MIDDLE = auto()  # 20 pts
    TOP = auto()     # 30 pts

@dataclass
class Alien:
    x: float
    y: float
    kind: AlienKind
    w: float = ALIEN_W
    h: float = ALIEN_H
    alive: bool = True
    toggle: bool = False  # tiny blink anim
    sprite: arcade.Sprite | None = None  # optional sprite for texture rendering

    def points(self):
        return {AlienKind.BOTTOM: POINTS_BOTTOM,
                AlienKind.MIDDLE: POINTS_MIDDLE,
                AlienKind.TOP: POINTS_TOP}[self.kind]

    def colors(self):
        return {AlienKind.BOTTOM: ALIEN_COLORS_BOT,
                AlienKind.MIDDLE: ALIEN_COLORS_MID,
                AlienKind.TOP: ALIEN_COLORS_TOP}[self.kind]

    def draw(self):
        if self.sprite:
            self.sprite.center_x = self.x
            self.sprite.center_y = self.y
            self.sprite.width = self.w
            self.sprite.height = self.h
            self.sprite.draw()
        else:
            c0, c1 = self.colors()
            col = c0 if not self.toggle else c1
            draw_filled_rect(self.x, self.y, self.w, self.h, col)
            arcade.draw_circle_filled(self.x - self.w*0.25, self.y + self.h*0.5, 3, col)
            arcade.draw_circle_filled(self.x + self.w*0.25, self.y + self.h*0.5, 3, col)

class ShieldGrid:
    """Destructible shield made of a small grid of cells."""
    def __init__(self, center_x: float, base_y: float):
        self.cx = center_x
        self.by = base_y
        self.cols = SHIELD_GRID_COLS
        self.rows = SHIELD_GRID_ROWS
        self.cells = [[True for _ in range(self.cols)] for _ in range(self.rows)]
        # round top corners
        for r in range(self.rows):
            for c in range(self.cols):
                if r >= self.rows - 2 and c in (0, self.cols-1):
                    self.cells[r][c] = False

    @property
    def width(self):
        return self.cols * SHIELD_CELL_W + (self.cols-1) * 1

    def any_cells(self) -> bool:
        return any(any(row) for row in self.cells)

    def draw(self):
        ox = self.cx - self.width/2
        oy = self.by
        for r in range(self.rows):
            for c in range(self.cols):
                if not self.cells[r][c]:
                    continue
                x = ox + c*(SHIELD_CELL_W+1) + SHIELD_CELL_W/2
                y = oy + r*(SHIELD_CELL_H+1) + SHIELD_CELL_H/2
                draw_filled_rect(x, y, SHIELD_CELL_W, SHIELD_CELL_H, SHIELD_COLOR)

    def hit(self, bx: float, by: float, br: float) -> bool:
        """Erase the cell that a bullet hits (+sometimes neighbor)."""
        ox = self.cx - self.width/2
        oy = self.by
        for r in range(self.rows):
            for c in range(self.cols):
                if not self.cells[r][c]:
                    continue
                x = ox + c*(SHIELD_CELL_W+1) + SHIELD_CELL_W/2
                y = oy + r*(SHIELD_CELL_H+1) + SHIELD_CELL_H/2
                if circle_vs_rect(bx, by, br, x, y, SHIELD_CELL_W, SHIELD_CELL_H):
                    self.cells[r][c] = False
                    # chip a neighbor for organic erosion
                    for dr, dc in random.sample([(0,1),(0,-1),(1,0),(-1,0)], k=2):
                        rr, cc = r+dr, c+dc
                        if 0 <= rr < self.rows and 0 <= cc < self.cols and self.cells[rr][cc]:
                            if random.random() < 0.35:
                                self.cells[rr][cc] = False
                    return True
        return False

@dataclass
class UFO:
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    active: bool = False
    points: int = 100
    sprite: arcade.Sprite | None = None  # optional sprite

    def spawn(self, width: float, height: float):
        left_to_right = random.choice([True, False])
        self.y = height - 46
        self.points = random.randint(*UFO_POINTS_RANGE)
        self.active = True
        if left_to_right:
            self.x = -40
            self.vx = +UFO_SPEED
        else:
            self.x = width + 40
            self.vx = -UFO_SPEED

    def update(self, dt: float, width: float):
        if not self.active:
            return
        self.x += self.vx * dt
        if self.x < -60 or self.x > width + 60:
            self.active = False

# Simple particle
@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    col: tuple

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt

    def draw(self):
        alpha = max(0, min(255, int(255 * (self.life / PARTICLE_LIFETIME[1]))))
        col = (*self.col[:3], alpha)
        arcade.draw_circle_filled(self.x, self.y, 2, col)

# ==================== Game ====================
class State(Enum):
    MENU = auto()
    PLAY = auto()
    WAVE_CLEARED = auto()
    GAME_OVER = auto()
    PAUSED = auto()

class SpaceInvadersDeluxe(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, "Space Invaders — Deluxe (Arcade 3.x)", resizable=True)
        self.background_color = BG

        # Background stars
        self.stars = []
        self._init_stars()

        # Textures (better visuals) — optional
        self.tex_player = try_load_texture(":resources:images/space_shooter/playerShip1_orange.png")
        self.tex_life   = self.tex_player  # reuse mini ship for lives icons
        self.tex_alien  = try_load_texture(":resources:images/space_shooter/meteorGrey_small1.png")
        self.tex_ufo    = try_load_texture(":resources:images/space_shooter/ufoBlue.png")

        # Sprites
        self.player_sprite = arcade.Sprite()
        if self.tex_player:
            self.player_sprite.texture = self.tex_player
        self.player_sprite.center_x = WIDTH/2
        self.player_sprite.center_y = 70
        self.player_sprite.width = 64
        self.player_sprite.height = 48

        self.life_sprite = None
        if self.tex_life:
            self.life_sprite = arcade.Sprite()
            self.life_sprite.texture = self.tex_life
            self.life_sprite.width = 26
            self.life_sprite.height = 20

        # Player state
        self.px = self.player_sprite.center_x
        self.py = self.player_sprite.center_y
        self.left = False
        self.right = False
        self.cooldown = 0.0
        self.lives = LIVES_START

        # Bullets
        self.bullets: list[Bullet] = []
        self.enemy_bullets: list[Bullet] = []

        # Aliens
        self.aliens: list[Alien] = []
        self.alien_dx = ALIEN_SPEED_BASE

        # Shields
        self.shields: list[ShieldGrid] = []

        # UFO (with optional sprite)
        self.ufo = UFO()
        if self.tex_ufo:
            self.ufo.sprite = arcade.Sprite()
            self.ufo.sprite.texture = self.tex_ufo
            self.ufo.sprite.width = 64
            self.ufo.sprite.height = 40
        self.next_ufo_time = time.time() + random.uniform(UFO_MIN_DELAY, UFO_MAX_DELAY)

        # Particles
        self.particles: list[Particle] = []

        # UI / state
        self.score = 0
        self.wave = 1
        self.state = State.MENU

        # Text
        self.text_title = arcade.Text("SPACE INVADERS", self.width/2, self.height*0.68,
                                      arcade.color.LIGHT_GREEN, 48, anchor_x="center")
        self.text_prompt = arcade.Text("SPACE to start • ←/→ or A/D • SPACE/Click shoot • P pause • M mute",
                                       self.width/2, self.height*0.53, UI_COLOR, 14, anchor_x="center")
        self.text_over = arcade.Text("GAME OVER", self.width/2, self.height/2,
                                     arcade.color.RED, 56, anchor_x="center", anchor_y="center")
        self.text_win = arcade.Text("WAVE CLEARED!", self.width/2, self.height/2,
                                    arcade.color.GOLD, 48, anchor_x="center", anchor_y="center")
        self.text_score = arcade.Text("0", self.width/2, self.height-28, UI_COLOR, 18, anchor_x="center")
        self.text_wave = arcade.Text("WAVE 1", self.width-12, self.height-28, UI_COLOR, 16, anchor_x="right")
        self.text_hint = arcade.Text("ESC quit • M mute", self.width-16, 16, UI_COLOR, 12, anchor_x="right")

        # High scores
        self.high_scores = self._load_high_scores()

        # Sounds
        self.muted = False
        self.snd_shoot = self.snd_explode = self.snd_hit = self.snd_ufo = self.snd_gameover = self.snd_beat = None
        try:
            self.snd_shoot    = arcade.load_sound(":resources:sounds/laser1.wav")
            self.snd_explode  = arcade.load_sound(":resources:sounds/explosion1.wav")
            self.snd_hit      = arcade.load_sound(":resources:sounds/hit5.wav")
            self.snd_ufo      = arcade.load_sound(":resources:sounds/upgrade5.wav")
            self.snd_gameover = arcade.load_sound(":resources:sounds/gameover4.wav")
            self.snd_beat     = arcade.load_sound(":resources:sounds/hurt5.wav")  # percussive blip
        except Exception:
            pass

        # Heartbeat tempo
        self.beat_timer = 0.0
        self.beat_interval = 0.9

        # Controller (optional)
        self.joysticks = []
        self._setup_controllers()

        self._build_wave()

    # ---------- Setup helpers ----------
    def _init_stars(self):
        self.stars = []
        for _ in range(STAR_COUNT):
            x = random.uniform(0, self.width)
            y = random.uniform(0, self.height)
            spd = random.uniform(STAR_SPEED_MIN, STAR_SPEED_MAX)
            size = random.randint(STAR_SIZE_MIN, STAR_SIZE_MAX)
            self.stars.append([x, y, spd, size])

    def _setup_controllers(self):
        try:
            joysticks = arcade.get_joysticks()
            for js in joysticks:
                js.open()
            self.joysticks = joysticks
        except Exception:
            self.joysticks = []

    def _build_wave(self):
        # Formation & difficulty for this wave
        rows = ALIEN_ROWS_BASE + max(0, (self.wave - 1) // 2)  # +row every 2 waves
        cols = ALIENS_PER_ROW_BASE + ((self.wave - 1) % 2)     # 10/11 alternating
        rows = min(rows, 7)
        cols = min(cols, 12)

        w_spacing = max(56, ALIEN_W_SPACING - (self.wave - 1) * 2)
        h_spacing = max(44, ALIEN_H_SPACING - (self.wave - 1) * 1)

        self.alien_dx = ALIEN_SPEED_BASE * (1.0 + 0.16 * (self.wave - 1))
        self.enemy_fire_rate = ALIEN_FIRE_PER_SEC_BASE * (1.0 + 0.22 * (self.wave - 1))

        # Build grid; assign kinds by row fraction (top/mid/bot)
        self.aliens.clear()
        total_w = (cols - 1) * w_spacing
        start_x = self.width/2 - total_w/2
        y = ALIEN_START_Y
        for r in range(rows):
            frac = r / max(1, rows - 1)
            if frac < 0.34: kind = AlienKind.TOP
            elif frac < 0.67: kind = AlienKind.MIDDLE
            else: kind = AlienKind.BOTTOM
            x = start_x
            for _ in range(cols):
                sprite = None
                if self.tex_alien:
                    sprite = arcade.Sprite()
                    sprite.texture = self.tex_alien
                    sprite.width = ALIEN_W
                    sprite.height = ALIEN_H
                    sprite.center_x = x
                    sprite.center_y = y
                self.aliens.append(Alien(x=x, y=y, kind=kind, sprite=sprite))
                x += w_spacing
            y -= h_spacing

        # Shields
        self.shields.clear()
        if SHIELD_COUNT > 0:
            gap = self.width / (SHIELD_COUNT + 1)
            for i in range(SHIELD_COUNT):
                sx = gap * (i+1)
                self.shields.append(ShieldGrid(center_x=sx, base_y=SHIELD_Y))

        # Bullets / UFO timing / particles
        self.bullets.clear()
        self.enemy_bullets.clear()
        self.particles.clear()
        self.ufo.active = False
        self.next_ufo_time = time.time() + random.uniform(UFO_MIN_DELAY, UFO_MAX_DELAY)

        # Reset heartbeat
        self.beat_timer = 0.0

    # ---------- Draw ----------
    def on_draw(self):
        self.clear()

        # Starfield background
        for x, y, spd, size in self.stars:
            arcade.draw_circle_filled(x, y, size, arcade.color.DIM_GRAY)

        # Border
        arcade.draw_line(0, 0, self.width, 0, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(0, self.height, self.width, self.height, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(0, 0, 0, self.height, arcade.color.DARK_GREEN, 3)
        arcade.draw_line(self.width, 0, self.width, self.height, arcade.color.DARK_GREEN, 3)

        # Player sprite or fallback shape
        if self.tex_player:
            self.player_sprite.center_x = self.px
            self.player_sprite.center_y = self.py
            self.player_sprite.draw()
        else:
            draw_filled_rect(self.px, self.py, 60, 16, PLAYER_COLOR)
            arcade.draw_circle_filled(self.px, self.py + 12, 4, PLAYER_COLOR)

        # Aliens
        for a in self.aliens:
            if a.alive:
                a.draw()

        # Shields
        for s in self.shields:
            if s.any_cells():
                s.draw()

        # Bullets
        for b in self.bullets:
            b.draw()
        for b in self.enemy_bullets:
            b.draw()

        # UFO
        if self.ufo.active:
            if self.ufo.sprite:
                self.ufo.sprite.center_x = self.ufo.x
                self.ufo.sprite.center_y = self.ufo.y
                self.ufo.sprite.draw()
            else:
                draw_filled_rect(self.ufo.x, self.ufo.y, 46, 12, UFO_COLOR)
                arcade.draw_circle_filled(self.ufo.x, self.ufo.y + 8, 8, UFO_COLOR)

        # Particles
        for p in self.particles:
            p.draw()

        # HUD
        self.text_score.text = f"{self.score}"
        self.text_score.x = self.width/2
        self.text_score.y = self.height - 28
        self.text_wave.text = f"WAVE {self.wave}"
        self.text_wave.y = self.height - 28
        self.text_hint.x = self.width - 16

        # Lives icons
        lx = 16
        for i in range(self.lives):
            if self.life_sprite:
                self.life_sprite.center_x = lx + i*26
                self.life_sprite.center_y = self.height - 24
                self.life_sprite.draw()
            else:
                draw_filled_rect(lx + i*22, self.height-24, 18, 6, PLAYER_COLOR)

        self.text_score.draw()
        self.text_wave.draw()
        self.text_hint.draw()

        # Overlays
        if self.state == State.MENU:
            self.text_title.x, self.text_title.y = self.width/2, self.height*0.70
            self.text_prompt.x, self.text_prompt.y = self.width/2, self.height*0.56
            self.text_title.draw()
            self.text_prompt.draw()
            self._draw_high_scores()
        elif self.state == State.PAUSED:
            arcade.draw_text("PAUSED", self.width/2, self.height/2, UI_COLOR, 64, anchor_x="center", anchor_y="center")
        elif self.state == State.WAVE_CLEARED:
            self.text_win.x, self.text_win.y = self.width/2, self.height/2
            self.text_win.draw()
        elif self.state == State.GAME_OVER:
            self.text_over.x, self.text_over.y = self.width/2, self.height/2
            self.text_over.draw()

    def _draw_high_scores(self):
        arcade.draw_text("TOP SCORES", self.width/2, self.height*0.48, arcade.color.GOLD, 20, anchor_x="center")
        y = self.height*0.44
        if self.high_scores:
            for i, s in enumerate(self.high_scores[:TOP_N], start=1):
                arcade.draw_text(f"{i:>2}. {s}", self.width/2, y, UI_COLOR, 16, anchor_x="center")
                y -= 22
        else:
            arcade.draw_text("No scores yet — be the first!", self.width/2, y, UI_COLOR, 14, anchor_x="center")

    # ---------- Update ----------
    def on_update(self, dt: float):
        # Starfield scroll
        for star in self.stars:
            star[1] -= star[2] * dt
            if star[1] < -4:
                star[0] = random.uniform(0, self.width)
                star[1] = self.height + 4
                star[2] = random.uniform(STAR_SPEED_MIN, STAR_SPEED_MAX)
                star[3] = random.randint(STAR_SIZE_MIN, STAR_SIZE_MAX)

        if self.state in (State.MENU, State.GAME_OVER, State.WAVE_CLEARED, State.PAUSED):
            return

        # Player movement
        dx = 0.0
        if self.left and not self.right:
            dx = -PLAYER_SPEED * dt
        elif self.right and not self.left:
            dx = PLAYER_SPEED * dt
        # Controller left stick (optional)
        if self.joysticks:
            try:
                axis = self.joysticks[0].x  # -1..+1
                dx += axis * PLAYER_SPEED * dt
            except Exception:
                pass
        self.px = max(30, min(self.width - 30, self.px + dx))
        self.player_sprite.center_x = self.px

        # Cooldown
        self.cooldown = max(0.0, self.cooldown - dt)

        # Update bullets
        for b in self.bullets:
            b.update(dt)
        for b in self.enemy_bullets:
            b.update(dt)
        self.bullets = [b for b in self.bullets if -10 <= b.y <= self.height + 10]
        self.enemy_bullets = [b for b in self.enemy_bullets if -10 <= b.y <= self.height + 10]

        # Particles
        for p in self.particles:
            p.update(dt)
        self.particles = [p for p in self.particles if p.life > 0]

        # Aliens group motion
        alive = [a for a in self.aliens if a.alive]
        if not alive:
            self.state = State.WAVE_CLEARED
            self._maybe_submit_score()
            return

        alive_ratio = len(alive) / len(self.aliens)
        speed_mult = 1.0 + (1.0 - alive_ratio) * (ALIEN_SPEED_RAMP - 1.0)
        step = self.alien_dx * speed_mult * dt

        min_x = min(a.x - a.w/2 for a in alive)
        max_x = max(a.x + a.w/2 for a in alive)
        hit_wall = (min_x + step <= 10) or (max_x + step >= self.width - 10)

        if hit_wall:
            for a in alive:
                a.y -= ALIEN_DROP
                a.toggle = not a.toggle
            self.alien_dx = -self.alien_dx
        else:
            for a in alive:
                a.x += step

        # Lose if aliens reach player line
        if any(a.y - a.h/2 <= self.py + 10 for a in alive):
            self.state = State.GAME_OVER
            self._play(self.snd_gameover)
            self._maybe_submit_score()
            return

        # Enemy shooting
        shots_expected = self.enemy_fire_rate * dt
        n_shots, acc = 0, shots_expected
        while acc > 0:
            if random.random() < acc:
                n_shots += 1
            acc -= 1.0
        for _ in range(n_shots):
            shooter = random.choice(alive)
            self.enemy_bullets.append(Bullet(
                x=shooter.x, y=shooter.y - shooter.h/2 - 6,
                vy=-BULLET_SPEED * 0.7, r=BULLET_RADIUS+1, friendly=False
            ))

        # UFO spawn/update
        now = time.time()
        if not self.ufo.active and now >= self.next_ufo_time:
            self.ufo.spawn(self.width, self.height)
            self._play(self.snd_ufo)
        self.ufo.update(dt, self.width)
        if self.ufo.sprite and self.ufo.active:
            self.ufo.sprite.center_x = self.ufo.x
            self.ufo.sprite.center_y = self.ufo.y

        # Heartbeat tempo: closer aliens -> faster beat
        front_y = min(a.y for a in alive)
        distance = max(1.0, front_y - self.py)
        closeness = 1.0 - max(0.0, min(1.0, (distance - 60) / (self.height - 120)))
        target_interval = 0.9 - 0.6 * closeness  # 0.9s far → 0.3s close
        self.beat_interval = max(0.25, target_interval)
        self.beat_timer += dt
        if self.beat_timer >= self.beat_interval:
            self.beat_timer -= self.beat_interval
            self._play(self.snd_beat)

        # Collisions: player bullets vs shields/UFO/aliens
        next_bullets = []
        for b in self.bullets:
            if not b.friendly:
                next_bullets.append(b); continue
            hit = False
            # shields
            for s in self.shields:
                if s.any_cells() and s.hit(b.x, b.y, b.r):
                    self._play(self.snd_hit)
                    self._spawn_particles(b.x, b.y, SHIELD_COLOR)
                    hit = True
                    break
            if hit: continue
            # UFO
            if self.ufo.active and circle_vs_rect(b.x, b.y, b.r, self.ufo.x, self.ufo.y, 46, 20):
                self.score += random.randint(*UFO_POINTS_RANGE)
                self._play(self.snd_explode)
                self._spawn_particles(self.ufo.x, self.ufo.y, UFO_COLOR)
                self.ufo.active = False
                continue
            # aliens
            for a in self.aliens:
                if a.alive and circle_vs_rect(b.x, b.y, b.r, a.x, a.y, a.w, a.h):
                    a.alive = False
                    self.score += a.points()
                    self._play(self.snd_explode)
                    col = a.colors()[0]
                    self._spawn_particles(a.x, a.y, col)
                    hit = True
                    break
            if not hit:
                next_bullets.append(b)
        self.bullets = next_bullets

        # Collisions: enemy bullets vs shields/player
        next_enemy = []
        for b in self.enemy_bullets:
            blocked = False
            for s in self.shields:
                if s.any_cells() and s.hit(b.x, b.y, b.r):
                    self._play(self.snd_hit)
                    self._spawn_particles(b.x, b.y, SHIELD_COLOR)
                    blocked = True
                    break
            if blocked: continue
            # player rectangle approximation
            if circle_vs_rect(b.x, b.y, b.r, self.px, self.py + 6, 50, 24):
                self.lives -= 1
                self._play(self.snd_explode)
                self._spawn_particles(self.px, self.py + 8, PLAYER_COLOR)
                if self.lives <= 0:
                    self.state = State.GAME_OVER
                    self._play(self.snd_gameover)
                    self._maybe_submit_score()
                    return
                self.enemy_bullets.clear()
                self.px = self.width/2
                self.player_sprite.center_x = self.px
            else:
                next_enemy.append(b)
        self.enemy_bullets = next_enemy

    # ---------- Input ----------
    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close(); return

        if self.state == State.MENU:
            if key == arcade.key.SPACE:
                self._start_game()
            elif key == arcade.key.R:
                self.high_scores = []
                self._save_high_scores()
            return

        if key == arcade.key.P:
            if self.state == State.PLAY:
                self.state = State.PAUSED
            elif self.state == State.PAUSED:
                self.state = State.PLAY
            return
        if key == arcade.key.M:
            self.muted = not self.muted
            return

        if self.state == State.WAVE_CLEARED:
            if key == arcade.key.SPACE:
                self.wave += 1
                self.state = State.PLAY
                self._build_wave()
            return
        if self.state == State.GAME_OVER:
            if key == arcade.key.SPACE:
                self.state = State.MENU
            return

        # In play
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

    # Mouse: move & click to shoot
    def on_mouse_motion(self, x, y, dx, dy):
        if self.state == State.PLAY:
            self.px = max(30, min(self.width - 30, x))
            self.player_sprite.center_x = self.px

    def on_mouse_press(self, x, y, button, modifiers):
        if self.state == State.MENU and button == arcade.MOUSE_BUTTON_LEFT:
            self._start_game(); return
        if self.state == State.WAVE_CLEARED and button == arcade.MOUSE_BUTTON_LEFT:
            self.wave += 1; self.state = State.PLAY; self._build_wave(); return
        if self.state == State.PLAY and button == arcade.MOUSE_BUTTON_LEFT:
            self._shoot()

    # Controller button (optional)
    def on_joybutton_press(self, joystick, button):
        # Most controllers: button 0 (A / Cross)
        if self.state == State.PLAY and button == 0:
            self._shoot()
        if self.state == State.MENU and button == 0:
            self._start_game()
        if self.state == State.WAVE_CLEARED and button == 0:
            self.wave += 1; self.state = State.PLAY; self._build_wave()

    # ---------- Resize ----------
    def on_resize(self, width, height):
        super().on_resize(width, height)
        self.px = max(30, min(width - 30, self.px))
        self.player_sprite.center_x = self.px
        self.text_score.y = height - 28
        self.text_wave.y = height - 28
        self._init_stars()  # repopulate across new size

    # ---------- Actions ----------
    def _start_game(self):
        self.score = 0
        self.lives = LIVES_START
        self.wave = 1
        self.state = State.PLAY
        self._build_wave()

    def _shoot(self):
        if self.cooldown > 0.0 or self.state != State.PLAY:
            return
        self.cooldown = PLAYER_COOLDOWN
        self.bullets.append(Bullet(self.px, self.py + 18, BULLET_SPEED, BULLET_RADIUS, True))
        self._play(self.snd_shoot)

    def _spawn_particles(self, x, y, color):
        n = random.randint(*PARTICLE_COUNT_HIT)
        for _ in range(n):
            ang = random.uniform(0, 2 * math.pi)
            spd = random.uniform(*PARTICLE_SPEED)
            vx, vy = spd * math.cos(ang), spd * math.sin(ang)
            life = random.uniform(*PARTICLE_LIFETIME)
            self.particles.append(Particle(x, y, vx, vy, life, color))

    def _play(self, sound):
        if not self.muted and sound:
            try:
                arcade.play_sound(sound)
            except Exception:
                pass

    # ---------- High scores ----------
    def _load_high_scores(self):
        try:
            if HIGHSCORE_FILE.exists():
                with open(HIGHSCORE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        return [int(x) for x in data][:TOP_N]
        except Exception:
            pass
        return []

    def _save_high_scores(self):
        try:
            with open(HIGHSCORE_FILE, "w", encoding="utf-8") as f:
                json.dump(self.high_scores[:TOP_N], f)
        except Exception:
            pass

    def _maybe_submit_score(self):
        self.high_scores.append(int(self.score))
        self.high_scores = sorted(self.high_scores, reverse=True)[:TOP_N]
        self._save_high_scores()

if __name__ == "__main__":
    SpaceInvadersDeluxe()
    arcade.run()