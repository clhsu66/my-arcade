# Robotron 2084-ish — mouse-move + 8-way shoot keys (Arcade 3.3.2)
# Movement:  Mouse cursor (player follows your mouse)
# Shooting:  Q W E  |  A   D  |  Z X C   (8 directions)
#            Hold keys to auto-fire; combos allowed (e.g., W+D => up-right)
# Smart Bomb: B (3 per game)
# Start:      SPACE or Left click
# Pause:      P
# Restart:    R (after Game Over)
# Quit:       ESC
#
# Draw calls limited to Arcade 3.3.2-safe APIs: draw_circle_filled, draw_circle_outline,
# draw_polygon_filled, draw_line, arcade.Text. Vector art only; no external assets.

from __future__ import annotations
import math, random, tempfile, wave
from dataclasses import dataclass
from array import array
from typing import List, Optional, Tuple, Dict
import arcade

SCREEN_W, SCREEN_H = 960, 800
TITLE = "Robotron 2084-ish — Mouse Move + 8-way Keys"

# Timing
FIXED_DT = 1/120
MAX_ACCUM = 0.25

# Player (slower)
PLAYER_RADIUS = 12
# Player follows mouse directly, so no PLAYER_SPEED is needed.

# Bullets (slower)
BULLET_SPEED = 620.0
FIRE_COOLDOWN = 0.09
MAX_BULLETS = 18

# Enemies (slower)
GRUNT_RADIUS = 11
ENFORCER_RADIUS = 12
HULK_RADIUS = 16
SPARK_RADIUS = 4

GRUNT_SPEED_BASE = 90.0
ENFORCER_SPEED = 90.0
HULK_SPEED = 60.0
SPARK_SPEED = 260.0
ENFORCER_FIRE_COOLDOWN = (0.8, 1.5)  # random range, slower

# Humans
HUMAN_RADIUS = 9

# Spawn & waves
EDGE_SPAWN_MARGIN = 40
SAFE_SPAWN_DIST = 150
START_LIVES = 3
START_BOMBS = 3

WAVE_GRUNTS = 16
WAVE_ENFORCERS = 4
WAVE_HULKS = 2
WAVE_HUMANS = 8

WAVE_GRUNT_INC = 4
WAVE_ENFORCER_INC = 1
WAVE_HULK_INC = 1
WAVE_HUMAN_INC = 1

# Scoring
SCORE_GRUNT = 100
SCORE_ENFORCER = 200
SCORE_HUMAN = 500
SCORE_WAVE = 1000

# Colors
COL_BG = (0, 0, 0)
COL_PLAYER = arcade.color.CYAN
COL_PLAYER_OUT = arcade.color.WHITE
COL_BULLET = arcade.color.ELECTRIC_BLUE
COL_GRUNT = arcade.color.RED
COL_ENFORCER = arcade.color.ORANGE
COL_SPARK = arcade.color.YELLOW
COL_HULK = arcade.color.AVOCADO
COL_HUMAN = arcade.color.LIGHT_SKY_BLUE
COL_HUD = arcade.color.LIGHT_GREEN

# -------- helpers ----------
def clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v
def length(x, y): return math.hypot(x, y)
def norm_vec(dx, dy):
    d = math.hypot(dx, dy)
    if d == 0: return 0.0, 0.0
    return dx / d, dy / d

