"""Makes avatar/dynamis.glb, the gauntlet, and a lighter one for the phone. Only needed to change the model.

    pip install bpy numpy
    python avatar/source/make_dynamis.py avatar/dynamis.glb [--small] [--no-bake]

One unit is the length of the hand. In the file, y points along the fingers and z out of the back of the hand.
The names matter to frontend/src/dynamis/gauntlet.ts:
    joint_<finger>_<0-2>    turning one around x by a negative angle bends the finger towards the palm
    gem_<finger>            the stone
    flow_<finger>_a, _b     the light channel from the stone to the knuckle, and on to the core. uv.x runs from 0 at the stone to 1 at the core
    core, core_palm         the round heart of the gauntlet, on both sides
    seam                    thin lights in the cuff
"""
import math
import sys

import bpy
import numpy as np

TARGET = next(a for a in sys.argv[1:] if a.endswith(".glb"))
SMALL, BAKE = "--small" in sys.argv, "--no-bake" not in sys.argv
FINE = 0.55 if SMALL else 0.82
n = lambda count, least=2: max(least, int(round(count * FINE)))

GOLD, DARK, STEEL, UNDER = "gold", "dark", "steel", "under"
MATERIALS = {  # colour (linear), metalness, roughness
    GOLD: ((0.80, 0.42, 0.10), 1.0, 0.27), DARK: ((0.028, 0.032, 0.042), 1.0, 0.36),
    STEEL: ((0.15, 0.165, 0.19), 1.0, 0.33), UNDER: ((0.012, 0.013, 0.016), 0.35, 0.62)}
FINGERS = {  # knuckle x, z; lean outwards in degrees; lengths; half width at the knuckle
    "index": ((-0.142, 0.515), -7, (0.225, 0.140, 0.112), 0.0475),
    "middle": ((-0.046, 0.540), -1.5, (0.245, 0.155, 0.116), 0.0490),
    "ring": ((0.050, 0.520), 4.5, (0.225, 0.145, 0.113), 0.0465),
    "little": ((0.139, 0.468), 11, (0.175, 0.108, 0.098), 0.0410)}


class Part:
    """Collects faces by material, in the space of one joint."""

    def __init__(self, name, parent=None, matrix=None):
        self.name, self.parent = name, parent
        self.matrix = np.eye(4) if matrix is None else matrix
        self.verts, self.faces, self.mats, self.uvs = [], [], [], []

    def add(self, verts, faces, material, uvs=None):
        base = len(self.verts)
        self.verts += [tuple(v) for v in verts]
        self.uvs += [tuple(u) for u in uvs] if uvs is not None else [(0, 0)] * len(verts)
        for f in faces:
            self.faces.append([base + i for i in f])
            self.mats.append(material)


def grid(rows, cols, close=False):
    """Faces of a grid of points, row by row, turned outwards for the tubes below."""
    out = []
    for r in range(rows - 1):
        for c in range(cols if close else cols - 1):
            d = (c + 1) % cols
            out.append((r * cols + c, r * cols + d, (r + 1) * cols + d, (r + 1) * cols + c))
    return out


