"""Builds the avatar in Blender (bpy) and exports avatar.glb + avatar.blend.
Usage: python build.py OUT_DIR"""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, bpy, bmesh
from scipy.spatial import Delaunay, cKDTree
from scipy.interpolate import CubicSpline
import textures as T
from shape import *

OUT = os.path.abspath(sys.argv[1]); TEX = os.path.join(OUT, 'textures'); os.makedirs(TEX, exist_ok=True)
SCALE = .0419; Z0 = -6.0                 # metres per unit; base underside sits at the origin
rng = np.random.default_rng(11)
bpy.ops.wm.read_factory_settings(use_empty=True)

# ---------------------------------------------------------------- textures and materials
tp = lambda n: os.path.join(TEX, n)
if not os.path.exists(tp('beam.png')) or '--tex' in sys.argv:
    T.face_texture(tp('face.jpg')); T.iris_texture(tp('iris.png'))
    T.hair_textures(tp('hair.jpg'), tp('hair_n.jpg')); T.grid_texture(tp('grid.png')); T.beam_texture(tp('beam.png'))

def lin(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c] + [1]
def mat(name, color='ffffff', metal=0., rough=.5, tex=None, nrm=None, emit=None, power=0., etex=None, alpha=1., atex=False, coat=0., two=False):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = next(n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'); I = b.inputs
    I['Base Color'].default_value = lin(color); I['Metallic'].default_value = metal; I['Roughness'].default_value = rough
    I['Alpha'].default_value = alpha; I['Coat Weight'].default_value = coat; I['Coat Roughness'].default_value = .06
    def img(f, data=False):
        n = nt.nodes.new('ShaderNodeTexImage'); n.image = bpy.data.images.load(tp(f), check_existing=True)
        if data: n.image.colorspace_settings.name = 'Non-Color'
        return n
    if tex:
        n = img(tex); nt.links.new(n.outputs[0], I['Base Color'])
        if atex: nt.links.new(n.outputs[1], I['Alpha'])
    if nrm:
        k = nt.nodes.new('ShaderNodeNormalMap'); nt.links.new(img(nrm, True).outputs[0], k.inputs['Color']); nt.links.new(k.outputs[0], I['Normal'])
    if emit: I['Emission Color'].default_value = lin(emit); I['Emission Strength'].default_value = power
    if etex: nt.links.new(img(etex).outputs[0], I['Emission Color']); I['Emission Strength'].default_value = power
    if alpha < 1 or atex: m.surface_render_method = 'BLENDED'
    m.use_backface_culling = not two
    return m
M = dict(
    skin=mat('skin', tex='face.jpg', rough=.48), eye=mat('eye', tex='iris.png', rough=.12, coat=1),
    lash=mat('lash', '120c0b', rough=.7, two=True), teeth=mat('teeth', 'f6f1e9', rough=.22), gum=mat('mouth_inside', '6b2322', rough=.6, two=True),
    tongue=mat('tongue', 'b8544f', rough=.45),
    hair=mat('hair', tex='hair.jpg', nrm='hair_n.jpg', rough=.44, two=True),
    frame=mat('glasses_frame', 'dd8582', rough=.14, alpha=.68, coat=1), lens=mat('glasses_lens', '10141c', rough=.03, alpha=.05), stud=mat('glasses_stud', 'e8c9c6', 1., .25),
    silver=mat('armour_silver', 'a3a7b2', .5, .38, etex='grid.png', power=.45), trim=mat('armour_trim', 'a9adb8', .6, .42),
    dark=mat('armour_dark', '23262d', .7, .42), shell=mat('headphone_silver', 'b8bbc8', .6, .3), pad=mat('headphone_pad', '1f2229', .1, .7),
    lilac=mat('headphone_lilac', 'b79be6', .5, .25), base=mat('base_metal', '50545d', .85, .33), base2=mat('base_dark', '1a1d23', .6, .45),
    beam=mat('beam', tex='beam.png', atex=True, rough=1, two=True))
GLOW = {}
def glow(name, col='38d6ff', power=2.0):
    GLOW[name] = mat(name, '0a2a36', 0, .4, emit=col, power=power); return GLOW[name]

# ---------------------------------------------------------------- mesh helpers
def rot(ax, deg):
    a = math.radians(deg); c, s = math.cos(a), math.sin(a)
    return np.array({'x': [[1, 0, 0], [0, c, -s], [0, s, c]], 'y': [[c, 0, s], [0, 1, 0], [-s, 0, c]], 'z': [[c, -s, 0], [s, c, 0], [0, 0, 1]]}[ax], float)
class Part:
    def __init__(s, V, F, mat, uv=None, bevel=0, solid=0, flat=35, seg=1): s.V, s.F, s.mat, s.uv, s.bevel, s.solid, s.flat, s.seg = np.asarray(V, float), F, mat, uv, bevel, solid, flat, seg
    def mir(s):
        q = s.V * np.array([-1, 1, 1]); return Part(q, [f[::-1] for f in s.F], s.mat, s.uv, s.bevel, s.solid, s.flat, s.seg)
    def swap(s, m): s.mat = m; return s
def both(p): return [p, p.mir()]
def grid_faces(nu, nv, cu=False, cv=False):
    F = []
    for i in range(nu if cu else nu - 1):
        for j in range(nv if cv else nv - 1):
            a, b = i * nv + j, ((i + 1) % nu) * nv + j; c, d = ((i + 1) % nu) * nv + (j + 1) % nv, i * nv + (j + 1) % nv
            F.append([a, b, c, d])
    return F
def sheet(f, nu, nv, mat, **k):
    U, W = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv), indexing='ij')
    return Part(f(U.ravel(), W.ravel()), grid_faces(nu, nv), mat, **k)
def spline(pts, n, closed=False):
    P = np.array(pts, float)
    if closed: P = np.vstack([P, P[:1]])
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]
    cs = CubicSpline(d / d[-1], P, bc_type='periodic' if closed else 'natural')
    return cs(np.linspace(0, 1, n, endpoint=not closed))
