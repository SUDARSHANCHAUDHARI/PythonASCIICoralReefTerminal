#!/usr/bin/env python3
"""ASCII coral reef for the terminal (truecolor, no dependencies).

Run:       python3 coral_reef.py [--light day|dusk|night]
Snapshot:  python3 coral_reef.py --at 20 [--light MODE]   (one plain-text frame)

Keys:  L light (day / dusk / night) · T call the turtle · Space pause · R restart · Q/Esc quit
Mouse: click the water and the fish nearby scatter while bubbles rise; click an anemone and the clownfish hide.
Tip:   shrink the terminal font (Cmd -) for more detail; the reef scales to fit.

The simulation is a line-for-line port of the SIM-START ... SIM-END block in the three.js page
(ThreeJSASCIICoralReef/index.html). Keep the two in step. The view is WORLD_H units tall with y up from the
bottom edge; x runs across and the layout scales with the view's width. Everything that feeds back into the fish
(steering, bounds, the turtle's path, drift) uses only + - * / and sqrt, so the two ports stay bit for bit the same
even though flocking magnifies tiny differences.
"""
import argparse
import math
import os
import re
import select
import shutil
import sys
import time

try:
    import termios
    import tty
except ImportError:  # non-POSIX: run without keyboard or mouse controls
    termios = tty = None

# ---------- simulation (port of the page's SIM block) ----------
TAU = math.tau
PI = math.pi
LIGHT_MODES = ["day", "dusk", "night"]
LIGHT = {"day": (1, 1, 1, 1, 0), "dusk": (1, 0.62, 0.48, 0.6, 0.15), "night": (0.17, 0.25, 0.44, 0.1, 1)}   # tint r, g, b, light rays, night glow
WORLD_H = 60
SURFACE = 56.5                      # the underside of the water surface
DEEP = (0.015, 0.07, 0.15)          # the blue that far things fade into
SCHOOLS = (                         # kind, count, depth z (0 near, 1 far), length, lowest and highest goal
    ("anthias", 30, 0.12, 1.5, 13, 26),
    ("fusilier", 40, 0.35, 1.9, 22, 42),
    ("silver", 46, 0.66, 1.7, 28, 50),
)
BIG = (("angel", 0.18, 4.6, 14, 34), ("parrot", 0.38, 6, 12, 30), ("tang", 0.28, 3.8, 16, 40), ("grouper", 0.58, 7, 10, 24))   # kind, z, length, heights
FISH_H = {"anthias": 0.24, "fusilier": 0.2, "silver": 0.18, "clown": 0.27, "angel": 0.5, "parrot": 0.3, "tang": 0.42, "grouper": 0.3}   # half height / length
MAXV, MINV, NEIGH2, SEP2, CRUISE = 7, 2.2, 30, 4.4, 3.2
SCATTER_R, SCATTER_PUSH, HIDE_R, HIDE_TIME = 12, 16, 6, 4
TURTLE_V, TURTLE_FIRST, TURTLE_GAP, TURTLE_Y = 3.4, (12, 20), (40, 60), 33
MAX_BUBBLES, N_PLANKTON, GLOW_FADE = 260, 320, 0.45
BRANCH_COLS = ((1.0, 0.52, 0.22), (0.72, 0.32, 0.88), (1.0, 0.84, 0.3), (0.35, 0.72, 1.0))
FAN_COLS = ((0.92, 0.18, 0.32), (0.7, 0.24, 0.92), (1.0, 0.48, 0.14))
BRAIN_COLS = ((0.68, 0.74, 0.32), (0.95, 0.68, 0.42), (0.5, 0.85, 0.58))
TUBE_COLS = ((1.0, 0.8, 0.18), (0.86, 0.32, 0.76), (1.0, 0.42, 0.28))
M32 = 0xFFFFFFFF


def imul(a, b):
    return (a * b) & M32


class Rng:
    """mulberry32, bit for bit the same as the page's rng()."""

    def __init__(self, seed):
        self.a = seed & M32

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & M32
        t = self.a
        t = imul(t ^ (t >> 15), t | 1)
        t ^= (t + imul(t ^ (t >> 7), t | 61)) & M32
        return ((t ^ (t >> 14)) & M32) / 4294967296

    def uniform(self, lo, hi):
        return lo + (hi - lo) * self()


def hash2(x, y):
    h = (imul(x & M32, 374761393) + imul(y & M32, 668265263)) & M32
    h = imul(h ^ (h >> 13), 1274126177)
    return ((h ^ (h >> 16)) & M32) / 4294967296


def vnoise(x, y):
    xi, yi = math.floor(x), math.floor(y)
    xf, yf = x - xi, y - yi
    u, v = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf)
    a, b, c, d = hash2(xi, yi), hash2(xi + 1, yi), hash2(xi, yi + 1), hash2(xi + 1, yi + 1)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def clamp(x, lo, hi):
    return min(hi, max(lo, x))


def osc(p):
    """A sine-like wave with period 1 made of two parabolas: smooth, in -1..1, and plain arithmetic."""
    f = p - math.floor(p)
    return 16 * f * (0.5 - f) if f < 0.5 else -16 * (f - 0.5) * (1 - f)


def fog(c, k):
    """Fade a colour toward the deep blue."""
    return (c[0] + (DEEP[0] - c[0]) * k, c[1] + (DEEP[1] - c[1]) * k, c[2] + (DEEP[2] - c[2]) * k)


# ---- the reef: everything stands at a fraction of the view's width W
def sand_y(x):
    return 4 + 1.8 * vnoise(x * 0.06, 3.1)


def far_y(x):
    """The far reef's skyline."""
    return 13 + 7 * vnoise(x * 0.045, 2.3) + 2.5 * vnoise(x * 0.2, 5.1)


def bump(u):
    if u <= -1 or u >= 1:
        return 0
    q = 1 - u * u
    return q * q


def ground_y(L, x):
    """The top of the near reef: sand plus three rocky mounds."""
    h = 0
    for mx, w, mh in L.mounds:
        h += mh * bump((x - mx) / w)
    return sand_y(x) + h * (0.8 + 0.4 * vnoise(x * 0.35, 7.7))


class Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def layout(W):
    return Obj(
        W=W,
        mounds=[(f * W, w, h) for f, w, h in ((0.13, 12, 11), (0.45, 15, 9), (0.8, 13, 12.5))],   # centre x, half width, height
        anemones=[0.3 * W, 0.63 * W],
        vents=[0.2 * W, 0.88 * W],                                               # where bubbles seep out of the rock
        kelp=[f * W for f in (0.025, 0.07, 0.24, 0.55, 0.585, 0.93, 0.975)],
        sun=0.32 * W,
    )


def branch(r, segs, tips, col, x, y, a, ln, w, level):
    x1, y1 = x + math.cos(a) * ln, y + math.sin(a) * ln
    segs.append((x, y, x1, y1, w, level))
    if level == 0:
        tips.append((x1, y1, col))
        return
    for k in range(2):
        da = (0.45 if k else -0.45) + (r() - 0.5) * 0.4
        branch(r, segs, tips, col, x1, y1, a + da + (PI / 2 - a) * 0.25, ln * (0.62 + 0.15 * r()), w * 0.75, level - 1)