class Tube:
    """An oval tube along z. At angle 0 its surface looks to the back of the hand (-y), and positive angles go to +x."""

    def __init__(self, keys, power=2.4):
        """keys: (z, x, y, half width, half depth)"""
        self.keys, self.power = np.array(keys, float), power

    def at(self, z, angle, out=0.0):
        k = self.keys
        x, y, a, b = (np.interp(z, k[:, 0], k[:, i]) for i in (1, 2, 3, 4))
        s, c, p = math.sin(angle), math.cos(angle), 2 / self.power
        px = math.copysign(abs(s) ** p, s) * a
        py = -math.copysign(abs(c) ** p, c) * b
        normal = np.array([px / a ** 2, py / b ** 2])
        normal /= np.linalg.norm(normal) or 1
        return np.array([x + px + normal[0] * out, y + py + normal[1] * out, z])

    def body(self, part, material, zs, around=20, out=0.0, caps=(True, True)):
        around = n(around, 10)
        v = [self.at(z, 2 * math.pi * i / around, out) for z in zs for i in range(around)]
        f = grid(len(zs), around, close=True)
        if caps[0]:
            f.append(tuple(range(around))[::-1])
        if caps[1]:
            f.append(tuple((len(zs) - 1) * around + i for i in range(around)))
        part.add(v, f, material)

    def plate(self, part, material, z0, z1, wide, high=0.008, ridge=0.0, base=0.0, along=8, across=12, middle=0.0, edge=0.006, rim=None):
        """A raised plate. wide(t), z0(s) and z1(s) may be functions, for its outline: t from 0 to 1 along it, s from -1 to 1 across."""
        fn = lambda value: value if callable(value) else (lambda _: value)
        wide, z0, z1 = fn(wide), fn(z0), fn(z1)
        along, across = n(along, 3), n(across, 4)

        def patch(mat, h, inset, base, ridge):
            ts = [0, 0, None, *np.linspace(0, 1, along + 1)[1:-1], None, 1, 1]
            ss = [-1, -1, None, *np.linspace(-1, 1, across + 1)[1:-1], None, 1, 1]
            v = []
            for i, t in enumerate(ts):
                for j, s in enumerate(ss):
                    low = i in (0, len(ts) - 1) or j in (0, len(ss) - 1)
                    chamfer = not low and (i in (1, len(ts) - 2) or j in (1, len(ss) - 2))
                    mid_z, mid_w = (z0(0) + z1(0)) / 2, abs(wide(0.5)) * max(self.keys[:, 3].mean(), 0.01)
                    e = edge + 0.0
                    s_ = {None: (1 - 2 * e / max(mid_w * 2, 0.02)) * (-1 if j == 2 else 1)}.get(s, s) if s is None else s
                    lo, hi = z0(s_), z1(s_)
                    t_ = (e / max(hi - lo, 0.02) if i == 2 else 1 - e / max(hi - lo, 0.02)) if t is None else t
                    lo, hi = lo + inset, hi - inset
                    w = wide(t_) - inset / max(self.keys[:, 3].mean(), 0.01)
                    height = 0 if low else h * (0.62 if chamfer else 1)
                    v.append(self.at(lo + (hi - lo) * t_, middle + s_ * w, base + height + (0 if low or chamfer else ridge * (1 - abs(s_)) ** 1.3)))
            part.add(v, grid(len(ts), len(ss)), mat)
        if rim:  # a wider plate of another metal under it
            patch(rim, high * 0.62, 0, base, ridge * 0.5)
            patch(material, high * 0.75, edge * 1.05, base + high * 0.35, ridge)
        else:
            patch(material, high, 0, base, ridge)

    def ring(self, part, material, z, size, high, around=36, base=0.0):
        """A rounded band around the tube."""
        around = n(around, 14)
        shape = [(-1, 0), (-0.8, 0.7), (-0.35, 1), (0.35, 1), (0.8, 0.7), (1, 0)]
        v = [self.at(z + dz * size, 2 * math.pi * i / around, base + h * high) for dz, h in shape for i in range(around)]
        part.add(v, grid(len(shape), around, close=True), material)

    def strip(self, part, material, points, size, high, base=0.0, uv=None, deep=0.0):
        """A raised line over the surface through (z, angle) points. Corners are mitred."""
        p = np.array(points, float)
        flat = np.array([[self.at(z, a)[0], z] for z, a in p]) if uv is not None else None
        across = np.interp(p[:, 0], self.keys[:, 0], self.keys[:, 3])
        q = np.stack([p[:, 1] * across, p[:, 0]], 1)  # about flat
        v, uvs = [], []
        length = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))])
        for i in range(len(q)):
            before = q[i] - q[i - 1] if i else q[1] - q[0]
            after = q[i + 1] - q[i] if i < len(q) - 1 else before
            before, after = before / np.linalg.norm(before), after / np.linalg.norm(after)
            side = np.array([-(before + after)[1], (before + after)[0]])
            side /= np.linalg.norm(side)
            side /= max(0.5, abs(side @ np.array([-before[1], before[0]])))
            for k, h in ((-1, 0), (-0.72, 1), (0.72, 1), (1, 0)):
                at = q[i] + side * k * size
                v.append(self.at(at[1], at[0] / across[i], base + (h * high if h else -deep)))
                if uv is not None:
                    uvs.append((uv[0] + (uv[1] - uv[0]) * length[i] / length[-1], (k + 1) / 2))
        f = [tuple(reversed(x)) for x in grid(len(q), 4)]
        part.add(v, [*f, (0, 1, 2, 3), tuple(4 * (len(q) - 1) + i for i in (3, 2, 1, 0))], material, uvs if uv is not None else None)


