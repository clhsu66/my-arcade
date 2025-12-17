# space_invaders_classic.py
# Space Invaders for Arcade 3.x — continuous UFO, rectangular shields, pixel aliens,
# mouse+keyboard, self-contained sounds, and improved shield/alien behaviors.

import math
import os
import random
import tempfile
import wave
from array import array

import arcade
from PIL import Image, ImageDraw

# --------------------
# Tunables
# --------------------
SCREEN_WIDTH = 900
SCREEN_HEIGHT = 700
SCREEN_TITLE = "Space Invaders — Classic (Improved Shield & Bottom Rules)"

BG_COLOR = arcade.color.BLACK
STAR_COLOR = (220, 220, 220)

# Formation + pacing (slower + higher)
ALIEN_ROWS = 5
ALIEN_COLS = 11
ALIEN_SPACING_X = 58
ALIEN_SPACING_Y = 44
ALIEN_START_Y = SCREEN_HEIGHT - 100   # higher start (raised from -360)
ALIEN_SPEED_X = 30.0                  # slower horizontal march (reduced from 50.0)
ALIEN_STEP_DOWN = 18                  # gentler descent
ALIEN_MIN_X = 70
ALIEN_MAX_X = SCREEN_WIDTH - 70
ALIEN_FIRE_COOLDOWN = 1.25            # aliens shoot less often
ALIEN_BULLET_SPEED = 210.0

PLAYER_SPEED = 320.0
PLAYER_Y = 70
BULLET_SPEED = 520.0
BULLET_W, BULLET_H = 4, 14

# Shields (rectangular, light blue/gray)
SHIELD_COUNT = 4
SHIELD_WIDTH = 150
SHIELD_HEIGHT = 70
SHIELD_TILE = 10
SHIELD_COLOR = (172, 192, 204)

# UFO (continuous sweep)
UFO_SPEED = 150.0
UFO_Y = SCREEN_HEIGHT - 35

LIVES_START = 3
MUTED = False

# When an alien reaches/below this y, it's game over (no “teleport to top”)
ALIEN_FLOOR_Y = PLAYER_Y + 28

# --------------------
# Tiny sound synth (no external files)
# --------------------
TMP_DIR = tempfile.gettempdir()

def synth_beep(path, freq=700, dur=0.10, volume=0.25, sample_rate=44100):
    if os.path.exists(path):
        return path
    n = int(dur * sample_rate)
    data = array("h")
    for i in range(n):
        s = int(32767 * volume * math.sin(2 * math.pi * freq * i / sample_rate))
        data.append(s)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(data.tobytes())
    return path

SND_PLAYER = arcade.load_sound(synth_beep(os.path.join(TMP_DIR, "si_player.wav"), 950, 0.08))
SND_ALIEN  = arcade.load_sound(synth_beep(os.path.join(TMP_DIR, "si_alien.wav"), 520, 0.07))
SND_UFO    = arcade.load_sound(synth_beep(os.path.join(TMP_DIR, "si_ufo.wav"),   280, 0.18, 0.22))
SND_HIT    = arcade.load_sound(synth_beep(os.path.join(TMP_DIR, "si_hit.wav"),   200, 0.10, 0.30))

def play(snd):
    if not MUTED and snd:
        arcade.play_sound(snd)

# --------------------
# Procedural pixel textures (aliens + player + ufo)
# --------------------
def make_texture_from_pixels(pixels, scale=4, fg=(0, 255, 255), bg=(0, 0, 0, 0)):
    rows = len(pixels)
    cols = len(pixels[0])
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (cols * scale, rows * scale), bg)
    drw = ImageDraw.Draw(img)
    for y, row in enumerate(pixels):
        for x, c in enumerate(row):
            if c == "1":
                x0, y0 = x * scale, y * scale
                drw.rectangle([x0, y0, x0 + scale - 1, y0 + scale - 1], fill=fg)
    return arcade.Texture(name=str(id(img)), image=img)

ALIEN_PATTERNS = [
    # Cyan crab (top row)
    ([
        "00111100",
        "11000011",
        "11100111",
        "11111111",
        "01111110",
        "00111100",
        "01011010",
        "10100101",
    ], (0, 240, 255)),
    # Green bug
    ([
        "00111100",
        "01111110",
        "11100111",
        "11111111",
        "10111101",
        "00111100",
        "01000010",
        "10000001",
    ], (70, 255, 110)),
    # Orange squid
    ([
        "00111100",
        "01111110",
        "11011011",
        "11111111",
        "00111100",
        "00100100",
        "01000010",
        "10000001",
    ], (255, 180, 30)),
]

