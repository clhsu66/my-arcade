# Missile Command — Classic-Style (Arcade 3.3.2 compatible)
# Controls:
#  - Mouse moves crosshair
#  - Left click: fire from nearest alive base with ammo
#  - Keys 1/2/3: fire from left/center/right base explicitly
#  - SPACE: start wave (and after life loss)
#  - R: restart after GAME OVER
#  - ESC: quit
from __future__ import annotations
import math, random, tempfile, wave
from dataclasses import dataclass
from array import array
from typing import List, Tuple
import arcade

# ---------------- Window / World ----------------
SCREEN_W, SCREEN_H = 900, 900
TITLE = "Missile Command — Classic-Style (Arcade)"

GROUND_Y = 120               # baseline where cities/bases sit
CITY_W, CITY_H = 48, 36
BASE_R = 22                  # base visual radius (collision is smaller)
SAFE_MARGIN = 40             # keep spawns away from edges a bit

# Gameplay
FIXED_DT = 1/120
MAX_ACCUM = 0.25

BASE_AMMO = 10
PLAYER_LIVES = 3

INTERCEPT_SPEED = 380.0      # px/s (to the goal point)
ENEMY_SPEED_MIN = 90.0
ENEMY_SPEED_MAX = 140.0

EXPLODE_GROW = 180.0         # px/s
EXPLODE_SHRINK = 140.0       # px/s
EXPLODE_MAX_R = 65.0
ENEMY_BLAST_R = 55.0         # on ground impact (radius of damage)

# Wave scaling
WAVE_ENEMIES_BASE = 18
WAVE_ENEMIES_PER_WAVE = 6
WAVE_SIMULTANEOUS_BASE = 3
WAVE_SIMULTANEOUS_PER_WAVE = 1
SPLIT_CHANCE_BASE = 0.0
SPLIT_CHANCE_PER_WAVE = 0.08  # by wave 4 you start seeing splits
SPLIT_MIN_Y = SCREEN_H * 0.45
SPLIT_MAX_Y = SCREEN_H * 0.75

# Scoring
SCORE_ENEMY_KILL = 25
SCORE_CITY_SAVED = 100
SCORE_AMMO_LEFT = 5

# Colors
COL_BG = (0, 0, 0)
COL_GROUND = (20, 20, 20)
COL_CITY = arcade.color.LIGHT_GRAY
COL_CITY_DEAD = arcade.color.DARK_SLATE_GRAY
COL_BASE = arcade.color.DARK_ORANGE
COL_BASE_DEAD = (50, 20, 0)
COL_ENEMY = arcade.color.SALMON
COL_INTERCEPT = arcade.color.BABY_BLUE
COL_EXPLODE = arcade.color.GOLD
COL_EXPLODE_OUT = arcade.color.WHITE_SMOKE
COL_HUD = arcade.color.AMAZON

# ---------------- Small helpers ----------------
def clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v
def length(x, y): return math.hypot(x, y)
def norm(x, y):
    d = math.hypot(x, y)
    if d < 1e-6: return 0.0, 0.0
    return x / d, y / d