def lathe(part, material, profile, frame, around=24, uv=False, oval=1.0):
    """profile: (radius, height) from outside in. frame: origin, right, up, out."""
    o, right, up, out = frame
    around = n(around, 10)
    v = [o + right * r * math.cos(2 * math.pi * i / around) + up * r * oval * math.sin(2 * math.pi * i / around) + out * h for r, h in profile for i in range(around)]
    f = grid(len(profile), around, close=True)
    if profile[-1][0] > 1e-6:
        f.append(tuple((len(profile) - 1) * around + i for i in range(around)))
    top = max(r for r, _ in profile)
    part.add(v, f, material, [(0.5 + r / top / 2 * math.cos(2 * math.pi * i / around), 0.5 + r / top / 2 * math.sin(2 * math.pi * i / around)) for r, _ in profile for i in range(around)])


def frame_on(tube, z, angle, base=0.0):
    o = tube.at(z, angle, base)
    up = tube.at(z + 0.004, angle, base) - tube.at(z - 0.004, angle, base)
    right = tube.at(z, angle + 0.03, base) - tube.at(z, angle - 0.03, base)
    right /= np.linalg.norm(right)
    up /= np.linalg.norm(up)
    return o, right, up, np.cross(right, up)


def stone(name, parent, tube, z, size, base):
    """An oval cut stone in a gold setting with four claws."""
    o, right, up, out = frame = frame_on(tube, z, 0, base)
    lathe(parent, GOLD, [(size * 1.42, -0.012), (size * 1.42, 0.004), (size * 1.32, 0.0095), (size * 1.13, 0.0105), (size * 1.03, 0.007), (size * 1.0, -0.002)], frame, 28, oval=1.22)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2
        at = o + right * math.cos(a) * size * 1.02 + up * math.sin(a) * size * 1.22 * 1.02
        inward = -(right * math.cos(a) + up * math.sin(a))
        lathe(parent, GOLD, [(size * 0.17, 0.004), (size * 0.17, 0.012), (size * 0.12, 0.0155), (0.0, 0.0165)], (at + inward * size * 0.05, right, up, out), 8)
    gem = Part(f"gem_{name}", parent.name)
    sides = 10
    rings = [(1.0, 0.000, 0.0), (0.99, 0.006, 0.0), (0.80, 0.0135, 0.5), (0.50, 0.0185, 0.0)]
    v = [o + right * r * size * math.cos(2 * math.pi * (i + turn) / sides) + up * r * size * 1.22 * math.sin(2 * math.pi * (i + turn) / sides) + out * h for r, h, turn in rings for i in range(sides)]
    f = []
    for r in range(3):
        a, b = r * sides, (r + 1) * sides
        shift = 0 if rings[r + 1][2] >= rings[r][2] else 1  # which way the triangles lean
        for i in range(sides):
            j = (i + 1) % sides
            if rings[r][2] == rings[r + 1][2]:
                f.append((a + i, a + j, b + j, b + i))
            elif shift == 0:
                f += [(a + i, a + j, b + i), (a + j, b + j, b + i)]
            else:
                f += [(a + i, a + j, b + j), (a + i, b + j, b + i)]
    f.append(tuple(3 * sides + i for i in range(sides)))
    gem.add(v, f, f"gem_{name}")
    return gem


def joint_drum(part, radius, half, at=(0, 0, 0)):
    """The hinge between two parts of a finger: a dark drum from side to side with gold ends."""
    o = np.array(at, float)
    for side in (-1, 1):
        frame = (o, np.array([0, 0, 1.0]) * side, np.array([0, 1.0, 0]) * -1, np.array([1.0 * side, 0, 0]))
        frame = (frame[0], np.array([0, side * 1.0, 0]), np.array([0, 0, 1.0]), frame[3])
        lathe(part, DARK, [(radius, 0), (radius, half * 0.9)], frame, 18)
        lathe(part, GOLD, [(radius * 0.86, half * 0.88), (radius * 0.86, half * 1.02), (radius * 0.72, half * 1.1), (radius * 0.45, half * 1.1), (radius * 0.4, half * 1.03)], frame, 16)
        lathe(part, STEEL, [(radius * 0.24, half * 1.02), (radius * 0.24, half * 1.08), (radius * 0.12, half * 1.1)], frame, 8)
    # Ribs on the back, like the scales of a gauntlet.
    drum = Tube([(-1, 0, 0, 1, 1), (1, 0, 0, 1, 1)])
    for k in (-0.5, 0.0, 0.5):
        v = []
        for s, h in ((-0.17, 0), (-0.1, 1), (0.1, 1), (0.17, 0)):
            for x in (-0.84, 0.84):
                r = radius * (1 + 0.13 * h)
                v.append(o + np.array([x * half, -r * math.cos(k + s), r * math.sin(k + s)]))
        part.add(v, [tuple(reversed(f)) for f in grid(4, 2)], STEEL)


