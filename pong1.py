import random
import math
from dataclasses import dataclass
import arcade

# -------------------- Config --------------------
WIDTH, HEIGHT = 900, 540
BG = arcade.color.LIGHT_GREEN   # ping-pong table
FG = arcade.color.WHITE         # ball + net + borders
PADDLE_COLOR = arcade.color.BROWN_NOSE
SCORE_COLOR = arcade.color.BLACK

PADDLE_W = 12
PADDLE_H = 50
PADDLE_SPEED = 420.0

AI_MAX_SPEED = 260.0
AI_DEAD_ZONE = 24.0
AI_PREDICT = 0.20

BALL_RADIUS = 8
BALL_SPEED = 360.0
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
        self.y = max(self.h / 2, min(bounds_h - self.h / 2, self.y + dy))

    def draw(self):
        arcade.draw_line(self.x, self.y - self.h / 2, self.x, self.y + self.h / 2,
                         PADDLE_COLOR, line_width=self.w)

    def aabb(self):
        halfw, halfh = self.w / 2, self.h / 2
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
        direction = random.choice([-1, 1]) if to_right is None else (1 if to_right else -1)
        self.vx = direction * speed * math.cos(angle)
        self.vy = speed * math.sin(angle)


# -------------------- Game ----------------------
class Pong(arcade.Window):
    def __init__(self):
        super().__init__(WIDTH, HEIGHT, "Pong — Ping Pong Table Edition", resizable=True)
        self.background_color = BG

        margin = 40
        self.left = Paddle(x=margin, y=HEIGHT / 2)
        self.right = Paddle(x=WIDTH - margin, y=HEIGHT / 2)
        self.ball = Ball(x=WIDTH / 2, y=HEIGHT / 2, vx=0, vy=0)
        self.ball.serve_random()

        # Score/UI
        self.score_l = 0
        self.score_r = 0
        self.score_text_l = arcade.Text(str(self.score_l), WIDTH / 2 - 80, HEIGHT - 50,
                                        SCORE_COLOR, 36, anchor_x="center")
        self.score_text_r = arcade.Text(str(self.score_r), WIDTH / 2 + 80, HEIGHT - 50,
                                        SCORE_COLOR, 36, anchor_x="center")
        self.info = arcade.Text("W/S or mouse to move • SPACE serve • P pause • M mute • ESC quit",
                                20, 16, arcade.color.BLACK, 12)
        self.paused = False
        self.muted = False
        self.paused_text = arcade.Text("PAUSED", WIDTH / 2, HEIGHT / 2, arcade.color.BLACK, 64,
                                       anchor_x="center", anchor_y="center")

        # Sounds
        self.snd_paddle = self.snd_wall = self.snd_score = None
        try:
            self.snd_paddle = arcade.load_sound(":resources:sounds/hit5.wav")
            self.snd_wall = arcade.load_sound(":resources:sounds/laser1.wav")
            self.snd_score = arcade.load_sound(":resources:sounds/coin1.wav")
        except Exception:
            pass

    # ---------- Core loop ----------
    def on_draw(self):
        self.clear()

        # White border (manual, 4 lines)
        arcade.draw_line(0, 0, self.width, 0, FG, 4)                       # bottom
        arcade.draw_line(0, self.height, self.width, self.height, FG, 4)   # top
        arcade.draw_line(0, 0, 0, self.height, FG, 4)                      # left
        arcade.draw_line(self.width, 0, self.width, self.height, FG, 4)    # right

        # Center vertical net (dashed)
        dash_h = 14
        gap = 10
        cx = self.width / 2
        y = 40
        while y < self.height - 40:
            arcade.draw_line(cx, y, cx, min(y + dash_h, self.height - 40),
                             FG, line_width=3)
            y += dash_h + gap

        # Center horizontal line
        arcade.draw_line(0, self.height / 2, self.width, self.height / 2, FG, line_width=2)

        # Entities + UI
        self.left.draw()
        self.right.draw()
        self.ball.draw()
        self.score_text_l.draw()
        self.score_text_r.draw()
        self.info.draw()
        if self.paused:
            self.paused_text.x = self.width / 2
            self.paused_text.y = self.height / 2
            self.paused_text.draw()

    def on_update(self, dt: float):
        if self.paused:
            return

        self.left.update(dt, self.height)
        self._update_ai(dt)

        self.ball.x += self.ball.vx * dt
        self.ball.y += self.ball.vy * dt

        # Walls
        if self.ball.y < self.ball.r:
            self.ball.y = self.ball.r
            self.ball.vy = abs(self.ball.vy)
            self._play(self.snd_wall)
        elif self.ball.y > self.height - self.ball.r:
            self.ball.y = self.height - self.ball.r
            self.ball.vy = -abs(self.ball.vy)
            self._play(self.snd_wall)

        # Paddles
        if self._ball_hits_paddle(self.left):
            self._reflect_from_paddle(self.left)
            self._play(self.snd_paddle)
        elif self._ball_hits_paddle(self.right):
            self._reflect_from_paddle(self.right)
            self._play(self.snd_paddle)

        # Scoring
        if self.ball.x < -self.ball.r:
            self._score(right=True)
        elif self.ball.x > self.width + self.ball.r:
            self._score(left=True)

    # ---------- AI ----------
    def _update_ai(self, dt: float):
        target_y = self.height / 2
        if self.ball.vx > 0:
            predicted_y = self.ball.y + self.ball.vy * AI_PREDICT
            r = self.ball.r
            travel = predicted_y - r
            span = self.height - 2 * r
            if span > 0:
                m = travel % (2 * span)
                if m > span:
                    m = 2 * span - m
                predicted_y = r + m
            target_y = predicted_y
        dy = target_y - self.right.y
        if abs(dy) > AI_DEAD_ZONE:
            step = AI_MAX_SPEED * dt
            self.right.y += step if dy > 0 else -step
        self.right.y = max(self.right.h / 2, min(self.height - self.right.h / 2, self.right.y))

    # ---------- Helpers ----------
    def _play(self, sound):
        if not self.muted and sound:
            try:
                arcade.play_sound(sound)
            except Exception:
                pass

    def _ball_hits_paddle(self, paddle: Paddle) -> bool:
        xmin, ymin, xmax, ymax = paddle.aabb()
        cx = max(xmin, min(self.ball.x, xmax))
        cy = max(ymin, min(self.ball.y, ymax))
        dx = self.ball.x - cx
        dy = self.ball.y - cy
        return (dx * dx + dy * dy) <= (self.ball.r * self.ball.r)

    def _reflect_from_paddle(self, paddle: Paddle):
        xmin, ymin, xmax, ymax = paddle.aabb()
        if paddle is self.left:
            self.ball.x = xmax + self.ball.r
            self.ball.vx = abs(self.ball.vx)
        else:
            self.ball.x = xmin - self.ball.r
            self.ball.vx = -abs(self.ball.vx)
        offset = (self.ball.y - paddle.y) / (paddle.h / 2)
        self.ball.vy += offset * 120
        speed = (self.ball.vx ** 2 + self.ball.vy ** 2) ** 0.5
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
        self._play(self.snd_score)
        serve_right = not left
        self.ball.x, self.ball.y = self.width / 2, self.height / 2
        self.ball.serve_random(to_right=serve_right)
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
        elif key == arcade.key.P:
            self.paused = not self.paused
        elif key == arcade.key.M:
            self.muted = not self.muted
        elif key == arcade.key.W:
            self.left.move_up = True
        elif key == arcade.key.S:
            self.left.move_down = True

    def on_key_release(self, key, modifiers):
        if key == arcade.key.W:
            self.left.move_up = False
        elif key == arcade.key.S:
            self.left.move_down = False

    def on_mouse_motion(self, x: float, y: float, dx: float, dy: float):
        self.left.y = max(self.left.h / 2, min(self.height - self.left.h / 2, y))

    def on_resize(self, width: float, height: float):
        super().on_resize(width, height)
        self.left.y = max(self.left.h / 2, min(height - self.left.h / 2, self.left.y))
        self.right.x = width - 40
        self.right.y = max(self.right.h / 2, min(height - self.right.h / 2, self.right.y))
        self.ball.x = max(self.ball.r, min(width - self.ball.r, self.ball.x))
        self.ball.y = max(self.ball.r, min(height - self.ball.r, self.ball.y))
        self.score_text_l.x, self.score_text_l.y = width / 2 - 80, height - 50
        self.score_text_r.x, self.score_text_r.y = width / 2 + 80, height - 50
        self.paused_text.x, self.paused_text.y = width / 2, height / 2


if __name__ == "__main__":
    Pong()
    arcade.run()