def make_coral(r, tips, x, y, s, z):
    """One coral standing at (x, y): branching, brain, fan or tube, at scale s and depth z."""
    p = r()
    c = Obj(x=x, y=y, s=s, z=z, type="", col=None, segs=[], ribs=[], tubes=[], rx=0, ry=0, stem=0)
    if p < 0.32:
        c.type = "branch"
        c.col = BRANCH_COLS[math.floor(r() * len(BRANCH_COLS))]
        n = 3 + math.floor(r() * 3)
        for k in range(n):
            a = PI / 2 + (k / (n - 1) - 0.5) * 1.5 + (r() - 0.5) * 0.3
            branch(r, c.segs, tips if z < 0.5 else [], c.col, x, y, a, (1.5 + r()) * s, 0.5 * s, 2)
    elif p < 0.52:
        c.type = "brain"
        c.col = BRAIN_COLS[math.floor(r() * len(BRAIN_COLS))]
        c.rx = (1.6 + 1.2 * r()) * s
        c.ry = c.rx * (0.6 + 0.2 * r())
    elif p < 0.74:
        c.type = "fan"
        c.col = FAN_COLS[math.floor(r() * len(FAN_COLS))]
        c.stem = 0.9 * s
        n = 13
        for k in range(n):
            a, ln = PI / 2 + (k / (n - 1) - 0.5) * 2.0, (3.4 + 1.6 * r()) * s
            c.ribs.append((a, ln))
            if z < 0.5:
                tips.append((x + math.cos(a) * ln, y + c.stem + math.sin(a) * ln, c.col))
    else:
        c.type = "tube"
        c.col = TUBE_COLS[math.floor(r() * len(TUBE_COLS))]
        n = 3 + math.floor(r() * 4)
        for k in range(n):
            tb = ((k - (n - 1) / 2) * 0.85 * s + (r() - 0.5) * 0.3 * s, (1.6 + 3 * r()) * s, (0.5 + 0.2 * r()) * s)
            c.tubes.append(tb)
            if z < 0.5:
                tips.append((x + tb[0], y + tb[1], c.col))
    return c


def make_sim(aspect, seed=1, light="day"):
    Wu = WORLD_H * aspect
    sim = Obj(seed=seed, light=light, Wu=Wu, Hu=WORLD_H, t=0.0, r=Rng(seed * 977 + 13), L=layout(Wu), current=0.0,
              tint=list(LIGHT[light][:3]), rays=LIGHT[light][3], night=LIGHT[light][4],
              corals=[], back=[], tips=[], grass=[], kelp=[], anemones=[], schools=[], big=[], turtle=None,
              vents=[], bubbles=[], plankton=[], threats=[], movers=[])
    r, L = sim.r, sim.L
    x = 2 + r() * 2                                         # the near reef
    while x < Wu - 2:
        near = any(abs(x - ax) < 4.5 for ax in L.anemones)
        if not near:
            s = 0.85 + 0.45 * r()
            sim.corals.append(make_coral(r, sim.tips, x, ground_y(L, x) - 0.2, s, 0.05))
        x += 3.6 + 3.6 * r()
    x = 1 + r() * 3                                         # the far reef, small and hazy
    while x < Wu - 1:
        s = 0.5 + 0.25 * r()
        sim.back.append(make_coral(r, sim.tips, x, far_y(x) - 0.3, s, 0.72))
        x += 4.5 + 4 * r()
    x = 0.3                                                 # sea grass on the open sand
    while x < Wu:
        if ground_y(L, x) - sand_y(x) < 0.6:
            sim.grass.append(Obj(x=x, h=1.4 + 3 * r(), ph=r() * TAU, c=r()))
        x += 0.45 + 0.9 * r()
    for kx in L.kelp:
        kp = Obj(x=kx, y=far_y(kx) - 1.5, h=26 + 14 * r(), ph=r() * TAU, blades=[])
        side = 1
        s = 2.5
        while s < kp.h - 1:
            kp.blades.append((s, side, 1.6 + 1.8 * r()))
            side = -side
            s += 1.8 + 0.8 * r()
        sim.kelp.append(kp)
    for ax in L.anemones:
        an = Obj(x=ax, y=ground_y(L, ax), hide=0.0, rad=2.4, tent=[], clowns=[])
        for k in range(30):
            an.tent.append((k / 29 - 0.5, 2.6 + 1.0 * r(), r() * TAU))
        for k in range(2):
            an.clowns.append(r() * TAU)
        sim.anemones.append(an)
    for kind, n, z, ln, y0, y1 in SCHOOLS:
        cx = r.uniform(0.2, 0.8) * Wu
        cy = max(r.uniform(y0, y1), ground_y(L, cx) + 6)
        s = Obj(kind=kind, z=z, len=ln, y0=y0, y1=y1, fish=[], gx=cx, gy=cy, timer=r.uniform(4, 10), cx=cx, cy=cy, fear=0.0)
        for i in range(n):
            s.fish.append(Obj(x=cx + (r() - 0.5) * 10, y=cy + (r() - 0.5) * 5, vx=3 + r(), vy=r() - 0.5, wag=r() * TAU, fear=0.0))
        sim.schools.append(s)
    for kind, z, ln, y0, y1 in BIG:
        bx = r.uniform(0.1, 0.9) * Wu
        by = max(r.uniform(y0, y1), ground_y(L, bx) + ln * 0.4 + 1.5)
        sim.big.append(Obj(kind=kind, z=z, len=ln, y0=y0, y1=y1, x=bx, y=by, vx=(r() - 0.5) * 2, vy=0.0, tx=bx, ty=by,
                           timer=0.0, face=1.0, fear=0.0, wag=r() * TAU))
    sim.turtle = Obj(state="gone", x=-1000.0, y=TURTLE_Y, y0=TURTLE_Y, dir=-1, p=0.0, timer=r.uniform(TURTLE_FIRST[0], TURTLE_FIRST[1]))
    for vx in L.vents:
        sim.vents.append(Obj(x=vx, y=ground_y(L, vx), timer=r()))
    for _ in range(N_PLANKTON):
        px, py, pz = r() * Wu, 2 + r() * (SURFACE - 2), r()
        sim.plankton.append(Obj(x=px, y=py, z=pz, ph=r(), g=0.0))
    return sim


def set_light(sim, mode):
    if mode in LIGHT_MODES:
        sim.light = mode


def step_light(sim, dt):
    L, k = LIGHT[sim.light], min(1, dt * 0.7)
    for i in range(3):
        sim.tint[i] += (L[i] - sim.tint[i]) * k
    sim.rays += (L[3] - sim.rays) * k
    sim.night += (L[4] - sim.night) * k


