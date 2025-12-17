"""
Asteroids — Classic+ (Ghost Wrap, Saucer AI, Retro Beeps)
--------------------------------------------------------
A polished Python take on the 1979 "Asteroids" using the Arcade library.

New in this version
-------------------
• Screen‑edge "ghost" rendering so sprites look seamless while wrapping
• Flying saucer with simple AI (large & small variants) that roams and shoots
• Minimalist retro beeps (generated at runtime; no audio assets required)

Controls
--------
Left / Right  : Rotate ship
Up            : Thrust
Space         : Fire
Left Shift    : Hyperspace (random teleport)
R             : Restart (from Game Over)
Esc           : Quit

Requires
--------
Python 3.8+
arcade >= 3.0.0

Install:  pip install arcade
Run:      python asteroids_classic.py
"""

import math
import random
import time
import wave
import tempfile
from array import array
from dataclasses import dataclass, field
from typing import List, Tuple, Optional

import arcade

# -----------------------
# Tunables
# -----------------------
SCREEN_WIDTH = 1000
SCREEN_HEIGHT = 750
SCREEN_TITLE = "Asteroids — Classic+ (Arcade)"

STAR_COUNT = 120

SHIP_THRUST = 240.0      # px/s^2
SHIP_ROT_SPEED = 240.0   # deg/s
SHIP_MAX_SPEED = 360.0   # px/s
SHIP_RADIUS = 18         # collision approximation
RESPAWN_INVULN = 2.0     # seconds

FRICTION = 0.992         # multiplier per tick for ship velocity

BULLET_SPEED = 520.0     # px/s (added to ship velocity)
BULLET_LIFETIME = 1.4    # seconds
FIRE_RATE = 0.22         # seconds between shots
MAX_BULLETS = 6

AST_INIT_COUNT = 4
AST_MIN_RADIUS = 16
AST_MAX_RADIUS = 64
AST_SPLIT_COUNT = (2, 3)   # spawn 2..3 children when splitting
AST_SPEED_RANGE = (28.0, 110.0)
AST_SPIN_RANGE = (-60.0, 60.0)  # deg/s
AST_POINTS_RANGE = (9, 13)      # vertices per asteroid
AST_IRREGULARITY = 0.32         # radial noise

PARTICLE_COUNT = 18
PARTICLE_SPEED = (30.0, 220.0)
PARTICLE_FADE = 1.0

EXTRA_LIFE_EVERY = 10000

# Saucer settings
SAUCER_MIN_GAP = 10.0         # seconds between spawns at level 1
SAUCER_GAP_DECAY = 0.85       # gap multiplier per level (down to floor)
SAUCER_GAP_FLOOR = 4.0        # minimum seconds between spawns
SAUCER_SPEED_LARGE = 120.0
SAUCER_SPEED_SMALL = 160.0
SAUCER_FIRE_COOLDOWN_LARGE = (1.2, 1.7)
SAUCER_FIRE_COOLDOWN_SMALL = (0.8, 1.2)
SAUCER_INACCURACY_LARGE = 28.0   # degrees (bigger = worse aim)
SAUCER_INACCURACY_SMALL = 6.0
SAUCER_BULLET_SPEED = 360.0
SAUCER_DESPAWN_MARGIN = 50.0

# Audio
SFX_VOLUME = 0.18

# Colors
COLOR_HUD = arcade.color.AMAZON
COLOR_SHIP = arcade.color.WHITE
COLOR_THRUST = arcade.color.ORANGE_RED
COLOR_BULLET = arcade.color.BANANA_YELLOW
COLOR_ENEMY_BULLET = arcade.color.PALE_MAGENTA
COLOR_AST = arcade.color.LIGHT_GRAY
COLOR_SAUCER = arcade.color.SILVER
COLOR_STAR = (200, 200, 200)


# -----------------------
# Helpers
# -----------------------