def segment(part, length, r0, r1, kind, gem=None, tip=False):
    """One part of a finger, along z from its joint."""
    deep = 0.98
    if tip:
        keys = [(-0.02, 0, 0, r0 * 0.92, r0 * deep * 0.9), (length * 0.15, 0, 0, r0, r0 * deep), (length * 0.55, 0, 0.001, r0 * 0.96, r0 * 0.9), (length * 0.82, 0, 0.003, r0 * 0.78, r0 * 0.68),
                (length * 0.95, 0, 0.005, r0 * 0.5, r0 * 0.42), (length, 0, 0.006, r0 * 0.2, r0 * 0.16)]
    else:
        keys = [(-0.02, 0, 0, r0 * 0.9, r0 * 0.88), (length * 0.18, 0, 0, r0, r0 * deep), (length * 0.55, 0, 0, (r0 + r1) / 2 * 0.97, (r0 + r1) / 2 * 0.95), (length * 0.85, 0, 0, r1, r1 * deep), (length + 0.012, 0, 0, r1 * 0.9, r1 * 0.9)]
    t = Tube(keys, 2.5)
    lo, hi = length * 0.13, length * 0.87
    if tip:
        t.body(part, UNDER, [length * x for x in (0.0, 0.15, 0.4, 0.6, 0.76, 0.86, 0.93, 0.975, 1.0)], 18)
        # A pointed cap over the back and the end, and a band around it.
        t.plate(part, GOLD, lambda s: length * (0.24 - 0.10 * (1 - abs(s)) ** 1.2), length * 0.985, lambda u: 1.72 - 0.25 * u, 0.0055, 0.0035, along=9, across=12, edge=0.004)
        t.ring(part, DARK, length * 0.16, 0.007, 0.006, 22)
        # Finger pad
        t.plate(part, STEEL, length * 0.3, length * 0.86, 0.75, 0.003, middle=math.pi, along=4, across=6, edge=0.004)
        return t
    t.body(part, UNDER, [z for z in np.linspace(-0.005, length + 0.004, n(7, 5))], 18)
    point = lambda s: hi + 0.012 * (1 - abs(s)) ** 1.4
    notch = lambda s: lo + 0.014 * (1 - abs(s)) ** 1.4
    if kind == "main":
        t.plate(part, DARK, notch, point, lambda u: 1.62 - 0.22 * math.sin(math.pi * u), 0.0085, 0.003, along=8, across=12, rim=GOLD, edge=0.0055)
        for side in (-1, 1):  # a slim gold blade on each side
            t.plate(part, GOLD, lo + length * 0.12, hi - length * 0.12, lambda u: 0.13 * math.sin(math.pi * min(max(u, 0.06), 0.94)) + 0.02, 0.004, base=0.0085, middle=side * 0.98, along=6, across=4, edge=0.002)
    else:
        t.plate(part, GOLD, notch, point, lambda u: 1.6 - 0.18 * math.sin(math.pi * u), 0.0075, 0.0035, along=7, across=12, rim=DARK, edge=0.005)
        for z in (0.36, 0.5, 0.64):  # three engraved chevrons
            t.strip(part, DARK, [(length * (z - 0.05), -0.62), (length * (z + 0.05), 0), (length * (z - 0.05), 0.62)], 0.0026, 0.0016, 0.0113)
    # Under the finger: two pads
    for a, b in ((0.2, 0.47), (0.53, 0.8)):
        t.plate(part, DARK, length * a, length * b, 0.85, 0.0035, middle=math.pi, along=3, across=6, edge=0.004)
    return t


def meander(tube, part, material, z, high, units, size, thick, base, start=0.0, span=2 * math.pi):
    """The Greek key, around the tube."""
    shape = [(0, 0), (0, 1), (0.8, 1), (0.8, 0.28), (0.36, 0.28), (0.36, 0.64), (0.56, 0.64)]
    step = span / units
    for k in range(units):
        a = start + k * step
        tube.strip(part, material, [(z + v * high, a + (u + 0.05) * step) for u, v in shape], size, thick, base)
        tube.strip(part, material, [(z, a + 0.05 * step - 0.002), (z, a + 1.05 * step)], size, thick, base)