# -------- simple beep SFX (inline wavs) ----------
class SFX:
    def __init__(self):
        self.muted = False
        self.cache: Dict[str, arcade.Sound] = {}
        try:
            self._add("fire", 1320, 0.03, 0.20)
            self._add("hit", 880, 0.05, 0.22)
            self._add("kill", 220, 0.12, 0.28)
            self._add("rescue", 660, 0.10, 0.24)
            self._add("bonus", 990, 0.20, 0.22)
            self._add("over", 160, 0.35, 0.25)
            self._add("bomb", 80, 0.50, 0.35)
        except Exception:
            self.muted = True
            self.cache.clear()

    @staticmethod
    def _make_square(freq: float, dur: float, volume: float = 0.3, sr: int = 44100) -> str:
        n = int(sr * dur)
        amp = int(32767 * max(0, min(1, volume)))
        buf = array('h')
        inc = 2 * math.pi * freq / sr
        ph = 0.0
        for _ in range(n):
            buf.append(amp if math.sin(ph) >= 0 else -amp)
            ph += inc
        f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav"); f.close()
        with wave.open(f.name, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes(buf.tobytes())
        return f.name

    def _add(self, key, freq, dur, vol):
        try:
            p = self._make_square(freq, dur, vol)
            self.cache[key] = arcade.Sound(p, streaming=False)
        except Exception:
            self.muted = True

    def play(self, key, volume=0.2):
        if self.muted: return
        snd = self.cache.get(key)
        if snd:
            try: arcade.play_sound(snd, volume=volume)
            except Exception:
                self.muted = True

# -------- entities ----------
@dataclass
class Bullet:
    x: float; y: float; vx: float; vy: float; alive: bool=True
    def update(self, dt: float):
        if not self.alive: return
        self.x += self.vx * dt; self.y += self.vy * dt
        if self.x < -10 or self.x > SCREEN_W+10 or self.y < -10 or self.y > SCREEN_H+10:
            self.alive = False
    def draw(self):
        if not self.alive: return
        arcade.draw_line(self.x-4, self.y, self.x+4, self.y, COL_BULLET, 2)
        arcade.draw_line(self.x, self.y-4, self.x, self.y+4, COL_BULLET, 2)

@dataclass
class Spark:
    x: float; y: float; vx: float; vy: float; alive: bool=True
    def update(self, dt: float):
        if not self.alive: return
        self.x += self.vx * dt; self.y += self.vy * dt
        if self.x < -8 or self.x > SCREEN_W+8 or self.y < -8 or self.y > SCREEN_H+8:
            self.alive = False
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, SPARK_RADIUS, COL_SPARK)

@dataclass
class Grunt:
    x: float; y: float; speed: float; alive: bool=True
    def update(self, dt: float, px: float, py: float):
        if not self.alive: return
        dx, dy = px - self.x, py - self.y
        nx, ny = norm_vec(dx, dy)
        self.x += nx * self.speed * dt
        self.y += ny * self.speed * dt
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, GRUNT_RADIUS, COL_GRUNT)
        arcade.draw_circle_outline(self.x, self.y, GRUNT_RADIUS+1, arcade.color.WHITE, 1)

@dataclass
class Enforcer:
    x: float; y: float; vx: float; vy: float; fire_cd: float; alive: bool=True
    def update(self, dt: float, px: float, py: float, sparks: List[Spark]):
        if not self.alive: return
        self.x += self.vx * dt; self.y += self.vy * dt
        if self.x < EDGE_SPAWN_MARGIN or self.x > SCREEN_W-EDGE_SPAWN_MARGIN: self.vx *= -1
        if self.y < EDGE_SPAWN_MARGIN or self.y > SCREEN_H-EDGE_SPAWN_MARGIN: self.vy *= -1
        self.fire_cd -= dt
        if self.fire_cd <= 0.0:
            self.fire_cd = random.uniform(*ENFORCER_FIRE_COOLDOWN)
            # shoot toward player with spread
            dx, dy = px - self.x, py - self.y
            nx, ny = norm_vec(dx, dy)
            ang = math.atan2(ny, nx) + random.uniform(-0.30, 0.30)
            vx = math.cos(ang)*SPARK_SPEED
            vy = math.sin(ang)*SPARK_SPEED
            sparks.append(Spark(self.x, self.y, vx, vy))
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, ENFORCER_RADIUS, COL_ENFORCER)
        arcade.draw_line(self.x-12, self.y, self.x+12, self.y, arcade.color.WHITE, 2)