def step_big(sim, dt):
    r = sim.r
    for b in sim.big:
        b.timer -= dt
        dx, dy = b.tx - b.x, b.ty - b.y
        if b.timer <= 0 or dx * dx + dy * dy < 4:           # a new spot to swim to
            b.tx = r.uniform(0.08, 0.92) * sim.Wu
            b.ty = max(r.uniform(b.y0, b.y1), ground_y(sim.L, b.tx) + b.len * 0.4 + 1.5)
            b.timer = r.uniform(8, 16)
            dx, dy = b.tx - b.x, b.ty - b.y
        d, spd, k = math.sqrt(dx * dx + dy * dy) + 1e-6, CRUISE * (1 + 1.6 * b.fear), min(1, dt * 0.7)
        b.vx += (dx / d * spd - b.vx) * k
        b.vy += (dy / d * spd * 0.5 - b.vy) * k
        lo = ground_y(sim.L, b.x) + b.len * 0.35 + 0.8
        if b.y < lo:
            b.vy += (lo - b.y) * dt * 8
        b.x += b.vx * dt
        b.y += b.vy * dt
        if b.vx > 0.25 or b.vx < -0.25:
            g = 1 if b.vx > 0 else -1
            b.face += (g - b.face) * min(1, dt * 2.5)
        b.fear = max(0, b.fear - dt * 0.35)
        b.wag += dt * (2.2 + math.sqrt(b.vx * b.vx + b.vy * b.vy) * 0.7)


def step_turtle(sim, dt):
    t = sim.turtle
    if t.state == "gone":
        t.timer -= dt
        if t.timer <= 0:
            t.state = "swim"
            t.dir = -t.dir
            t.x = -12 if t.dir > 0 else sim.Wu + 12
            t.y0 = sim.r.uniform(TURTLE_Y - 5, TURTLE_Y + 6)
        else:
            return
    t.x += t.dir * TURTLE_V * dt
    t.y = t.y0 + 2.5 * osc(sim.t * 0.05 + 0.1)
    t.p += dt * 1.15
    if (t.dir > 0 and t.x > sim.Wu + 12) or (t.dir < 0 and t.x < -12):
        t.state = "gone"
        t.x = -1000
        t.timer = sim.r.uniform(TURTLE_GAP[0], TURTLE_GAP[1])


def call_turtle(sim):
    if sim.turtle.state != "gone":
        return "the turtle is already here"
    sim.turtle.timer = 0
    return "turtle called"


def step_school(sim, s, dt):
    """Flocking: each fish steers toward its neighbours' middle and heading, away from fish too close, toward the
    school's goal, off the reef, the surface and the edges, and clear of the big fish and the turtle."""
    r, f, W = sim.r, s.fish, sim.Wu
    n = len(f)
    s.timer -= dt
    if s.timer <= 0:                                        # a new goal, never inside the reef
        s.gx = r.uniform(0.1, 0.9) * W
        s.gy = max(r.uniform(s.y0, s.y1), ground_y(sim.L, s.gx) + 4)
        s.timer = r.uniform(6, 14)
    for i in range(n):
        a = f[i]
        cx = cy = ax = ay = sx = sy = 0.0
        k = 0
        for j in range(n):
            if j == i:
                continue
            b = f[j]
            dx, dy = b.x - a.x, b.y - a.y
            d2 = dx * dx + dy * dy
            if d2 < NEIGH2:
                cx += dx
                cy += dy
                ax += b.vx
                ay += b.vy
                k += 1
                if d2 < SEP2:
                    q = 1 / (d2 + 0.3)
                    sx -= dx * q
                    sy -= dy * q
        calm = 1 - min(1, a.fear)
        fx, fy = sx * 3, sy * 3 - a.vy * 0.6
        if k > 0:
            fx += cx / k * 0.5 * calm + (ax / k - a.vx) * 1.3
            fy += cy / k * 0.5 * calm + (ay / k - a.vy) * 1.3
        gx, gy = s.gx - a.x, s.gy - a.y
        gd = math.sqrt(gx * gx + gy * gy) + 1e-6
        fx += gx / gd * 2.4 * calm
        fy += gy / gd * 2.4 * calm
        lo, hi = ground_y(sim.L, a.x) + 1.8, SURFACE - 2.5
        if a.y < lo:
            fy += (lo - a.y) * 14 - min(0, a.vy) * 3
        if a.y > hi:
            fy -= (a.y - hi) * 6
        if a.x < 3:
            fx += (3 - a.x) * 4
        if a.x > W - 3:
            fx -= (a.x - W + 3) * 4
        for mx, my, mr2 in sim.threats:
            dx, dy = a.x - mx, a.y - my
            d2 = dx * dx + dy * dy
            if d2 < mr2:
                q = (1 - d2 / mr2) * 12 / (math.sqrt(d2) + 0.3)
                fx += dx * q
                fy += dy * q
        a.vx += fx * dt
        a.vy += fy * dt
        sp, top = math.sqrt(a.vx * a.vx + a.vy * a.vy), MAXV * (1 + 1.5 * a.fear)
        if sp > top:
            a.vx *= top / sp
            a.vy *= top / sp
        elif sp < MINV and sp > 1e-9:
            a.vx *= MINV / sp
            a.vy *= MINV / sp
        a.fear = max(0, a.fear - dt * 0.5)
        a.wag += dt * (5 + sp * 1.4)
    cx = cy = fear = 0.0                                    # move once every fish has steered
    for a in f:
        a.x += a.vx * dt
        a.y += a.vy * dt
        cx += a.x
        cy += a.y
        fear += a.fear
    s.cx, s.cy, s.fear = cx / n, cy / n, fear / n


def step_anemones(sim, dt):
    for an in sim.anemones:
        an.hide = max(0, an.hide - dt)
        target = 0.25 if an.hide > 0 else 2.4
        an.rad += (target - an.rad) * min(1, dt * (5 if an.hide > 0 else 1.2))


def add_bubble(sim, x, y, rad):
    sim.bubbles.append(Obj(x=x, y=y, r=rad, ph=sim.r(), age=0.0))
    if len(sim.bubbles) > MAX_BUBBLES:
        sim.bubbles.pop(0)


def step_bubbles(sim, dt):
    r = sim.r
    for v in sim.vents:
        v.timer -= dt
        if v.timer <= 0:
            add_bubble(sim, v.x + r.uniform(-0.5, 0.5), v.y + 0.3, r.uniform(0.16, 0.4))
            v.timer = r.uniform(0.12, 0.8)
    for b in sim.bubbles:
        b.y += (2 + 4 * b.r) * dt
        b.x += (0.9 * osc(sim.t * 1.3 + b.ph) + sim.current * 0.5) * dt
        b.r += 0.012 * dt
        b.age += dt
    sim.bubbles = [b for b in sim.bubbles if b.y < SURFACE + 0.3]


def step_plankton(sim, dt):
    W = sim.Wu
    for p in sim.plankton:
        p.x += (sim.current * 0.6 + 0.25 * osc(sim.t * 0.05 + p.ph)) * dt
        p.y += (0.2 * osc(sim.t * 0.08 + p.ph * 1.7) - 0.04) * dt
        if p.x < 0:
            p.x += W
        elif p.x >= W:
            p.x -= W
        if p.y < 2:
            p.y += SURFACE - 2
        elif p.y > SURFACE:
            p.y -= SURFACE - 2
        p.g = max(0, p.g - dt * GLOW_FADE)
        for mx, my, mr2, mk in sim.movers:                   # anything swimming past makes it glow
            dx, dy = p.x - mx, p.y - my
            if dx * dx + dy * dy < mr2 and p.g < mk:
                p.g = mk