def sweep(path, prof, mat, closed=False, up=(0, 0, 1), scale=None, uvscale=(1, 1), **k):
    """prof: (m,2) closed outline as (side, up) coordinates. scale: (n,2) per-ring."""
    P = np.asarray(path, float); n = len(P); prof = np.asarray(prof, float); m = len(prof)
    tan = (np.roll(P, -1, 0) - np.roll(P, 1, 0)) if closed else np.gradient(P, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-9
    U = np.broadcast_to(np.asarray(up, float), P.shape)
    side = np.cross(tan, U); side /= np.linalg.norm(side, axis=1, keepdims=True) + 1e-9
    upv = np.cross(side, tan)
    sc = np.ones((n, 2)) if scale is None else np.asarray(scale)
    V = (P[:, None] + side[:, None] * (prof[None, :, 0:1] * sc[:, None, 0:1]) + upv[:, None] * (prof[None, :, 1:2] * sc[:, None, 1:2])).reshape(-1, 3)
    F = grid_faces(n, m, closed, True)
    if not closed: F += [list(range(m))[::-1], [(n - 1) * m + i for i in range(m)]]
    return Part(V, F, mat, **k)
circ = lambda m, a=1, b=None: np.stack([a * np.cos(np.linspace(0, 2 * np.pi, m, False)), (b or a) * np.sin(np.linspace(0, 2 * np.pi, m, False))], 1)
box2 = lambda a, b: np.array([[-a, -b], [a, -b], [a, b], [-a, b]], float)
def revolve(prof, mat, n=96, c=(0, 0, 0), R=None, closed=True, sx=1, **k):
    """prof (r,z) polyline turned about Z, then rotated by R and moved to c."""
    p = np.array(prof, float); a = np.linspace(0, 2 * np.pi, n, False)
    V = np.stack([np.outer(np.cos(a), p[:, 0]) * sx, np.outer(np.sin(a), p[:, 0]), np.tile(p[:, 1], (n, 1))], -1).reshape(-1, 3)
    if R is not None: V = V @ R.T
    return Part(V + np.array(c), grid_faces(n, len(p), True, closed), mat, **k)
def rbox(c, size, mat, R=None, bevel=.04, **k):
    V = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float) * np.array(size) / 2
    if R is not None: V = V @ R.T
    return Part(V + np.array(c), [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]], mat, bevel=bevel, **k)
def prism(poly, y, depth, mat, **k):
    """Extrudes an outline drawn in the front view (x,z); y may be a function of (x,z)."""
    p = np.array(poly, float); f = y if callable(y) else (lambda x, z: np.full(len(x), float(y)))
    yy = f(p[:, 0], p[:, 1]); n = len(p)
    V = np.vstack([np.c_[p[:, 0], yy, p[:, 1]], np.c_[p[:, 0], yy + depth, p[:, 1]]])
    return Part(V, [list(range(n)), list(range(n, 2 * n))[::-1]] + [[i, i + n, (i + 1) % n + n, (i + 1) % n] for i in range(n)], mat, **k)

root = bpy.data.objects.new('avatar', None); bust = bpy.data.objects.new('bust', None); head_grp = bpy.data.objects.new('head_group', None)
for o in (root, bust, head_grp): bpy.context.collection.objects.link(o)
def world(P): return (np.asarray(P, float) - np.array([0, 0, Z0])) * SCALE
bust.parent = root; head_grp.parent = bust
HEADPIV = np.array([0, .3, 0.]); head_grp.location = world(HEADPIV)

def emit(name, parts, parent, pivot=None, recalc=True):
    """Finishes each part (thickness, bevel, normals) and joins them into one named object."""
    pivot = np.array([0, 0, Z0]) if pivot is None else np.array(pivot, float)
    objs = []
    for i, p in enumerate(parts):
        me = bpy.data.meshes.new(name); me.from_pydata(((p.V - pivot) * SCALE).tolist(), [], [list(map(int, f)) for f in p.F])
        uv = me.uv_layers.new(name='UVMap')
        idx = np.zeros(len(me.loops), int); me.loops.foreach_get('vertex_index', idx)
        U = p.uv if p.uv is not None else np.c_[p.V[:, 0] / .36 + .5, p.V[:, 2] / .36]
        uv.data.foreach_set('uv', np.asarray(U, float)[idx].astype('f4').ravel())
        if recalc:
            bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.recalc_face_normals(bm, faces=bm.faces); bm.to_mesh(me); bm.free()
        me.materials.append(p.mat)
        o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
        bpy.context.view_layer.objects.active = o; bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
        if p.solid: q = o.modifiers.new('s', 'SOLIDIFY'); q.thickness = p.solid * SCALE; q.offset = -1; q.use_even_offset = True
        if p.bevel:
            q = o.modifiers.new('b', 'BEVEL'); q.width = p.bevel * SCALE; q.segments = p.seg; q.limit_method = 'ANGLE'; q.angle_limit = math.radians(38); q.harden_normals = False
        for q in list(o.modifiers): bpy.ops.object.modifier_apply(modifier=q.name)
        o.data.shade_smooth(); o.data.set_sharp_from_angle(angle=math.radians(p.flat)); objs.append(o)
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    if len(objs) > 1: bpy.ops.object.join()
    o = objs[0]; o.name = name; o.data.name = name
    o.parent = parent
    base = np.array(parent.get('pivot', [0, 0, Z0])); o.location = (pivot - base) * SCALE
    return o
for g, p in ((root, [0, 0, Z0]), (bust, [0, 0, Z0]), (head_grp, HEADPIV)): g['pivot'] = [float(v) for v in p]

# ================================================================ HEAD
C = np.array([0, 0, 2.9])
def to_dir(p):
    th = np.linalg.norm(p, axis=1); k = np.where(th < 1e-6, 1, np.sin(th) / np.maximum(th, 1e-9))
    return np.c_[p[:, 0] * k, -np.cos(th), p[:, 1] * k]
def to_par(P):
    d = P - C; d = d / np.linalg.norm(d, axis=1, keepdims=True); th = np.arccos(np.clip(-d[:, 1], -1, 1)); s = np.maximum(np.hypot(d[:, 0], d[:, 2]), 1e-9)
    return np.c_[d[:, 0], d[:, 2]] * (th / s)[:, None]
def front(xz): xz = np.asarray(xz); return np.c_[xz[:, 0], ysurf(xz[:, 0], xz[:, 1]), xz[:, 1]]

def ring(up, lo, n):                      # closed loop, denser towards the corners
    s = -np.cos(np.linspace(0, np.pi, n)); return np.r_[np.c_[s, up(s)], np.c_[s[1:-1][::-1], lo(s[1:-1][::-1])]]
pts, tag, tval = [], [], []               # tag: 0 skin, 1 mouth, 2/3 eye
EN = 21; MN = 31
eye_d = [-.03, 0, .035, .08, .14, .21, .3]
for e, sd in ((2, -1), (3, 1)):
    for d in eye_d:
        r = ring(lambda s: eye_up(s, d), lambda s: eye_lo(s, d), EN)
        r = np.c_[sd * (EYE_X + r[:, 0] * (EHW + d)), EYE_Z + r[:, 1]]
        pts.append(r); tag += [e] * len(r); tval += [d] * len(r)
lipt = [-.12, 0, .12, .28, .46, .64, .82, 1, 1.16, 1.4]
for t in lipt:
    ex = max(t - 1, 0); w = MW * (1 + .03 * min(max(t, 0), 1)) + ex * .5 + min(t, 0) * .1
    r = ring(lambda s: open_up(s) + t * (lip_up(s) - open_up(s)) + ex * .1, lambda s: open_lo(s) + t * (lip_lo(s) - open_lo(s)) - ex * .1, MN)
    pts.append(np.c_[r[:, 0] * w, r[:, 1]]); tag += [1] * len(r); tval += [t] * len(r)