PLAYER_PIXELS = [
    "000010000",
    "000111000",
    "001111100",
    "011111110",
    "001111100",
    "000111000",
    "000111000",
]

UFO_PIXELS = [
    "00011111000",
    "00111111100",
    "01111111110",
    "11111111111",
    "11111111111",
    "00111111100",
]

def make_player_texture():
    return make_texture_from_pixels(PLAYER_PIXELS, scale=4, fg=(255, 210, 90))

def make_ufo_texture():
    return make_texture_from_pixels(UFO_PIXELS, scale=3, fg=(255, 80, 80))

# --------------------
# Game
# --------------------
class SpaceInvaders(arcade.Window):
    def __init__(self):
        super().__init__(SCREEN_WIDTH, SCREEN_HEIGHT, SCREEN_TITLE, resizable=False)
        arcade.set_background_color(BG_COLOR)
        self.started = False
        self.paused = False
        self.score = 0
        self.lives = LIVES_START

        # Sprite containers
        self.player_list = arcade.SpriteList()
        self.alien_list = arcade.SpriteList()
        self.bullet_list = arcade.SpriteList()
        self.alien_bullet_list = arcade.SpriteList()
        self.shield_tiles = arcade.SpriteList()
        self.ufo_list = arcade.SpriteList()
        self.star_list = arcade.SpriteList()

        # Textures
        self.alien_textures = [make_texture_from_pixels(pat, scale=3, fg=color) for pat, color in ALIEN_PATTERNS]
        self.player_tex = make_player_texture()
        self.ufo_tex = make_ufo_texture()

        # Group motion + cooldowns
        self.group_dx = ALIEN_SPEED_X
        self.alien_shoot_cd = 0.0
        self.ufo_respawn_timer = 0.0

        # Input flags
        self.move_left = False
        self.move_right = False

    def setup(self):
        self._build_starry_bg()
        self._build_player()
        self._build_aliens()
        self._build_shields()
        self._spawn_ufo_continuous()

    # ---------- Builders ----------
    def _build_starry_bg(self):
        self.star_list.clear()
        for _ in range(220):
            s = arcade.SpriteSolidColor(2, 2, STAR_COLOR)
            s.center_x = random.randint(0, SCREEN_WIDTH)
            s.center_y = random.randint(0, SCREEN_HEIGHT)
            self.star_list.append(s)

    def _build_player(self):
        self.player_list.clear()
        p = arcade.Sprite()
        p.texture = self.player_tex
        p.scale = 1.2
        p.center_x = SCREEN_WIDTH / 2
        p.center_y = PLAYER_Y
        self.player_list.append(p)
        self.player = p

    def _build_aliens(self):
        self.alien_list.clear()
        start_x = (SCREEN_WIDTH - (ALIEN_COLS - 1) * ALIEN_SPACING_X) / 2
        for r in range(ALIEN_ROWS):
            tex = self.alien_textures[r % len(self.alien_textures)]
            y = ALIEN_START_Y - r * ALIEN_SPACING_Y
            for c in range(ALIEN_COLS):
                x = start_x + c * ALIEN_SPACING_X
                s = arcade.Sprite()
                s.texture = tex
                s.center_x = x
                s.center_y = y
                s.row = r
                self.alien_list.append(s)

    def _build_shields(self):
        self.shield_tiles.clear()
        gap = SCREEN_WIDTH // (SHIELD_COUNT + 1)
        base_y = 160
        for i in range(SHIELD_COUNT):
            cx = gap * (i + 1)
            left = cx - SHIELD_WIDTH // 2
            bottom = base_y
            cols = SHIELD_WIDTH // SHIELD_TILE
            rows = SHIELD_HEIGHT // SHIELD_TILE
            for rr in range(rows):
                for cc in range(cols):
                    tile = arcade.SpriteSolidColor(SHIELD_TILE - 2, SHIELD_TILE - 2, SHIELD_COLOR)
                    tile.center_x = left + cc * SHIELD_TILE + SHIELD_TILE / 2
                    tile.center_y = bottom + rr * SHIELD_TILE + SHIELD_TILE / 2
                    self.shield_tiles.append(tile)

    def _spawn_ufo_continuous(self):
        self.ufo_list.clear()
        u = arcade.Sprite()
        u.texture = self.ufo_tex
        u.scale = 1.3
        u.center_y = UFO_Y
        if random.random() < 0.5:
            u.center_x = -40
            u.change_x = UFO_SPEED
        else:
            u.center_x = SCREEN_WIDTH + 40
            u.change_x = -UFO_SPEED
        self.ufo_list.append(u)

    # ---------- Draw / Update ----------
    def on_draw(self):
        self.clear()
        self.star_list.draw()
        self.shield_tiles.draw()
        self.alien_list.draw()
        self.player_list.draw()
        self.bullet_list.draw()
        self.alien_bullet_list.draw()
        self.ufo_list.draw()

        arcade.draw_text(f"Score: {self.score}", 12, SCREEN_HEIGHT - 28, arcade.color.WHITE, 16)
        arcade.draw_text(f"Lives: {self.lives}", SCREEN_WIDTH - 110, SCREEN_HEIGHT - 28, arcade.color.WHITE, 16)

        if not self.started:
            arcade.draw_text("SPACE or Click to Start",
                             SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2,
                             arcade.color.LIGHT_GRAY, 26, anchor_x="center")
        if self.paused and self.started:
            arcade.draw_text("PAUSED",
                             SCREEN_WIDTH / 2, SCREEN_HEIGHT / 2,
                             arcade.color.LIGHT_GRAY, 30, anchor_x="center")

    def on_update(self, dt: float):
        if self.paused:
            return

        # Star twinkle
        for s in self.star_list:
            if random.random() < 0.003:
                s.alpha = 255 if s.alpha < 255 else 180

        if not self.started:
            return

        # Player movement
        vx = (-PLAYER_SPEED if self.move_left else 0) + (PLAYER_SPEED if self.move_right else 0)
        self.player.center_x = max(20, min(SCREEN_WIDTH - 20, self.player.center_x + vx * dt))

        # Aliens move & chew shields they touch
        self._move_aliens(dt)
        self._aliens_chew_shields()

        # UFO
        self._update_ufo(dt)

        # Bullets fly
        for b in self.bullet_list:
            b.center_y += BULLET_SPEED * dt
        for b in self.alien_bullet_list:
            b.center_y -= ALIEN_BULLET_SPEED * dt

        # Cull off-screen bullets
        for bl in (self.bullet_list, self.alien_bullet_list):
            for b in list(bl):
                if b.top < 0 or b.bottom > SCREEN_HEIGHT:
                    b.remove_from_sprite_lists()

        # Collisions
        self._handle_collisions()

        # Alien firing (rate limited)
        self.alien_shoot_cd -= dt
        if self.alien_shoot_cd <= 0 and len(self.alien_list) > 0:
            self._alien_shoot()
            self.alien_shoot_cd = ALIEN_FIRE_COOLDOWN

        # If any alien reaches the bottom threshold → Game Over (reset)
        if any(a.center_y <= ALIEN_FLOOR_Y for a in self.alien_list):
            self._reset_game()

        # Next wave if cleared
        if len(self.alien_list) == 0:
            self._next_wave()

    # ---------- Behaviors ----------
    def _move_aliens(self, dt: float):
        if len(self.alien_list) == 0:
            return

        xs = [a.center_x for a in self.alien_list]
        left, right = min(xs), max(xs)

        hit_edge = (right + self.group_dx * dt >= ALIEN_MAX_X) or (left + self.group_dx * dt <= ALIEN_MIN_X)
        if hit_edge:
            for a in self.alien_list:
                a.center_y -= ALIEN_STEP_DOWN
            self.group_dx = -self.group_dx

        for a in self.alien_list:
            a.center_x += self.group_dx * dt

    def _aliens_chew_shields(self):
        """When aliens overlap shields, clear all overlapped tiles (fully remove that section)."""
        if len(self.shield_tiles) == 0 or len(self.alien_list) == 0:
            return
        # Broad-phase: use a copy to avoid modifying during iteration
        for alien in list(self.alien_list):
            hits = arcade.check_for_collision_with_list(alien, self.shield_tiles)
            if hits:
                # remove every overlapped tile (full bite)
                for t in hits:
                    t.remove_from_sprite_lists()

    def _update_ufo(self, dt: float):
        if not self.ufo_list:
            self.ufo_respawn_timer -= dt
            if self.ufo_respawn_timer <= 0:
                self._spawn_ufo_continuous()
            return
        u = self.ufo_list[0]
        u.center_x += u.change_x * dt
        if u.right < -10:
            u.left = SCREEN_WIDTH + 10
        elif u.left > SCREEN_WIDTH + 10:
            u.right = -10

    def _alien_shoot(self):
        columns = {}
        for a in self.alien_list:
            columns.setdefault(int(round(a.center_x)), []).append(a)
        if not columns:
            return
        col = random.choice(list(columns.values()))
        shooter = sorted(col, key=lambda s: s.center_y)[0]
        b = arcade.SpriteSolidColor(BULLET_W, BULLET_H, (255, 80, 0))
        b.center_x = shooter.center_x
        b.center_y = shooter.center_y - 18
        self.alien_bullet_list.append(b)
        play(SND_ALIEN)

    def _handle_collisions(self):
        # Player bullets → aliens
        for b in list(self.bullet_list):
            hits = arcade.check_for_collision_with_list(b, self.alien_list)
            if hits:
                b.remove_from_sprite_lists()
                for a in hits:
                    a.remove_from_sprite_lists()
                    self.score += 10
                    play(SND_HIT)

        # Player bullets → UFO
        if self.ufo_list:
            u = self.ufo_list[0]
            for b in list(self.bullet_list):
                if arcade.check_for_collision(b, u):
                    b.remove_from_sprite_lists()
                    self.score += 50
                    play(SND_UFO)
                    u.remove_from_sprite_lists()
                    self.ufo_respawn_timer = 0.6

        # Any bullet → shields (chip)
        for bl in (self.bullet_list, self.alien_bullet_list):
            for b in list(bl):
                hits = arcade.check_for_collision_with_list(b, self.shield_tiles)
                if hits:
                    b.remove_from_sprite_lists()
                    for t in hits[:3]:
                        t.remove_from_sprite_lists()
                    play(SND_HIT)

        # Alien bullets → player
        for b in list(self.alien_bullet_list):
            if arcade.check_for_collision(b, self.player):
                b.remove_from_sprite_lists()
                self.lives -= 1
                play(SND_HIT)
                if self.lives <= 0:
                    self._reset_game()

    def _next_wave(self):
        # Keep score/lives; very slight speed-up but cap low to keep it calm
        self._build_aliens()
        self.group_dx = math.copysign(min(abs(self.group_dx) * 1.05, 90), self.group_dx)

    def _reset_game(self):
        self.score = 0
        self.lives = LIVES_START
        self.group_dx = ALIEN_SPEED_X
        self.bullet_list.clear()
        self.alien_bullet_list.clear()
        self._build_aliens()
        self._build_shields()
        self._spawn_ufo_continuous()
        self.started = False

    # ---------- Input ----------
    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()
        if key == arcade.key.SPACE:
            if not self.started:
                self.started = True
            self._fire_player()
        if key in (arcade.key.LEFT, arcade.key.A):
            self.move_left = True
        if key in (arcade.key.RIGHT, arcade.key.D):
            self.move_right = True
        if key == arcade.key.P:
            self.paused = not self.paused
        if key == arcade.key.M:
            global MUTED
            MUTED = not MUTED

    def on_key_release(self, key, modifiers):
        if key in (arcade.key.LEFT, arcade.key.A):
            self.move_left = False
        if key in (arcade.key.RIGHT, arcade.key.D):
            self.move_right = False

    def on_mouse_motion(self, x, y, dx, dy):
        self.player.center_x = max(20, min(SCREEN_WIDTH - 20, x))

    def on_mouse_press(self, x, y, button, modifiers):
        if not self.started:
            self.started = True
        self._fire_player()

    def _fire_player(self):
        if len(self.bullet_list) >= 2:
            return
        b = arcade.SpriteSolidColor(BULLET_W, BULLET_H, (245, 245, 235))
        b.center_x = self.player.center_x
        b.center_y = self.player.center_y + 20
        self.bullet_list.append(b)
        play(SND_PLAYER)

# --------------------
# Run
# --------------------
if __name__ == "__main__":
    game = SpaceInvaders()
    game.setup()
    arcade.run()