import random
import time
from dataclasses import dataclass
from enum import Enum, auto
import arcade

# ==================== Config ====================
WIDTH, HEIGHT = 900, 600
BG = arcade.color.BLACK

# Colors
PLAYER_COLOR = arcade.color.CYAN
ALIEN_COLORS_TOP = (arcade.color.LIGHT_SALMON, arcade.color.SALMON_PINK)
ALIEN_COLORS_MID = (arcade.color.SPRING_BUD, arcade.color.LIGHT_GREEN)
ALIEN_COLORS_BOT = (arcade.color.CYAN, arcade.color.TEAL_BLUE)
BULLET_COLOR = arcade.color.WHITE
ENEMY_BULLET_COLOR = arcade.color.PASTEL_RED
UI_COLOR = arcade.color.LIGHT_GRAY
SHIELD_COLOR = arcade.color.DARK_SLATE_GRAY
UFO_COLOR = arcade.color.RED_ORANGE

# Player
PLAYER_W, PLAYER_H = 60, 14
PLAYER_SPEED = 360.0
PLAYER_COOLDOWN = 0.25

# Bullets
BULLET_SPEED = 520.0
BULLET_RADIUS = 4

# Wave 1 defaults (later waves will modify these)
ALIEN_ROWS_BASE = 5
ALIENS_PER_ROW_BASE = 10
ALIEN_W, ALIEN_H = 44, 20
ALIEN_H_SPACING = 50
ALIEN_W_SPACING = 70
ALIEN_START_Y = HEIGHT - 120
ALIEN_SPEED_BASE = 64.0     # horizontal base speed (slightly higher)
ALIEN_DROP = 24             # drop distance when hitting walls
ALIEN_SPEED_RAMP = 1.9      # stronger ramp as aliens die
ALIEN_FIRE_PER_SEC_BASE = 1.0  # expected enemy bullets/sec at wave 1

# Shields: grid of destructible cells that chip away on hit
SHIELD_COUNT = 3
SHIELD_GRID_COLS = 10
SHIELD_GRID_ROWS = 5
SHIELD_CELL_W = 8
SHIELD_CELL_H = 6
SHIELD_Y = 140

# Player lives/score
LIVES_START = 3
POINTS_BOTTOM = 10
POINTS_MIDDLE = 20
POINTS_TOP = 30

# UFO (bonus saucer)
UFO_MIN_DELAY = 6.0
UFO_MAX_DELAY = 15.0
UFO_SPEED = 160.0
UFO_POINTS_RANGE = (100, 300)

# ==================== Helpers ====================
def draw_filled_rect(x: float, y: float, w: float, h: float, color):
    """Arcade 3.x safe 'filled rectangle' via a thick line."""
    arcade.draw_line(x - w/2, y, x + w/2, y, color, line_width=h)

def circle_vs_rect(cx, cy, r, rx, ry, rw, rh) -> bool:
    """Circle vs axis-aligned rectangle (rect centered at rx,ry)."""
    halfw, halfh = rw/2, rh/2
    clamped_x = max(rx - halfw, min(cx, rx + halfw))
    clamped_y = max(ry - halfh, min(cy, ry + halfh))
    dx, dy = cx - clamped_x, cy - clamped_y
    return (dx*dx + dy*dy) <= (r*r)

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
    BOTTOM = auto()  # 10 points
    MIDDLE = auto()  # 20 points
    TOP = auto()     # 30 points

@dataclass
class Alien:
    x: float
    y: float
    kind: AlienKind
    w: float = ALIEN_W
    h: float = ALIEN_H
    alive: bool = True
    toggle: bool = False  # tiny blink anim

    @property
    def points(self):
        return {AlienKind.BOTTOM: POINTS_BOTTOM,
                AlienKind.MIDDLE: POINTS_MIDDLE,
                AlienKind.TOP: POINTS_TOP}[self.kind]

    @property
    def colors(self):
        return {AlienKind.BOTTOM: ALIEN_COLORS_BOT,
                AlienKind.MIDDLE: ALIEN_COLORS_MID,
                AlienKind.TOP: ALIEN_COLORS_TOP}[self.kind]

    def draw(self):
        c0, c1 = self.colors
        col = c0 if not self.toggle else c1
        draw_filled_rect(self.x, self.y, self.w, self.h, col)
        # antenna dots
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
        # Round the top corners a bit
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
        """Erase one (maybe neighbor) cell where bullet hits. Return True if absorbed."""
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
                    # Chip a neighbor occasionally for an organic erosion look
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

    def spawn(self, width: float, height: float):
        left_to_right = random.choice([True, False])
        self.y = height - 40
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

    def draw(self):
        if not self.active:
            return
        draw_filled_rect(self.x, self.y, 46, 12, UFO_COLOR)
        arcade.draw_circle_filled(self.x, self.y + 8, 8, UFO_COLOR)

class State(Enum):
    MENU = auto()
    PLAY = auto()
    WIN = auto()
    GAME_OVER = auto()
    PAUSED = auto()

