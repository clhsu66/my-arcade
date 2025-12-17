import random
import math
from dataclasses import dataclass
import arcade

# -------------------- Config --------------------
WIDTH, HEIGHT = 900, 540
BG = arcade.color.BLACK
FG = arcade.color.WHITE

PADDLE_W = 12
PADDLE_H = 100
PADDLE_SPEED = 420.0  # player paddle speed (px/sec)
AI_MAX_SPEED = 360.0  # AI paddle max speed (px/sec)
AI_DEAD_ZONE = 10.0   # how close to target before AI stops (px)
AI_PREDICT = 0.20     # seconds to lead the target (simple prediction)

BALL_RADIUS = 8
BALL_SPEED = 360.0    # initial ball speed (px/sec)
SCORE_TO_WIN = 7

# -------------------- Data ----------------------
@dataclass
class Paddle:
    x: float
    y: float
    w: float = PADDLE_W
    h: float = PADDLE_H
    move_up: bool = False
    move_down: bool = False

    def update(self, dt: float, bounds_h: int):
        dy = 0.0
        if self.move_up and not self.move_down:
            dy = PADDLE_SPEED * dt
        elif self.move_down and not self.move_up:
            dy = -PADDLE_SPEED * dt
        self.y = max(self.h/2, min(bounds_h - self.h/2, self.y + dy))

    def draw(self):
        # Draw as a thick vertical line (compatible with Arcade 3.x)
        arcade.draw_line(self.x, self.y - self.h/2, self.x, self.y + self.h/2, FG, line_width=self.w)

    def aabb(self):
        halfw, halfh = self.w/2, self.h/2
        return (self.x - halfw, self.y - halfh, self.x + halfw, self.y + halfh)


@dataclass
class Ball:
    x: float
    y: float
    vx: float
    vy: float
    r: float = BALL_RADIUS

    def draw(self):
        arcade.draw_circle_filled(self.x, self.y, self.r, FG)

    def serve_random(self, speed=BALL_SPEED, to_right: bool | None = None):
        angle = random.uniform(-0.35, 0.35)
        if to_right is None:
            direction = random.choice([-1, 1])
        else:
            direction = 1 if to_right else -1
        self.vx = direction * speed * math.cos(angle)
        self.vy = speed * math.sin(angle)