def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def wrap_position(x: float, y: float) -> Tuple[float, float]:
    if x < 0:
        x += SCREEN_WIDTH
    elif x > SCREEN_WIDTH:
        x -= SCREEN_WIDTH
    if y < 0:
        y += SCREEN_HEIGHT
    elif y > SCREEN_HEIGHT:
        y -= SCREEN_HEIGHT
    return x, y


def rotate_point(px: float, py: float, angle_deg: float) -> Tuple[float, float]:
    r = math.radians(angle_deg)
    c, s = math.cos(r), math.sin(r)
    return px * c - py * s, px * s + py * c


def ghost_offsets(x: float, y: float, margin: float) -> List[Tuple[float, float]]:
    """Return translation offsets to draw ghost copies when near edges.
    Includes (0,0) as first element. Use margin ~= object radius/size.
    """
    offs = [(0.0, 0.0)]
    left = x < margin
    right = x > (SCREEN_WIDTH - margin)
    bottom = y < margin
    top = y > (SCREEN_HEIGHT - margin)
    if left:
        offs.append((SCREEN_WIDTH, 0.0))
    if right:
        offs.append((-SCREEN_WIDTH, 0.0))
    if bottom:
        offs.append((0.0, SCREEN_HEIGHT))
    if top:
        offs.append((0.0, -SCREEN_HEIGHT))
    # Corners
    if left and bottom:
        offs.append((SCREEN_WIDTH, SCREEN_HEIGHT))
    if left and top:
        offs.append((SCREEN_WIDTH, -SCREEN_HEIGHT))
    if right and bottom:
        offs.append((-SCREEN_WIDTH, SCREEN_HEIGHT))
    if right and top:
        offs.append((-SCREEN_WIDTH, -SCREEN_HEIGHT))
    return offs


# -----------------------
# Simple retro sound generator (square wave WAVs written to temp files)
# -----------------------

