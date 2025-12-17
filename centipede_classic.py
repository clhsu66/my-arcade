# Centipede — Classic-Style (Arcade 3.3.2 compatible, no external assets)
# Mouse controls:
#   Move:  Move the mouse — blaster follows the cursor (anywhere on screen)
#   Fire:  Left mouse button (hold for auto-fire, rate-limited)
# Keyboard:
#   SPACE: Start (from WAIT)   |  P: Pause/Unpause
#   R: Restart (after GAME OVER) | ESC: Quit
#
# Features:
#   - Centipede drops a row & reverses on wall/mushroom (correct downward movement)
#   - Poisoned mushrooms (from Scorpion) make the head dive straight down
#   - Flea drops mushrooms when field is sparse; Spider roams; Scorpion poisons
#   - Vector art only; Arcade 3.3.2-safe draw calls
from __future__ import annotations
import random, tempfile, wave, math
from dataclasses import dataclass
from array import array
from typing import List, Tuple, Dict, Optional
import arcade

# ---------------- Window / Grid ----------------
SCREEN_W, SCREEN_H = 900, 900
TITLE = "Centipede — Classic-Style (Arcade)"

TILE = 20
GRID_W = SCREEN_W // TILE   # 45
GRID_H = SCREEN_H // TILE   # 45

# ---------------- Gameplay tuning ----------------
FIXED_DT = 1/120
MAX_ACCUM = 0.25

START_LIVES = 3
SHOT_SPEED = 900.0
FIRE_COOLDOWN = 0.08        # seconds between shots when holding fire
MAX_SHOTS = 4               # hard cap on simultaneous shots

MUSHROOM_HP = 4
MUSHROOM_DENSITY = 0.06     # ~6% of playfield filled at start
MUSHROOM_MIN_Y = 1          # keep very bottom row clear
MUSHROOM_MAX_Y = GRID_H - 3

# Centipede
CSEG_RADIUS = TILE * 0.45
C_HEAD_COLOR = arcade.color.LIGHT_PINK
C_BODY_COLOR = arcade.color.MAGENTA
C_EYE_COLOR  = arcade.color.WHITE

CSTEP_BASE_TIME = 0.060     # time per grid step at wave 1 (faster over waves)
CSTEP_ACCEL = 0.004         # subtract per wave, clamped
CSTEP_MIN   = 0.028
CENTI_LENGTH = 12
BOTTOM_REGION_Y = 6         # when poisoned dive reaches <= this row, resume normal

# Spider
SPIDER_SPAWN_CHANCE = 0.14
SPIDER_SPEED = 240.0
SPIDER_ZONE_TOP = SCREEN_H - 10
SPIDER_COLOR = arcade.color.ORANGE_RED

# Flea
FLEA_MIN_MUSHROOMS = 35          # if fewer than this, flea likely to spawn
FLEA_CHANCE = 0.25               # base chance per second (scaled by deficit)
FLEA_SPEED = 220.0
FLEA_DROP_CHANCE = 0.33          # chance to drop a mushroom per row
FLEA_SCORE = 200

