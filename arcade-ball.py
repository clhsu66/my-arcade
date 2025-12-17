import random
import math
from dataclasses import dataclass
from typing import Tuple, List
import arcade

WIDTH, HEIGHT = 800, 600
BG_COLOR = arcade.color.DARK_SLATE_BLUE

# ------------------ Physics: Balls ------------------

@dataclass
class Ball:
    x: float
    y: float
    vx: float  # pixels/second
    vy: float  # pixels/second
    radius: int
    color: Tuple[int, int, int]
    mass: float = 1.0  # equal mass since equal radius

    def clamp_inside(self, w: int, h: int):
        self.x = max(self.radius, min(self.x, w - self.radius))
        self.y = max(self.radius, min(self.y, h - self.radius))

    def integrate_and_bounce(self, w: int, h: int, dt: float):
        self.x += self.vx * dt
        self.y += self.vy * dt

        if self.x < self.radius:
            self.x = self.radius
            self.vx = abs(self.vx)
        elif self.x > w - self.radius:
            self.x = w - self.radius
            self.vx = -abs(self.vx)

        if self.y < self.radius:
            self.y = self.radius
            self.vy = abs(self.vy)
        elif self.y > h - self.radius:
            self.y = h - self.radius
            self.vy = -abs(self.vy)

    def draw(self):
        arcade.draw_circle_filled(self.x, self.y, self.radius, self.color)


def resolve_ball_collision(a: Ball, b: Ball, restitution: float = 1.0):
    """Impulse-based elastic collision + positional correction."""
    nx = b.x - a.x
    ny = b.y - a.y
    dist_sq = nx * nx + ny * ny
    r_sum = a.radius + b.radius

    if dist_sq == 0:
        nx, ny = (random.uniform(-1, 1), random.uniform(-1, 1))
        dist_sq = nx * nx + ny * ny

    dist = math.sqrt(dist_sq)
    if dist >= r_sum:
        return

    nx /= dist
    ny /= dist

    rvx = b.vx - a.vx
    rvy = b.vy - a.vy
    rel_norm_speed = rvx * nx + rvy * ny
    if rel_norm_speed <= 0:
        inv_m1 = 1.0 / a.mass
        inv_m2 = 1.0 / b.mass
        j = -(1.0 + restitution) * rel_norm_speed
        j /= (inv_m1 + inv_m2)
        imp_x = j * nx
        imp_y = j * ny
        a.vx -= imp_x * inv_m1
        a.vy -= imp_y * inv_m1
        b.vx += imp_x * inv_m2
        b.vy += imp_y * inv_m2

    # Positional correction (split evenly; equal mass)
    penetration = r_sum - dist
    percent = 0.8
    slop = 0.01
    corr_mag = max(penetration - slop, 0.0) * percent
    a.x -= nx * (corr_mag * 0.5)
    a.y -= ny * (corr_mag * 0.5)
    b.x += nx * (corr_mag * 0.5)
    b.y += ny * (corr_mag * 0.5)


def separate_overlap_only(a: Ball, b: Ball):
    """Push overlapping balls apart without changing velocities."""
    nx = b.x - a.x
    ny = b.y - a.y
    dist_sq = nx * nx + ny * ny
    r_sum = a.radius + b.radius
    if dist_sq == 0:
        nx, ny = (1.0, 0.0)
        dist_sq = 1.0
    dist = math.sqrt(dist_sq)
    if dist >= r_sum:
        return
    nx /= dist
    ny /= dist
    penetration = r_sum - dist
    push = penetration * 0.5
    a.x -= nx * push
    a.y -= ny * push
    b.x += nx * push
    b.y += ny * push


def find_spawn_position(radius: int, balls: List[Ball], w: int, h: int, max_attempts: int = 2000):
    """Find a spot for a new ball that doesn't overlap existing ones."""
    pad = radius + 3
    for _ in range(max_attempts):
        x = random.uniform(pad, w - pad)
        y = random.uniform(pad, h - pad)
        ok = True
        for b in balls:
            if (x - b.x) ** 2 + (y - b.y) ** 2 < (radius + b.radius + 2) ** 2:
                ok = False
                break
        if ok:
            return x, y
    return None

# ------------------ Simple On-Screen Slider ------------------

class Slider:
    """
    Minimal custom horizontal slider drawn with resilient primitives.
    value is a float in [min_v, max_v]. Use int(round(value)) if you need integers.
    """
    def __init__(self, x: int, y: int, width: int, min_v: float, max_v: float, value: float, label: str):
        self.x = x
        self.y = y
        self.width = width
        self.height = 18
        self.min_v = min_v
        self.max_v = max_v
        self.value = max(min_v, min(max_v, value))
        self.label = label
        self.dragging = False

        self.label_text = arcade.Text("", self.x, self.y + 20, arcade.color.WHITE, 14)
        self._update_label()

    def _update_label(self):
        self.label_text.text = f"{self.label}: {self.value:.0f}"

    def set_bounds(self, min_v: float, max_v: float):
        t = 0.0 if self.max_v == self.min_v else (self.value - self.min_v) / (self.max_v - self.min_v)
        self.min_v, self.max_v = min_v, max_v
        self.value = min_v + t * (max_v - min_v)
        self.value = max(self.min_v, min(self.max_v, self.value))
        self._update_label()

    def set_value(self, v: float):
        self.value = max(self.min_v, min(self.max_v, v))
        self._update_label()

    def draw(self):
        # Track drawn as a line for compatibility
        left = self.x
        right = self.x + self.width
        cy = self.y + self.height / 2
        arcade.draw_line(left, cy, right, cy, arcade.color.GRAY_BLUE, line_width=6)

        # Knob
        t = 0.0 if self.max_v == self.min_v else (self.value - self.min_v) / (self.max_v - self.min_v)
        knob_x = left + t * (right - left)
        # simple "outlined" knob: dark outer then light inner
        arcade.draw_circle_filled(knob_x, cy, 9, arcade.color.BLACK_OLIVE)
        arcade.draw_circle_filled(knob_x, cy, 8, arcade.color.WHITE_SMOKE)

        # Label
        self.label_text.draw()

    def hit_test(self, x: float, y: float) -> bool:
        return self.x <= x <= self.x + self.width and self.y <= y <= self.y + self.height

    def on_mouse_press(self, x: float, y: float):
        if self.hit_test(x, y):
            self.dragging = True
            self.on_mouse_drag(x, y)

    def on_mouse_release(self, x: float, y: float):
        self.dragging = False

    def on_mouse_drag(self, x: float, y: float):
        if not self.dragging:
            return
        t = (x - self.x) / self.width
        t = max(0.0, min(1.0, t))
        self.value = self.min_v + t * (self.max_v - self.min_v)
        self._update_label()