class SoundBank:
    def __init__(self):
        self.sounds = {}
        self._make_defaults()

    @staticmethod
    def _square_wave_bytes(freq: float, duration: float, volume: float = 0.3, sr: int = 44100) -> bytes:
        n = int(sr * duration)
        amp = int(32767 * clamp(volume, 0.0, 1.0))
        buf = array('h')
        phase_inc = 2 * math.pi * freq / sr
        phase = 0.0
        for _ in range(n):
            sample = amp if math.sin(phase) >= 0 else -amp
            buf.append(sample)
            phase += phase_inc
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as f:
            with wave.open(f, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes(buf.tobytes())
            return f.name

    def make(self, key: str, freq: float, dur: float, vol: float):
        path = self._square_wave_bytes(freq, dur, vol)
        self.sounds[key] = arcade.Sound(path, streaming=False)

    def _make_defaults(self):
        self.make('shoot', 880, 0.05, 0.25)
        self.make('bang', 110, 0.18, 0.35)
        self.make('thrust', 220, 0.08, 0.20)
        self.make('saucer', 440, 0.08, 0.22)
        self.make('saucer_shoot', 660, 0.05, 0.22)
        self.make('extra_life', 1760, 0.12, 0.25)

    def play(self, key: str, volume: float = SFX_VOLUME):
        s = self.sounds.get(key)
        if s:
            arcade.play_sound(s, volume=volume)


# -----------------------
# Data classes
# -----------------------

@dataclass
class Bullet:
    x: float
    y: float
    vx: float
    vy: float
    born: float
    enemy: bool = False

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.x, self.y = wrap_position(self.x, self.y)

    def alive(self, now: float) -> bool:
        return (now - self.born) <= BULLET_LIFETIME

    def draw(self):
        color = COLOR_ENEMY_BULLET if self.enemy else COLOR_BULLET
        for dx, dy in ghost_offsets(self.x, self.y, 6):
            arcade.draw_circle_filled(self.x + dx, self.y + dy, 2.8, color)


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.vx *= 0.985
        self.vy *= 0.985
        self.life -= PARTICLE_FADE * dt
        self.x, self.y = wrap_position(self.x, self.y)

    def draw(self):
        if self.life <= 0:
            return
        alpha = int(255 * clamp(self.life, 0.0, 1.0))
        for dx, dy in ghost_offsets(self.x, self.y, 4):
            arcade.draw_point(self.x + dx, self.y + dy, (*COLOR_BULLET[:3], alpha), 4)


@dataclass
class Asteroid:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    angle: float
    spin: float
    outline: List[Tuple[float, float]] = field(default_factory=list)

    def __post_init__(self):
        if not self.outline:
            self.outline = self.generate_outline(self.radius)

    @staticmethod
    def generate_outline(radius: float) -> List[Tuple[float, float]]:
        pts = []
        n = random.randint(*AST_POINTS_RANGE)
        for i in range(n):
            t = i / n * 2 * math.pi
            r = radius * (1.0 + random.uniform(-AST_IRREGULARITY, AST_IRREGULARITY))
            pts.append((math.cos(t) * r, math.sin(t) * r))
        return pts

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.angle = (self.angle + self.spin * dt) % 360
        self.x, self.y = wrap_position(self.x, self.y)

    def draw(self):
        # Transform local outline by rotation + translation
        transformed = []
        for ox, oy in self.outline:
            rx, ry = rotate_point(ox, oy, self.angle)
            transformed.append((rx + self.x, ry + self.y))
        # Draw with ghosting
        for dx, dy in ghost_offsets(self.x, self.y, self.radius + 2):
            shifted = [(px + dx, py + dy) for px, py in transformed]
            arcade.draw_polygon_outline(shifted, COLOR_AST, 2)


@dataclass
class Ship:
    x: float
    y: float
    angle: float = 90.0  # facing up
    vx: float = 0.0
    vy: float = 0.0
    thrusting: bool = False
    alive: bool = True
    invuln_until: float = 0.0

    def forward_vec(self) -> Tuple[float, float]:
        # Align physics with our drawing convention where angle=0 points UP.
        # Forward is the local +Y axis rotated by angle -> (-sin θ, cos θ)
        r = math.radians(self.angle)
        return -math.sin(r), math.cos(r)

    def accelerate(self, dt: float):
        fx, fy = self.forward_vec()
        self.vx += fx * SHIP_THRUST * dt
        self.vy += fy * SHIP_THRUST * dt
        speed = math.hypot(self.vx, self.vy)
        if speed > SHIP_MAX_SPEED:
            scale = SHIP_MAX_SPEED / max(speed, 1e-6)
            self.vx *= scale
            self.vy *= scale

    def update(self, dt: float):
        if self.thrusting:
            self.accelerate(dt)
        self.vx *= FRICTION
        self.vy *= FRICTION
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.x, self.y = wrap_position(self.x, self.y)

    def collider_radius(self) -> float:
        return SHIP_RADIUS

    def draw(self, now: float):
        # Blink while invulnerable
        if (now < self.invuln_until) and (int(now * 16) % 2 == 0):
            return
        L = 28
        W = 20
        nose = (0, L * 0.6)
        left = (-W * 0.5, -L * 0.4)
        right = (W * 0.5, -L * 0.4)
        pts_local = [nose, left, right]
        pts_world = []
        for px, py in pts_local:
            rx, ry = rotate_point(px, py, self.angle)
            pts_world.append((rx + self.x, ry + self.y))
        # Outline with ghosting
        for dx, dy in ghost_offsets(self.x, self.y, SHIP_RADIUS + 4):
            shifted = [(px + dx, py + dy) for px, py in pts_world]
            arcade.draw_polygon_outline(shifted, COLOR_SHIP, 2)
        # Thrust flame
        if self.thrusting:
            flame = (0, -L * 0.7)
            fl, fr = (-W * 0.25, -L * 0.4), (W * 0.25, -L * 0.4)
            fx, fy = rotate_point(*flame, self.angle)
            flx, fly = rotate_point(*fl, self.angle)
            frx, fry = rotate_point(*fr, self.angle)
            for dx, dy in ghost_offsets(self.x, self.y, SHIP_RADIUS + 12):
                arcade.draw_triangle_filled(fx + self.x + dx, fy + self.y + dy,
                                            flx + self.x + dx, fly + self.y + dy,
                                            frx + self.x + dx, fry + self.y + dy,
                                            COLOR_THRUST)


@dataclass
class Saucer:
    x: float
    y: float
    vx: float
    vy: float
    small: bool
    next_fire: float
    next_jitter: float

    def radius(self) -> float:
        return 18 if self.small else 26

    def update(self, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt
        # keep roughly on screen vertically with gentle wrapping
        if self.y < -SAUCER_DESPAWN_MARGIN:
            self.y = SCREEN_HEIGHT + SAUCER_DESPAWN_MARGIN
        elif self.y > SCREEN_HEIGHT + SAUCER_DESPAWN_MARGIN:
            self.y = -SAUCER_DESPAWN_MARGIN

    def offscreen_past_margin(self) -> bool:
        return (self.vx < 0 and self.x < -SAUCER_DESPAWN_MARGIN) or \
               (self.vx > 0 and self.x > SCREEN_WIDTH + SAUCER_DESPAWN_MARGIN)

    def draw(self):
        # Simple saucer shape: two stacked hull arcs + dome
        r = self.radius()
        w = r * 2.2
        h = r * 0.8
        dome_r = r * 0.6
        color = COLOR_SAUCER
        # Body as an oval outline — approximate with polygon
        def body_vertices(cx, cy):
            pts = []
            for i in range(24):
                t = i / 24 * 2 * math.pi
                pts.append((cx + math.cos(t) * w * 0.5, cy + math.sin(t) * h * 0.5))
            return pts
        for dx, dy in ghost_offsets(self.x, self.y, r + 4):
            pts = body_vertices(self.x + dx, self.y + dy)
            arcade.draw_polygon_outline(pts, color, 2)
            # Dome
            arcade.draw_arc_outline(self.x + dx, self.y + dy + h * 0.25, dome_r*2, dome_r*1.2, color, 0, 180, 2)
            # Feet
            arcade.draw_line(self.x - w*0.3 + dx, self.y - h*0.5 + dy, self.x - w*0.15 + dx, self.y - h*0.7 + dy, color, 2)
            arcade.draw_line(self.x + w*0.3 + dx, self.y - h*0.5 + dy, self.x + w*0.15 + dx, self.y - h*0.7 + dy, color, 2)


# -----------------------
# Game Window
# -----------------------

class AsteroidsGame(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_WIDTH, SCREEN_HEIGHT, SCREEN_TITLE, update_rate=1/120)
        arcade.set_background_color((5, 5, 10))
        self.sfx = SoundBank()
        self.init_game()

    # --- Game state ---
    def init_game(self):
        self.ship = Ship(SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2)
        self.asteroids: List[Asteroid] = []
        self.bullets: List[Bullet] = []
        self.enemy_bullets: List[Bullet] = []
        self.particles: List[Particle] = []
        self.saucer: Optional[Saucer] = None
        self.keys = set()
        self.score = 0
        self.lives = 3
        self.level = 1
        self.next_shot_time = 0.0
        self.last_time = time.perf_counter()
        self.next_extra_life = EXTRA_LIFE_EVERY
        self.starfield = [(random.random() * SCREEN_WIDTH,
                           random.random() * SCREEN_HEIGHT,
                           random.randint(1, 2)) for _ in range(STAR_COUNT)]
        self.spawn_initial_asteroids(AST_INIT_COUNT)
        # Saucer timing
        self.next_saucer_time = time.perf_counter() + self.current_saucer_gap()
        self.next_saucer_beep = 0.0
        self.last_thrust_beep = 0.0

    def current_saucer_gap(self) -> float:
        gap = SAUCER_MIN_GAP * (SAUCER_GAP_DECAY ** (self.level - 1))
        return max(SAUCER_GAP_FLOOR, gap)

    # --- Asteroids ---
    def spawn_initial_asteroids(self, count: int):
        for _ in range(count):
            self.asteroids.append(self.random_asteroid(avoid=(self.ship.x, self.ship.y), min_dist=200))

    def random_asteroid(self, avoid: Tuple[float, float], min_dist: float) -> Asteroid:
        for _ in range(64):
            x = random.uniform(0, SCREEN_WIDTH)
            y = random.uniform(0, SCREEN_HEIGHT)
            if math.hypot(x - avoid[0], y - avoid[1]) >= min_dist:
                break
        angle = random.uniform(0, 360)
        speed = random.uniform(*AST_SPEED_RANGE)
        vx = math.cos(math.radians(angle)) * speed
        vy = math.sin(math.radians(angle)) * speed
        radius = random.uniform(AST_MAX_RADIUS * 0.8, AST_MAX_RADIUS)
        spin = random.uniform(*AST_SPIN_RANGE)
        return Asteroid(x, y, vx, vy, radius, random.uniform(0, 360), spin)

    def split_asteroid(self, rock: Asteroid):
        children = []
        if rock.radius > AST_MIN_RADIUS * 1.6:
            num = random.randint(*AST_SPLIT_COUNT)
            for _ in range(num):
                radius = max(AST_MIN_RADIUS, rock.radius * random.uniform(0.45, 0.6))
                angle = random.uniform(0, 360)
                speed = random.uniform(*AST_SPEED_RANGE)
                vx = math.cos(math.radians(angle)) * speed
                vy = math.sin(math.radians(angle)) * speed
                child = Asteroid(rock.x, rock.y, vx, vy, radius, random.uniform(0, 360), random.uniform(*AST_SPIN_RANGE))
                children.append(child)
        return children

    # --- Bullets ---
    def try_fire(self, now: float):
        if len(self.bullets) >= MAX_BULLETS:
            return
        if now < self.next_shot_time:
            return
        fx, fy = self.ship.forward_vec()
        vx = self.ship.vx + fx * BULLET_SPEED
        vy = self.ship.vy + fy * BULLET_SPEED
        nose_x, nose_y = rotate_point(0, 16, self.ship.angle)
        b = Bullet(self.ship.x + nose_x, self.ship.y + nose_y, vx, vy, now)
        self.bullets.append(b)
        self.next_shot_time = now + FIRE_RATE
        self.sfx.play('shoot')

    def saucer_fire(self, now: float):
        if not self.saucer:
            return
        # Aim at ship with inaccuracy based on saucer size
        dx = self.ship.x - self.saucer.x
        dy = self.ship.y - self.saucer.y
        angle = math.degrees(math.atan2(dy, dx))
        spread = SAUCER_INACCURACY_SMALL if self.saucer.small else SAUCER_INACCURACY_LARGE
        angle += random.uniform(-spread, spread)
        vx = math.cos(math.radians(angle)) * SAUCER_BULLET_SPEED
        vy = math.sin(math.radians(angle)) * SAUCER_BULLET_SPEED
        b = Bullet(self.saucer.x, self.saucer.y, vx, vy, now, enemy=True)
        self.enemy_bullets.append(b)
        self.sfx.play('saucer_shoot')
        # schedule next
        cd = random.uniform(*(SAUCER_FIRE_COOLDOWN_SMALL if self.saucer.small else SAUCER_FIRE_COOLDOWN_LARGE))
        self.saucer.next_fire = now + cd

    # --- Update / Draw ---
    def on_update(self, dt: float):
        now = time.perf_counter()
        # Input driven state
        if arcade.key.LEFT in self.keys:
            self.ship.angle += SHIP_ROT_SPEED * dt
        if arcade.key.RIGHT in self.keys:
            self.ship.angle -= SHIP_ROT_SPEED * dt
        self.ship.angle %= 360
        self.ship.thrusting = arcade.key.UP in self.keys
        if arcade.key.SPACE in self.keys:
            self.try_fire(now)

        # Thrust sound pulser
        if self.ship.thrusting and (now - self.last_thrust_beep) > 0.18:
            self.sfx.play('thrust')
            self.last_thrust_beep = now

        self.ship.update(dt)

        for rock in self.asteroids:
            rock.update(dt)
        for b in self.bullets:
            b.update(dt)
        self.bullets = [b for b in self.bullets if b.alive(now)]
        for b in self.enemy_bullets:
            b.update(dt)
        self.enemy_bullets = [b for b in self.enemy_bullets if b.alive(now)]
        for p in self.particles:
            p.update(dt)
        self.particles = [p for p in self.particles if p.life > 0]

        # Saucer management
        self.update_saucer(now, dt)

        # Collisions: bullets vs asteroids
        new_rocks: List[Asteroid] = []
        surviving_bullets: List[Bullet] = []
        hit_rocks = set()
        for bi, b in enumerate(self.bullets):
            hit = False
            for ri, rock in enumerate(self.asteroids):
                if math.hypot(b.x - rock.x, b.y - rock.y) <= rock.radius:
                    hit = True
                    hit_rocks.add(ri)
                    self.score += 100 if rock.radius < 24 else (50 if rock.radius < 40 else 20)
                    self.puff_explosion(rock.x, rock.y)
                    new_rocks.extend(self.split_asteroid(rock))
                
            if not hit:
                surviving_bullets.append(b)
        self.asteroids = [r for i, r in enumerate(self.asteroids) if i not in hit_rocks] + new_rocks
        self.bullets = surviving_bullets

        # Collisions: player bullets vs saucer
        if self.saucer:
            saucer_r = self.saucer.radius()
            destroyed = False
            for b in self.bullets:
                if math.hypot(b.x - self.saucer.x, b.y - self.saucer.y) <= saucer_r:
                    destroyed = True
                    self.score += 200 if self.saucer.small else 100
                    self.puff_explosion(self.saucer.x, self.saucer.y)
                    self.saucer = None
                    self.sfx.play('bang')
                    break
            if destroyed:
                # clear any enemy bullets nearby (optional flavor)
                self.enemy_bullets = [eb for eb in self.enemy_bullets if math.hypot(eb.x - self.ship.x, eb.y - self.ship.y) > 8]

        # Collisions: saucer/enemy bullets vs ship
        if self.ship.alive and time.perf_counter() > self.ship.invuln_until:
            # Asteroids
            for rock in self.asteroids:
                if math.hypot(self.ship.x - rock.x, self.ship.y - rock.y) <= (rock.radius + self.ship.collider_radius()):
                    self.ship_hit()
                    break
            # Enemy bullets
            if self.ship.alive:
                for b in self.enemy_bullets:
                    if math.hypot(self.ship.x - b.x, self.ship.y - b.y) <= (self.ship.collider_radius() + 4):
                        self.ship_hit()
                        break
            # Saucer body
            if self.ship.alive and self.saucer:
                if math.hypot(self.ship.x - self.saucer.x, self.ship.y - self.saucer.y) <= (self.ship.collider_radius() + self.saucer.radius()):
                    self.ship_hit()

        # New level if cleared
        if not self.asteroids:
            self.level += 1
            for _ in range(min(AST_INIT_COUNT + self.level - 1, 10)):
                self.asteroids.append(self.random_asteroid((self.ship.x, self.ship.y), 240))

        # Extra life
        if self.score >= self.next_extra_life:
            self.lives += 1
            self.next_extra_life += EXTRA_LIFE_EVERY
            self.sfx.play('extra_life')

    def update_saucer(self, now: float, dt: float):
        # Spawn
        if not self.saucer and now >= self.next_saucer_time:
            small = random.random() < min(0.15 + 0.1 * (self.level - 1), 0.6)
            side = random.choice(['L', 'R'])
            y = random.uniform(120, SCREEN_HEIGHT - 120)
            speed = SAUCER_SPEED_SMALL if small else SAUCER_SPEED_LARGE
            vx = speed if side == 'L' else -speed
            x = -SAUCER_DESPAWN_MARGIN if side == 'L' else SCREEN_WIDTH + SAUCER_DESPAWN_MARGIN
            vy = random.uniform(-40, 40)
            self.saucer = Saucer(x, y, vx, vy, small, now + 0.8, now + 0.6)
            self.next_saucer_beep = 0.0
        # Active
        if self.saucer:
            s = self.saucer
            s.update(dt)
            # jitter vertical velocity occasionally
            if now >= s.next_jitter:
                s.vy = clamp(s.vy + random.uniform(-60, 60), -90, 90)
                s.next_jitter = now + random.uniform(0.6, 1.2)
            # fire
            if now >= s.next_fire:
                self.saucer_fire(now)
            # beeping
            if now >= self.next_saucer_beep:
                self.sfx.play('saucer')
                self.next_saucer_beep = now + (0.5 if s.small else 0.7)
            # despawn when past edge
            if s.offscreen_past_margin():
                self.saucer = None
                self.next_saucer_time = now + self.current_saucer_gap()
        else:
            # if no saucer, schedule next if not already set
            self.next_saucer_time = max(self.next_saucer_time, now + 0.0)

    def puff_explosion(self, x: float, y: float):
        for _ in range(PARTICLE_COUNT):
            ang = random.uniform(0, 360)
            spd = random.uniform(*PARTICLE_SPEED)
            vx = math.cos(math.radians(ang)) * spd
            vy = math.sin(math.radians(ang)) * spd
            self.particles.append(Particle(x, y, vx, vy, 1.0))
        self.sfx.play('bang')

    def ship_hit(self):
        self.puff_explosion(self.ship.x, self.ship.y)
        self.lives -= 1
        if self.lives < 0:
            self.ship.alive = False
            return
        # Respawn center with invuln
        self.ship = Ship(SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2)
        self.ship.invuln_until = time.perf_counter() + RESPAWN_INVULN

    def on_draw(self):
        self.clear()
        # Starfield background
        for sx, sy, r in self.starfield:
            arcade.draw_circle_filled(sx, sy, r, COLOR_STAR)

        now = time.perf_counter()
        # Draw entities
        for rock in self.asteroids:
            rock.draw()
        for b in self.bullets:
            b.draw()
        for b in self.enemy_bullets:
            b.draw()
        for p in self.particles:
            p.draw()
        if self.ship.alive:
            self.ship.draw(now)
        else:
            self.draw_game_over()
        if self.saucer:
            self.saucer.draw()

        # HUD
        arcade.draw_text(f"SCORE: {self.score}", 20, SCREEN_HEIGHT - 36, COLOR_HUD, 16)
        arcade.draw_text(f"LIVES: {max(self.lives, 0)}", 20, SCREEN_HEIGHT - 60, COLOR_HUD, 16)
        arcade.draw_text(f"LEVEL: {self.level}", SCREEN_WIDTH - 140, SCREEN_HEIGHT - 36, COLOR_HUD, 16)

    def draw_game_over(self):
        arcade.draw_text("GAME OVER", SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2 + 20,
                         arcade.color.RED, 40, anchor_x="center")
        arcade.draw_text("Press R to Restart", SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2 - 28,
                         arcade.color.LIGHT_GRAY, 20, anchor_x="center")

    # --- Input ---
    def on_key_press(self, key: int, modifiers: int):
        self.keys.add(key)
        now = time.perf_counter()
        if key == arcade.key.SPACE:
            self.try_fire(now)
        elif key == arcade.key.ESCAPE:
            arcade.exit()
        elif key == arcade.key.LSHIFT:
            # Hyperspace
            self.ship.x = random.uniform(0, SCREEN_WIDTH)
            self.ship.y = random.uniform(0, SCREEN_HEIGHT)
            self.ship.vx = 0
            self.ship.vy = 0
            self.ship.invuln_until = time.perf_counter() + 0.8
        elif key == arcade.key.R and not self.ship.alive:
            self.init_game()

    def on_key_release(self, key: int, modifiers: int):
        if key in self.keys:
            self.keys.remove(key)


if __name__ == "__main__":
    AsteroidsGame().run()