def rotation(axis, degrees):
    a, (x, y, z) = math.radians(degrees), axis
    c, s, m = math.cos(a), math.sin(a), 1 - math.cos(a)
    r = np.eye(4)
    r[:3, :3] = [[c + x * x * m, x * y * m - z * s, x * z * m + y * s], [y * x * m + z * s, c + y * y * m, y * z * m - x * s], [z * x * m - y * s, z * y * m + x * s, c + z * z * m]]
    return r


def moved(x, y, z):
    m = np.eye(4)
    m[:3, 3] = x, y, z
    return m


def build():
    parts = []
    hand = Part("hand")
    parts.append(hand)
    seam = Part("seam", "hand")
    parts.append(seam)
    # ---- The hand. z runs from the wrist to the knuckles.
    palm = Tube([(-0.03, 0, 0, 0.108, 0.078), (0.05, -0.002, 0, 0.122, 0.080), (0.16, -0.006, 0.002, 0.152, 0.082), (0.3, -0.004, 0.002, 0.176, 0.076), (0.42, 0, 0, 0.186, 0.066), (0.5, 0, 0, 0.184, 0.055), (0.55, 0, 0, 0.17, 0.040)], 2.7)
    top = lambda s: 0.485 + 0.045 * (1 - (s + 0.12) ** 2) - 0.03 * max(0, s)  # follows the knuckles
    v = []
    zs = np.linspace(-0.03, 1, n(11, 8))
    around = n(32, 18)
    for t in zs:
        for i in range(around):
            a = 2 * math.pi * i / around
            s = math.sin(a)
            v.append(palm.at(-0.03 + (top(s) + 0.03) * (t + 0.03) / 1.03, a))
    f = grid(len(zs), around, close=True)
    hand.add(v, [*f, tuple((len(zs) - 1) * around + i for i in range(around))], UNDER)
    # Two layers on the back, the upper one with a point towards the wrist.
    palm.plate(hand, DARK, lambda s: 0.055 + 0.05 * abs(s) ** 1.5, lambda s: top(s * 0.95) - 0.028, lambda u: 1.28 + 0.12 * u, 0.012, 0.004, along=12, across=22, rim=GOLD, edge=0.008)
    palm.plate(hand, STEEL, lambda s: 0.105 + 0.10 * abs(s) ** 1.3, lambda s: 0.40 - 0.03 * s * s, lambda u: 0.62 + 0.24 * u, 0.010, 0.002, base=0.011, along=10, across=16, rim=GOLD, edge=0.007)
    # The heart of it, on the back and in the palm.
    core_z = 0.262
    for name, angle, base, scale in (("core", 0, 0.018, 1.0), ("core_palm", math.pi, 0.004, 1.12)):
        frame = frame_on(palm, core_z, angle, base)
        r = 0.058 * scale
        lathe(hand, GOLD, [(r * 1.36, -0.016), (r * 1.36, 0.008), (r * 1.28, 0.014), (r * 1.12, 0.0145), (r * 1.06, 0.010), (r * 1.06, 0.0)], frame, 40)
        lathe(hand, DARK, [(r * 1.07, 0.004), (r * 0.80, 0.004), (r * 0.78, 0.012), (r * 0.70, 0.013), (r * 0.66, 0.006), (r * 0.66, -0.002)], frame, 36)
        o, right, up, out = frame
        for k in range(12):  # vanes, like a repulsor's
            a = 2 * math.pi * k / 12
            d, e = right * math.cos(a) + up * math.sin(a), -right * math.sin(a) + up * math.cos(a)
            q = [(0.82, -0.05), (1.05, -0.075), (1.05, 0.075), (0.82, 0.05)]
            low = [o + (d * x + e * y) * r + out * 0.004 for x, y in q]
            high = [p + out * 0.0055 for p in low]
            hand.add([*low, *high], [(4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)], GOLD if k % 3 == 0 else STEEL)
        light = Part(name, "hand")
        lathe(light, name, [(r * 1.05, 0.0046), (r * 0.80, 0.0046)], frame, 36)
        lathe(light, name, [(r * 0.67, 0.002), (r * 0.6, 0.008), (r * 0.45, 0.0125), (r * 0.22, 0.0155), (0, 0.0165)], frame, 32)
        parts.append(light)
    # The palm's plates: under each finger, the ball of the little finger, and the wrist.
    for (x, z), _, _, w in FINGERS.values():
        a = math.pi - x / 0.186 * 1.02
        palm.plate(hand, DARK, 0.375 - abs(x) * 0.18, z - 0.055, w / 0.19, 0.006, 0.002, middle=a, along=4, across=6, rim=GOLD, edge=0.005)
    palm.plate(hand, STEEL, 0.05, 0.31, lambda u: 0.36 - 0.1 * u, 0.008, 0.003, middle=math.pi - 0.92, along=7, across=8, rim=GOLD, edge=0.006)

    # ---- The fingers
    for name, ((x, z), lean, lengths, r) in FINGERS.items():
        place = moved(x, 0.0, z) @ rotation((0, 1, 0), lean)
        rs = [r, r * 0.93, r * 0.86, r * 0.80]
        parent = "hand"
        for k, length in enumerate(lengths):
            joint = Part(f"joint_{name}_{k}", parent, place)
            parts.append(joint)
            joint_drum(joint, rs[k] * (1.06 if k == 0 else 0.98), rs[k] * (0.94 if k == 0 else 1.0))
            t = segment(joint, length, rs[k], rs[k + 1], ("main", "second", "tip")[k], tip=k == 2)
            if k == 0:
                at = length * 0.53
                parts.append(stone(name, joint, t, at, r * 0.49, 0.0095))
                flow = Part(f"flow_{name}_a", joint.name)
                t.strip(flow, f"flow_{name}", [(q, 0) for q in np.linspace(at - r * 0.74, length * 0.13 + 0.013, 4)], 0.0042, 0.0022, 0.0125, uv=(0, 0.22))
                parts.append(flow)
            parent, place = joint.name, moved(0, 0, length)
        # From the knuckle over the back of the hand to the core.
        a0, a1 = x / 0.186 * 1.10, x / 0.186 * 0.52
        bend = 0.405
        d = np.array([a0 * 0.186, z - core_z])
        d /= np.linalg.norm(d)
        end = (core_z + d[1] * 0.080, d[0] * 0.080 / 0.172)
        path = [(z - 0.052, a0), (bend + (z - 0.052 - bend) * 0.5, a0), (bend - 0.012, a0 * 0.8 + end[1] * 0.2), *([end] if True else [])]
        fine = []
        for p, q in zip(path[:-1], path[1:]):
            fine += [tuple(np.array(p) + (np.array(q) - np.array(p)) * k) for k in (0, 0.5)]
        fine.append(path[-1])
        palm.strip(hand, UNDER, fine, 0.0088, 0.0026, 0.0205, deep=0.011)
        flow = Part(f"flow_{name}_b", "hand")
        palm.strip(flow, f"flow_{name}", fine, 0.0046, 0.0024, 0.0224, uv=(0.3, 1.0))
        parts.append(flow)

    # ---- The thumb. Its nail looks to the side and a little to the back.
    base = moved(-0.092, 0.018, 0.105) @ rotation((0, 1, 0), -47) @ rotation((1, 0, 0), -12) @ rotation((0, 0, 1), -38)
    lengths, rs = (0.200, 0.150, 0.128), (0.062, 0.0535, 0.050, 0.046)
    parent, place = "hand", base
    for k, length in enumerate(lengths):
        joint = Part(f"joint_thumb_{k}", parent, place)
        parts.append(joint)
        if k:
            joint_drum(joint, rs[k] * 0.98, rs[k] * 1.0)
        if k == 0:
            t = Tube([(-0.06, 0.02, 0.012, 0.05, 0.05), (0.02, 0.006, 0.006, 0.070, 0.064), (0.09, 0, 0.002, 0.068, 0.062), (0.16, 0, 0, 0.056, 0.053), (0.205, 0, 0, 0.049, 0.047)], 2.4)
            t.body(joint, UNDER, np.linspace(-0.06, 0.203, n(8, 6)), 20)
            t.plate(joint, DARK, lambda s: 0.045 + 0.03 * abs(s), lambda s: 0.168 + 0.012 * (1 - abs(s)), lambda u: 1.45 - 0.1 * u, 0.0085, 0.003, along=7, across=12, rim=GOLD, edge=0.0055)
            t.plate(joint, STEEL, 0.03, 0.15, 0.9, 0.005, 0.002, middle=math.pi, along=5, across=7, edge=0.005)
            thumb_base = t
        else:
            t = segment(joint, length, rs[k], rs[k + 1], "main" if k == 1 else "tip", tip=k == 2)
        if k == 1:
            at = length * 0.54
            parts.append(stone("thumb", joint, t, at, 0.0245, 0.0095))
            flow = Part("flow_thumb_a", joint.name)
            t.strip(flow, "flow_thumb", [(q, 0) for q in np.linspace(at - 0.037, length * 0.13 + 0.013, 4)], 0.0042, 0.0022, 0.0125, uv=(0, 0.22))
            parts.append(flow)
        parent, place = joint.name, moved(0, 0, length)
    flow = Part("flow_thumb_c", "joint_thumb_0")
    thumb_base.strip(flow, "flow_thumb", [(z, 0.0) for z in np.linspace(0.166, 0.062, 5)], 0.0044, 0.0022, 0.0125, uv=(0.3, 0.62))
    parts.append(flow)
    path = [(0.226, -0.76), (0.238, -0.61), (0.249, -0.462)]
    palm.strip(hand, UNDER, path, 0.0088, 0.0026, 0.0205, deep=0.011)
    flow = Part("flow_thumb_b", "hand")
    palm.strip(flow, "flow_thumb", path, 0.0046, 0.0024, 0.0224, uv=(0.66, 1.0))
    parts.append(flow)

    # ---- The wrist and the cuff
    cuff = Tube([(-0.52, 0, 0.004, 0.192, 0.172), (-0.44, 0, 0.004, 0.186, 0.165), (-0.30, 0, 0.003, 0.166, 0.145), (-0.17, 0, 0.002, 0.143, 0.119), (-0.08, 0, 0, 0.125, 0.099), (0.0, 0, 0, 0.118, 0.088), (0.05, 0, 0, 0.122, 0.085)], 2.2)
    cuff.body(hand, UNDER, [-0.515, -0.44, -0.37, -0.30, -0.235, -0.17, -0.125, -0.08, -0.035, 0.01, 0.045], 34, caps=(False, False))
    for z in (-0.062, -0.034, -0.006, 0.022):  # the bending part: overlapping scales
        cuff.ring(hand, STEEL if z in (-0.034, 0.022) else DARK, z, 0.0175, 0.011, 40)
    cuff.ring(hand, GOLD, -0.092, 0.013, 0.019, 44)
    cuff.ring(hand, GOLD, -0.225, 0.008, 0.017, 44)
    # The band with the Greek key
    cuff.ring(hand, DARK, -0.158, 0.062, 0.011, 44)
    band = Tube([(z, x, y, a + 0.0, b + 0.0) for z, x, y, a, b in cuff.keys], 2.2)
    meander(band, hand, GOLD, -0.180, 0.044, 16 if SMALL else 20, 0.0031, 0.0026, 0.0108)
    # The long plates of the cuff
    for k in range(6):
        middle = k * math.pi / 3
        front = k == 0
        cuff.plate(hand, DARK if front or k % 2 == 0 else STEEL, lambda s: -0.478 + 0.018 * abs(s), lambda s: -0.238 - 0.012 * s * s, 0.475, 0.0135, 0.004, middle=middle, along=7, across=9, rim=GOLD, edge=0.0065)
    for k in range(6):
        cuff.strip(seam, "seam", [(z, math.pi / 6 + k * math.pi / 3) for z in np.linspace(-0.455, -0.255, 5)], 0.0034, 0.0045, 0.0)
    # Laurel on the front plate, like his wreath
    for side in (-1, 1):
        stem = [(-0.446 + 0.165 * q, side * (0.03 + 0.21 * math.sin(math.pi * (0.12 + 0.72 * q)))) for q in np.linspace(0, 1, n(9, 6))]
        cuff.strip(hand, GOLD, stem, 0.0016, 0.0022, 0.0172)
        count = 7
        for i in range(count):
            q = 0.08 + 0.86 * i / (count - 1)
            z, a = -0.446 + 0.165 * q, side * (0.03 + 0.21 * math.sin(math.pi * (0.12 + 0.72 * q)))
            for turn in (0.62, -0.62):
                heading = turn + side * 0.35 * (0.5 - q)
                size = 0.031 * (1 - 0.3 * q)
                rows = []
                for u, w, h in ((0, 0.05, 0.6), (0.3, 0.75, 1), (0.6, 0.8, 1.15), (0.85, 0.4, 1), (1, 0.03, 0.6)):
                    for s in (-1, 0, 1):
                        dz, dx = u * size, s * w * size * 0.26
                        zz, xx = z + dz * math.cos(heading) - dx * math.sin(heading), dz * math.sin(heading) + dx * math.cos(heading)
                        rows.append(cuff.at(zz, a + xx / 0.18, 0.0172 + 0.0042 * h * (1 if s == 0 else 0.25)))
                hand.add(rows, grid(5, 3), GOLD)
    cuff.ring(hand, GOLD, -0.498, 0.017, 0.022, 48)
    cuff.ring(seam, "seam", -0.4765, 0.0036, 0.0115, 44)
    # The open end: dark inside, with a ring of light
    inside = Tube([(-0.52, 0, 0.004, 0.186, 0.166), (-0.40, 0, 0.004, 0.150, 0.130)], 2.2)
    v = [inside.at(z, 2 * math.pi * i / 32, o) for z, o in ((-0.512, 0.006), (-0.505, -0.006), (-0.42, 0)) for i in range(32)]
    hand.add(v, [tuple(reversed(f)) for f in grid(3, 32, close=True)] + [tuple(64 + i for i in range(32))[::-1]], UNDER)
    v = [inside.at(-0.4995, 2 * math.pi * i / 32, o) for o in (-0.012, -0.024) for i in range(32)]
    seam.add(v, grid(2, 32, close=True), "seam")
    return parts