# Scorpion
SCORPION_CHANCE = 0.08           # per second (when none exists)
SCORPION_SPEED = 180.0
SCORPION_Y_RANGE = (GRID_H//3, GRID_H - 6)
SCORPION_SCORE = 1000

# Scoring
SCORE_MUSHROOM_HIT = 1
SCORE_MUSHROOM_KILL = 5
SCORE_SEGMENT = 10
SCORE_HEAD = 20
SCORE_SPIDER = 300
SCORE_WAVE_CLEAR_BONUS = 500

# Colors
COL_BG = (0, 0, 0)
COL_HUD = arcade.color.AMAZON
COL_GRID = (25, 25, 25)
COL_SHOT = arcade.color.CYAN
COL_PLAYER = arcade.color.LIGHT_SKY_BLUE
COL_PLAYER_OUT = arcade.color.WHITE
COL_MUSH = arcade.color.APPLE_GREEN
COL_MUSH_DMG = arcade.color.DARK_SPRING_GREEN
COL_MUSH_POISON = arcade.color.NEON_GREEN   # fixed: valid color name
COL_SCORPION = arcade.color.RED_ORANGE
COL_FLEA = arcade.color.CERULEAN

# ---------------- helpers ----------------
def clamp(v, lo, hi): return lo if v < lo else hi if v > hi else v
def tile_to_px(tx: int, ty: int) -> Tuple[float, float]:
    return tx * TILE + TILE * 0.5, ty * TILE + TILE * 0.5
def px_to_tile(x: float, y: float) -> Tuple[int, int]:
    return int(x // TILE), int(y // TILE)

# ---------------- micro SFX (simple square beeps; muted if audio fails) ----------------
class SFX:
    def __init__(self):
        self.muted = False
        self.sounds: Dict[str, arcade.Sound] = {}
        try:
            self._add("fire", 1320, 0.03, 0.20)
            self._add("hit", 880, 0.05, 0.25)
            self._add("kill", 220, 0.12, 0.28)
            self._add("spider", 440, 0.08, 0.25)
            self._add("over", 160, 0.35, 0.25)
            self._add("bonus", 660, 0.20, 0.20)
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
        f = tempfile.NamedTemporaryFile(delete=False, suffix=".wav"); f.close()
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
            try: arcade.play_sound(s, volume=volume)
            except Exception: self.muted = True

# ---------------- game entities ----------------
@dataclass
class Shot:
    x: float; y: float
    vy: float = SHOT_SPEED
    alive: bool = True
    def update(self, dt: float):
        if not self.alive: return
        self.y += self.vy * dt
        if self.y > SCREEN_H - 5:
            self.alive = False
    def draw(self):
        if not self.alive: return
        arcade.draw_line(self.x, self.y, self.x, self.y + 10, COL_SHOT, 2)

@dataclass
class Mushroom:
    tx: int; ty: int
    hp: int = MUSHROOM_HP
    poisoned: bool = False
    def rect_pts(self) -> List[Tuple[float, float]]:
        cx, cy = tile_to_px(self.tx, self.ty)
        half = TILE * 0.45
        return [(cx - half, cy - half), (cx + half, cy - half),
                (cx + half, cy + half), (cx - half, cy + half)]
    def draw(self):
        pts = self.rect_pts()
        if self.poisoned:
            color = COL_MUSH_POISON
        else:
            color = COL_MUSH if self.hp >= 3 else COL_MUSH_DMG
        arcade.draw_polygon_filled(pts, color)
        cx, cy = tile_to_px(self.tx, self.ty)
        r = max(2, TILE * 0.10)
        arcade.draw_circle_filled(cx - 4, cy + 4, r, (230, 255, 230))
        arcade.draw_circle_filled(cx + 5, cy, r, (230, 255, 230))
        arcade.draw_circle_filled(cx - 2, cy - 5, r, (230, 255, 230))

@dataclass
class CentiSeg:
    tx: int; ty: int
    is_head: bool = False
    def draw(self, dir_x: int):
        cx, cy = tile_to_px(self.tx, self.ty)
        color = C_HEAD_COLOR if self.is_head else C_BODY_COLOR
        arcade.draw_circle_filled(cx, cy, CSEG_RADIUS * 0.9, color)
        arcade.draw_line(cx - 8, cy - 8, cx - 12, cy - 12, color, 2)
        arcade.draw_line(cx + 8, cy - 8, cx + 12, cy - 12, color, 2)
        if self.is_head:
            dx = 1 if dir_x >= 0 else -1
            arcade.draw_circle_filled(cx - 4 * dx, cy + 4, 3, C_EYE_COLOR)
            arcade.draw_circle_filled(cx + 4 * dx, cy + 4, 3, C_EYE_COLOR)

@dataclass
class Spider:
    x: float; y: float
    vx: float; vy: float
    alive: bool = True
    def update(self, dt: float):
        if not self.alive: return
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.x < 10 or self.x > SCREEN_W - 10: self.vx *= -1
        if self.y < 6 or self.y > SPIDER_ZONE_TOP: self.vy *= -1
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, 10, SPIDER_COLOR)
        for dx in (-14, -10, 10, 14):
            arcade.draw_line(self.x, self.y, self.x + dx, self.y - 8, SPIDER_COLOR, 2)

@dataclass
class Flea:
    x: float; y: float
    vy: float = -FLEA_SPEED
    alive: bool = True
    def update(self, dt: float, mush_map: Dict[Tuple[int,int], Mushroom]):
        if not self.alive: return
        self.y += self.vy * dt
        tx, ty = px_to_tile(self.x, self.y)
        if 0 <= ty < GRID_H and 0 <= tx < GRID_W:
            if random.random() < FLEA_DROP_CHANCE and (tx, ty) not in mush_map:
                mush_map[(tx, ty)] = Mushroom(tx, ty, MUSHROOM_HP)
        if self.y < 0:
            self.alive = False
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, 8, COL_FLEA)
        arcade.draw_line(self.x-10, self.y, self.x+10, self.y, COL_FLEA, 2)