def step_sim(sim, dt):
    sim.t += dt
    sim.current = 0.6 * osc(sim.t * 0.035) + 0.25 * osc(sim.t * 0.11 + 0.3)
    step_light(sim, dt)
    step_big(sim, dt)
    step_turtle(sim, dt)
    sim.threats = [(b.x, b.y, b.len * b.len * 0.8) for b in sim.big]
    if sim.turtle.state == "swim":
        sim.threats.append((sim.turtle.x, sim.turtle.y, 64))
    for s in sim.schools:
        step_school(sim, s, dt)
    step_anemones(sim, dt)
    step_bubbles(sim, dt)
    sim.movers = [(b.x, b.y, b.len * b.len * 0.5, 0.4 + 0.6 * b.fear) for b in sim.big]
    for s in sim.schools:
        sim.movers.append((s.cx, s.cy, 36, 0.3 + 0.7 * s.fear))
    if sim.turtle.state == "swim":
        sim.movers.append((sim.turtle.x, sim.turtle.y, 49, 0.9))
    step_plankton(sim, dt)


def poke(sim, x, y):
    """A click at (x, y): bubbles burst out and the plankton there lights up. On an anemone the clownfish hide;
    anywhere else every fish within SCATTER_R darts away from the spot."""
    r = sim.r
    for _ in range(14):
        add_bubble(sim, x + r.uniform(-1.2, 1.2), y + r.uniform(-0.8, 0.8), r.uniform(0.15, 0.45))
    for p in sim.plankton:
        dx, dy = p.x - x, p.y - y
        if dx * dx + dy * dy < 64:
            p.g = 1
    for an in sim.anemones:
        dx, dy = x - an.x, y - an.y - 2.5
        if dx * dx + dy * dy < HIDE_R * HIDE_R:
            an.hide = HIDE_TIME
            return "the clownfish hide in the anemone"
    n = 0
    for s in sim.schools:
        for a in s.fish:
            dx, dy = a.x - x, a.y - y
            d = math.sqrt(dx * dx + dy * dy)
            if d < SCATTER_R:
                push, q = SCATTER_PUSH * (1 - d / SCATTER_R), 1 / (d + 1e-6)
                a.vx += dx * q * push
                a.vy += dy * q * push
                a.fear = 1
                n += 1
    for b in sim.big:
        dx, dy = b.x - x, b.y - y
        d = math.sqrt(dx * dx + dy * dy)
        if d < SCATTER_R:
            q = 1 / (d + 1e-6)
            b.tx = clamp(b.x + dx * q * 20, 0.05 * sim.Wu, 0.95 * sim.Wu)
            b.ty = clamp(b.y + dy * q * 8, b.y0, b.y1)
            b.timer = 6
            b.fear = 1
            n += 1
    return "%d fish scatter" % n if n else "bubbles"


def fish_count(sim):
    return sum(len(s.fish) for s in sim.schools) + len(sim.big) + 2 * len(sim.anemones)


def turtle_text(sim):
    t = sim.turtle
    return "turtle in %d s" % math.ceil(t.timer) if t.state == "gone" else "turtle passing"


def status_text(sim):
    return "coral reef · %s · %d fish · %d bubbles · %s" % (sim.light, fish_count(sim), len(sim.bubbles), turtle_text(sim))


# ---- drawing as points: push(x, y, r, g, b, size, layer). Layers, back to front: 0 far corals (static), 1 kelp and
# far fish, 2 rocks and near corals (static), 3 anemones, sea grass, near fish and the turtle, 4 bubbles and
# plankton (round), 5 soft additive glow. Layers 0-4 are lit by the light's tint; the glow is not.
def emit_coral(c, push, layer):
    k, s = c.z * 0.9, c.s
    if c.type == "branch":
        for x0, y0, x1, y1, w, level in c.segs:
            ln = math.hypot(x1 - x0, y1 - y0)
            n, m = max(1, math.ceil(ln / 0.25 - 1e-9)), max(1, math.ceil(w / 0.25 - 1e-9))
            nx, ny = -(y1 - y0) / ln, (x1 - x0) / ln
            for a in range(n + 1):
                t = a / n
                x, y = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                f = 0.55 + 0.2 * (2 - level) + 0.15 * t                  # darker at the base, pale toward the tips
                col = fog((min(1, c.col[0] * f + 0.1 * t * (1 if level == 0 else 0)), min(1, c.col[1] * f), min(1, c.col[2] * f)), k)
                for b in range(m):
                    o = (0 if m == 1 else b / (m - 1) - 0.5) * w
                    push(x + nx * o, y + ny * o, col[0], col[1], col[2], max(0.3, w / m * 1.3), layer)
            if level == 0:
                tc = fog((min(1, c.col[0] + 0.25), min(1, c.col[1] + 0.25), min(1, c.col[2] + 0.25)), k)
                push(x1, y1, tc[0], tc[1], tc[2], 0.45 * max(0.6, s), layer)
    elif c.type == "brain":
        gy = 0
        while gy < c.ry:
            gx = -c.rx
            while gx <= c.rx:
                qx, qy = gx / c.rx, gy / c.ry
                if qx * qx + qy * qy < 1:
                    g = math.sin(gx * 2.8 / s + 3.5 * vnoise(gx * 0.9 / s + c.x, gy * 0.9 / s + 2))   # the winding grooves
                    f = (0.5 + 0.5 * qy) * (0.45 if abs(g) < 0.35 else 1)
                    col = fog((c.col[0] * f, c.col[1] * f, c.col[2] * f), k)
                    push(c.x + gx, c.y + gy, col[0], col[1], col[2], 0.32, layer)
                gx += 0.25
            gy += 0.25
    elif c.type == "fan":
        ox, oy, dark = c.x, c.y + c.stem, fog((c.col[0] * 0.5, c.col[1] * 0.45, c.col[2] * 0.45), k)
        y = c.y
        while y < oy:
            push(ox, y, dark[0], dark[1], dark[2], 0.36 * max(1, s), layer)
            y += 0.25
        rib, net = fog(c.col, k), fog((c.col[0] * 0.75, c.col[1] * 0.7, c.col[2] * 0.75), k)
        for a, ln in c.ribs:
            q = 0
            while q < ln:
                push(ox + math.cos(a) * q, oy + math.sin(a) * q, rib[0], rib[1], rib[2], 0.3, layer)
                q += 0.22
        a0, a1, nr = c.ribs[0][0], c.ribs[-1][0], len(c.ribs)
        rr = 0.7 * s
        while rr < 5 * s:                                            # the mesh between the ribs
            a = a0
            while a <= a1:
                u = (a - a0) / (a1 - a0) * (nr - 1)
                i = min(nr - 2, math.floor(u))
                f = u - i
                lim = c.ribs[i][1] * (1 - f) + c.ribs[i + 1][1] * f
                if rr < lim:
                    push(ox + math.cos(a) * rr, oy + math.sin(a) * rr, net[0], net[1], net[2], 0.26, layer)
                a += 0.22 / rr
            rr += 0.7 * s
    else:
        for dx, h, w in c.tubes:
            gy = 0
            while gy < h:
                gx = -w
                while gx <= w:
                    f = 1.15 if gy > h - 0.4 else 0.6 + 0.4 * (1 - abs(gx) / w)
                    col = fog((min(1, c.col[0] * f), min(1, c.col[1] * f), min(1, c.col[2] * f)), k)
                    push(c.x + dx + gx, c.y + gy, col[0], col[1], col[2], 0.3, layer)
                    gx += 0.25
                gy += 0.25
            hole = fog((0.06, 0.03, 0.05), k)
            gx = -w * 0.55
            while gx <= w * 0.55:
                push(c.x + dx + gx, c.y + h - 0.05, hole[0], hole[1], hole[2], 0.3, layer)
                gx += 0.25