RP = np.vstack(pts); tag = np.array(tag); tval = np.array(tval)
par = to_par(front(RP)); nring = len(par)
# loops that bound the holes, in parameter space
def loop(i0, n): return par[i0:i0 + n]
ne, nm = 2 * EN - 2, 2 * MN - 2
holes = [loop(0, ne), loop(ne * len(eye_d), ne), loop(2 * ne * len(eye_d), nm)]
outer = [loop(ne * (len(eye_d) - 1), ne), loop(ne * (2 * len(eye_d) - 1), ne), loop(2 * ne * len(eye_d) + nm * (len(lipt) - 1), nm)]
from matplotlib.path import Path
fill = []
def hexgrid(h, r):
    n = int(r / h) + 2; i, j = np.meshgrid(np.arange(-n, n + 1), np.arange(-n, n + 1)); p = np.c_[(i.ravel() + .5 * (j.ravel() % 2)) * h, j.ravel() * h * .866]
    return p[np.linalg.norm(p, axis=1) < r]
R1, R2, R3 = .62, 1.15, 2.5
for h, a, b in ((.030, 0, R1), (.052, R1, R2), (.11, R2, R3)):
    g = hexgrid(h, b); r = np.linalg.norm(g, axis=1); fill.append(np.c_[g[r >= a], np.full((r >= a).sum(), h)])
fill = np.vstack(fill); F2 = fill[:, :2]
ok = cKDTree(par).query(F2)[0] > fill[:, 2] * .62
for l in outer: ok &= ~Path(l).contains_points(F2)
F2 = F2[ok]; par = np.vstack([par, F2]); tag = np.r_[tag, np.zeros(len(F2), int)]; tval = np.r_[tval, np.full(len(F2), 9.)]
tri = Delaunay(par).simplices; cen = par[tri].mean(1); keep = np.ones(len(tri), bool)
for l in holes: keep &= ~Path(l).contains_points(cen)
tri = tri[keep]
a, b, c = par[tri[:, 0]], par[tri[:, 1]], par[tri[:, 2]]
area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
tri = tri[np.abs(area) > 1e-8]; area = area[np.abs(area) > 1e-8]; tri[area < 0] = tri[area < 0][:, ::-1]
D = to_dir(par); r = np.full(len(D), 4.6)
for _ in range(110): r -= head_sdf(C + D * r[:, None]) * .7
HV = C + D * r[:, None]
# lips
is_m = tag == 1; t = tval
lower = HV[:, 2] < mid(np.clip(HV[:, 0] / MW, -1, 1))
taper = np.sqrt(np.clip(1 - (np.abs(HV[:, 0]) / (MW * 1.04)) ** 4, 0, 1))
prof = np.where(is_m & (t >= 0) & (t <= 1), np.sin(np.pi * np.clip(.25 + .75 * t, 0, 1)) ** .8, 0)
HV[:, 1] -= is_m * prof * taper * np.where(lower, .17, .12)
HV[is_m & (t < 0), 1] += .13
HV[is_m & (t == 0), 1] += .02
# eyelids hug the eyeball
def eyeball_c(sd): return np.array([sd * (EYE_X + .03), float(ysurf(EYE_X, EYE_Z)) + .13 + EYE_R, EYE_Z])
def lid_y(x, z, sd):
    c = eyeball_c(sd); q = EYE_R ** 2 - (x - c[0]) ** 2 - (z - c[2]) ** 2; return c[1] - np.sqrt(np.maximum(q, .0004))
for e, sd in ((2, -1), (3, 1)):
    k = tag == e; ly = lid_y(HV[k, 0], HV[k, 2], sd); d = tval[k]
    off = np.select([d < 0, d == 0], [.0, -.06], -.085)
    w = smooth(.31, .1, d); HV[k, 1] = HV[k, 1] * (1 - w) + (ly + off) * w
    crease = np.exp(-((d - .14) / .05) ** 2) * (HV[k, 2] > EYE_Z + .08); HV[k, 1] += .03 * crease
# smile folds
f = np.abs(HV[:, 0]) - (.62 + .52 * smooth(2.15, 1.35, HV[:, 2])); HV[:, 1] += .035 * np.exp(-(f / .07) ** 2) * smooth(2.2, 1.9, HV[:, 2]) * smooth(1.2, 1.5, HV[:, 2]) * (tag == 0) * (HV[:, 1] < -1)

def morph(P, name, kind='skin'):
    """Returns the moved positions of points for a blend shape; every head part uses the same field."""
    P = np.array(P, float); x, y, z = P.T; ax = np.abs(x); m = mid(np.clip(x / MW, -1, 1))
    soft = .02 + .55 * smooth(.6, 1.35, ax); low = smooth(-soft, soft, m - z)
    G = lambda cx, cz, sx, sz: np.exp(-((ax - cx) / sx) ** 2 - ((z - cz) / sz) ** 2) * (y < -.6)
    s = np.clip(x / MW, -1, 1)
    if name == 'jawOpen':
        w = {'jaw': 1., 'upper': 0.}.get(kind, low * smooth(1.0, -.9, y) * smooth(2.1, 1.35, ax * .75 + .2 * z))
        h = np.array([.45, 2.35]); a = np.radians(15) * w; dy, dz = y - h[0], z - h[1]
        P[:, 1] = h[0] + dy * np.cos(a) - dz * np.sin(a) * 1.0; P[:, 2] = h[1] + dy * np.sin(a) + dz * np.cos(a)
        if kind == 'skin': P[:, 0] *= 1 - .07 * G(MW, 1.5, .4, .5)
    elif kind in ('jaw', 'upper') and name not in ('mouthClose',): pass
    elif name == 'mouthClose':
        gap = np.maximum(open_up(s) - open_lo(s), 0)
        if kind == 'jaw': P[:, 1] += .06; P[:, 2] -= .05
        elif kind == 'skin':
            near = np.exp(-(ax / 1.15) ** 4) * (y < -.9)
            P[:, 2] += near * (low * gap * .74 * smooth(.35, 1.0, z) - (1 - low) * gap * .27 * smooth(2.0, 1.65, z))
    elif name == 'mouthFunnel':
        g = np.exp(-(ax / 1.5) ** 4 - ((z - 1.3) / .62) ** 4) * (y < -.6)
        P[:, 0] *= 1 - .42 * g; P[:, 1] -= .22 * g * (1 - .5 * np.clip(ax, 0, 1)); P[:, 2] += (-.18 * smooth(.3, .9, ax) + .06 * (1 - low) - .10 * low) * g
    elif name == 'mouthSmile':
        g = G(MW, 1.5, .5, .5); P[:, 0] += np.sign(x) * .10 * g; P[:, 2] += .13 * g; P[:, 2] += .06 * G(1.15, 2.2, .5, .4)
    elif name == 'browInnerUp':
        P[:, 2] += .2 * np.exp(-((z - 4.0) / .42) ** 2) * smooth(2.0, 1.0, ax) * (y < -.6)
    elif name.startswith('eyeBlink'):
        sd = -1 if name.endswith('Right') else 1        # her left is +X on screen
        e = np.clip((x * sd - EYE_X) / EHW, -1.0, 1.0); zu, zl = EYE_Z + eye_up(e), EYE_Z + eye_lo(e)
        over = np.maximum(np.abs((x * sd - EYE_X) / EHW) - 1, 0) * EHW
        midl = EYE_Z + .045 * e; d = np.where(z > midl, z - zu, zl - z)
        near = (y < -.8) * (x * sd > 0)
        w = np.where(z > midl, smooth(.46, .0, d), 0) * smooth(.3, 0, over) * near
        nz = z - w * (zu - zl) * .9
        wl = np.where(z <= midl, smooth(.25, 0, d), 0) * smooth(.3, 0, over) * near
        nz = nz + wl * (zu - zl) * .08
        ly = lid_y(x, nz, sd) - .085 - (.02 if kind == 'lash' else 0); hug = np.maximum(w, 0) * smooth(.4, .12, d)
        if kind == 'lash': P[:, 1] += (lid_y(x, nz, sd) - lid_y(x, z, sd)) * w
        else: P[:, 1] = np.where(w > 0, np.minimum(y * (1 - hug) + ly * hug, np.maximum(ly, y - .4)), y)
        P[:, 2] = nz
    return P