def material(name):
    if m := bpy.data.materials.get(name):
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    color, metal, rough = MATERIALS.get(name, ((0.1, 0.7, 1.0), 0.0, 0.2))
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Metallic"].default_value, shader.inputs["Roughness"].default_value = metal, rough
    return m


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    made, total = {}, 0
    for part in build():
        mesh = bpy.data.meshes.new(part.name)
        mesh.from_pydata([tuple(map(float, v)) for v in part.verts], [], part.faces)
        names = list(dict.fromkeys(part.mats))
        for name in names:
            mesh.materials.append(material(name))
        mesh.polygons.foreach_set("material_index", [names.index(m) for m in part.mats])
        layer = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            layer.data[loop.index].uv = part.uvs[loop.vertex_index]
        thing = bpy.data.objects.new(part.name, mesh)
        bpy.context.collection.objects.link(thing)
        bpy.context.view_layer.objects.active = thing
        bpy.ops.object.select_all(action="DESELECT")
        thing.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.remove_doubles(threshold=1e-6)
        bpy.ops.mesh.dissolve_degenerate(threshold=1e-6)
        bpy.ops.object.mode_set(mode="OBJECT")
        if part.name.startswith("gem_"):
            mesh.shade_flat()
        else:
            mesh.shade_smooth()
            mesh.set_sharp_from_angle(angle=math.radians(33))
        if part.parent:
            thing.parent = made[part.parent]
        from mathutils import Matrix
        thing.matrix_local = Matrix(part.matrix.tolist())
        made[part.name] = thing
        mesh.calc_loop_triangles()
        total += len(mesh.loop_triangles)
    print("triangles:", total)
    metal = [o for o in made.values() if o.name == "hand" or o.name.startswith("joint_")]
    if BAKE:
        shade(metal)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.export_scene.gltf(filepath=TARGET, export_format="GLB", export_yup=True, export_apply=True, export_image_format="JPEG", export_jpeg_quality=82, export_animations=False)