# -------------------- Game ----------------------
class Pong(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, "Pong (Arcade 3.x) — Single Player", resizable=True)
        self.background_color = BG

        # Entities
        margin = 40
        self.left = Paddle(x=margin, y=HEIGHT/2)
        self.right = Paddle(x=WIDTH - margin, y=HEIGHT/2)  # AI paddle
        self.ball = Ball(x=WIDTH/2, y=HEIGHT/2, vx=0, vy=0)
        self.ball.serve_random()

        # Score
        self.score_l = 0
        self.score_r = 0
        self.score_text_l = arcade.Text(str(self.score_l), WIDTH/2 - 80, HEIGHT - 50, FG, 36, anchor_x="center")
        self.score_text_r = arcade.Text(str(self.score_r), WIDTH/2 + 80, HEIGHT - 50, FG, 36, anchor_x="center")
        self.info = arcade.Text("W/S to move • SPACE to (re)serve • ESC to quit",
                                20, 16, arcade.color.LIGHT_GRAY, 12)

    # ---------- Core loop ----------
    def on_draw(self):
        self.clear()

        # Net (dashed)
        dash_h = 14
        gap = 10
        cx = self.width / 2
        y = 40
        while y < self.height - 40:
            arcade.draw_line(cx, y, cx, min(y + dash_h, self.height - 40), FG, line_width=3)
            y += dash_h + gap

        # Objects & UI
        self.left.draw()
        self.right.draw()
        self.ball.draw()
        self.score_text_l.draw()
        self.score_text_r.draw()
        self.info.draw()

    def on_update(self, dt: float):
        # Player paddle (left)
        self.left.update(dt, self.height)

        # --- AI paddle (right) ---
        self._update_ai(dt)

        # Ball movement
        self.ball.x += self.ball.vx * dt
        self.ball.y += self.ball.vy * dt

        # Walls
        if self.ball.y < self.ball.r:
            self.ball.y = self.ball.r
            self.ball.vy = abs(self.ball.vy)
        elif self.ball.y > self.height - self.ball.r:
            self.ball.y = self.height - self.ball.r
            self.ball.vy = -abs(self.ball.vy)

        # Paddles
        if self._ball_hits_paddle(self.left):
            self._reflect_from_paddle(self.left)
        elif self._ball_hits_paddle(self.right):
            self._reflect_from_paddle(self.right)

        # Score
        if self.ball.x < -self.ball.r:
            self._score(right=True)
        elif self.ball.x > self.width + self.ball.r:
            self._score(left=True)

    # ---------- AI ----------
    def _update_ai(self, dt: float):
        """
        Simple AI:
        - Only tracks the ball when it is moving toward the AI (vx > 0).
        - Targets the ball's y plus a small lead time (AI_PREDICT).
        - Moves up to AI_MAX_SPEED with a dead-zone to avoid jitter.
        """
        target_y = self.right.y

        if self.ball.vx > 0:
            # Predict where the ball will be in a short time
            predicted_y = self.ball.y + self.ball.vy * AI_PREDICT
            # Reflect prediction off top/bottom bounds (very rough)
            period = 2 * (self.height - self.ball.r)
            # Mirror math to fold predicted position into [r, H-r]
            raw = predicted_y - self.ball.r
            if period > 0:
                m = raw % period
                if m > (self.height - self.ball.r - self.ball.r):
                    m = period - m
                predicted_y = m + self.ball.r
            target_y = predicted_y
        else:
            # Ball going away: drift back to center
            target_y = self.height / 2

        # Apply dead-zone and capped speed
        dy = target_y - self.right.y
        if abs(dy) > AI_DEAD_ZONE:
            step = AI_MAX_SPEED * dt
            if dy > 0:
                self.right.y += min(step, dy)
            else:
                self.right.y -= min(step, -dy)

        # Clamp inside window
        self.right.y = max(self.right.h/2, min(self.height - self.right.h/2, self.right.y))

    # ---------- Helpers ----------
    def _ball_hits_paddle(self, paddle: Paddle) -> bool:
        xmin, ymin, xmax, ymax = paddle.aabb()
        cx = max(xmin, min(self.ball.x, xmax))
        cy = max(ymin, min(self.ball.y, ymax))
        dx = self.ball.x - cx
        dy = self.ball.y - cy
        return (dx*dx + dy*dy) <= (self.ball.r * self.ball.r)

    def _reflect_from_paddle(self, paddle: Paddle):
        # Push ball out of paddle and flip x-velocity
        xmin, ymin, xmax, ymax = paddle.aabb()
        if paddle is self.left:
            self.ball.x = xmax + self.ball.r
            self.ball.vx = abs(self.ball.vx)
        else:
            self.ball.x = xmin - self.ball.r
            self.ball.vx = -abs(self.ball.vx)

        # Add "english" based on impact point
        offset = (self.ball.y - paddle.y) / (paddle.h / 2)
        self.ball.vy += offset * 120

        # Slightly increase speed (cap)
        speed = (self.ball.vx**2 + self.ball.vy**2) ** 0.5
        target = min(speed * 1.03, 720.0)
        if speed > 1e-6:
            scale = target / speed
            self.ball.vx *= scale
            self.ball.vy *= scale

    def _score(self, left=False, right=False):
        if left:
            self.score_l += 1
            self.score_text_l.text = str(self.score_l)
        if right:
            self.score_r += 1
            self.score_text_r.text = str(self.score_r)

        # Serve toward the player who conceded
        serve_right = not left   # if left scored, serve to right, etc.
        self.ball.x, self.ball.y = self.width/2, self.height/2
        self.ball.serve_random(to_right=serve_right)

        # Win check -> reset
        if self.score_l >= SCORE_TO_WIN or self.score_r >= SCORE_TO_WIN:
            self.score_l = self.score_r = 0
            self.score_text_l.text = "0"
            self.score_text_r.text = "0"

    # ---------- Input ----------
    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()
        elif key == arcade.key.SPACE and self.ball.vx == 0 and self.ball.vy == 0:
            self.ball.serve_random()

        # Left paddle (player)
        elif key == arcade.key.W:
            self.left.move_up = True
        elif key == arcade.key.S:
            self.left.move_down = True

    def on_key_release(self, key, modifiers):
        if key == arcade.key.W:
            self.left.move_up = False
        elif key == arcade.key.S:
            self.left.move_down = False

    # ---------- Resize ----------
    def on_resize(self, width: float, height: float):
        super().on_resize(width, height)
        # Keep paddles within new bounds
        self.left.y = max(self.left.h/2, min(height - self.left.h/2, self.left.y))
        self.right.x = width - 40
        self.right.y = max(self.right.h/2, min(height - self.right.h/2, self.right.y))
        # Ball bounds
        self.ball.x = max(self.ball.r, min(width - self.ball.r, self.ball.x))
        self.ball.y = max(self.ball.r, min(height - self.ball.r, self.ball.y))
        # Move scores to new top
        self.score_text_l.x, self.score_text_l.y = width/2 - 80, height - 50
        self.score_text_r.x, self.score_text_r.y = width/2 + 80, height - 50

if __name__ == "__main__":
    Pong()       # create the window
    arcade.run() # run the app (no args in Arcade 3.x)