@dataclass
class Scorpion:
    x: float; y: float
    vx: float
    alive: bool = True
    def update(self, dt: float, mush_map: Dict[Tuple[int,int], Mushroom]):
        if not self.alive: return
        self.x += self.vx * dt
        tx, ty = px_to_tile(self.x, self.y)
        if (tx, ty) in mush_map: mush_map[(tx, ty)].poisoned = True
        for off in (-1, 1):
            if (tx+off, ty) in mush_map: mush_map[(tx+off, ty)].poisoned = True
        if self.x < -20 or self.x > SCREEN_W + 20:
            self.alive = False
    def draw(self):
        if not self.alive: return
        arcade.draw_circle_filled(self.x, self.y, 9, COL_SCORPION)
        arcade.draw_line(self.x-12, self.y, self.x+12, self.y, COL_SCORPION, 3)

# ---------------- Centipede swarm structure ----------------
class Centipede:
    """One centipede chain (can split into multiple chains)."""
    def __init__(self, length: int, start_tx: int, start_ty: int, dir_x: int = 1):
        self.dir_x = dir_x  # +1 right, -1 left
        self.segs: List[CentiSeg] = [CentiSeg(start_tx - i * dir_x, start_ty, is_head=(i == 0))
                                     for i in range(length)]
        self.step_timer = 0.0
        self.step_period = CSTEP_BASE_TIME
        self._prev_positions: List[Tuple[int,int]] = []
        self.poison_dive = False  # when true: step straight down (decreasing ty) each tick

    def set_speed_for_wave(self, wave: int):
        self.step_period = max(CSTEP_MIN, CSTEP_BASE_TIME - (wave - 1) * CSTEP_ACCEL)

    def _blocked_ahead(self, mush_map: Dict[Tuple[int,int], Mushroom]) -> Tuple[bool, bool]:
        """Return (blocked, poisoned_ahead) looking one tile in dir_x."""
        hx, hy = self.segs[0].tx, self.segs[0].ty
        nx, ny = hx + self.dir_x, hy
        poisoned = False
        blocked = (nx < 0 or nx >= GRID_W)
        if not blocked:
            m = mush_map.get((nx, ny))
            if m:
                blocked = True
                poisoned = m.poisoned
        return blocked, poisoned

    def _move_one_step(self, mush_map: Dict[Tuple[int,int], Mushroom]):
        self._prev_positions = [(s.tx, s.ty) for s in self.segs]
        hx, hy = self.segs[0].tx, self.segs[0].ty

        if self.poison_dive:
            # DOWN = ty - 1 (since y=0 is bottom)
            nx, ny = hx, max(hy - 1, 0)
            for i in reversed(range(1, len(self.segs))):
                self.segs[i].tx, self.segs[i].ty = self._prev_positions[i-1]
                self.segs[i].is_head = False
            self.segs[0].tx, self.segs[0].ty = nx, ny
            self.segs[0].is_head = True
            # stop diving when we reach the bottom region
            if ny <= BOTTOM_REGION_Y:
                self.poison_dive = False
            return

        blocked, poisoned_ahead = self._blocked_ahead(mush_map)
        if blocked:
            # drop a row and reverse (DOWN = ty - 1)
            ny = max(hy - 1, 0)
            nx = clamp(hx, 0, GRID_W - 1)
            self.dir_x *= -1
            if poisoned_ahead:
                self.poison_dive = True
        else:
            nx, ny = hx + self.dir_x, hy

        for i in reversed(range(1, len(self.segs))):
            self.segs[i].tx, self.segs[i].ty = self._prev_positions[i-1]
            self.segs[i].is_head = False
        self.segs[0].tx, self.segs[0].ty = nx, ny
        self.segs[0].is_head = True

    def update(self, dt: float, mush_map: Dict[Tuple[int,int], Mushroom]):
        self.step_timer += dt
        while self.step_timer >= self.step_period:
            self.step_timer -= self.step_period
            self._move_one_step(mush_map)

    def hit_segment(self, idx: int, mush_map: Dict[Tuple[int,int], Mushroom]) -> List['Centipede']:
        """Remove seg at index; spawn a mushroom there; split tail into new centipede."""
        sx, sy = self.segs[idx].tx, self.segs[idx].ty
        if (sx, sy) not in mush_map and sy < GRID_H - 1:
            mush_map[(sx, sy)] = Mushroom(sx, sy, MUSHROOM_HP)
        tail_new: List[Centipede] = []
        if idx == 0:
            pass
        elif idx == len(self.segs) - 1:
            pass
        else:
            tail = self.segs[idx + 1:]
            if tail:
                new = Centipede(0, 0, 0, dir_x=self.dir_x)
                new.segs = [CentiSeg(seg.tx, seg.ty, is_head=False) for seg in tail]
                if new.segs: new.segs[0].is_head = True
                new.step_period = self.step_period
                tail_new.append(new)
            self.segs = self.segs[:idx]
            if self.segs: self.segs[0].is_head = True
        if idx < len(self.segs):
            del self.segs[idx]
            if self.segs: self.segs[0].is_head = True
        return tail_new

    def draw(self):
        for s in self.segs:
            s.draw(self.dir_x)

