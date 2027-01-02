"""Endless marble run for the lower half of story videos, made from scratch.

Usage:
    python -m autopilot.marbles out.mp4 [--seed 7] [--seconds 90]

Neon marbles fall through pegs, bumpers, ramps and spinning crosses while the
camera follows the leaders. Every seed gives a new course and new colors, so no
foreign gameplay footage is needed and no two videos share the same picture.
Silent, 1080x960, 30 fps.
"""
from __future__ import annotations

import argparse
import colorsys
import math
import random
import subprocess
from pathlib import Path

import pymunk
from PIL import Image, ImageDraw, ImageFilter

W, H, FPS = 1080, 960, 30
SUB = 8            # physics steps per frame
R = 24             # marble radius
MARBLES = 14
WALL = 40
ROW = 620          # height of one course section


def rgb(h: float, s: float = 0.85, v: float = 1.0) -> tuple[int, int, int]:
    return tuple(int(255 * c) for c in colorsys.hsv_to_rgb(h % 1, s, v))


class Course:
    """Builds sections below the camera and removes those far above it."""

    def __init__(self, space: pymunk.Space, rng: random.Random):
        self.space, self.rng = space, rng
        self.items: list[dict] = []
        self.next_y, self.last = 500.0, ""

    def add(self, kind: str, y: float, shape: pymunk.Shape, body: pymunk.Body | None = None, **look) -> None:
        shape.elasticity, shape.friction = look.pop("bounce", 0.55), 0.3
        self.space.add(*([body] if body else []), shape)
        self.items.append({"kind": kind, "y": y, "shape": shape, "body": body, "lit": 0.0, **look})

    def grow(self, until: float) -> None:
        while self.next_y < until:
            kinds = [k for k in ("pegs", "bumpers", "ramps", "crosses") if k != self.last]
            self.last = self.rng.choice(kinds)
            getattr(self, self.last)(self.next_y, self.rng.random())
            self.next_y += ROW

    def prune(self, above: float) -> None:
        for it in [i for i in self.items if i["y"] < above]:
            self.space.remove(it["shape"], *([it["body"]] if it["body"] else []))
            self.items.remove(it)

    def pegs(self, y: float, hue: float) -> None:
        for row in range(4):
            for i in range(7 if row % 2 else 6):
                x = 150 + i * 156 - (78 if row % 2 else 0) + self.rng.uniform(-8, 8)
                s = pymunk.Circle(self.space.static_body, 15, (x, y + row * 125))
                self.add("dot", y + row * 125, s, r=15, color=rgb(hue + row * 0.04))

    def bumpers(self, y: float, hue: float) -> None:
        for row, xs in enumerate(((270, 810), (540,), (230, 850))):
            for x in xs:
                r = self.rng.randint(52, 74)
                at = (x + self.rng.uniform(-30, 30), y + 20 + row * 185)
                s = pymunk.Circle(self.space.static_body, r, at)
                self.add("dot", at[1], s, r=r, color=rgb(hue + row * 0.08), bounce=1.15)

    def ramps(self, y: float, hue: float) -> None:
        left = self.rng.random() < 0.5
        for i in range(3):
            y0 = y + i * 180
            a, b = ((WALL, y0), (760, y0 + 110)) if left else ((W - WALL, y0), (W - 760, y0 + 110))
            s = pymunk.Segment(self.space.static_body, a, b, 9)
            self.add("bar", y0 + 110, s, color=rgb(hue + i * 0.05), bounce=0.3)
            left = not left

    def crosses(self, y: float, hue: float) -> None:
        for i, (x, dy) in enumerate(((300, 90), (780, 90), (540, 380))):
            body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
            body.position = (x, y + dy)
            body.angular_velocity = self.rng.choice((-1, 1)) * self.rng.uniform(1.8, 2.8)
            first = True
            for ang in (0, math.pi / 2):
                d = (150 * math.cos(ang), 150 * math.sin(ang))
                s = pymunk.Segment(body, (-d[0], -d[1]), d, 10)
                self.add("bar", y + dy + 150, s, body if first else None, color=rgb(hue + i * 0.07))
                first = False


def glow_dot(r: int, color: tuple[int, int, int]) -> Image.Image:
    size = r * 5
    im = Image.new("RGB", (size, size))
    c = size / 2
    ImageDraw.Draw(im).ellipse((c - r * 1.15, c - r * 1.15, c + r * 1.15, c + r * 1.15),
                               fill=tuple(int(v * 0.55) for v in color))
    return im.filter(ImageFilter.GaussianBlur(r * 0.5))