# ---------------- Sound (tiny beeps; safe on 3.3.2/mac) ----------------
class SFX:
    def __init__(self):
        self.muted = False
        self.sounds = {}
        try:
            self._add("launch", 880, 0.05, 0.22)
            self._add("boom", 220, 0.18, 0.28)
            self._add("city", 110, 0.25, 0.30)
            self._add("over", 160, 0.35, 0.25)
        except Exception:
            self.muted = True
            self.sounds.clear()

    @staticmethod
    def _make_square(freq: float, duration: float, volume: float = 0.3, sr: int = 44100) -> str:
        n = int(sr * duration)
        amp = int(32767 * max(0, min(1, volume)))
        buf = array('h')
        inc = 2 * math.pi * freq / sr
        ph = 0.0
        for _ in range(n):
            buf.append(amp if math.sin(ph) >= 0 else -amp)
            ph += inc
        f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
        f.close()
        with wave.open(f.name, 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes(buf.tobytes())
        return f.name

    def _add(self, key, freq, dur, vol):
        try:
            path = self._make_square(freq, dur, vol)
            self.sounds[key] = arcade.Sound(path, streaming=False)
        except Exception:
            self.muted = True

    def play(self, key, volume=0.18):
        if self.muted: return
        s = self.sounds.get(key)
        if s:
            try:
                arcade.play_sound(s, volume=volume)
            except Exception:
                self.muted = True

# ---------------- Entities ----------------
@dataclass
class Explosion:
    x: float; y: float
    r: float = 2.0
    phase: int = 0  # 0=grow, 1=shrink, 2=dead
    friendly: bool = True

    def update(self, dt: float):
        if self.phase == 0:
            self.r += EXPLODE_GROW * dt
            if self.r >= EXPLODE_MAX_R:
                self.phase = 1
        elif self.phase == 1:
            self.r -= EXPLODE_SHRINK * dt
            if self.r <= 0:
                self.phase = 2

    def alive(self) -> bool:
        return self.phase != 2

    def hits_point(self, px: float, py: float) -> bool:
        return (self.x - px) ** 2 + (self.y - py) ** 2 <= self.r ** 2

    def draw(self):
        if self.phase == 2: return
        arcade.draw_circle_filled(self.x, self.y, max(self.r, 1.5), COL_EXPLODE)
        arcade.draw_circle_outline(self.x, self.y, max(self.r, 1.5), COL_EXPLODE_OUT, 2)

@dataclass
class Missile:
    # Base class for both enemy and interceptor "travelers"
    x: float; y: float
    tx: float; ty: float
    speed: float
    color: Tuple[int, int, int]
    trail: List[Tuple[float, float]]
    alive: bool = True
    can_split: bool = False  # enemy only

    def update(self, dt: float):
        if not self.alive: return
        dx, dy = self.tx - self.x, self.ty - self.y
        vx, vy = norm(dx, dy)
        step = self.speed * dt
        dist = math.hypot(dx, dy)
        if dist <= step:
            self.x, self.y = self.tx, self.ty
        else:
            self.x += vx * step
            self.y += vy * step
        # append to trail
        if not self.trail or length(self.x - self.trail[-1][0], self.y - self.trail[-1][1]) > 6:
            self.trail.append((self.x, self.y))
            if len(self.trail) > 64:
                del self.trail[0]

    def draw(self):
        if not self.trail: return
        # trail as connected segments
        for i in range(1, len(self.trail)):
            x1, y1 = self.trail[i - 1]; x2, y2 = self.trail[i]
            arcade.draw_line(x1, y1, x2, y2, self.color, 2.0)
        # head
        arcade.draw_circle_filled(self.x, self.y, 3.5, self.color)

@dataclass
class City:
    x: float; y: float
    alive: bool = True

    def rect_xywh(self) -> Tuple[float, float, float, float]:
        # x,y lower-left and width,height
        return self.x - CITY_W / 2, self.y, CITY_W, CITY_H

    def draw(self):
        x, y, w, h = self.rect_xywh()
        color = COL_CITY if self.alive else COL_CITY_DEAD
        # rectangle via polygon (LL, LR, UR, UL)
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        arcade.draw_polygon_filled(pts, color)

@dataclass
class Base:
    x: float; y: float
    ammo: int = BASE_AMMO
    alive: bool = True

    def draw(self):
        color = COL_BASE if self.alive else COL_BASE_DEAD
        # bunker as a trapezoid polygon
        top = self.y + BASE_R * 0.45
        pts = [
            (self.x - BASE_R, self.y),
            (self.x + BASE_R, self.y),
            (self.x + BASE_R * 0.4, top),
            (self.x - BASE_R * 0.4, top),
        ]
        arcade.draw_polygon_filled(pts, color)
        arcade.draw_circle_filled(self.x, self.y, 4, arcade.color.BLACK)
        # ammo pips
        if self.alive and self.ammo > 0:
            n = min(self.ammo, 10)
            for i in range(n):
                arcade.draw_circle_filled(self.x - BASE_R + 5 + i * 5, self.y - 10, 2, arcade.color.LIGHT_YELLOW)

# ---------------- Game ----------------
class MissileCommand(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_W, SCREEN_H, TITLE, update_rate=1/120)
        arcade.set_background_color(COL_BG)
        self.sfx = SFX()

        # world
        self.cities: List[City] = []
        self.bases: List[Base] = []
        self.enemies: List[Missile] = []
        self.intercepts: List[Missile] = []
        self.expl: List[Explosion] = []          # player explosions
        self.expl_enemy: List[Explosion] = []    # enemy ground-impact blasts

        # state
        self.wave = 1
        self.score = 0
        self.lives = PLAYER_LIVES
        self.state = "WAIT"   # WAIT / PLAY / BETWEEN / OVER
        self.sim_accum = 0.0
        self.aim_x = SCREEN_W / 2
        self.aim_y = SCREEN_H * 0.6

        # spawns
        self.to_spawn_total = 0
        self.spawn_left = 0
        self.spawn_interval = 0.6
        self.spawn_timer = 0.0
        self.spawn_cap = 3

        # HUD
        self.txt_score = arcade.Text("", 18, SCREEN_H - 30, COL_HUD, 16)
        self.txt_wave = arcade.Text("", SCREEN_W - 160, SCREEN_H - 30, COL_HUD, 16)
        self.txt_lives = arcade.Text("", 18, SCREEN_H - 54, COL_HUD, 16)

        self.reset_world(full=True)

    # ---------- setup / waves ----------
    def reset_world(self, *, full: bool):
        self.enemies.clear(); self.intercepts.clear()
        self.expl.clear(); self.expl_enemy.clear()

        if full:
            self.bases = [
                Base(SCREEN_W * 0.20, GROUND_Y - 4, BASE_AMMO, True),
                Base(SCREEN_W * 0.50, GROUND_Y - 4, BASE_AMMO, True),
                Base(SCREEN_W * 0.80, GROUND_Y - 4, BASE_AMMO, True),
            ]
            xs = [
                SCREEN_W * 0.10, SCREEN_W * 0.27,
                SCREEN_W * 0.40, SCREEN_W * 0.60,
                SCREEN_W * 0.73, SCREEN_W * 0.90,
            ]
            self.cities = [City(x, GROUND_Y) for x in xs]
        else:
            for b in self.bases:
                if b.alive:
                    b.ammo = BASE_AMMO

        self.schedule_wave()
        self.hud_update()

    def schedule_wave(self):
        self.state = "WAIT"  # wait for SPACE to start
        self.to_spawn_total = WAVE_ENEMIES_BASE + (self.wave - 1) * WAVE_ENEMIES_PER_WAVE
        self.spawn_left = self.to_spawn_total
        self.spawn_cap = min(WAVE_SIMULTANEOUS_BASE + (self.wave - 1) * WAVE_SIMULTANEOUS_PER_WAVE, 10)
        self.spawn_interval = max(0.25, 0.65 - (self.wave - 1) * 0.05)

    # ---------- spawners ----------
    def can_target(self) -> List[Tuple[float, float, str]]:
        targets = []
        for i, c in enumerate(self.cities):
            if c.alive:
                x, y, w, h = c.rect_xywh()
                targets.append((x + w / 2, y + 4, f"C{i}"))
        for i, b in enumerate(self.bases):
            if b.alive:
                targets.append((b.x, b.y + 6, f"B{i}"))
        return targets

    def spawn_enemy(self):
        targets = self.can_target()
        if not targets:
            return
        sx = random.uniform(SAFE_MARGIN, SCREEN_W - SAFE_MARGIN)
        sy = SCREEN_H - 5
        tx, ty, _ = random.choice(targets)
        speed = random.uniform(ENEMY_SPEED_MIN, ENEMY_SPEED_MAX) + 6 * (self.wave - 1)
        m = Missile(sx, sy, tx, ty, speed, COL_ENEMY, trail=[(sx, sy)], alive=True)
        split_chance = max(0.0, min(0.6, SPLIT_CHANCE_BASE + (self.wave - 1) * SPLIT_CHANCE_PER_WAVE))
        m.can_split = (random.random() < split_chance)
        self.enemies.append(m)

    def launch_intercept(self, bx: Base, target_x: float, target_y: float):
        if not bx.alive or bx.ammo <= 0: return
        bx.ammo -= 1
        m = Missile(bx.x, bx.y + 6, target_x, target_y, INTERCEPT_SPEED, COL_INTERCEPT, trail=[(bx.x, bx.y + 6)], alive=True)
        self.intercepts.append(m)
        self.sfx.play("launch")
        self.hud_update()

    # ---------- update ----------
    def on_update(self, dt: float):
        self.sim_accum = min(self.sim_accum + dt, MAX_ACCUM)
        while self.sim_accum >= FIXED_DT:
            self._step(FIXED_DT)
            self.sim_accum -= FIXED_DT

    def _step(self, dt: float):
        if self.state == "OVER":
            return
        if self.state == "WAIT":
            return
        if self.state == "BETWEEN":
            self.state = "WAIT"
            return

        # PLAYING
        now_targets = self.can_target()
        if not now_targets:
            # all cities & bases destroyed — lose a life / game over
            self.lives -= 1
            if self.lives < 0:
                self.state = "OVER"; self.sfx.play("over")
            else:
                for b in self.bases:
                    if b.alive: b.ammo = BASE_AMMO
                self.state = "WAIT"
            self.hud_update()
            return

        # spawn logic (limit simultaneous enemy warheads alive on screen)
        active_enemies = sum(1 for e in self.enemies if e.alive)
        if self.spawn_left > 0 and active_enemies < self.spawn_cap:
            self.spawn_timer -= dt
            if self.spawn_timer <= 0.0:
                self.spawn_enemy()
                self.spawn_left -= 1
                self.spawn_timer = self.spawn_interval

        # move missiles
        for m in self.enemies: m.update(dt)
        for m in self.intercepts: m.update(dt)

        # splits (branch two new warheads from a splitter)
        for m in list(self.enemies):
            if m.alive and m.can_split and SPLIT_MIN_Y <= m.y <= SPLIT_MAX_Y:
                m.can_split = False
                tgts = self.can_target()
                if len(tgts) >= 2:
                    t1 = random.choice(tgts)
                    t2 = random.choice([t for t in tgts if t != t1])
                    for t in (t1, t2):
                        nm = Missile(m.x, m.y, t[0], t[1], m.speed * 1.05, COL_ENEMY, trail=[(m.x, m.y)], alive=True)
                        self.enemies.append(nm)

        # detonations: intercepts create friendly explosion when they reach target
        for m in self.intercepts:
            if m.alive and length(m.x - m.tx, m.y - m.ty) <= 4.0:
                m.alive = False
                self.expl.append(Explosion(m.x, m.y, r=2.0, phase=0, friendly=True))
                self.sfx.play("boom")

        # enemy missiles vs player explosions / ground
        for e in self.enemies:
            if not e.alive: continue
            # hit by friendly explosion?
            dead = False
            for ex in self.expl:
                if ex.alive() and ex.hits_point(e.x, e.y):
                    e.alive = False; dead = True
                    self.score += SCORE_ENEMY_KILL
                    break
            if dead: continue
            # reached ground/target?
            if length(e.x - e.tx, e.y - e.ty) <= 4.0 or e.y <= GROUND_Y + 3:
                e.alive = False
                # enemy ground explosion (quick shrink)
                self.expl_enemy.append(Explosion(e.x, e.y, r=ENEMY_BLAST_R * 0.6, phase=1, friendly=False))
                self.damage_ground(e.x, e.y)

        # update explosions and prune
        for ex in self.expl: ex.update(dt)
        for ex in self.expl_enemy: ex.update(dt)
        self.expl = [ex for ex in self.expl if ex.alive()]
        self.expl_enemy = [ex for ex in self.expl_enemy if ex.alive()]
        self.enemies = [m for m in self.enemies if m.alive]
        self.intercepts = [m for m in self.intercepts if m.alive]

        # end-of-wave check
        if self.spawn_left == 0 and not self.enemies and not self.expl_enemy:
            # award end-of-wave bonus
            bonus = sum(SCORE_CITY_SAVED for c in self.cities if c.alive) + \
                    sum(b.ammo * SCORE_AMMO_LEFT for b in self.bases if b.alive)
            self.score += bonus
            self.wave += 1
            for b in self.bases:
                if b.alive: b.ammo = BASE_AMMO
            self.schedule_wave()
            self.hud_update()

        self.hud_update()

    def damage_ground(self, x: float, y: float):
        # Damage cities within ENEMY_BLAST_R; bases within ~0.7R
        r2_city = ENEMY_BLAST_R ** 2
        for c in self.cities:
            if not c.alive: continue
            cx, cy, cw, ch = c.rect_xywh()
            px = clamp(x, cx, cx + cw); py = clamp(y, cy, cy + ch)
            if (px - x) ** 2 + (py - y) ** 2 <= r2_city:
                c.alive = False
                self.sfx.play("city")
        for b in self.bases:
            if not b.alive: continue
            if (b.x - x) ** 2 + (b.y - y) ** 2 <= (ENEMY_BLAST_R * 0.7) ** 2:
                b.alive = False
                b.ammo = 0

    # ---------- input ----------
    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        self.aim_x, self.aim_y = clamp(x, 0, SCREEN_W), clamp(y, GROUND_Y + 30, SCREEN_H - 10)

    def fire_from_nearest(self, x: float, y: float):
        choices = [(length(b.x - x, b.y - y), b) for b in self.bases if b.alive and b.ammo > 0]
        if not choices: return
        _, bx = min(choices, key=lambda t: t[0])
        self.launch_intercept(bx, x, y)

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        if self.state == "WAIT":
            return
        if button == arcade.MOUSE_BUTTON_LEFT and self.state == "PLAY":
            self.fire_from_nearest(x, y)

    def on_key_press(self, key: int, modifiers: int):
        if key == arcade.key.ESCAPE:
            arcade.exit()
        if key == arcade.key.R and self.state == "OVER":
            self.wave = 1; self.score = 0; self.lives = PLAYER_LIVES
            self.reset_world(full=True)
            self.state = "WAIT"; return

        if key == arcade.key.SPACE and self.state == "WAIT":
            self.state = "PLAY"
            self.spawn_timer = 0.2
            return

        if self.state == "PLAY":
            if key in (arcade.key.KEY_1, arcade.key.NUM_1):
                self.launch_intercept(self.bases[0], self.aim_x, self.aim_y)
            elif key in (arcade.key.KEY_2, arcade.key.NUM_2):
                self.launch_intercept(self.bases[1], self.aim_x, self.aim_y)
            elif key in (arcade.key.KEY_3, arcade.key.NUM_3):
                self.launch_intercept(self.bases[2], self.aim_x, self.aim_y)

    # ---------- HUD / draw ----------
    def hud_update(self):
        self.txt_score.text = f"SCORE: {self.score}"
        self.txt_wave.text = f"WAVE: {self.wave}"
        self.txt_lives.text = f"LIVES: {self.lives}"

    def draw_ground(self):
        # ground strip as polygon (LL, LR, UR, UL)
        y0 = GROUND_Y - 18; y1 = GROUND_Y
        pts = [(0, y0), (SCREEN_W, y0), (SCREEN_W, y1), (0, y1)]
        arcade.draw_polygon_filled(pts, COL_GROUND)
        # dotted runway line
        for x in range(10, SCREEN_W, 22):
            arcade.draw_line(x, GROUND_Y + 2, x + 10, GROUND_Y + 2, (40, 40, 40), 3)

    def draw_crosshair(self):
        x, y = self.aim_x, self.aim_y
        arcade.draw_circle_outline(x, y, 14, arcade.color.WHITE, 2)
        arcade.draw_line(x - 18, y, x - 5, y, arcade.color.WHITE, 2)
        arcade.draw_line(x + 5, y, x + 18, y, arcade.color.WHITE, 2)
        arcade.draw_line(x, y - 18, x, y - 5, arcade.color.WHITE, 2)
        arcade.draw_line(x, y + 5, x, y + 18, arcade.color.WHITE, 2)

    def on_draw(self):
        self.clear()
        self.draw_ground()

        for c in self.cities: c.draw()
        for b in self.bases: b.draw()

        for m in self.enemies: m.draw()
        for m in self.intercepts: m.draw()

        for ex in self.expl_enemy: ex.draw()
        for ex in self.expl: ex.draw()

        self.draw_crosshair()

        self.txt_score.draw(); self.txt_wave.draw(); self.txt_lives.draw()

        if self.state == "WAIT":
            arcade.draw_text("PRESS SPACE TO START", SCREEN_W / 2, SCREEN_H / 2 + 16,
                             arcade.color.YELLOW, 28, anchor_x="center")
            arcade.draw_text("Left-click to fire (nearest base).  1/2/3 = force base.",
                             SCREEN_W / 2, SCREEN_H / 2 - 16, arcade.color.LIGHT_GRAY, 16, anchor_x="center")
        if self.state == "OVER":
            arcade.draw_text("GAME OVER — Press R", SCREEN_W / 2, SCREEN_H / 2,
                             arcade.color.WHITE, 32, anchor_x="center")

# ------------- main -------------
if __name__ == "__main__":
    MissileCommand().run()