@dataclass
class Hulk:
    x: float; y: float; vx: float; vy: float; alive: bool=True
    def update(self, dt: float):
        if not self.alive: return
        self.x += self.vx * dt; self.y += self.vy * dt
        # bounce off walls
        if self.x < 20 or self.x > SCREEN_W-20: self.vx *= -1
        if self.y < 20 or self.y > SCREEN_H-20: self.vy *= -1
    def draw(self):
        if not self.alive: return
        half = HULK_RADIUS
        pts = [(self.x-half, self.y-half), (self.x+half, self.y-half),
               (self.x+half, self.y+half), (self.x-half, self.y+half)]
        arcade.draw_polygon_filled(pts, COL_HULK)
        arcade.draw_circle_outline(self.x, self.y, HULK_RADIUS+2, arcade.color.DARK_SPRING_GREEN, 2)

@dataclass
class Human:
    x: float; y: float; rescued: bool=False
    def draw(self):
        if self.rescued: return
        arcade.draw_circle_filled(self.x, self.y, HUMAN_RADIUS, COL_HUMAN)
        arcade.draw_line(self.x-8, self.y-8, self.x+8, self.y-8, arcade.color.WHITE, 2)

# -------- main game ----------
class RobotronGame(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_W, SCREEN_H, TITLE, update_rate=1/120)
        arcade.set_background_color(COL_BG)
        self.sfx = SFX()

        # player (follows mouse)
        self.px = SCREEN_W/2; self.py = SCREEN_H/2
        self._mouse_pos = (self.px, self.py)

        # fire state
        self.fire_cd = 0.0
        self.fire_keys: Dict[int, bool] = {  # active shoot buttons
            arcade.key.Q: False, arcade.key.W: False, arcade.key.E: False,
            arcade.key.A: False,                  arcade.key.D: False,
            arcade.key.Z: False, arcade.key.X: False, arcade.key.C: False,
        }
        self.bombs = START_BOMBS

        # mobs & lists
        self.bullets: List[Bullet] = []
        self.sparks: List[Spark] = []
        self.grunts: List[Grunt] = []
        self.enforcers: List[Enforcer] = []
        self.hulks: List[Hulk] = []
        self.humans: List[Human] = []

        # game state
        self.wave = 1
        self.lives = START_LIVES
        self.score = 0
        self.state = "WAIT"  # WAIT / PLAY / PAUSE / OVER
        self.accum = 0.0

        # HUD
        self.txt_lives = arcade.Text("", 10, SCREEN_H-28, COL_HUD, 16)
        self.txt_score = arcade.Text("", 10, SCREEN_H-52, COL_HUD, 16)
        self.txt_wave  = arcade.Text("", SCREEN_W-160, SCREEN_H-28, COL_HUD, 16)
        self.txt_bomb  = arcade.Text("", SCREEN_W-160, SCREEN_H-52, COL_HUD, 16)

        self.start_wave(full=True)

    # ----- wave setup -----
    def start_wave(self, *, full: bool):
        if full:
            self.wave = 1
            self.lives = START_LIVES
            self.score = 0
            self.bombs = START_BOMBS

        # clear lists
        self.bullets.clear(); self.sparks.clear()
        self.grunts.clear(); self.enforcers.clear(); self.hulks.clear()
        self.humans.clear()

        # place humans
        n_hum = WAVE_HUMANS + (self.wave-1)*WAVE_HUMAN_INC
        for _ in range(n_hum):
            x, y = self._rand_safe_pos(self.px, self.py, SAFE_SPAWN_DIST*0.8)
            self.humans.append(Human(x, y))

        # spawn enemies
        n_g = WAVE_GRUNTS + (self.wave-1)*WAVE_GRUNT_INC
        n_e = WAVE_ENFORCERS + (self.wave-1)*WAVE_ENFORCER_INC
        n_h = WAVE_HULKS + (self.wave-1)*WAVE_HULK_INC

        for _ in range(n_g):
            x, y = self._spawn_edge_away(self.px, self.py)
            spd = GRUNT_SPEED_BASE + 5*(self.wave-1)
            self.grunts.append(Grunt(x, y, spd))
        for _ in range(n_e):
            x, y = self._spawn_edge_away(self.px, self.py)
            ang = random.random()*math.tau
            vx = math.cos(ang)*ENFORCER_SPEED; vy = math.sin(ang)*ENFORCER_SPEED
            cd = random.uniform(*ENFORCER_FIRE_COOLDOWN)
            self.enforcers.append(Enforcer(x, y, vx, vy, cd))
        for _ in range(n_h):
            x, y = self._spawn_edge_away(self.px, self.py)
            ang = random.random()*math.tau
            vx = math.cos(ang)*HULK_SPEED; vy = math.sin(ang)*HULK_SPEED
            self.hulks.append(Hulk(x, y, vx, vy))

        self.px, self.py = SCREEN_W/2, SCREEN_H/2
        self._mouse_pos = (self.px, self.py)
        self.state = "WAIT"
        self._hud_update()

    def _spawn_edge_away(self, ax: float, ay: float) -> Tuple[float,float]:
        for _ in range(200):
            side = random.choice(["L","R","T","B"])
            if side == "L": x = random.uniform(0, EDGE_SPAWN_MARGIN); y = random.uniform(0, SCREEN_H)
            elif side == "R": x = random.uniform(SCREEN_W-EDGE_SPAWN_MARGIN, SCREEN_W); y = random.uniform(0, SCREEN_H)
            elif side == "T": x = random.uniform(0, SCREEN_W); y = random.uniform(SCREEN_H-EDGE_SPAWN_MARGIN, SCREEN_H)
            else: x = random.uniform(0, SCREEN_W); y = random.uniform(0, EDGE_SPAWN_MARGIN)
            if math.hypot(x-ax, y-ay) >= SAFE_SPAWN_DIST:
                return x, y
        return random.uniform(0, SCREEN_W), random.uniform(0, SCREEN_H)

    def _rand_safe_pos(self, ax: float, ay: float, safe_dist: float) -> Tuple[float,float]:
        for _ in range(200):
            x = random.uniform(60, SCREEN_W-60); y = random.uniform(60, SCREEN_H-60)
            if math.hypot(x-ax, y-ay) >= safe_dist: return x, y
        return ax+safe_dist, ay

    # ----- update -----
    def on_update(self, dt: float):
        self.accum = min(self.accum + dt, MAX_ACCUM)
        while self.accum >= FIXED_DT:
            self.step(FIXED_DT)
            self.accum -= FIXED_DT

    def step(self, dt: float):
        if self.state in ("WAIT","PAUSE","OVER"):
            return

        # Mouse-driven movement: player = mouse (clamped)
        mx, my = self._mouse_pos
        self.px = clamp(mx, 10, SCREEN_W-10)
        self.py = clamp(my, 10, SCREEN_H-10)

        # Shooting (8-way): sum active shoot keys → direction → fire
        self.fire_cd -= dt
        sx, sy = self._shoot_dir_vector()
        if (sx != 0 or sy != 0) and self.fire_cd <= 0 and len([b for b in self.bullets if b.alive]) < MAX_BULLETS:
            nx, ny = norm_vec(sx, sy)
            self.bullets.append(Bullet(self.px, self.py, nx*BULLET_SPEED, ny*BULLET_SPEED))
            self.fire_cd = FIRE_COOLDOWN
            self.sfx.play("fire")

        # update bullets/sparks
        for b in self.bullets: b.update(dt)
        self.bullets = [b for b in self.bullets if b.alive]
        for s in self.sparks: s.update(dt)
        self.sparks = [s for s in self.sparks if s.alive]

        # enemies
        for g in self.grunts: g.update(dt, self.px, self.py)
        for e in self.enforcers: e.update(dt, self.px, self.py, self.sparks)
        for h in self.hulks: h.update(dt)

        # collisions
        self._collisions()

        # wave complete?
        if not any(g.alive for g in self.grunts) and not any(e.alive for e in self.enforcers) and not any(s.alive for s in self.sparks):
            self.score += SCORE_WAVE + 100*sum(not hu.rescued for hu in self.humans)
            self.sfx.play("bonus")
            self.wave += 1
            self.start_wave(full=False)
            self.state = "WAIT"

        self._hud_update()

    # ----- shooting direction -----
    def _shoot_dir_vector(self) -> Tuple[int, int]:
        # Map keys to directional components; allow combos (e.g., W+D)
        up = self.fire_keys[arcade.key.W]
        down = self.fire_keys[arcade.key.X]
        left = self.fire_keys[arcade.key.A]
        right = self.fire_keys[arcade.key.D]
        up |= self.fire_keys[arcade.key.Q] or self.fire_keys[arcade.key.E]
        down |= self.fire_keys[arcade.key.Z] or self.fire_keys[arcade.key.C]
        left |= self.fire_keys[arcade.key.Q] or self.fire_keys[arcade.key.Z]
        right |= self.fire_keys[arcade.key.E] or self.fire_keys[arcade.key.C]

        sx = (-1 if left else 0) + (1 if right else 0)
        sy = (1 if up else 0) + (-1 if down else 0)
        return sx, sy

    # ----- collisions -----
    def _kill_player(self):
        self.lives -= 1
        self.sfx.play("over")
        if self.lives < 0:
            self.state = "OVER"
        else:
            # reset to center; keep the wave
            self.px, self.py = SCREEN_W/2, SCREEN_H/2
            self._mouse_pos = (self.px, self.py)
            self.bullets.clear()
            self.sparks.clear()
            self.state = "WAIT"

    def _collisions(self):
        # bullets vs grunts/enforcers (hulks are invulnerable)
        for b in self.bullets:
            if not b.alive: continue
            for g in self.grunts:
                if g.alive and (g.x-b.x)**2 + (g.y-b.y)**2 <= (GRUNT_RADIUS+5)**2:
                    g.alive = False; b.alive = False
                    self.score += SCORE_GRUNT; self.sfx.play("kill"); break
            if not b.alive: continue
            for e in self.enforcers:
                if e.alive and (e.x-b.x)**2 + (e.y-b.y)**2 <= (ENFORCER_RADIUS+5)**2:
                    e.alive = False; b.alive = False
                    self.score += SCORE_ENFORCER; self.sfx.play("kill"); break

        # player vs sparks / enemies
        pr = PLAYER_RADIUS
        for s in self.sparks:
            if s.alive and (s.x-self.px)**2 + (s.y-self.py)**2 <= (SPARK_RADIUS+pr)**2:
                self._kill_player(); return
        for g in self.grunts:
            if g.alive and (g.x-self.px)**2 + (g.y-self.py)**2 <= (GRUNT_RADIUS+pr)**2:
                self._kill_player(); return
        for e in self.enforcers:
            if e.alive and (e.x-self.px)**2 + (e.y-self.py)**2 <= (ENFORCER_RADIUS+pr)**2:
                self._kill_player(); return
        for h in self.hulks:
            if h.alive and (h.x-self.px)**2 + (h.y-self.py)**2 <= (HULK_RADIUS+pr+2)**2:
                self._kill_player(); return

        # rescue humans; hulks crush humans they touch
        for hu in self.humans:
            if hu.rescued: continue
            if (hu.x-self.px)**2 + (hu.y-self.py)**2 <= (HUMAN_RADIUS+pr)**2:
                hu.rescued = True; self.score += SCORE_HUMAN; self.sfx.play("rescue")
            else:
                for h in self.hulks:
                    if h.alive and (hu.x-h.x)**2 + (hu.y-h.y)**2 <= (HUMAN_RADIUS+HULK_RADIUS)**2:
                        hu.rescued = True  # crushed
                        break

    # ----- input -----
    def on_draw(self):
        self.clear()
        # Humans behind
        for hu in self.humans: hu.draw()
        # Enemies
        for h in self.hulks: h.draw()
        for g in self.grunts: g.draw()
        for e in self.enforcers: e.draw()
        for s in self.sparks: s.draw()
        # Player
        self._draw_player()
        # Bullets on top
        for b in self.bullets: b.draw()
        # HUD
        self.txt_lives.draw(); self.txt_score.draw(); self.txt_wave.draw(); self.txt_bomb.draw()

        if self.state == "WAIT":
            arcade.draw_text("PRESS SPACE OR CLICK TO START", SCREEN_W/2, SCREEN_H/2+20,
                             arcade.color.YELLOW, 28, anchor_x="center")
            arcade.draw_text("Move: Mouse cursor  |  Shoot: QWE/AD/ZXC (hold)  |  Smart Bomb: B",
                             SCREEN_W/2, SCREEN_H/2-18, arcade.color.LIGHT_GRAY, 16, anchor_x="center")
        elif self.state == "PAUSE":
            arcade.draw_text("PAUSED — Press P", SCREEN_W/2, SCREEN_H/2,
                             arcade.color.WHITE, 30, anchor_x="center")
        elif self.state == "OVER":
            arcade.draw_text("GAME OVER — Press R", SCREEN_W/2, SCREEN_H/2,
                             arcade.color.WHITE, 34, anchor_x="center")

    def _draw_player(self):
        x, y = self.px, self.py
        arcade.draw_circle_filled(x, y, PLAYER_RADIUS, COL_PLAYER)
        arcade.draw_circle_outline(x, y, PLAYER_RADIUS+2, COL_PLAYER_OUT, 2)
        # indicate current shoot direction
        sx, sy = self._shoot_dir_vector()
        if sx != 0 or sy != 0:
            nx, ny = norm_vec(sx, sy)
            arcade.draw_line(x, y, x+nx*24, y+ny*24, COL_PLAYER_OUT, 2)

    def _hud_update(self):
        self.txt_lives.text = f"Lives: {self.lives}"
        self.txt_score.text = f"Score: {self.score}"
        self.txt_wave.text  = f"Wave: {self.wave}"
        self.txt_bomb.text  = f"Bombs: {self.bombs}"

    def on_key_press(self, key: int, modifiers: int):
        if key == arcade.key.ESCAPE: arcade.exit()

        if key in self.fire_keys:
            self.fire_keys[key] = True

        if key == arcade.key.SPACE:
            if self.state == "WAIT": self.state = "PLAY"
            elif self.state == "OVER": self.start_wave(full=True)
        if key == arcade.key.P:
            if self.state == "PLAY": self.state = "PAUSE"
            elif self.state == "PAUSE": self.state = "PLAY"
        if key == arcade.key.R and self.state == "OVER":
            self.start_wave(full=True)
        if key == arcade.key.B and self.state == "PLAY" and self.bombs > 0:
            self._smart_bomb()

    def on_key_release(self, key: int, modifiers: int):
        if key in self.fire_keys:
            self.fire_keys[key] = False

    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        self._mouse_pos = (x, y)

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        self._mouse_pos = (x, y)
        if button == arcade.MOUSE_BUTTON_LEFT:
            if self.state == "WAIT": self.state = "PLAY"
            elif self.state == "OVER": self.start_wave(full=True)

    # ----- smart bomb -----
    def _smart_bomb(self):
        self.bombs -= 1
        killed = 0
        for g in self.grunts:
            if g.alive: g.alive = False; killed += 1
        for e in self.enforcers:
            if e.alive: e.alive = False; killed += 1
        for s in self.sparks:
            s.alive = False
        # hulks survive
        self.score += killed * 50
        self.sfx.play("bomb")
        self._hud_update()

# -------- main --------
if __name__ == "__main__":
    game = RobotronGame()
    game.run()