# ---------------- main game ----------------
class CentipedeGame(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_W, SCREEN_H, TITLE, update_rate=1/120)
        arcade.set_background_color(COL_BG)
        self.sfx = SFX()

        # world
        self.mush_map: Dict[Tuple[int,int], Mushroom] = {}
        self.centipedes: List[Centipede] = []
        self.shots: List[Shot] = []
        self.spider: Optional[Spider] = None
        self.flea: Optional[Flea] = None
        self.scorpion: Optional[Scorpion] = None

        # player (follows mouse anywhere)
        self.px = SCREEN_W * 0.5
        self.py = SCREEN_H * 0.2
        self.fire_held = False
        self.fire_cool = 0.0
        self.lives = START_LIVES
        self.score = 0
        self.wave = 1

        # state
        self.state = "WAIT"   # WAIT / PLAY / PAUSE / OVER
        self.sim_accum = 0.0

        # HUD
        self.txt_score = arcade.Text("", 18, SCREEN_H - 30, COL_HUD, 16)
        self.txt_lives = arcade.Text("", 18, SCREEN_H - 54, COL_HUD, 16)
        self.txt_wave  = arcade.Text("", SCREEN_W - 160, SCREEN_H - 30, COL_HUD, 16)

        self._new_wave(full_reset=True)

    # ---------- setup ----------
    def _seed_mushrooms(self):
        self.mush_map.clear()
        total_tiles = GRID_W * (MUSHROOM_MAX_Y - MUSHROOM_MIN_Y)
        target = int(total_tiles * MUSHROOM_DENSITY)
        tries = target * 4
        while target > 0 and tries > 0:
            tries -= 1
            tx = random.randint(0, GRID_W - 1)
            ty = random.randint(MUSHROOM_MIN_Y, MUSHROOM_MAX_Y)
            if (tx, ty) not in self.mush_map:
                self.mush_map[(tx, ty)] = Mushroom(tx, ty, MUSHROOM_HP)
                target -= 1

    def _new_wave(self, *, full_reset: bool):
        if full_reset:
            self.lives = START_LIVES
            self.score = 0
            self.wave = 1
        self._seed_mushrooms()
        # Spawn centipede at the TOP (near top row).
        start_ty = GRID_H - 2
        self.centipedes = [Centipede(CENTI_LENGTH, start_tx=GRID_W // 2, start_ty=start_ty, dir_x=1)]
        for c in self.centipedes:
            c.set_speed_for_wave(self.wave)
        self.shots.clear()
        self.spider = None
        self.flea = None
        self.scorpion = None
        self.px = SCREEN_W * 0.5
        this_py = SCREEN_H * 0.2
        self.py = this_py
        self.state = "WAIT"
        self._hud_update()

    # ---------- update loop ----------
    def on_update(self, dt: float):
        self.sim_accum = min(self.sim_accum + dt, MAX_ACCUM)
        while self.sim_accum >= FIXED_DT:
            self._step(FIXED_DT)
            self.sim_accum -= FIXED_DT

    def _step(self, dt: float):
        if self.state in ("WAIT", "OVER", "PAUSE"):
            return

        # clamp player within the screen (mouse sets px/py)
        self.px = clamp(self.px, TILE*0.5, SCREEN_W - TILE*0.5)
        self.py = clamp(self.py, TILE*0.5, SCREEN_H - TILE*0.5)

        # fire loop
        self.fire_cool -= dt
        if self.fire_held and self.fire_cool <= 0 and len([s for s in self.shots if s.alive]) < MAX_SHOTS:
            self.shots.append(Shot(self.px, self.py + 12))
            self.fire_cool = FIRE_COOLDOWN
            self.sfx.play("fire")

        # shots update
        for s in self.shots: s.update(dt)
        self.shots = [s for s in self.shots if s.alive]

        # centipedes update
        for c in self.centipedes:
            c.update(dt, self.mush_map)
        self._handle_collisions()

        # flea spawn/update (when shroom count is low)
        if (self.flea is None or not self.flea.alive):
            mush_count = len(self.mush_map)
            if mush_count < FLEA_MIN_MUSHROOMS:
                deficit = FLEA_MIN_MUSHROOMS - mush_count
                chance = FLEA_CHANCE * (deficit / max(1, FLEA_MIN_MUSHROOMS))
                if random.random() < chance * dt:
                    x = random.uniform(12, SCREEN_W - 12)
                    self.flea = Flea(x, SCREEN_H - 8)
        if self.flea: self.flea.update(dt, self.mush_map)

        # scorpion spawn/update
        if (self.scorpion is None or not self.scorpion.alive) and random.random() < SCORPION_CHANCE * dt:
            y_row = random.randint(*SCORPION_Y_RANGE)
            y = y_row * TILE + TILE * 0.5
            direction = random.choice([-1, 1])
            x = -10 if direction > 0 else SCREEN_W + 10
            self.scorpion = Scorpion(x, y, direction * SCORPION_SPEED)
        if self.scorpion: self.scorpion.update(dt, self.mush_map)

        # spider spawn/update
        if (self.spider is None or not self.spider.alive) and random.random() < SPIDER_SPAWN_CHANCE * dt:
            x = random.choice([10, SCREEN_W-10])
            y = random.uniform(10, SPIDER_ZONE_TOP)
            vx = random.choice([-1,1]) * SPIDER_SPEED
            vy = random.choice([-1,1]) * SPIDER_SPEED * 0.6
            self.spider = Spider(x, y, vx, vy)
        if self.spider: self.spider.update(dt)

        # wave clear?
        if all(len(c.segs) == 0 for c in self.centipedes):
            self.score += SCORE_WAVE_CLEAR_BONUS
            self.sfx.play("bonus")
            self.wave += 1
            self.centipedes = [Centipede(CENTI_LENGTH,
                                         start_tx=random.randint(2, GRID_W-3),
                                         start_ty=GRID_H - 2,
                                         dir_x=random.choice([-1,1]))]
            for c in self.centipedes:
                c.set_speed_for_wave(self.wave)
            # sprinkle extra mushrooms each wave
            for _ in range(20):
                tx = random.randint(0, GRID_W-1)
                ty = random.randint(MUSHROOM_MIN_Y, MUSHROOM_MAX_Y)
                if (tx,ty) not in self.mush_map:
                    self.mush_map[(tx,ty)] = Mushroom(tx,ty,MUSHROOM_HP)
            self.state = "WAIT"
        self._hud_update()

    # ---------- collisions & interactions ----------
    def _handle_collisions(self):
        # Shots vs Mushrooms
        for s in self.shots:
            if not s.alive: continue
            tx, ty = px_to_tile(s.x, s.y)
            m = self.mush_map.get((tx, ty))
            if m:
                s.alive = False
                m.hp -= 1
                self.score += SCORE_MUSHROOM_HIT
                if m.hp <= 0:
                    self.score += SCORE_MUSHROOM_KILL
                    del self.mush_map[(tx, ty)]
                self.sfx.play("hit")

        # Shots vs Centipede segments
        new_chains: List[Centipede] = []
        for s in self.shots:
            if not s.alive: continue
            stx, sty = px_to_tile(s.x, s.y)
            for c in list(self.centipedes):
                if not c.segs: continue
                for idx, seg in enumerate(c.segs):
                    if seg.tx == stx and seg.ty == sty:
                        s.alive = False
                        self.score += (SCORE_HEAD if seg.is_head else SCORE_SEGMENT)
                        spawned = c.hit_segment(idx, self.mush_map)
                        if spawned: new_chains.extend(spawned)
                        if not c.segs: self.centipedes.remove(c)
                        self.sfx.play("kill")
                        break
        if new_chains:
            for nc in new_chains: nc.set_speed_for_wave(self.wave)
            self.centipedes.extend(new_chains)

        # Centipede head collision with player (tile overlap is lethal)
        ptx, pty = px_to_tile(self.px, self.py)
        for c in self.centipedes:
            if any(seg.tx == ptx and seg.ty == pty for seg in c.segs):
                self._player_die(); return

        # Spider vs player
        if self.spider and self.spider.alive:
            if abs(self.spider.x - self.px) < 14 and abs(self.spider.y - self.py) < 14:
                self._player_die(); return

        # Shots vs spider
        if self.spider and self.spider.alive:
            for s in self.shots:
                if not s.alive: continue
                if (self.spider.x - s.x)**2 + (self.spider.y - s.y)**2 < (12**2):
                    self.spider.alive = False
                    s.alive = False
                    self.score += SCORE_SPIDER
                    self.sfx.play("spider")
                    break

        # Shots vs flea
        if self.flea and self.flea.alive:
            for s in self.shots:
                if not s.alive: continue
                if (self.flea.x - s.x)**2 + (self.flea.y - s.y)**2 < (10**2):
                    self.flea.alive = False
                    s.alive = False
                    self.score += FLEA_SCORE
                    self.sfx.play("kill")
                    break

        # Shots vs scorpion
        if self.scorpion and self.scorpion.alive:
            for s in self.shots:
                if not s.alive: continue
                if (self.scorpion.x - s.x)**2 + (self.scorpion.y - s.y)**2 < (12**2):
                    self.scorpion.alive = False
                    s.alive = False
                    self.score += SCORPION_SCORE
                    self.sfx.play("kill")
                    break

        # Spider eats mushrooms it crosses
        if self.spider and self.spider.alive:
            tx, ty = px_to_tile(self.spider.x, self.spider.y)
            if (tx, ty) in self.mush_map and random.random() < 0.25:
                del self.mush_map[(tx, ty)]

    def _player_die(self):
        self.lives -= 1
        self.sfx.play("over")
        if self.lives < 0:
            self.state = "OVER"
        else:
            self.px, self.py = SCREEN_W * 0.5, SCREEN_H * 0.2
            self.shots.clear()
            self.state = "WAIT"
        self._hud_update()

    # ---------- draw ----------
    def _draw_player(self):
        x, y = self.px, self.py
        pts = [(x, y + 10), (x - 10, y - 10), (x + 10, y - 10)]
        arcade.draw_polygon_filled(pts, COL_PLAYER)
        arcade.draw_circle_outline(x, y, 12, COL_PLAYER_OUT, 1)

    def _hud_update(self):
        self.txt_score.text = f"SCORE: {self.score}"
        self.txt_lives.text = f"LIVES: {self.lives}"
        self.txt_wave.text  = f"WAVE: {self.wave}"

    def on_draw(self):
        self.clear()
        for m in self.mush_map.values(): m.draw()
        for c in self.centipedes: c.draw()
        if self.flea: self.flea.draw()
        if self.scorpion: self.scorpion.draw()
        if self.spider: self.spider.draw()
        self._draw_player()
        for s in self.shots: s.draw()
        self.txt_score.draw(); self.txt_lives.draw(); self.txt_wave.draw()

        if self.state == "WAIT":
            arcade.draw_text("PRESS SPACE OR CLICK TO START", SCREEN_W/2, SCREEN_H/2 + 20,
                             arcade.color.YELLOW, 28, anchor_x="center")
            arcade.draw_text("Move mouse to aim/move. Hold Left Mouse to fire.",
                             SCREEN_W/2, SCREEN_H/2 - 18, arcade.color.LIGHT_GRAY, 16, anchor_x="center")
        if self.state == "PAUSE":
            arcade.draw_text("PAUSED — Press P", SCREEN_W/2, SCREEN_H/2,
                             arcade.color.WHITE, 28, anchor_x="center")
        if self.state == "OVER":
            arcade.draw_text("GAME OVER — Press R", SCREEN_W/2, SCREEN_H/2,
                             arcade.color.WHITE, 32, anchor_x="center")

    # ---------- input ----------
    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        self.px, self.py = x, y
    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        if button == arcade.MOUSE_BUTTON_LEFT:
            if self.state == "WAIT":
                self.state = "PLAY"
            elif self.state == "OVER":
                self._new_wave(full_reset=True)
            else:
                self.fire_held = True
    def on_mouse_release(self, x: float, y: float, button: int, modifiers: int):
        if button == arcade.MOUSE_BUTTON_LEFT:
            self.fire_held = False
    def on_key_press(self, key: int, modifiers: int):
        if key == arcade.key.ESCAPE: arcade.exit()
        if key == arcade.key.SPACE:
            if self.state == "WAIT": self.state = "PLAY"
            elif self.state == "OVER": self._new_wave(full_reset=True)
        if key == arcade.key.P:
            if self.state == "PLAY": self.state = "PAUSE"
            elif self.state == "PAUSE": self.state = "PLAY"
        if key == arcade.key.R and self.state == "OVER":
            self._new_wave(full_reset=True)

# ------------- main -------------
if __name__ == "__main__":
    CentipedeGame().run()