# ------------------ Game Window ------------------

class MyGame(arcade.Window):
    def __init__(self, init_count: int = 8, init_radius: int = 18):
        super().__init__(WIDTH, HEIGHT, "Arcade: On-screen Sliders (Count & Radius)")
        self.background_color = BG_COLOR

        random.seed(42)
        self.balls: List[Ball] = []

        # UI sliders
        self.radius_slider = Slider(20, HEIGHT - 50, 300, 6, 60, float(init_radius), "Radius")
        cap = self._estimate_capacity(int(round(self.radius_slider.value)))
        self.count_slider = Slider(20, HEIGHT - 85, 300, 1, float(cap), float(init_count), "Count")

        # Seed initial balls
        for _ in range(init_count):
            self._try_add_ball(int(round(self.radius_slider.value)))

        # Info text
        self.help_text = arcade.Text("Drag sliders. ESC to quit.", 20, HEIGHT - 120, arcade.color.WHITE, 13)

    # ---------- helpers ----------
    def _estimate_capacity(self, radius: int) -> int:
        # Very rough packing estimate: each ball uses a (2r + 4)^2 area
        cell = (2 * radius + 4) ** 2
        return max(1, (WIDTH * HEIGHT) // cell)

    def _try_add_ball(self, radius: int) -> bool:
        w, h = self.get_size()
        colors = [arcade.color.AQUA, arcade.color.SALMON, arcade.color.SPRING_GREEN, arcade.color.GOLD]
        pos = find_spawn_position(radius, self.balls, w, h)
        if not pos:
            return False
        x, y = pos
        angle = random.uniform(0, 2 * math.pi)
        speed = random.uniform(150.0, 230.0)  # px/sec
        vx = math.cos(angle) * speed
        vy = math.sin(angle) * speed
        color = random.choice(colors)
        self.balls.append(Ball(x, y, vx, vy, radius, color, mass=1.0))
        return True

    def _apply_radius_change(self, new_r: int):
        for b in self.balls:
            b.radius = new_r
            b.mass = 1.0
            b.clamp_inside(*self.get_size())

        # Resolve overlaps caused by resizing
        for _ in range(8):
            for i in range(len(self.balls)):
                for j in range(i + 1, len(self.balls)):
                    separate_overlap_only(self.balls[i], self.balls[j])

        w, h = self.get_size()
        for b in self.balls:
            b.clamp_inside(w, h)

    # ---------- arcade callbacks ----------
    def on_draw(self):
        self.clear()
        for b in self.balls:
            b.draw()
        self.radius_slider.draw()
        self.count_slider.draw()
        self.help_text.draw()

    def on_update(self, dt: float):
        # Integrate motion and wall bounces
        w, h = self.get_size()
        for b in self.balls:
            b.integrate_and_bounce(w, h, dt)

        # Pairwise collisions
        n = len(self.balls)
        for i in range(n):
            for j in range(i + 1, n):
                resolve_ball_collision(self.balls[i], self.balls[j], restitution=1.0)

        # Read slider targets
        desired_radius = int(round(self.radius_slider.value))
        desired_count = int(round(self.count_slider.value))

        # If radius changed, apply & adjust count capacity
        if self.balls and self.balls[0].radius != desired_radius:
            self._apply_radius_change(desired_radius)

        # Recompute capacity based on current radius and clamp the count slider's max
        cap = self._estimate_capacity(desired_radius)
        self.count_slider.set_bounds(1, float(cap))
        desired_count = int(round(min(self.count_slider.value, cap)))

        # Adjust count up/down
        if desired_count > len(self.balls):
            to_add = desired_count - len(self.balls)
            for _ in range(to_add):
                if not self._try_add_ball(desired_radius):
                    self.count_slider.set_value(float(len(self.balls)))
                    break
        elif desired_count < len(self.balls):
            del self.balls[desired_count:]  # remove extras
            self.count_slider.set_value(float(len(self.balls)))

        # Keep labels clean (integers)
        self.radius_slider.set_value(float(desired_radius))
        self.count_slider.set_value(float(len(self.balls)))

    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()

    def on_mouse_press(self, x: float, y: float, button: int, modifiers: int):
        self.radius_slider.on_mouse_press(x, y)
        self.count_slider.on_mouse_press(x, y)

    def on_mouse_release(self, x: float, y: float, button: int, modifiers: int):
        self.radius_slider.on_mouse_release(x, y)
        self.count_slider.on_mouse_release(x, y)

    def on_mouse_drag(self, x: float, y: float, dx: float, dy: float, buttons: int, modifiers: int):
        self.radius_slider.on_mouse_drag(x, y)
        self.count_slider.on_mouse_drag(x, y)


if __name__ == "__main__":
    game = MyGame(init_count=8, init_radius=18)
    arcade.run()