def emit_rocks(sim, push):
    x = 0.15
    while x < sim.Wu:
        top, bot = ground_y(sim.L, x), sand_y(x) - 0.5
        if top - bot >= 1.0:
            y = bot
            while y < top:
                n, e = vnoise(x * 0.9, y * 0.9), top - y
                if e < 0.6:
                    c = (0.78, 0.7, 0.52)                                   # the lit top
                elif n > 0.7:
                    c = (0.7, 0.32, 0.58)                                   # pink coralline crust
                elif n < 0.22:
                    c = (0.24, 0.5, 0.28)                                   # green algae
                else:
                    v = 0.32 + 0.24 * vnoise(x * 2.3, y * 2.3)
                    c = (v, v * 0.82, v * 0.68)
                sh = (0.6 + 0.4 * min(1, (y - bot) / 5)) * (0.75 + 0.25 * min(1, e / 1.5) * (1 - min(1, e / 6)) * 2)   # darker toward the sand and deep inside
                push(x, y, c[0] * sh, c[1] * sh, c[2] * sh, 0.42, 2)
                y += 0.35
        x += 0.35


def emit_static(sim, push):
    """The parts that never move, worked out once per layout."""
    for c in sim.back:
        emit_coral(c, push, 0)
    emit_rocks(sim, push)
    for c in sim.corals:
        emit_coral(c, push, 2)


def fish_col(kind, xn, yn):
    tail = xn < -0.4
    if kind == "anthias":
        return (0.85, 0.4, 0.95) if tail else (1.0, 0.75, 0.6) if yn < -0.35 else (1.0, 0.45, 0.36)
    if kind == "fusilier":
        return (1.0, 0.82, 0.2) if tail else (0.22, 0.45, 1.0) if yn > 0.3 else (1.0, 0.85, 0.22) if yn > -0.05 else (0.82, 0.88, 0.95)
    if kind == "silver":
        return (0.25, 0.38, 0.52) if yn > 0.35 else (0.72, 0.8, 0.88)
    if kind == "clown":
        if xn < -0.56:
            return (0.08, 0.04, 0.02)
        return (1, 1, 1) if abs(xn - 0.22) < 0.06 or abs(xn + 0.1) < 0.065 or (-0.45 < xn < -0.36) else (1.0, 0.42, 0.03)
    if kind == "angel":
        if tail:
            return (1.0, 0.82, 0.15)
        if xn > 0.3:
            return (0.06, 0.06, 0.18) if -0.2 < yn < 0.45 else (1.0, 0.85, 0.3)
        return (1.0, 0.85, 0.2) if math.sin(xn * 34 + yn * 5) > 0.5 else (0.1, 0.2, 0.78)
    if kind == "parrot":
        if tail:
            return (0.9, 0.45, 0.78)
        if xn > 0.38:
            return (0.4, 0.85, 0.75)
        return (0.9, 0.5, 0.78) if hash2(math.floor((xn + 1) * 14), math.floor((yn + 2) * 5)) > 0.62 else (0.12, 0.68, 0.58)
    if kind == "tang":
        if tail:
            return (1.0, 0.85, 0.1)
        return (0.03, 0.03, 0.08) if yn > 0.3 - abs(xn) and yn < 0.62 and -0.28 < xn < 0.26 else (0.1, 0.28, 0.95)
    return (0.6, 0.45, 0.3) if yn < -0.45 else (0.65, 0.5, 0.32) if vnoise(xn * 9 + 4, yn * 3.2) > 0.62 else (0.38, 0.25, 0.13)   # grouper


def emit_fish(push, kind, x, y, face, ln, z, wag, tilt, layer):
    """A fish seen from the side, nose toward face (+1 right, -1 left; in between while it turns), tail swinging with wag."""
    H, st, k, sw = FISH_H[kind] * ln, max(0.24, ln / 13), z * 0.7, math.sin(wag)
    gx = -0.62 * ln
    while gx <= 0.5 * ln:
        xn = gx / ln
        if xn > -0.4:
            q = (xn - 0.05) / 0.45
            hh = 0 if q >= 1 else H * math.sqrt(1 - q * q)
        else:
            hh = H * (0.16 + 2.4 * (-0.4 - xn))                      # the tail fin fans out
        off = sw * 0.6 * H * max(0, -0.15 - xn) * 2.2
        gy = -hh
        while gy <= hh + 1e-9:
            c = fog(fish_col(kind, xn, gy / H), k)
            push(x + face * gx, y + gy + off + tilt * gx, c[0], c[1], c[2], st * 1.25, layer)
            gy += st
        gx += st
    e = fog((0.02, 0.02, 0.03), k)
    push(x + face * 0.34 * ln, y + 0.2 * H + tilt * 0.34 * ln, e[0], e[1], e[2], st * 1.1, layer)


def emit_school(s, push, layer):
    ln = s.len * (1 - 0.4 * s.z)
    for a in s.fish:
        tilt = clamp(a.vy / (abs(a.vx) + 1), -0.5, 0.5)
        emit_fish(push, s.kind, a.x, a.y, -1 if a.vx < 0 else 1, ln, s.z, a.wag, tilt, layer)


def emit_big(b, push, layer):
    tilt = clamp(b.vy / (abs(b.vx) + 1), -0.35, 0.35)
    emit_fish(push, b.kind, b.x, b.y, b.face, b.len * (1 - 0.4 * b.z), b.z, b.wag, tilt, layer)


def emit_kelp(sim, push):
    t, STALK, BLADE, FLOAT = sim.t, fog((0.32, 0.44, 0.1), 0.3), fog((0.46, 0.62, 0.14), 0.3), fog((0.7, 0.62, 0.2), 0.3)
    for kp in sim.kelp:
        def sway(s):
            u = s / kp.h
            return (1.3 * math.sin(t * 0.45 + kp.ph + s * 0.08) + sim.current * 2.5) * u * math.sqrt(u)
        s = 0
        while s < kp.h:
            push(kp.x + sway(s), kp.y + s, STALK[0], STALK[1], STALK[2], 0.62, 1)
            s += 0.3
        for sb, side, ln in kp.blades:
            bx, by, fl = kp.x + sway(sb), kp.y + sb, 0.6 * math.sin(t * 0.9 + kp.ph + sb)
            push(bx + side * 0.3, by + 0.15, FLOAT[0], FLOAT[1], FLOAT[2], 0.55, 1)
            q = 0.3
            while q < ln:
                push(bx + side * q * 0.85, by + q * 0.5 - q * q * 0.06 + fl * q * 0.15, BLADE[0], BLADE[1], BLADE[2], 0.5, 1)
                q += 0.25


