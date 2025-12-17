import random
import arcade

# =========================
# Config
# =========================
WIDTH = 960
HEIGHT = 640
TITLE = "Space Invaders — Sprites (keyboard + mouse)"

# Alien formation (good spacing / scale)
ALIEN_COLS = 11
ALIEN_ROWS = 5
ALIEN_TARGET_HEIGHT = 28          # pixels tall after scaling
ALIEN_SPACING_X = 18              # gap between aliens
ALIEN_SPACING_Y = 22              # gap between rows
ALIEN_TOP_MARGIN = 170            # distance from top of window

# Motion
ALIEN_SPEED = 70                  # horizontal px/sec (ramps slightly)
ALIEN_DROP = 16                   # drop when hitting side
ALIEN_WIGGLE_BASE = 0.36          # seconds per frame at full formation
ALIEN_WIGGLE_MIN = 0.18

# Player
PLAYER_TARGET_HEIGHT = 40
PLAYER_Y = 64
PLAYER_SPEED = 360

# Bullets
BULLET_W = 4
BULLET_H = 14
BULLET_SPEED = 520
SHOOT_COOLDOWN = 0.22

# Stars
STAR_COUNT = 110

# Colors
UI = arcade.color.LIGHT_GRAY
SCORE_COLOR = arcade.color.WHITE

# =========================
# Helpers
# =========================
def try_tex(path: str):
    try:
        return arcade.load_texture(path)
    except Exception:
        return None

def scale_to_height(tex, target_h: int) -> float:
    if not tex or tex.height == 0:
        return 1.0
    raw = target_h / tex.height
    return max(0.25, round(raw * 2) / 2.0)  # snap to 0.5 for crispness