SHAPES = ['jawOpen', 'mouthClose', 'mouthFunnel', 'mouthSmile', 'browInnerUp', 'eyeBlinkLeft', 'eyeBlinkRight']

# hair tint on the scalp is done by the hair cap; the head only needs the front projection
uvf = lambda P: np.c_[(P[:, 0] - FX0) / (FX1 - FX0), (P[:, 2] - FZ0) / (FZ1 - FZ0)]
tc = HV[tri].mean(1); scalp = ((tc[:, 2] > 5.85) & (tc[:, 1] > -1.75)) | (tc[:, 1] > .35) | ((tc[:, 2] > 4.6) & (tc[:, 1] > -.7))
uvh = uvf(HV) * 1.0
chunks = [(HV, tri[~scalp].tolist(), M['skin'], uvh, 'skin')]
used = np.unique(tri[scalp]); rem = np.full(len(HV), -1); rem[used] = np.arange(len(used))
chunks.append((HV[used], rem[tri[scalp]].tolist(), M['hair'], HV[used][:, :2] * .3, 'upper'))
# upper and lower teeth, mouth lining, tongue
ym = float(ysurf(0, 1.35)); arc = lambda x: ym + .10 + .52 * np.abs(x) ** 2.1
def tooth(cx, w, zt, zb, flare):
    n, k = 7, 7; u, v = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, k), indexing='ij'); u, v = u.ravel(), v.ravel()
    sq = lambda q: np.sign(q) * np.abs(q) ** .8
    xx = cx + sq(u) * w / 2 * (1 - .10 * (v < 0) * -v * flare); zz = (zt + zb) / 2 + sq(v) * (zt - zb) / 2 + .025 * flare * (np.abs(u) ** 3) * (v < 0)
    bulge = .055 * np.sqrt(np.clip(1 - np.abs(u) ** 5, 0, 1)) * np.sqrt(np.clip(1 - np.abs(v) ** 6, 0, 1))
    return np.c_[xx, arc(xx) - bulge, zz], grid_faces(n, k)
def row(ws, top, bot, kind, fl):
    x = 0.
    for i, w in enumerate(ws):
        for sd in (-1, 1):
            V, F = tooth(sd * (x + w / 2), w * .985, top, bot(x + w / 2, i), fl); chunks.append((V, F if True else F, M['teeth'], uvf(V) * 0, kind))
        x += w