def emit_grass(sim, push):
    for g in sim.grass:
        y0, sw = sand_y(g.x), 0.6 * math.sin(sim.t * 1.1 + g.ph) + sim.current * 0.8
        s = 0
        while s < g.h:
            u, f = s / g.h, 0.8 + 0.4 * g.c
            push(g.x + sw * u * u * g.h * 0.4, y0 + s, (0.12 + 0.28 * u) * f, (0.38 + 0.34 * u) * f, (0.12 + 0.14 * u) * f, 0.34, 3)
            s += 0.3


def emit_anemones(sim, push):
    for an in sim.anemones:
        for j in range(len(an.clowns)):                          # the clownfish, behind the tentacles when they hide
            th, rad = sim.t * (0.9 + 0.25 * j) + an.clowns[j], an.rad * (1 + 0.2 * j)
            cx, cy = an.x + rad * math.cos(th) * 1.4, an.y + 4.2 + rad * 0.55 * math.sin(th)
            emit_fish(push, "clown", cx, cy, -1 if math.sin(th) > 0 else 1, 2.0, 0.05, sim.t * 9 + an.clowns[j], 0, 3)
        y = 0
        while y < 1.8:
            x = -1.6
            while x <= 1.6:
                push(an.x + x, an.y + y, 0.62, 0.22, 0.4, 0.36, 3)
                x += 0.3
            y += 0.3
        for o, ln, ph in an.tent:
            px, py = an.x + o * 3.4, an.y + 1.8
            a0 = PI / 2 - o * 2.4
            s = 0
            while s < ln:
                a, u = a0 + 0.5 * math.sin(sim.t * 1.4 + ph + s * 1.1) + sim.current * 0.3, s / ln
                px += math.cos(a) * 0.25
                py += math.sin(a) * 0.25
                push(px, py, 0.9 + 0.1 * u, 0.42 + 0.48 * u, 0.62 + 0.33 * u, 0.36, 3)
                s += 0.25


def limb(P, x0, y0, a, ln, w, col, st):
    """A tapering flipper from (x0, y0) at angle a."""
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    s = 0
    while s <= ln:
        u = s / ln
        half = w * (0.5 + 1.2 * u * (1 - u)) * (1 - 0.5 * u)
        o = -half
        while o <= half + 1e-9:
            P(x0 + ux * s + nx * o, y0 + uy * s + ny * o, col)
            o += st
        s += st


def emit_turtle(sim, push):
    t = sim.turtle
    if t.state == "gone":
        return
    sc, k, d, st = 1, 0.15, t.dir, 0.26
    rx, ry, cx, cy = 4.2 * sc, 2.4 * sc, t.x, t.y
    SKIN, SKIN2 = (0.66, 0.64, 0.4), (0.36, 0.34, 0.18)

    def P(gx, gy, c):
        f = fog(c, k)
        push(cx + d * gx, cy + gy, f[0], f[1], f[2], st * 1.3, 3)

    stroke = math.sin(t.p * PI)
    limb(P, -rx * 0.75, -ry * 0.3, PI + 0.7 + 0.25 * stroke, 2.0 * sc, 0.6 * sc, SKIN2, st)    # rear flipper
    limb(P, rx * 0.35, -ry * 0.2, PI + 0.6 - 0.55 * stroke, 3.8 * sc, 0.8 * sc, SKIN2, st)     # far front flipper
    gy = -0.9 * sc
    while gy <= 0.9 * sc:                                                                         # neck and head
        gx = rx - 0.4
        while gx <= rx + 2.0 * sc:
            hx, hy = (gx - rx - 0.9 * sc) / sc, (gy - 0.15 * sc) / (0.75 * sc)
            nx, ny = (gx - rx + 0.2) / sc, gy / (0.6 * sc)
            if hx * hx + hy * hy < 1 or nx * nx + ny * ny < 1:
                P(gx, gy, SKIN2 if hash2(math.floor(gx * 3 + 50), math.floor(gy * 3 + 50)) > 0.7 else SKIN)
            gx += st
        gy += st
    P(rx + 1.35 * sc, 0.35 * sc, (0.02, 0.02, 0.02))
    gy = -ry * 0.55
    while gy <= ry:                                                                               # the shell
        gx = -rx
        while gx <= rx:
            qx, qy = gx / rx, (gy / ry if gy > 0 else gy / (ry * 0.55))
            q = qx * qx + qy * qy
            if q < 1:
                if gy < -ry * 0.25:
                    c = (0.72, 0.66, 0.42)                                                        # the pale underside
                elif q > 0.8:
                    c = (0.7, 0.6, 0.3)                                                           # the rim
                else:
                    u = (gx + 20) / (1.5 * sc)
                    v = (gy + 20) / (1.15 * sc) + (math.floor(u) % 2) * 0.5
                    fu, fv, h = u - math.floor(u), v - math.floor(v), hash2(math.floor(u), math.floor(v))
                    c = (0.2, 0.14, 0.05) if fu < 0.14 or fv < 0.16 else (0.58 + 0.16 * h, 0.42 + 0.12 * h, 0.16)   # plates
                P(gx, gy, c)
            gx += st
        gy += st
    limb(P, rx * 0.5, -ry * 0.4, PI + 0.85 - 0.65 * stroke, 4.6 * sc, 1.0 * sc, SKIN, st)      # near front flipper


def emit_dynamic(sim, push):
    """The parts that move or change, every frame."""
    emit_kelp(sim, push)
    for s in sim.schools:
        if s.z >= 0.5:
            emit_school(s, push, 1)
    for b in sim.big:
        if b.z >= 0.5:
            emit_big(b, push, 1)
    emit_anemones(sim, push)
    emit_grass(sim, push)
    for s in sim.schools:
        if s.z < 0.5:
            emit_school(s, push, 3)
    for b in sim.big:
        if b.z < 0.5:
            emit_big(b, push, 3)
    emit_turtle(sim, push)
    for b in sim.bubbles:
        push(b.x, b.y, 0.55, 0.82, 0.95, b.r * 2, 4)
    for p in sim.plankton:
        c = 0.2 + 0.25 * p.z
        push(p.x, p.y, c * 0.8, c * 0.9, c, 0.12 + 0.14 * p.z, 4)
    T, ry, sx = sim.tint, sim.rays, sim.L.sun                     # the sun (or the moon) through the surface
    push(sx, SURFACE + 2, 0.3 * ry * T[0], 0.42 * ry * T[1], 0.45 * ry * T[2], 30, 5)
    push(sx, SURFACE + 1.5, 0.55 * ry * T[0], 0.6 * ry * T[1], 0.55 * ry * T[2], 7, 5)
    if sim.night > 0.02:
        nk = sim.night
        push(sx, SURFACE + 1.5, 0.12 * nk, 0.16 * nk, 0.22 * nk, 9, 5)
        for x, y, c in sim.tips:                                  # corals glow a little at night
            push(x, y, c[0] * 0.5 * nk, c[1] * 0.5 * nk, c[2] * 0.5 * nk, 1.6, 5)
        for an in sim.anemones:
            push(an.x, an.y + 3.6, 0.32 * nk, 0.12 * nk, 0.38 * nk, 9, 5)
        for p in sim.plankton:
            v = nk * p.g
            if v > 0.02:
                push(p.x, p.y, 0.15 * v, 0.8 * v, 0.95 * v, 2.6, 5)
                push(p.x, p.y, 0.4 * v, 1.0 * v, 1.0 * v, 0.7, 5)
    for b in sim.bubbles:
        push(b.x - b.r * 0.3, b.y + b.r * 0.3, 0.1 * ry, 0.13 * ry, 0.14 * ry, b.r * 3, 5)