def shade(things):
    """Works out how much light reaches each place (ambient occlusion), which gives the plates their depth."""
    size = 512 if SMALL else 1024
    image = bpy.data.images.new("occlusion", size, size, is_data=True)
    bpy.ops.object.select_all(action="DESELECT")
    for thing in things:
        thing.select_set(True)
        bpy.context.view_layer.objects.active = thing
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=0.0015)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(margin=0.002)
    bpy.ops.object.mode_set(mode="OBJECT")
    names = {s.material.name for t in things for s in t.material_slots}
    group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
    group.interface.new_socket("Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    for name in names:
        tree = bpy.data.materials[name].node_tree
        picture = tree.nodes.new("ShaderNodeTexImage")
        picture.image = image
        tree.nodes.active = picture
    scene = bpy.context.scene
    scene.render.engine, scene.cycles.device, scene.cycles.samples = "CYCLES", "CPU", 48
    scene.world = bpy.data.worlds.new("w")
    scene.world.light_settings.distance = 0.09
    scene.render.bake.margin = 3
    for thing in bpy.context.scene.objects:  # the stones and lights cast no shade
        if thing not in things:
            thing.hide_render = True
    bpy.ops.object.bake(type="AO")
    for name in names:
        tree = bpy.data.materials[name].node_tree
        out = tree.nodes.new("ShaderNodeGroup")
        out.node_tree = group
        tree.links.new(tree.nodes.active.outputs["Color"], out.inputs["Occlusion"])
    image.pack()


main()