def make(out: Path, seed: int = 0, seconds: float = 90.0) -> Path:
    rng = random.Random(seed)
    space = pymunk.Space()
    space.gravity = (0, 900)
    space.damping = 0.86
    walls = [pymunk.Segment(space.static_body, (x, -3000), (x, 1e6), 30) for x in (WALL - 30, W - WALL + 30)]
    for w in walls:
        w.elasticity = 0.6
    space.add(*walls)
    course = Course(space, rng)
    base = rng.random()
    marbles = []
    for i in range(MARBLES):
        b = pymunk.Body(1, pymunk.moment_for_circle(1, 0, R))
        b.position = (rng.uniform(150, W - 150), rng.uniform(-100, 320))
        s = pymunk.Circle(b, R)
        s.elasticity, s.friction = 0.5, 0.3
        space.add(b, s)
        color = rgb(base + i / MARBLES, 0.75)
        marbles.append({"body": b, "color": color, "glow": glow_dot(R, color), "trail": [], "still": 0})

    hue = base + 0.5
    back = Image.new("RGB", (1, H))
    for y in range(H):
        back.putpixel((0, y), rgb(hue + 0.08 * y / H, 0.7, 0.16 - 0.08 * y / H))
    back = back.resize((W, H))
    out.parent.mkdir(parents=True, exist_ok=True)
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    cam = 0.0
    try:
        for _ in range(int(seconds * FPS)):
            course.grow(cam + 2 * H)
            course.prune(cam - H)
            for _ in range(SUB):
                space.step(1 / FPS / SUB)
            ys = sorted(m["body"].position.y for m in marbles)
            cam += (max(cam, ys[-4] - H * 0.55) - cam) * 0.06
            for m in marbles:
                b = m["body"]
                m["still"] = m["still"] + 1 if b.velocity.length < 25 else 0
                if m["still"] > 20:      # stuck on a peg or in a corner
                    b.velocity = (rng.choice((-1, 1)) * 260, -220)
                    m["still"] = 0
                if b.position.y < cam - 120:  # left behind: drop in again from above
                    b.position, b.velocity = (rng.uniform(150, W - 150), cam - 60), (0, 250)
                    m["trail"].clear()
                m["trail"] = [*m["trail"], tuple(b.position)][-12:]
            enc.stdin.write(frame(back, course, marbles, cam).tobytes())
    finally:
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("ffmpeg could not write the marble run")
    return out


def frame(back: Image.Image, course: Course, marbles: list[dict], cam: float) -> Image.Image:
    from PIL import ImageChops
    k = 2  # drawn twice as large, so edges are smooth
    im = Image.new("RGB", (W * k, H * k))
    d = ImageDraw.Draw(im)
    for m in marbles:
        n = len(m["trail"])
        for i, (x, y) in enumerate(m["trail"][:-1]):
            f = (i + 1) / n
            r = R * (0.25 + 0.6 * f) * k
            d.ellipse((x * k - r, (y - cam) * k - r, x * k + r, (y - cam) * k + r),
                      fill=tuple(int(c * 0.35 * f) for c in m["color"]))
    for it in course.items:
        if not cam - 200 < it["y"] < cam + H + 300:
            continue
        s = it["shape"]
        near = min((s.point_query(tuple(m["body"].position)).distance for m in marbles), default=99)
        it["lit"] = 1.0 if near < R + 3 else it["lit"] * 0.88
        color = tuple(int(c * 0.7 + (255 - c * 0.7) * it["lit"] * 0.8) for c in it["color"])
        if it["kind"] == "dot":
            x, y, r = s.offset[0] * k, (s.offset[1] - cam) * k, it["r"] * k
            d.ellipse((x - r, y - r, x + r, y + r), fill=color)
            if it["r"] > 30:
                q = r * 0.72
                d.ellipse((x - q, y - q, x + q, y + q), fill=tuple(c // 3 for c in color))
        else:
            ends = [s.body.local_to_world(p) for p in (s.a, s.b)]
            pts = [(p[0] * k, (p[1] - cam) * k) for p in ends]
            d.line(pts, fill=color, width=int(s.radius * 2 * k))
            for x, y in pts:
                r = s.radius * k
                d.ellipse((x - r, y - r, x + r, y + r), fill=color)
    for side in (0, W - WALL):
        d.rectangle((side * k, 0, (side + WALL) * k, H * k), fill=(26, 26, 44))
    for m in marbles:
        x, y = m["body"].position.x * k, (m["body"].position.y - cam) * k
        r = R * k
        d.ellipse((x - r, y - r, x + r, y + r), fill=m["color"])
        a = m["body"].angle
        px, py = x + math.cos(a) * r * 0.5, y + math.sin(a) * r * 0.5
        d.ellipse((px - r / 4, py - r / 4, px + r / 4, py + r / 4), fill=(255, 255, 255))
    im = im.resize((W, H), Image.BOX)
    glow = Image.new("RGB", (W, H))
    for m in marbles:
        g = m["glow"]
        x, y = int(m["body"].position.x - g.width / 2), int(m["body"].position.y - cam - g.height / 2)
        glow.paste(g, (x, y))
    return ImageChops.screen(ImageChops.add(back, glow), im)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=90.0)
    a = ap.parse_args()
    print(make(a.out, a.seed, a.seconds))


if __name__ == "__main__":
    main()