# ---------- terminal rendering (ports the page's water shader; static cells are cached) ----------
RAMP = " .,:-~=+*vxo%#&W@"
BG = (2, 8, 18)
SEED = 1
FPS = 24
MIN_W, MIN_H = 40, 16
MOUSE_ON, MOUSE_OFF = "\x1b[?1000h\x1b[?1006h", "\x1b[?1000l\x1b[?1006l"   # SGR click reports
MOUSE_RE = re.compile(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])")
ESC_PREFIX_RE = re.compile(r"\x1b[\[O](<[\d;]*)?")


def mix3(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def rays(u, depth_k, T):
    """Slanted shafts of light from the surface at ray coordinate u (the page's rays())."""
    r = max(0.0, 0.55 * math.sin(u * 0.19 + T * 0.23) + 0.45 * math.sin(u * 0.37 - T * 0.17 + 1.7)
            + 0.3 * math.sin(u * 0.071 + T * 0.11 + 4.0) - 0.55)
    return r * r * 3.2 * depth_k


def caustic(x, y, T):
    """The moving net of light on the sand."""
    a = math.sin(x * 0.9 + 1.6 * math.sin(y * 1.1 + T * 0.8) + T * 0.5)
    b = math.sin(x * 0.55 - y * 1.3 + 1.4 * math.sin(x * 0.42 - T * 0.6))
    c = 1 - abs(a + b) * 0.5
    c = c * c
    return c * c


class Canvas:
    """Everything that never moves, worked out once per terminal size: what the page's shader paints in every cell
    apart from the moving light, and the far corals, rocks and near corals stamped into cells."""

    def __init__(self, W, rows, sim):
        self.W, self.rows = W, rows
        self.cu, self.ru = sim.Wu / W, WORLD_H / rows
        self.cells = []                     # per row: per cell (kind, base colour, a, b, c)
        for r in range(rows):
            y = (rows - 1 - r + 0.5) * self.ru
            row = []
            for c in range(W):
                x = (c + 0.5) * self.cu
                sy, fy = sand_y(x), far_y(x)
                u, dk = x + (SURFACE - y) * 0.45, clamp(1 - (SURFACE - y) / 50, 0, 1)
                if y < sy:                                               # sand with ripples, fading into the blue at the back
                    rip = 0.5 + 0.5 * math.sin(x * 1.25 + 3 * vnoise(x * 0.18, y * 0.6))
                    f = (0.7 + 0.3 * rip) * (0.75 + 0.25 * vnoise(x * 0.5 + 9, y * 2))
                    back = y / sy
                    alb = mix3((0.22 * f, 0.19 * f, 0.14 * f), DEEP, 0.35 * back)
                    row.append((0, alb, x, y, 1 - 0.4 * back))
                elif y < fy:                                             # the far reef, a hazy wall
                    n = vnoise(x * 0.5, y * 0.5)
                    col = (0.09 * (0.7 + 0.6 * n), 0.19 * (0.7 + 0.6 * n), 0.27 * (0.7 + 0.6 * n))
                    if vnoise(x * 0.9 + 3, y * 0.9) > 0.75:
                        col = (0.19, 0.17, 0.3)
                    if y > fy - 0.8:
                        col = (0.17, 0.31, 0.38)
                    row.append((1, col, u, dk, 0))
                else:                                                    # open water, lighter toward the surface
                    t = y / sim.Hu
                    col = mix3((0.01, 0.05, 0.12), (0.05, 0.22, 0.32), t ** 1.4)
                    row.append((2, col, u, dk, x if y > SURFACE - 1.7 else None))
            self.cells.append(row)
        self.stamps = ({}, {})                                            # layer 0, layer 2: cell -> colour
        pick = {0: self.stamps[0], 2: self.stamps[1]}

        def push(x, y, r, g, b, size, layer):
            c, rr = self.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                pick[layer][(rr, c)] = (r, g, b)

        emit_static(sim, push)

    def cell(self, x, y):
        return math.floor(x / self.cu), self.rows - 1 - math.floor(y / self.ru)


def render(sim, cv):
    W, rows, cu, ru = cv.W, cv.rows, cv.cu, cv.ru
    T, rk = sim.t, sim.rays
    t0, t1, t2 = sim.tint
    col = []
    for r in range(rows):
        y = (rows - 1 - r + 0.5) * ru
        row = []
        for kind, base, a, b, c in cv.cells[r]:
            if kind == 0:
                f = caustic(a, b, T) * rk * c
                cr, cg, cb = base[0] + 0.5 * f, base[1] + 0.55 * f, base[2] + 0.45 * f
            elif kind == 1:
                f = rays(a, b, T) * rk
                cr, cg, cb = base[0] + 0.05 * f, base[1] + 0.1 * f, base[2] + 0.11 * f
            else:
                f = rays(a, b, T) * rk
                cr, cg, cb = base[0] + 0.14 * f, base[1] + 0.28 * f, base[2] + 0.3 * f
                if c is not None:                                        # near the surface: the waves
                    wave = SURFACE + 0.7 * math.sin(c * 0.33 + T * 0.9) + 0.4 * math.sin(c * 0.81 - T * 1.3)
                    if y > wave:
                        q = 0.5 + 0.5 * math.sin(c * 0.9 + T * 1.6 + 2 * math.sin(c * 0.21 - T * 0.7))
                        cr, cg, cb = 0.12 + 0.2 * q * rk, 0.34 + 0.3 * q * rk, 0.42 + 0.3 * q * rk
                    elif y > wave - 0.5:
                        cr, cg, cb = cr + 0.15 * rk, cg + 0.25 * rk, cb + 0.25 * rk
            row.append([cr * t0, cg * t1, cb * t2])
        col.append(row)

    layers = ([], [], [], [], [], [])
    emit_dynamic(sim, lambda x, y, r, g, b, size, layer: layers[layer].append((x, y, r, g, b, size)))

    def put(pts):
        for x, y, r, g, b, _ in pts:
            c, rr = cv.cell(x, y)
            if 0 <= c < W and 0 <= rr < rows:
                col[rr][c] = [r * t0, g * t1, b * t2]

    def stamp(st):
        for (rr, c), (r, g, b) in st.items():
            col[rr][c] = [r * t0, g * t1, b * t2]

    stamp(cv.stamps[0])
    put(layers[1])
    stamp(cv.stamps[1])
    put(layers[3])
    for x, y, r, g, b, size in layers[4]:                                 # bubbles and plankton, blended by the share of the cell they cover
        c, rr = cv.cell(x, y)
        if 0 <= c < W and 0 <= rr < rows:
            a = min(1.0, size * size / (cu * ru))
            cell = col[rr][c]
            cell[0] += (r * t0 - cell[0]) * a
            cell[1] += (g * t1 - cell[1]) * a
            cell[2] += (b * t2 - cell[2]) * a
    for x, y, r, g, b, size in layers[5]:                                 # soft additive glow
        rad = size / 2
        ca0, rb = cv.cell(x - rad, y - rad)
        ca1, ra = cv.cell(x + rad, y + rad)
        for rr in range(max(0, ra), min(rows, rb + 1)):
            cy = (rows - 1 - rr + 0.5) * ru
            for c in range(max(0, ca0), min(W, ca1 + 1)):
                d = math.hypot((c + 0.5) * cu - x, cy - y) / rad
                if d < 1:
                    f = (1 - d) ** 2
                    cell = col[rr][c]
                    cell[0] += r * f
                    cell[1] += g * f
                    cell[2] += b * f

    chars, colours = [], []
    n = len(RAMP)
    for row in col:
        crow, ccol = [], []
        for rr, gg, bb in row:
            lum = max(rr, gg, bb)
            idx = int(min(0.999, max(0.0, lum ** 0.75 * 1.1 if lum > 0 else 0.0)) * n)
            crow.append(RAMP[idx])
            k = (0.45 + 0.75 * lum) / max(lum, 1e-3)
            ccol.append((min(255, max(0, int(rr * k * 255))), min(255, max(0, int(gg * k * 255))),
                         min(255, max(0, int(bb * k * 255)))))
        chars.append(crow)
        colours.append(ccol)
    return chars, colours


def status(sim, paused, W, last_click):
    line = " " + status_text(sim) + (" · paused" if paused else "") + (" · " + last_click if last_click else "")
    line += " · L T click Space R Q"
    return line[:W].ljust(W)


def to_ansi(ch, co, line):
    out = ["\x1b[H", "\x1b[48;2;%d;%d;%dm" % BG]
    last = None
    for crow, ccol in zip(ch, co):
        for s, rgb in zip(crow, ccol):
            if rgb != last:
                out.append("\x1b[38;2;%d;%d;%dm" % rgb)
                last = rgb
            out.append(s)
        out.append("\r\n")
    out.append("\x1b[38;2;125;143;160m" + line)
    return "".join(out)


_pending = ""   # unfinished escape sequence carried over to the next read


def read_keys(fd):
    """Return keys pressed since the last frame: names, plus ("mouse", b, x, y, down) for SGR mouse events."""
    global _pending
    fresh = ""
    while select.select([fd], [], [], 0)[0]:
        chunk = os.read(fd, 64)
        if not chunk:
            break
        fresh += chunk.decode(errors="ignore")
    data, _pending = _pending + fresh, ""
    keys, i = [], 0
    while i < len(data):
        if data[i] == "\x1b":
            if data[i + 1:i + 2] in ("[", "O") and data[i + 2:i + 3] in ("A", "B", "C", "D"):
                i += 3                                   # arrow keys do nothing here
                continue
            m = MOUSE_RE.match(data, i)
            if m:
                keys.append(("mouse", int(m[1]), int(m[2]), int(m[3]), m[4] == "M"))
                i = m.end()
                continue
            if fresh and ESC_PREFIX_RE.fullmatch(data, i):   # split mid-sequence: finish it next frame
                _pending = data[i:]
                break
            if data.startswith("\x1b[<", i):   # malformed mouse report: skip it, never treat it as Esc
                i += 3
                continue
            keys.append("esc")
        else:
            keys.append(data[i].lower())
        i += 1
    return keys


def parse_args(argv):
    ap = argparse.ArgumentParser(description="ASCII coral reef for the terminal.")
    ap.add_argument("--at", type=float, metavar="T", help="print one plain-text frame at T seconds and exit")
    ap.add_argument("--light", choices=LIGHT_MODES, default="day", help="day, dusk or night (default day)")
    return ap.parse_args(argv)


def view_size():
    W, H = shutil.get_terminal_size((100, 40))
    return W, H - 1                      # the last row is the status line


def main():
    args = parse_args(sys.argv[1:])
    light = args.light

    def new_sim(W, rows):
        return make_sim(W / (rows * 2), SEED, light)   # a terminal cell is about twice as tall as it is wide

    if args.at is not None:
        W, rows = view_size()
        if W < MIN_W or rows < MIN_H - 1:
            print("Make the terminal at least %dx%d." % (MIN_W, MIN_H))
            return
        sim = new_sim(W, rows)
        while sim.t + 1e-9 < args.at:
            step_sim(sim, min(1 / 30, args.at - sim.t))
        ch, _ = render(sim, Canvas(W, rows, sim))
        print("\n".join("".join(r).rstrip() for r in ch))
        print(status(sim, False, W, "").rstrip())
        return

    out = sys.stdout
    fd = sys.stdin.fileno()
    old = None
    if termios and sys.stdin.isatty():
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
    out.write("\x1b[?1049h\x1b[?25l\x1b[48;2;%d;%d;%dm\x1b[2J" % BG + (MOUSE_ON if old else ""))
    sim, cv, size, paused, last_click = None, None, None, False, ""
    last = time.monotonic()
    try:
        while True:
            now = time.monotonic()
            dt, last = min(0.1, now - last), now
            W, rows = view_size()
            if (W, rows) != size:
                size = (W, rows)
                out.write("\x1b[2J")
                if W >= MIN_W and rows >= MIN_H - 1:
                    sim = new_sim(W, rows)
                    cv = Canvas(W, rows, sim)
                    last = time.monotonic()        # building the view is not reef time
                else:
                    sim = cv = None
            for k in read_keys(fd) if old else []:
                if isinstance(k, tuple):
                    _, b, x, y, down = k
                    if down and not b & 64 and not b & 3 and sim:   # left button press; wheel ignored
                        last_click = poke(sim, (x - 0.5) * cv.cu, (rows - (y - 0.5)) * cv.ru)
                    continue
                if k in ("q", "esc"):
                    return
                if not sim:
                    continue
                if k == " ":
                    paused = not paused
                elif k == "r":
                    sim, last_click = new_sim(W, rows), ""
                elif k == "l":
                    light = LIGHT_MODES[(LIGHT_MODES.index(light) + 1) % len(LIGHT_MODES)]
                    set_light(sim, light)
                elif k == "t":
                    last_click = call_turtle(sim)
            if not sim:
                out.write("\x1b[H\x1b[38;2;255;255;255mMake the terminal at least %dx%d." % (MIN_W, MIN_H))
                out.flush()
                time.sleep(0.3)
                continue
            if not paused:
                step_sim(sim, dt)
            ch, co = render(sim, cv)
            out.write(to_ansi(ch, co, status(sim, paused, W, last_click)))
            out.flush()
            time.sleep(max(0.0, 1 / FPS - (time.monotonic() - now)))
    except KeyboardInterrupt:
        pass
    finally:
        if old:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
        out.write((MOUSE_OFF if old else "") + "\x1b[0m\x1b[2J\x1b[?25h\x1b[?1049l")
        out.flush()


if __name__ == "__main__":
    main()
