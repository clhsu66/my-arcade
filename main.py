import random
import math
from dataclasses import dataclass
from typing import Tuple, List
import argparse
import arcade

WIDTH, HEIGHT = 800, 600

@dataclass
class Ball:
    x: float
    y: float
    vx: float  # pixels/second
    vy: float  # pixels/second
    radius: int
    color: Tuple[int, int, int]
    mass: float = 1.0  # equal mass since equal radius

    def integrate_and_bounce(self, w: int, h: int, dt: float):
        # Integrate
        self.x += self.vx * dt
        self.y += self.vy * dt

        # Walls (account for radius)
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
    """Impulse-based elastic collision with positional correction."""
    nx = b.x - a.x
    ny = b.y - a.y
    dist_sq = nx * nx + ny * ny
    r_sum = a.radius + b.radius

    if dist_sq == 0:
        # Nudge if perfectly overlapping
        nx, ny = (random.uniform(-1, 1), random.uniform(-1, 1))
        dist_sq = nx * nx + ny * ny

    dist = math.sqrt(dist_sq)
    if dist >= r_sum:
        return  # no collision

    # Normalize normal
    nx /= dist
    ny /= dist

    # Relative velocity along normal
    rvx = b.vx - a.vx
    rvy = b.vy - a.vy
    rel_norm_speed = rvx * nx + rvy * ny
    if rel_norm_speed > 0:
        # separating
        pass
    else:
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

    # Positional correction to separate overlapping balls
    penetration = r_sum - dist
    percent = 0.8
    slop = 0.01
    corr_mag = max(penetration - slop, 0.0) / (1.0 / a.mass + 1.0 / b.mass) * percent
    corr_x = corr_mag * nx
    corr_y = corr_mag * ny
    a.x -= corr_x / a.mass
    a.y -= corr_y / a.mass
    b.x += corr_x / b.mass
    b.y += corr_y / b.mass


def spawn_non_overlapping(count: int, radius: int, w: int, h: int) -> List[Tuple[float, float]]:
    """Place 'count' centers with no overlap; simple rejection sampling."""
    positions: List[Tuple[float, float]] = []
    pad = radius + 4  # small spacing pad
    attempts = 0
    max_attempts = 10000

    while len(positions) < count and attempts < max_attempts:
        attempts += 1
        x = random.uniform(pad, w - pad)
        y = random.uniform(pad, h - pad)
        ok = True
        for (px, py) in positions:
            if (x - px) ** 2 + (y - py) ** 2 < (2 * radius + 2) ** 2:
                ok = False
                break
        if ok:
            positions.append((x, y))

    if len(positions) < count:
        print(f"Warning: placed only {len(positions)} of {count} balls (space too tight?).")
    return positions


class MyGame(arcade.Window):
    def __init__(self, count: int = 4, radius: int = 20):
        super().__init__(WIDTH, HEIGHT, "Arcade: Adjustable Equal Balls with Collisions")
        self.background_color = arcade.color.DARK_SLATE_BLUE
        self.info = arcade.Text(
            f"{count} balls | radius {radius} | ESC to quit",
            10, HEIGHT - 24, arcade.color.WHITE, 14
        )
        self.radius = radius
        self.balls: List[Ball] = []

        random.seed(42)
        colors = [arcade.color.AQUA, arcade.color.SALMON, arcade.color.SPRING_GREEN, arcade.color.GOLD]

        # Spawn positions without overlap
        positions = spawn_non_overlapping(count, radius, WIDTH, HEIGHT)

        for i, (x, y) in enumerate(positions):
            angle = random.uniform(0, 2 * math.pi)
            speed = random.uniform(150.0, 230.0)  # pixels/second
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed
            color = colors[i % len(colors)]
            self.balls.append(Ball(x, y, vx, vy, radius, color))

    def on_draw(self):
        self.clear()
        self.info.draw()
        for b in self.balls:
            b.draw()

    def on_update(self, dt: float):
        # 1) Integrate & wall bounce
        w, h = self.get_size()
        for b in self.balls:
            b.integrate_and_bounce(w, h, dt)

        # 2) Resolve pairwise collisions
        n = len(self.balls)
        for i in range(n):
            for j in range(i + 1, n):
                resolve_ball_collision(self.balls[i], self.balls[j], restitution=1.0)

    def on_key_press(self, key, modifiers):
        if key == arcade.key.ESCAPE:
            self.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Elastic collisions with equal-sized balls (Arcade 3).")
    parser.add_argument("-n", "--count", type=int, default=4, help="Number of balls")
    parser.add_argument("-r", "--radius", type=int, default=20, help="Ball radius (pixels)")
    args = parser.parse_args()

    # Optional: sanity clamp to keep spawning feasible
    max_reasonable = max(1, (WIDTH * HEIGHT) // ((args.radius * 2 + 4) ** 2))
    if args.count > max_reasonable:
        print(f"Requested {args.count} balls is high for radius {args.radius}; clamping to {max_reasonable}.")
        args.count = max_reasonable

    game = MyGame(count=args.count, radius=args.radius)
    arcade.run()