# ==================== Game ====================
class SpaceInvadersUFO(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, "Space Invaders — UFO & Types (Arcade 3.x)", resizable=True)
        self.background_color = BG

        # Player
        self.px = WIDTH/2
        self.py = 60
        self.left = False
        self.right = False
        self.cooldown = 0.0
        self.lives = LIVES_START

        # Bullets
        self.bullets: list[Bullet] = []         # player bullets
        self.enemy_bullets: list[Bullet] = []   # alien bullets

        # Aliens
        self.aliens: list[Alien] = []
        self.alien_dx = ALIEN_SPEED_BASE

        # Shields
        self.shields: list[ShieldGrid] = []

        # UFO
        self.ufo = UFO()
        self.next_ufo_time = time.time() + random.uniform(UFO_MIN_DELAY, UFO_MAX_DELAY)

        # UI / state
        self.score = 0
        self.wave = 1
        self.state = State.MENU

        self.text_title = arcade.Text("SPACE INVADERS", self.width/2, self.height*0.65,
                                      arcade.color.LIGHT_GREEN, 48, anchor_x="center")
        self.text_prompt = arcade.Text("SPACE to start • ←/→ or A/D • SPACE/Click shoot • P pause • M mute",
                                       self.width/2, self.height*0.50, UI_COLOR, 14, anchor_x="center")
        self.text_over = arcade.Text("GAME OVER", self.width/2, self.height/2,
                                     arcade.color.RED, 56, anchor_x="center", anchor_y="center")
        self.text_win = arcade.Text("WAVE CLEARED!", self.width/2, self.height/2,
                                    arcade.color.GOLD, 48, anchor_x="center", anchor_y="center")
        self.text_score = arcade.Text("SCORE: 0", 12, self.height-28, UI_COLOR, 16)
        self.text_lives = arcade.Text("LIVES: 0", 140, self.height-28, UI_COLOR, 16)
        self.text_wave = arcade.Text("WAVE: 1", 240, self.height-28, UI_COLOR, 16)
        self.text_hint = arcade.Text("ESC quit • M mute", self.width-16, 16, UI_COLOR, 12, anchor_x="right")

        # Sounds (optional)
        self.muted = False
        self.snd_shoot = self.snd_explode = self.snd_hit = self.snd_ufo = None
        try:
            self.snd_shoot   = arcade.load_sound(":resources:sounds/laser1.wav")
            self.snd_explode = arcade.load_sound(":resources:sounds/explosion1.wav")
            self.snd_hit     = arcade.load_sound(":resources:sounds/hit5.wav")
            self.snd_ufo     = arcade.load_sound(":resources:sounds/upgrade5.wav")
        except Exception:
            pass

        # Enemy fire control
        self.enemy_fire_rate = ALIEN_FIRE_PER_SEC_BASE

        self._build_wave()

    # ---------- Wave setup ----------
    def _build_wave(self):
        # Formation & difficulty for this wave
        rows = ALIEN_ROWS_BASE + max(0, (self.wave - 1) // 2)  # +1 row every 2 waves
        cols = ALIENS_PER_ROW_BASE + ((self.wave - 1) % 2)     # alternate 10/11 per row
        rows = min(rows, 7)
        cols = min(cols, 12)

        w_spacing = max(56, ALIEN_W_SPACING - (self.wave - 1) * 2)
        h_spacing = max(44, ALIEN_H_SPACING - (self.wave - 1) * 1)

        self.alien_dx = ALIEN_SPEED_BASE * (1.0 + 0.15 * (self.wave - 1))
        self.enemy_fire_rate = ALIEN_FIRE_PER_SEC_BASE * (1.0 + 0.20 * (self.wave - 1))

        # Build alien grid centered; assign kinds by row: top→TOP, middle→MIDDLE, bottom→BOTTOM
        self.aliens.clear()
        total_w = (cols - 1) * w_spacing
        start_x = self.width/2 - total_w/2
        y = ALIEN_START_Y
        for r in range(rows):
            # map row index to type: upper third TOP, middle third MIDDLE, rest BOTTOM
            frac = r / max(1, rows - 1)
            if frac < 0.34:
                kind = AlienKind.TOP
            elif frac < 0.67:
                kind = AlienKind.MIDDLE
            else:
                kind = AlienKind.BOTTOM
            x = start_x
            for _ in range(cols):
                self.aliens.append(Alien(x=x, y=y, kind=kind))
                x += w_spacing
            y -= h_spacing

        # Shields
        self.shields.clear()
        if SHIELD_COUNT > 0:
            gap = self.width / (SHIELD_COUNT + 1)
            for i in range(SHIELD_COUNT):
                sx = gap * (i+1)
                self.shields.append(ShieldGrid(center_x=sx, base_y=SHIELD_Y))

        # Bullets & UFO timing
        self.bullets.clear()
        self.enemy_bullets.clear()
        self.ufo.active = False
        self.next_ufo_time = time.time() + random.uniform(UFO_MIN_DELAY, UFO_MAX_DELAY)

    # ---------- Draw ----------
    def on_draw(self):
        self.clear()

        # Border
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
        self.ufo.draw()

        # UI
        self.text_score.text = f"SCORE: {self.score}"
        self.text_lives.text = f"LIVES: {self.lives}"
        self.text_wave.text = f"WAVE: {self.wave}"
        self.text_score.y = self.height - 28
        self.text_lives.y = self.height - 28
        self.text_wave.y = self.height - 28
        self.text_hint.x = self.width - 16

        self.text_score.draw()
        self.text_lives.draw()
        self.text_wave.draw()
        self.text_hint.draw()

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

        # Player move
        dx = 0.0
        if self.left and not self.right:
            dx = -PLAYER_SPEED * dt
        elif self.right and not self.left:
            dx = PLAYER_SPEED * dt
        self.px = max(PLAYER_W/2, min(self.width - PLAYER_W/2, self.px + dx))

        # Cooldown
        self.cooldown = max(0.0, self.cooldown - dt)

        # Update bullets
        for b in self.bullets:
            b.update(dt)
        for b in self.enemy_bullets:
            b.update(dt)

        # Cull offscreen
        self.bullets = [b for b in self.bullets if -10 <= b.y <= self.height + 10]
        self.enemy_bullets = [b for b in self.enemy_bullets if -10 <= b.y <= self.height + 10]

        # Aliens
        alive = [a for a in self.aliens if a.alive]
        if not alive:
            # Wave cleared → next wave
            self.state = State.WIN
            return

        # Stronger classic speed ramp as aliens die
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

        # If aliens reach player line → game over
        if any(a.y - a.h/2 <= self.py + PLAYER_H/2 for a in alive):
            self.state = State.GAME_OVER
            return

        # Enemy shooting (rate spread over alive aliens)
        shots_expected = self.enemy_fire_rate * dt
        n_shots = 0
        acc = shots_expected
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

        # Collisions: player bullets vs shields/UFO/aliens
        next_bullets = []
        for b in self.bullets:
            if not b.friendly:
                next_bullets.append(b)
                continue
            hit = False
            # shields first
            for s in self.shields:
                if s.any_cells() and s.hit(b.x, b.y, b.r):
                    self._play(self.snd_hit)
                    hit = True
                    break
            if hit:
                continue
            # UFO
            if self.ufo.active and circle_vs_rect(b.x, b.y, b.r, self.ufo.x, self.ufo.y, 46, 12):
                self.score += self.ufo.points
                self.ufo.active = False
                self._play(self.snd_explode)
                continue
            # aliens
            for a in self.aliens:
                if a.alive and circle_vs_rect(b.x, b.y, b.r, a.x, a.y, a.w, a.h):
                    a.alive = False
                    self.score += a.points
                    self._play(self.snd_explode)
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
                    blocked = True
                    break
            if blocked:
                continue
            if circle_vs_rect(b.x, b.y, b.r, self.px, self.py, PLAYER_W, PLAYER_H):
                # player hit
                self.lives -= 1
                self._play(self.snd_explode)
                if self.lives <= 0:
                    self.state = State.GAME_OVER
                    return
                # brief grace: clear enemy bullets & center player
                self.enemy_bullets.clear()
                self.px = self.width/2
            else:
                next_enemy.append(b)
        self.enemy_bullets = next_enemy

    # ---------- Input ----------
    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()
            return

        if self.state == State.MENU:
            if key == arcade.key.SPACE:
                self._start_game()
            return

        if key == arcade.key.P:
            self.state = State.PAUSED if self.state == State.PLAY else State.PLAY
            return
        if key == arcade.key.M:
            self.muted = not self.muted
            return

        if self.state == State.WIN:
            if key == arcade.key.SPACE:
                self.wave += 1
                self.state = State.PLAY
                self._build_wave()
            return
        if self.state == State.GAME_OVER:
            if key == arcade.key.SPACE:
                self.wave = 1
                self.lives = LIVES_START
                self.score = 0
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

    # Mouse: move & click to shoot
    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        if self.state == State.PLAY:
            self.px = max(PLAYER_W/2, min(self.width - PLAYER_W/2, x))

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        if self.state == State.MENU and button == arcade.MOUSE_BUTTON_LEFT:
            self._start_game()
            return
        if self.state == State.WIN and button == arcade.MOUSE_BUTTON_LEFT:
            self.wave += 1
            self.state = State.PLAY
            self._build_wave()
            return
        if self.state == State.PLAY and button == arcade.MOUSE_BUTTON_LEFT:
            self._shoot()

    # ---------- Resize ----------
    def on_resize(self, width: float, height: float):
        super().on_resize(width, height)
        self.px = max(PLAYER_W/2, min(width - PLAYER_W/2, self.px))

    # ---------- Helpers ----------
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
        self.bullets.append(Bullet(self.px, self.py + PLAYER_H/2 + 12,
                                   BULLET_SPEED, BULLET_RADIUS, True))
        self._play(self.snd_shoot)

    def _play(self, sound):
        if not self.muted and sound:
            try:
                arcade.play_sound(sound)
            except Exception:
                pass

if __name__ == "__main__":
    SpaceInvadersUFO()
    arcade.run()