row([.235, .185, .185, .165, .15, .13], 1.62, lambda x, i: 1.135 + .17 * x * x + (.03 if i == 1 else 0), 'upper', 1)
chunks_n = len(chunks); row([.15, .155, .165, .16, .15], .98, lambda x, i: 1.17 + .1 * x * x, 'jaw', -1)
for c in chunks[chunks_n:]: c[0][:, 1] += .12
def blob(c, r, mat, kind, n=20, cut=None):
    u, v = np.meshgrid(np.linspace(0, 2 * np.pi, n), np.linspace(0, np.pi, n // 2 + 2), indexing='ij'); u, v = u.ravel(), v.ravel()
    V = np.c_[np.cos(u) * np.sin(v), np.sin(u) * np.sin(v), np.cos(v)]
    if cut is not None: V[:, 1] = np.maximum(V[:, 1], cut)
    V = V * np.array(r) + np.array(c); chunks.append((V, grid_faces(n, n // 2 + 2), mat, V[:, :2] * 0, kind))
blob((0, ym + .98, 1.30), (.60, .72, .17), M['tongue'], 'jaw'); chunks[-1][0][:, 2] -= .22
# lining: a bag open to the front; its lower half travels with the jaw
u, v = np.meshgrid(np.linspace(0, 2 * np.pi, 28), np.linspace(0, 1, 9), indexing='ij'); u, v = u.ravel(), v.ravel()
rr = np.sqrt(1 - v ** 2 * .999); V = np.c_[np.cos(u) * rr * 1.08, ym + .24 + v * 1.3 + .42 * np.cos(u) ** 2 * (1 - v), 1.25 + np.sin(u) * rr * .60]
chunks.append((V, grid_faces(28, 9), M['gum'], V[:, :2] * 0, 'lining'))
# lashes: tapered curved blades and a dark lid edge
def lash(sd, s, up, L, lean):
    f = eye_up if up else eye_lo; x = sd * (EYE_X + s * EHW); z = EYE_Z + float(f(s, .004)); y = lid_y(np.array([x]), np.array([z]), sd)[0] - .075
    q = np.linspace(0, 1, 5); dz = 1 if up else -1
    P = np.c_[x + sd * lean * L * q, y - L * (.95 * q - .25 * q ** 2), z + dz * L * (.12 * q + .75 * q ** 2)]
    w = (.017 if up else .009) * (1 - q ** 1.4) + .0015
    V = np.vstack([np.c_[P[:, 0] - w, P[:, 1:]], np.c_[P[:, 0] + w, P[:, 1:]]])
    return V, [[i, i + 1, i + 6, i + 5] for i in range(4)]
for sd in (-1, 1):
    for s in np.linspace(-.86, .97, 30):
        q = (s + 1) / 2; V, F = lash(sd, s, True, .10 + .13 * q ** 1.3 + .04 * rng.random(), -.25 + 1.0 * q + .3 * (rng.random() - .5)); chunks.append((V, F, M['lash'], V[:, :2] * 0, 'lash'))
    for s in np.linspace(-.6, .9, 16):
        V, F = lash(sd, s, False, .055 + .03 * (s + 1) / 2, .5 * s); chunks.append((V, F, M['lash'], V[:, :2] * 0, 'lashlow'))
    s = -np.cos(np.linspace(.12, np.pi, 34)); x = sd * (EYE_X + s * EHW * 1.01); th = .028 + .034 * (s + 1) / 2
    z0, z1 = EYE_Z + eye_up(s, -.012), EYE_Z + eye_up(s, -.012) + th
    V = np.vstack([np.c_[x, lid_y(x, z0, sd) - .078, z0], np.c_[x, lid_y(x, z1, sd) - .098, z1]]); chunks.append((V, [[i, i + 1, i + 35, i + 34] for i in range(33)], M['lash'], V[:, :2] * 0, 'lash'))

AV = np.vstack([c[0] for c in chunks]); AF, mi, off = [], [], 0; mats = []
for V, F, m, uv, kind in chunks:
    if m not in mats: mats.append(m)
    AF += [[int(q) + off for q in f] for f in F]; mi += [mats.index(m)] * len(F); off += len(V)
me = bpy.data.meshes.new('head'); me.from_pydata(((AV - HEADPIV) * SCALE).tolist(), [], AF)
for m in mats: me.materials.append(m)
me.polygons.foreach_set('material_index', mi)
AU = np.vstack([c[3] for c in chunks]); idx = np.zeros(len(me.loops), int); me.loops.foreach_get('vertex_index', idx)
me.uv_layers.new(name='UVMap').data.foreach_set('uv', AU[idx].astype('f4').ravel()); me.shade_smooth()
# orient teeth outward
bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table(); bm.normal_update()
flip = [f for f in bm.faces if mats[f.material_index] in (M['teeth'],) and f.normal.y > 0]
bmesh.ops.reverse_faces(bm, faces=flip); bm.to_mesh(me); bm.free()
head = bpy.data.objects.new('head', me); bpy.context.collection.objects.link(head); head.parent = head_grp
head.shape_key_add(name='Basis')
for sh in SHAPES:
    Q = []
    for V, F, m, uv, kind in chunks:
        if kind == 'lining': 
            W = V.copy()
            if sh == 'jawOpen': k = smooth(1.35, 1.1, V[:, 2])[:, None]; W = V * (1 - k) + morph(V, sh, 'jaw') * k
            if sh == 'mouthFunnel': W[:, 0] *= .72
            Q.append(W)
        elif kind == 'lashlow': Q.append(V if sh.startswith('eyeBlink') else morph(V, sh))
        else: Q.append(morph(V, sh, kind))
    kb = head.shape_key_add(name=sh); kb.slider_min = 0; kb.data.foreach_set('co', ((np.vstack(Q) - HEADPIV) * SCALE).astype('f4').ravel())

# eyes: own pivots so they can look around
for nm, sd in (('eye_L', 1), ('eye_R', -1)):
    c = eyeball_c(sd); n = 28; u, v = np.meshgrid(np.linspace(0, 2 * np.pi, n), np.linspace(0, np.pi, 18), indexing='ij'); u, v = u.ravel(), v.ravel()
    q = np.c_[np.cos(u) * np.sin(v), -np.cos(v), np.sin(u) * np.sin(v)]
    e = emit(nm, [Part(c + q * EYE_R, grid_faces(n, 18), M['eye'], uv=np.c_[q[:, 0] * .5 + .5, q[:, 2] * .5 + .5], flat=180)], head_grp, pivot=c)

# ================================================================ HAIR
Gd = np.array([
 [(-.07,-1.86,5.98),(.62,-1.92,5.72),(1.25,-1.78,5.25),(1.82,-1.35,4.62),(2.32,-.6,3.95),(2.85,.6,3.0),(3.4,.75,1.9),(3.6,.2,.9),(3.0,-.35,-.55)],
 [(-.07,-1.0,6.72),(.95,-1.12,6.62),(1.85,-.9,6.0),(2.55,-.42,5.05),(2.95,.2,3.9),(3.35,.85,2.7),(3.8,.95,1.55),(3.95,.65,.45),(3.3,.3,-.8)],
 [(-.07,.3,6.95),(1.1,.45,6.75),(2.0,.75,6.0),(2.5,1.15,4.9),(2.7,1.5,3.8),(2.95,1.75,2.6),(3.2,1.85,1.5),(3.3,1.75,.4),(3.0,1.45,-.75)],
 [(-.07,1.75,6.45),(.7,2.35,5.8),(1.15,2.75,4.9),(1.3,2.95,3.9),(1.35,3.0,2.9),(1.4,2.95,1.9),(1.45,2.85,1.0),(1.4,2.65,.1),(1.2,2.25,-.75)],
 [(-.03,2.0,6.2),(-.02,2.6,5.6),(.0,2.95,4.7),(.0,3.1,3.8),(.0,3.12,2.9),(.0,3.05,1.9),(.0,2.95,1.0),(.0,2.75,.1),(.0,2.3,-.7)]], float)
gcs = CubicSpline(np.array([0, .25, .55, .85, 1.]), Gd, axis=0, bc_type='natural')
CUP = np.array([2.5, -.12, 2.55])
def guide(a, n=26):
    P = gcs(np.clip(a, 0, 1)); d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]; return CubicSpline(d / d[-1], P)(np.linspace(0, 1, n))
def pushout(P, gap, cup=True):
    gap = np.broadcast_to(gap, len(P))
    for _ in range(4):
        e = .02; d = head_sdf(P, False); g = np.stack([head_sdf(P + np.eye(3)[i] * e, False) - d for i in range(3)], -1); g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
        P = P + g * np.maximum(gap - d, 0)[:, None]
    if cup:                                 # stay behind the headphone cups
        q = (P - CUP) / np.array([.75, 1, 1.12]); k = (np.linalg.norm(q, axis=1) < 1.12); P[k, 1] += (np.sqrt(np.maximum(1.12 ** 2 - q[k, 0] ** 2 - q[k, 2] ** 2, 0)) - q[k, 1]) * .9
        for j in range(3): P[1:-1] = P[1:-1] * .5 + (P[2:] + P[:-2]) * .25
    return P
hairparts = []
def clump(a, inset, w, th, amp, ph, sd, length=1., lift=0., n=24, m=6, wv=2.3, spread=0.):
    P = guide(a, n); t = np.linspace(0, 1, n); P = P[0] + (P - P[0]) if length == 1 else CubicSpline(t, P)(t * length)
    cen = np.array([0, .75, 0]); fall = smooth(.35, .8, t)[:, None]
    hor = (P - cen) * np.array([1, 1, 0]); P = P - hor * inset * fall
    P = pushout(P, -.08 + (.18 + lift) * smooth(0, .10, np.linspace(0, 1, n)), cup=a < .5)
    N = (P - np.array([0, .4, 3.4])); N[:, 2] *= 1 - smooth(.3, .6, t); N /= np.linalg.norm(N, axis=1, keepdims=True)
    tan = np.gradient(P, axis=0); tan /= np.linalg.norm(tan, axis=1, keepdims=True); S = np.cross(tan, N)
    g = smooth(.36, .8, t); k = 2 * np.pi * wv * t + ph
    P = P + S * (amp * g * np.sin(k) * 1.25)[:, None] + N * (amp * .75 * g * np.cos(k * .93 + .5))[:, None] + S * (spread * t ** 2)[:, None]
    ww = w * np.clip(np.minimum((t + .05) / .22, 1), 0, 1) ** .6 * (1 - .15 * np.sin(k)) * np.clip((1.01 - t) / .30, 0, 1) ** .6
    prof = circ(m); sc = np.c_[ww / 2, np.minimum(ww * .4, th)]
    uo = rng.random(); L = 1.3
    p = sweep(P, prof, M['hair'], up=N, scale=sc, flat=180)
    uu = np.tile(np.abs(np.linspace(-1, 1, m, False)) * w * .55 + uo, n); p.uv = np.c_[uu, np.repeat(t * L + uo, m)]
    if sd < 0: p = p.mir()
    hairparts.append(p)
for sd in (-1, 1):
    N1 = 30
    for i in range(N1):                      # outer layer
        a = (i + .5 * rng.random()) / (N1 - .5); clump(a, .02 * rng.random(), .80 + .35 * rng.random(), .13, .21 + .07 * rng.random(), a * 5 + rng.random() * .9, sd, lift=.10 + .1 * rng.random(), length=.93 + .07 * rng.random())
    for i in range(16):                      # under layer
        a = i / 15; clump(a, .0, 1.1, .1, .2, a * 6 + .5 + rng.random(), sd, lift=.03, length=.94, m=5, n=22)
    for i in range(12):                      # inner volume beside the neck
        a = rng.random() * .95; clump(a, .16 + .24 * rng.random(), .95 + .3 * rng.random(), .12, .2, a * 5 + 1.5 * rng.random(), sd, length=.88 + .12 * rng.random(), m=5, n=22)
    for i in range(22):                      # flyaways
        a = rng.random(); clump(a, -.03 - .05 * rng.random(), .06, .03, .2, rng.random() * 6.3, sd, lift=.22 + .1 * rng.random(), length=.9 + .1 * rng.random(), m=4, spread=.25 * (rng.random() - .3))
    for q in ([(.03,-1.95,5.85),(.5,-2.22,5.35),(.95,-2.2,4.85),(1.42,-1.98,4.4),(1.8,-1.6,4.1)], [(.02,-1.95,5.8),(.36,-2.26,5.3),(.72,-2.3,4.9),(1.05,-2.2,4.62)], [(.05,-1.95,5.9),(.7,-2.15,5.4),(1.3,-1.95,4.85),(1.75,-1.6,4.3),(2.0,-1.2,3.75)]):
        for r_ in range(2):                  # loose strands on the forehead
            P = spline(np.array(q) + rng.normal(0, .035, 3), 16); P = pushout(P, .06, False); t = np.linspace(0, 1, 16)
            N = P - np.array([0, .4, 3.4]); w = .055 * (1 - t) ** .7 + .006; p = sweep(P, circ(4), M['hair'], up=N / np.linalg.norm(N, axis=1, keepdims=True), scale=np.c_[w, w * .5], flat=180); p.uv = np.c_[np.tile([.1, .2, .3, .2], 16), np.repeat(t, 4)]
            hairparts.append(p if sd > 0 else p.mir())
    A, TT = np.linspace(0, 1, 22), 25; S = np.stack([pushout(guide(a, 30)[:TT], .07, cup=a < .5) for a in A]).reshape(-1, 3)
    if sd < 0: S = S * np.array([-1, 1, 1])
    hairparts.append(Part(S, grid_faces(22, TT), M['hair'], uv=np.c_[np.repeat(A * 5, TT), np.tile(np.linspace(0, 1.1, TT), 22)], flat=180))
emit('hair', hairparts, head_grp, pivot=HEADPIV)

# ================================================================ GLASSES
def gy(x, z): return -2.50 + .085 * np.abs(x) ** 2.3 + .10 * (z - 2.9) * -.3
lens2 = [(.33, 3.32), (.75, 3.62), (1.35, 3.66), (1.90, 3.52), (2.04, 3.15), (1.90, 2.62), (1.55, 2.2), (1.08, 2.08), (.62, 2.28), (.37, 2.75)]
lp = spline(lens2, 56, True); lp3 = np.c_[lp[:, 0], gy(lp[:, 0], lp[:, 1]), lp[:, 1]]
rrect = lambda a, b, e=4, m=10: np.stack([np.sign(np.cos(k)) * np.abs(np.cos(k)) ** (2 / e) * a for k in np.linspace(0, 2 * np.pi, m, False)] + [np.sign(np.sin(k)) * np.abs(np.sin(k)) ** (2 / e) * b for k in np.linspace(0, 2 * np.pi, m, False)]).reshape(2, -1).T
rimw = np.where(lp[:, 1] > 3.3, 1.25, .95)
fr = both(sweep(lp3, rrect(.050, .066), M['frame'], True, up=(0, 1, 0), scale=np.c_[rimw, np.ones(56)], flat=180))
bx = np.linspace(-.42, .42, 15); fr.append(sweep(np.c_[bx, gy(bx, 3.2) - .02, 3.2 + .16 * (1 - (bx / .42) ** 2)], rrect(.075, .075), M['frame'], up=(0, 1, 0), flat=180))
tem = spline([(2.0, float(gy(2.0, 3.4)), 3.45), (2.27, float(gy(2.0, 3.4)) + .1, 3.45), (2.42, -1.35, 3.42), (2.45, -.6, 3.36), (2.42, .3, 3.2)], 24)
fr += both(sweep(tem, rrect(.05, .12), M['frame'], flat=180))
nose = spline([(.36, -2.5, 2.95), (.33, -2.36, 2.78), (.36, -2.32, 2.55)], 8); fr += both(sweep(nose, circ(8, .05, .09), M['frame'], flat=180))
for zz in (3.49, 3.41): fr += both(revolve([(.0, 0), (.035, 0), (.035, .03), (0, .035)], M['stud'], 12, (2.03, float(gy(2.03, 3.4)) - .07, zz), rot('x', 90)))
n = len(lp); LV = np.vstack([lp3, [[1.18, float(gy(1.18, 2.9)) - .05, 2.9]]]); lens = both(Part(LV, [[i, (i + 1) % n, n] for i in range(n)], M['lens'], flat=180))
emit('glasses', fr, head_grp, pivot=HEADPIV); emit('glasses_lenses', lens, head_grp, pivot=HEADPIV)

# ================================================================ HEADPHONES  (local +Z = out of the ear)
Rcup = rot('z', -38) @ rot('y', 90)        # cups toe forward so the lights face the viewer
def cup(prof, mat, d=0., n=44, **k): return revolve(prof, mat, n, CUP + Rcup @ np.array([0, 0, d]), Rcup, **k)
sq = lambda p, kx=.92: p
hp = both(cup([(.55, -.28), (.80, -.32), (.95, -.22), (1.0, -.05), (.97, .1), (.55, .1)], M['pad'], flat=60)) 
hp += both(cup([(0, .08), (1.03, .08), (1.06, .16), (1.0, .32), (.88, .42), (.80, .43), (.78, .38), (0, .38)], M['shell'], flat=40, closed=False))
hp += both(cup([(.0, .40), (.62, .40), (.60, .52), (.50, .56), (.43, .54), (.41, .47), (0, .47)], M['lilac'], closed=False, flat=40))
hp += both(cup([(0, .475), (.30, .475), (.27, .50), (0, .505)], M['pad'], closed=False))
for i in range(9):
    a = i / 9 * 2 * np.pi; hp += both(cup([(.985, -.1 + .0), (1.012, -.1), (1.012, -.07), (.985, -.07)], M['dark'])) if i == 0 else []
arm = spline([CUP + (.22, -.12, .85), CUP + (.26, -.32, 1.2), CUP + (.18, -.58, 1.6), CUP + (-.02, -.84, 2.02)], 20)
aw = np.linspace(1, .62, 20); aw[-2:] = [.52, .3]
hp += both(sweep(arm, rrect(.10, .2), M['shell'], up=(-.62, .78, 0), scale=np.c_[np.ones(20), aw], flat=60))
hp += both(revolve([(0, -.02), (.28, -.02), (.28, .12), (.22, .16), (0, .16)], M['shell'], 24, CUP + (.22, -.10, .85), Rcup, closed=False))
emit('headphone_shell', hp, head_grp, pivot=HEADPIV)
for nm, sd in (('glow_headphone_L', 1), ('glow_headphone_R', -1)):
    g = glow(nm, power=1.5); o = [cup([(.66, .385), (.755, .385), (.745, .44), (.67, .44)], g), cup([(.335, .475), (.385, .475), (.38, .51), (.34, .51)], g)]
    off = Rcup @ np.array([0, 0, 1.]); o.append(sweep(arm[6:17] + off * .095, rrect(.035, .05), g, up=(-.62, .78, 0), flat=180))
    emit(nm, o if sd > 0 else [p.mir() for p in o], head_grp, pivot=HEADPIV)

# ================================================================ BODY
arm_parts, dk = [], []
def chest_y(x, z):                          # front surface of the torso
    q = np.clip(1 - (np.abs(x) / 3.5) ** 2.4, 0, 1); return -1.95 * np.sqrt(q) * (1 - .10 * np.clip(-2.4 - z, 0, 3) ** 1.6) - .1
zb = lambda x: -4.12 + 1.35 * (np.abs(x) / 2.9) ** 2.1
def zt(x): x = np.abs(x); return np.where(x < .55, -3.05, np.where(x < 1.0, -3.05 + (x - .55) / .45 * .75, -2.30 + (x - 1.0) * .22))
def plate(x0, x1, sgn=-1, top=zt):
    def f(u, v):
        x = x0 + (x1 - x0) * u; a, b = zb(x), top(x); z = b + (a - b) * v; y = chest_y(x, z); y = y + .55 * v ** 6
        return np.c_[x, y if sgn < 0 else -y * .8 + .25, z]
    return f
for a, b in ((.018, 1.72), (1.76, 2.55)):
    arm_parts += both(sheet(plate(a, b), 18, 9, M['silver'], solid=.13, bevel=.025))
    arm_parts += both(sheet(plate(a, b, 1, lambda x: -1.6 - .12 * np.abs(x)), 14, 8, M['silver'], solid=.13, bevel=.025))
arm_parts += both(sheet(lambda u, v: np.c_[2.60 + .05 * np.sin(np.pi * u), -.95 + u * 1.75, (-1.95 - .8 * v)], 10, 6, M['silver'], solid=.1, bevel=.02))
# closed underside and core
def core(u, v):
    a = 2 * np.pi * u; x = 2.53 * np.sign(np.cos(a)) * np.abs(np.cos(a)) ** .8 * (1 - .0 * v); z0 = -1.5 - .1 * np.abs(x); z1 = zb(x) + .10
    s = np.sin(a); y = np.where(s < 0, 1.62, 1.45) * np.sign(s) * np.abs(s) ** .8 * (1 - .28 * v ** 3); return np.c_[x, y, z0 + (z1 - z0) * v]
cs = sheet(core, 61, 10, M['dark'], flat=50); n = 10
cs.V = np.vstack([cs.V, [[0, 0, -1.4], [0, 0, -4.0]]]); q = len(cs.V); cs.F += [[i * n, (i + 1) * n, q - 2] for i in range(60)] + [[i * n + 9, (i + 1) * n + 9, q - 1] for i in range(60)]; dk.append(cs)
# shoulders deck under the collar
dk.append(revolve([(.0, -1.0), (1.2, -1.15), (2.0, -1.62), (2.75, -1.9), (2.85, -2.2), (0, -2.2)], M['dark'], 48, sx=1.03, closed=False, flat=50)); dk[-1].V[:, 1] *= .60
# neck
dk.append(revolve([(.0, .22), (.74, .22), (.86, .1), (.86, -.05), (.92, -.12), (.92, -.32), (.87, -.38), (.93, -.5), (1.0, -.9), (1.12, -1.35), (0, -1.35)], M['dark'], 48, (0, .15, 0), closed=False, flat=40))
fy = lambda x, z: -np.sqrt(np.maximum(1.02 ** 2 - x ** 2, .05)) + .12 - .55 * np.clip(-.35 - z, 0, 3) ** 1.15
dk.append(prism([(-.52, -.62), (.52, -.62), (.40, -1.35), (.30, -2.0), (-.30, -2.0), (-.40, -1.35)], lambda x, z: fy(x * 0, z) - .08, .5, M['dark'], bevel=.05))
for zz, w in ((-.95, .30), (-1.42, .27), (-1.8, .22)): dk.append(rbox((0, float(fy(0, zz)) - .13, zz), (w * 2, .16, .32), M['trim' if zz == -1.42 else 'dark'], rot('x', -24), .05).swap(M['dark']))
dk.append(prism([(-.62, -2.2), (.62, -2.2), (.50, -2.72), (.36, -3.12), (-.36, -3.12), (-.50, -2.72)], lambda x, z: chest_y(x, z) - .02, .6, M['dark'], bevel=.05))
dk.append(rbox((0, -2.08, -2.45), (.22, .1, .16), M['dark'], None, .03))
# stand-up collar, open at the front
def collar(u, v, dr=0.):
    a = np.radians(32 + 148 * u); pr = CubicSpline([0, .3, .62, 1], [[1.28, .62], [1.24, -.1], [1.45, -.85], [2.35, -1.42]])(v)
    r = pr[:, 0] + dr; z = pr[:, 1] - .62 * (1 - v) * smooth(.45, 1., u) * .4 - .55 * (1 - smooth(0, .12, u)) * (1 - v)
    return np.c_[np.sin(a) * r * (1 + .12 * v), -np.cos(a) * r * (1 - .28 * v) + .16, z]
arm_parts += both(sheet(collar, 28, 12, M['silver'], solid=.12, bevel=.03))
# V struts from collar to sternum
vs = np.array([(.74, -.98, .12), (.78, -1.08, -.42), (.74, -1.36, -1.05), (.54, -1.80, -1.72), (.42, -2.02, -2.1)]); st = spline(vs, 16)
arm_parts += both(sweep(st, box2(.13, .10), M['trim'], up=(0, -1, .5), bevel=.04, scale=np.c_[np.linspace(.8, 1.05, 16), np.ones(16)]))
# clavicle bars: hook by the sternum, then out to the shoulder
bar = np.array([(.40, -2.72), (.58, -2.82), (.80, -2.62), (.98, -2.30), (1.55, -2.10), (2.45, -1.92), (2.78, -1.62), (2.70, -1.42), (2.30, -1.62), (1.45, -1.80), (.72, -1.92), (.46, -2.12), (.62, -2.40)])
def prism_dense(poly, *a, **k):
    P = np.array(poly, float); out = []
    for i in range(len(P)):
        q = P[(i + 1) % len(P)]; m = max(1, int(np.linalg.norm(q - P[i]) / .25)); out += [P[i] + (q - P[i]) * j / m for j in range(m)]
    return prism(out, *a, **k)
by = lambda x, z: chest_y(x, np.maximum(z, -2.4)) - .20
arm_parts += both(prism_dense(bar, by, .34, M['trim'], bevel=.05))
# straps over the shoulder
strap = spline([(2.42, -1.62, -1.72), (2.36, -1.32, -1.22), (2.30, -.6, -.98), (2.3, .3, -1.0), (2.36, 1.05, -1.3), (2.45, 1.4, -1.9)], 16)
arm_parts += both(sweep(strap, box2(.30, .075), M['trim'], up=(.25, 0, 1), bevel=.03))
# shoulder joint, arm stub
J = np.array([2.98, -1.12, -2.38]); Rj = rot('z', 16) @ rot('x', 90)
dk += both(revolve([(0, -.8), (.52, -.8), (.52, .02), (.46, .1), (.36, .12), (0, .12)], M['dark'], 40, J, Rj, closed=False, flat=40))
dk += both(revolve([(0, .1), (.17, .1), (.15, .17), (0, .18)], M['trim'], 28, J, Rj, closed=False, flat=40))
stub = spline([(2.3, 0, -2.0), (3.2, 0, -2.25), (4.0, 0, -2.72)], 8); dk += both(sweep(stub, rrect(.92, .60, 4, 20), M['dark'], up=(0, 0, 1), scale=np.c_[np.linspace(1.0, .85, 8), np.linspace(1.05, .8, 8)], bevel=.05, flat=40))
dk += both(rbox((3.62, -.86, -2.72), (.42, .1, .2), M['trim'], rot('y', 28), .03).swap(M['dark']))
# pauldrons
def paul(u, v):
    a = np.radians(-100 + 200 * u); b = v * np.radians(97)
    x = np.sin(b) * np.cos(a) * (1.62 - .1 * np.cos(2 * a)); y = np.sin(b) * np.sin(a) * 1.32; z = np.cos(b) * 1.02
    p = np.c_[x, y, z] @ rot('y', 30).T; return p + np.array([3.22, .05, -2.12])
pl = sheet(paul, 30, 14, M['silver'], solid=.12, bevel=.03); arm_parts += both(pl)
rim = np.array([paul(np.array([u]), np.array([1.]))[0] for u in np.linspace(0, 1, 40)]); arm_parts += both(sweep(rim, rrect(.07, .07), M['trim'], up=(.5, 0, .86), flat=180))
emit('armour', arm_parts, bust); emit('armour_core', dk, bust)

gc = glow('glow_collar', power=1.5); cl = []
a = np.radians(np.linspace(-34, 34, 20)); cl.append(sweep(np.c_[np.sin(a) * .95, -np.cos(a) * .95 + .13, -.30 + .30 * (np.abs(a) / a.max()) ** 2.5 * .55], rrect(.035, .035), gc, up=(0, -1, 0), flat=180))
cl += both(rbox((.66, -.70, -.02), (.12, .07, .08), gc, rot('z', 40), .02)); cl += both(rbox((.42, -1.13, -1.02), (.09, .10, .12), gc, rot('y', 25), .02))
edge = collar(np.full(14, .055), np.linspace(.12, .80, 14), .035); cl += both(sweep(edge, rrect(.055, .03), gc, up=(.4, -1, .1), flat=180))
emit('glow_collar', cl, bust)
for nm, sd in (('glow_chest_L', 1), ('glow_chest_R', -1)):
    p = prism([(.80, -2.32), (.98, -2.06), (1.36, -1.96), (1.28, -2.12), (1.06, -2.2)][:0] or [(.76, -2.28), (1.22, -2.13), (1.32, -1.92), (.90, -2.02)], lambda x, z: by(x, z) - .035, .1, glow(nm), bevel=.015); emit(nm, [p if sd > 0 else p.mir()], bust)
for nm, sd in (('glow_shoulder_L', 1), ('glow_shoulder_R', -1)):
    p = revolve([(.215, .1), (.315, .1), (.30, .17), (.23, .17)], glow(nm), 40, J, Rj); emit(nm, [p if sd > 0 else p.mir()], bust)

# ================================================================ BASE
b = [revolve([(0, -6.), (3.75, -6.), (3.92, -5.9), (3.97, -5.72), (3.93, -5.70), (3.93, -5.58), (3.97, -5.56), (3.95, -5.38), (3.62, -5.12), (3.50, -5.10), (3.46, -5.16), (3.32, -5.16)], M['base'], 72, closed=False, flat=28),
     revolve([(3.34, -5.17), (2.78, -5.17), (2.74, -5.12), (2.25, -5.12), (2.22, -5.15), (2.19, -5.12), (.8, -5.12), (.72, -5.04), (0, -5.04)], M['base2'], 64, closed=False, flat=28),
     revolve([(0, -5.1), (.62, -5.1), (.55, -4.9), (.55, -4.1), (.8, -3.85), (0, -3.85)], M['base2'], 48, closed=False, flat=40)]
emit('base_body', b, root)
emit('glow_base_inner', [revolve([(2.84, -5.17), (3.26, -5.17), (3.22, -5.10), (2.88, -5.10)], glow('glow_base_inner'), 80)], root)
emit('glow_base_outer', [revolve([(3.90, -5.69), (3.965, -5.69), (3.965, -5.59), (3.90, -5.59)], glow('glow_base_outer'), 80)], root)
n = 96; an = np.linspace(0, 2 * np.pi, n + 1); emit('beam', [Part(np.vstack([np.c_[3.05 * np.cos(an), 3.05 * np.sin(an), np.full(n + 1, z)] for z in (-5.08, -3.5)]), [[i, i + 1, i + n + 2, i + n + 1] for i in range(n)], M['beam'], uv=np.vstack([np.c_[an / (2 * np.pi), np.full(n + 1, z)] for z in (0., 1.)]), flat=180)], root, recalc=False)

# ================================================================ EXPORT
for g in (root, bust, head_grp): del g['pivot']
bpy.ops.object.select_all(action='DESELECT')
tot = 0
for o in bpy.data.objects:
    if o.type == 'MESH':
        o.data.calc_loop_triangles(); tot += len(o.data.loop_triangles); print(f'{o.name:22s}{len(o.data.loop_triangles):7d} tris')
print('TOTAL', tot)
bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, 'avatar.blend'), compress=True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, 'avatar.glb'), export_format='GLB', export_yup=True, export_morph=True, export_morph_normal=True, export_tangents=False, export_image_format='AUTO', export_extras=False)
print('GLB MB', os.path.getsize(os.path.join(OUT, 'avatar.glb')) / 1e6)