# =========================
# Game
# =========================
class Game(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, TITLE, resizable=False)
        arcade.set_background_color(arcade.color.BLACK)

        # Sprite lists
        self.player_list = arcade.SpriteList()
        self.alien_list  = arcade.SpriteList()
        self.player_bullets = arcade.SpriteList()
        self.alien_bullets  = arcade.SpriteList()

        # Background stars
        self.stars = [(random.randrange(self.width),
                       random.randrange(self.height),
                       random.choice((1, 1, 2)))
                      for _ in range(STAR_COUNT)]

        # Input state
        self.left_pressed = False
        self.right_pressed = False
        self.shoot_pressed = False
        self.cooldown = 0.0

        # Formation motion
        self.dir = 1
        self.speed = ALIEN_SPEED
        self.wiggle_timer = 0.0
        self.wiggle_frame = 0  # 0 or 1

        # Flow / HUD
        self.state = "TITLE"   # TITLE | RUN | GAMEOVER
        self.wave = 1
        self.score = 0

        # Textures
        self.tex_player = try_tex(":resources:images/space_shooter/playerShip1_orange.png")
        # Two-frame aliens for three rows (top/mid/bottom)
        self.tex_top = [try_tex(":resources:images/space_shooter/enemyGreen1.png"),
                        try_tex(":resources:images/space_shooter/enemyGreen2.png")]
        self.tex_mid = [try_tex(":resources:images/space_shooter/enemyBlue1.png"),
                        try_tex(":resources:images/space_shooter/enemyBlue2.png")]
        self.tex_bot = [try_tex(":resources:images/space_shooter/enemyRed1.png"),
                        try_tex(":resources:images/space_shooter/enemyRed2.png")]

        # Player sprite
        self.player = arcade.Sprite()
        if self.tex_player:
            self.player.texture = self.tex_player
            self.player.scale = scale_to_height(self.tex_player, PLAYER_TARGET_HEIGHT)
        else:
            # fallback rectangle if resources fail
            self.player = arcade.SpriteSolidColor(50, 24, arcade.color.ORANGE_PEEL)
        self.player.center_x = self.width // 2
        self.player.center_y = PLAYER_Y
        self.player_list.append(self.player)

        # UI text (fast)
        self.text_title = arcade.Text("SPACE INVADERS", self.width/2, self.height*0.70,
                                      arcade.color.SPRING_GREEN, 64, anchor_x="center")
        self.text_prompt = arcade.Text("SPACE to start • ←/→ or A/D • SPACE/Click to shoot • Mouse to steer",
                                       self.width/2, self.height*0.56, UI, 18, anchor_x="center")
        self.text_score = arcade.Text("0", self.width/2, self.height-30, SCORE_COLOR, 24, anchor_x="center")
        self.text_wave  = arcade.Text("", self.width-70, self.height-30, UI, 18, anchor_x="center")

    # ------------- Formation build -------------
    def _frames_for_row(self, row_index):
        if row_index == 0: return self.tex_top
        if row_index in (1, 2): return self.tex_mid
        return self.tex_bot

    def _build_aliens(self):
        self.alien_list.clear()
        cols, rows = ALIEN_COLS, ALIEN_ROWS

        # Compute total width of formation for centering
        # We’ll use the top row texture size to estimate spacing visually
        base_tex = self.tex_top[0] or self.tex_mid[0] or self.tex_bot[0]
        if base_tex:
            scale = scale_to_height(base_tex, ALIEN_TARGET_HEIGHT)
            est_w = base_tex.width * scale
            est_h = base_tex.height * scale
        else:
            est_w, est_h = 28, 20

        total_w = cols * est_w + (cols - 1) * ALIEN_SPACING_X
        start_x = (self.width - total_w) / 2 + est_w / 2
        start_y = self.height - ALIEN_TOP_MARGIN

        for r in range(rows):
            frames = self._frames_for_row(r)
            row_scale = scale_to_height(frames[0], ALIEN_TARGET_HEIGHT) if frames[0] else 1.0
            y = start_y - r * (est_h + ALIEN_SPACING_Y)
            for c in range(cols):
                x = start_x + c * (est_w + ALIEN_SPACING_X)
                s = arcade.Sprite()
                if frames[0]:
                    s.texture = frames[0]
                    s.scale = row_scale
                else:
                    s = arcade.SpriteSolidColor(int(est_w), int(est_h), arcade.color.LIGHT_GRAY)
                s.center_x = x
                s.center_y = y
                # store kind for scoring & wiggle
                s.properties = {"row": r}
                self.alien_list.append(s)

        # reset motion & animation
        self.dir = 1
        self.speed = ALIEN_SPEED + (self.wave - 1) * 8
        self.wiggle_timer = 0.0
        self.wiggle_frame = 0

    # ------------- Input -------------
    def on_key_press(self, key, modifiers):
        if key in (arcade.key.SPACE, arcade.key.ENTER) and self.state != "RUN":
            self._start()
            return
        if key == arcade.key.ESCAPE:
            self.close(); return
        if key in (arcade.key.LEFT, arcade.key.A):  self.left_pressed = True
        if key in (arcade.key.RIGHT, arcade.key.D): self.right_pressed = True
        if key == arcade.key.SPACE:                 self.shoot_pressed = True

    def on_key_release(self, key, modifiers):
        if key in (arcade.key.LEFT, arcade.key.A):  self.left_pressed = False
        if key in (arcade.key.RIGHT, arcade.key.D): self.right_pressed = False
        if key == arcade.key.SPACE:                 self.shoot_pressed = False

    # Mouse/trackpad: ALWAYS active together with keyboard
    def on_mouse_motion(self, x, y, dx, dy):
        if self.state == "RUN":
            self.player.center_x = max(self.player.width/2,
                                       min(self.width - self.player.width/2, x))

    def on_mouse_drag(self, x, y, dx, dy, buttons, modifiers):
        self.on_mouse_motion(x, y, dx, dy)

    def on_mouse_press(self, x, y, button, modifiers):
        if self.state != "RUN":
            self._start()
        else:
            self._shoot()

    # ------------- Flow -------------
    def _start(self):
        self.state = "RUN"
        self.score = 0
        self.text_score.text = "0"
        self.wave = 1
        self.player_bullets.clear()
        self.alien_bullets.clear()
        self.player.center_x = self.width // 2
        self._build_aliens()
        self.cooldown = 0.0

    # ------------- Update -------------
    def on_update(self, dt: float):
        # TITLE/GAMEOVER don’t update gameplay
        if self.state != "RUN":
            return

        # Keyboard movement (works alongside mouse)
        vx = (self.right_pressed - self.left_pressed) * PLAYER_SPEED
        if vx:
            self.player.center_x += vx * dt
            self.player.center_x = max(self.player.width/2,
                                       min(self.width - self.player.width/2, self.player.center_x))

        # Shooting
        if self.shoot_pressed:
            self._shoot()
        self.cooldown = max(0.0, self.cooldown - dt)

        # Move bullets
        for b in self.player_bullets:
            b.center_y += BULLET_SPEED * dt
        for b in [b for b in self.player_bullets if b.top > self.height]:
            b.remove_from_sprite_lists()

        # Formation motion using safe bounds (left/right)
        alive = self.alien_list  # all are “alive” in this simple starter
        if len(alive) > 0:
            min_x = min(s.left for s in alive)
            max_x = max(s.right for s in alive)
            hit_edge = (self.dir == 1 and max_x >= self.width - 10) or \
                       (self.dir == -1 and min_x <= 10)
            if hit_edge:
                self.dir *= -1
                for s in alive:
                    s.center_y -= ALIEN_DROP
                # tiny ramp up for tension
                self.speed = min(260, self.speed * 1.04)
            for s in alive:
                s.center_x += self.dir * self.speed * dt

            # Wiggle animation (swap two textures by row)
            alive_ratio = 1.0  # (we’re not removing aliens yet in this trimmed build)
            target_interval = max(ALIEN_WIGGLE_MIN, ALIEN_WIGGLE_BASE * (0.6 + 0.4 * alive_ratio))
            self.wiggle_timer += dt
            if self.wiggle_timer >= target_interval:
                self.wiggle_timer -= target_interval
                self.wiggle_frame ^= 1
                for s in alive:
                    r = s.properties.get("row", 0)
                    frames = self._frames_for_row(r)
                    if frames[self.wiggle_frame]:
                        s.texture = frames[self.wiggle_frame]

        # Bullet vs aliens (basic scoring; removes aliens)
        for b in list(self.player_bullets):
            hits = arcade.check_for_collision_with_list(b, self.alien_list)
            if hits:
                b.remove_from_sprite_lists()
                for s in hits:
                    r = s.properties.get("row", 0)
                    pts = 30 if r == 0 else 20 if r in (1, 2) else 10
                    self.score += pts
                    self.text_score.text = str(self.score)
                    s.remove_from_sprite_lists()

        # Next wave when all aliens cleared
        if len(self.alien_list) == 0:
            self.wave += 1
            self._build_aliens()

    def _shoot(self):
        if self.cooldown > 0.0:
            return
        b = arcade.SpriteSolidColor(BULLET_W, BULLET_H, arcade.color.WHITE)
        b.center_x = self.player.center_x
        b.center_y = self.player.top + BULLET_H // 2
        self.player_bullets.append(b)
        self.cooldown = SHOOT_COOLDOWN

    # ------------- Draw -------------
    def on_draw(self):
        self.clear()

        # Stars
        for sx, sy, r in self.stars:
            arcade.draw_circle_filled(sx, sy, r, arcade.color.DIM_GRAY)

        # HUD top line
        self.text_score.draw()
        self.text_wave.text = f"WAVE {self.wave if self.state=='RUN' else ''}".strip()
        self.text_wave.draw()

        # Sprites
        self.player_list.draw()
        if self.state == "RUN":
            self.alien_list.draw()
        self.player_bullets.draw()
        self.alien_bullets.draw()

        # Overlays
        if self.state == "TITLE":
            self.text_title.draw()
            self.text_prompt.draw()
        elif self.state == "GAMEOVER":
            arcade.Text("GAME OVER", self.width/2, self.height/2,
                        arcade.color.RED, 56, anchor_x="center").draw()

# =========================
# Run
# =========================
if __name__ == "__main__":
    print("Space Invaders: keyboard (←/→ or A/D) + mouse to move • SPACE/Click to shoot")
    Game()
    arcade.run()