"""Painted textures for the avatar (numpy + PIL)."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from shape import *

def face_texture(path, S=2048):
    # front projection: x in [-2.7,2.7], z in [-0.3,6.1]
    W, H = S, S
    X, Z = np.meshgrid(np.linspace(FX0, FX1, W), np.linspace(FZ1, FZ0, H))
    base = np.array([222, 163, 128], float)
    img = np.ones((H, W, 3)) * base
    def blend(mask, col, a=1.0):
        m = (np.clip(mask, 0, 1) * a)[..., None]
        img[:] = img * (1 - m) + np.array(col, float) * m
    g = lambda x, z, sx, sz: np.exp(-((X - x) / sx) ** 2 - ((Z - z) / sz) ** 2)
    ax = np.abs(X)
    ga = lambda x, z, sx, sz: np.exp(-((ax - x) / sx) ** 2 - ((Z - z) / sz) ** 2)
    blend(g(0, 4.7, 1.2, .7), (236, 182, 146), .55)
    blend(ga(1.35, 2.05, .62, .5), (221, 118, 98), .55)       # blush
    blend(g(0, 2.2, .34, .3), (224, 138, 110), .45)           # nose tip
    blend(g(0, 3.0, .12, .7), (240, 188, 154), .5)
    blend(ga(1.08, EYE_Z + .12, .66, .36), (176, 108, 84), .5)  # sockets
    blend(ga(1.0, EYE_Z - .42, .5, .14), (190, 124, 100), .35)
    blend(smooth(1.7, 2.2, ax), (176, 113, 86), .55)          # contour
    blend(smooth(.5, -.1, Z), (170, 108, 84), .6)
    blend(g(0, .66, .5, .09), (176, 108, 84), .45)            # under lip
    blend(g(0, 1.8, .5, .07), (166, 98, 76), .55)             # under nose
    # smile fold
    fx = .62 + .52 * smooth(2.15, 1.35, Z)
    blend(np.exp(-((ax - fx) / .05) ** 2) * smooth(2.2, 1.95, Z) * smooth(1.2, 1.5, Z), (165, 96, 74), .4)
    # nostrils
    blend(ga(.2, 1.88, .1, .05), (70, 30, 24), .95)
    # noise so that skin is not plastic
    rng = np.random.default_rng(1)
    n = gaussian_filter(rng.standard_normal((H, W)), 2.0); n /= n.std()
    n2 = gaussian_filter(rng.standard_normal((H // 4, W // 4)), 10); n2 /= n2.std()
    n2 = np.asarray(Image.fromarray(n2.astype('f4')).resize((W, H), 2))
    img += (n * 1.3 + n2 * 1.8)[..., None]
    # lips
    s = np.clip(X / MW, -1, 1)
    inside = (np.abs(X) < MW * 1.02) & (Z < lip_up(s)) & (Z > lip_lo(s))
    m = gaussian_filter(inside.astype(float), 3)
    lipc = np.where((Z > mid(s))[..., None], np.array([186, 88, 80.]), np.array([212, 110, 100.]))
    lipn = gaussian_filter1d(rng.standard_normal((1, W)), 3, axis=1); lipn = lipn / lipn.std()
    lipc = lipc + (lipn * 4)[..., None]
    img[:] = img * (1 - m[..., None]) + lipc * m[..., None]
    lo = np.exp(-((Z - (lip_lo(s) * .45 + open_lo(s) * .55)) / .07) ** 2) * (np.abs(X) < .5)
    blend(gaussian_filter(lo, 14), (240, 160, 146), .55)
    edge = np.minimum(np.abs(Z - open_up(s)), np.abs(Z - open_lo(s)))
    blend(np.exp(-(edge / .035) ** 2) * (np.abs(X) < MW * 1.03), (120, 44, 42), .7)
    blend(ga(MW + .02, 1.5, .07, .05), (110, 50, 42), .75)
    img = Image.fromarray(np.clip(img * np.array([.93, .86, .82]), 0, 255).astype('u1'))
    # brows and lash lines at 2x
    k = 2
    big = Image.new('L', (W * k, H * k), 0); d = ImageDraw.Draw(big)
    P = lambda x, z: ((x - FX0) / (FX1 - FX0) * W * k, (FZ1 - z) / (FZ1 - FZ0) * H * k)
    for sd in (-1, 1):
        for i in range(1150):
            t = rng.random() ** .95
            v = rng.random() * 2 - 1
            bx = .43 + 1.12 * t
            cz = 3.93 + .30 * np.sin(np.pi * min(t / .68, 1) * .5) - .24 * max(t - .62, 0) ** 1.35 / .3
            th = .125 * (1 - t ** 3) * .98 * (0.75 + .25 * min(t / .15, 1)) + .004
            z = cz + v * th
            L = .2 * (1 - .35 * t)
            ang = np.radians(72 - 85 * min(t * 1.5, 1) - 18 * v * (t > .1)) 
            pts = [P(sd * (bx + L * q * np.cos(ang - q * .35)), z + L * q * np.sin(ang - q * .35)) for q in (0, .35, .7, 1)]
            d.line(pts, fill=int(150 + 90 * rng.random()), width=int(rng.integers(4, 7)))
    big = big.resize((W, H), Image.LANCZOS)
    soft = np.asarray(big.filter(ImageFilter.GaussianBlur(7)), float) / 255 * .45
    A = np.clip(np.asarray(big, float) / 255 * .92 + soft, 0, .95)[..., None]
    out = np.asarray(img, float) * (1 - A) + np.array([38, 25, 21.]) * A
    # lid line
    for sd in (-1, 1):
        ex = (X * sd - EYE_X) / EHW
        si = np.clip(ex, -1, 1)
        up, lo = eye_up(si), eye_lo(si)
        dz = (Z - EYE_Z)
        on = (np.abs(ex) < 1.08)
        a = np.exp(-(np.maximum(dz - up, 0) / .045) ** 2) * on * (dz > (up + lo) / 2)
        b = np.exp(-(np.maximum(lo - dz, 0) / .02) ** 2) * on * (dz <= (up + lo) / 2) * .55
        cr = np.exp(-((dz - up - .13) / .022) ** 2) * (np.abs(ex) < 1.0) * .5
        for mm, col in ((cr, (120, 66, 50)), (b, (96, 52, 44)), (a, (24, 14, 13))):
            mm = gaussian_filter(mm, 1.5)[..., None]
            out = out * (1 - mm) + np.array(col, float) * mm
    # scalp beneath the hair: dark
    Image.fromarray(np.clip(out, 0, 255).astype('u1')).save(path, quality=93)

def iris_texture(path, S=512):
    # front projection of the eyeball, [-1,1] is the full ball
    y, x = np.mgrid[1:-1:S * 1j, -1:1:S * 1j]
    r = np.hypot(x, y); th = np.arctan2(y, x)
    R = IRIS / EYE_R
    rng = np.random.default_rng(3)
    img = np.ones((S, S, 3)) * np.array([240, 234, 230.])
    v = np.clip((r - .45) / .5, 0, 1)[..., None]
    img = img * (1 - v * .35) + np.array([214, 150, 136.]) * v * .35
    f = gaussian_filter1d(rng.standard_normal(720), 2, mode='wrap'); f /= f.std()
    fib = f[((th + np.pi) / (2 * np.pi) * 719).astype(int)]
    q = np.clip(r / R, 0, 1)
    c = np.array([74, 38, 20.]) * (1 - q[..., None]) + np.array([112, 62, 34.]) * q[..., None]
    c = c + fib[..., None] * np.array([18, 11, 7.]) + (np.clip(-y / R, 0, 1) * 46)[..., None] * np.array([1, .62, .36])
    c *= (1 - .75 * smooth(.8, 1.0, q))[..., None]
    c *= smooth(.40, .47, q)[..., None]; c += 8
    m = smooth(R * 1.05, R * .97, r)[..., None]
    img = img * (1 - m) + c * m
    Image.fromarray(np.clip(img, 0, 255).astype('u1')).save(path)

def hair_textures(cpath, npath, W=512, H=1024):
    rng = np.random.default_rng(5)
    def streak(sig, wob):
        a = gaussian_filter(rng.standard_normal((H, W)), (wob, sig), mode='wrap'); return a / a.std()
    n = streak(1.0, 130) * .6 + streak(3, 160) * .7 + streak(9, 220) * .6
    n /= n.std()
    t = np.clip(.5 + n * .24, 0, 1)[..., None]
    col = np.array([12, 9, 9.]) * (1 - t) + np.array([74, 57, 48.]) * t
    Image.fromarray(np.clip(col, 0, 255).astype('u1')).save(cpath, quality=92)
    dx = (np.roll(n, -1, 1) - np.roll(n, 1, 1)) * .6
    v = np.dstack([-dx, np.zeros_like(dx), np.ones_like(dx)]); v /= np.linalg.norm(v, axis=2, keepdims=True)
    Image.fromarray(((v * .5 + .5) * 255).astype('u1')).save(npath, quality=93)

def grid_texture(path, S=256):
    a = np.zeros((S, S)); a[:, :3] = a[:3, :] = 1; a[:, -2:] = a[-2:, :] = 1
    a = np.clip(a * .9 + gaussian_filter(a, 5, mode='wrap') * .55, 0, 1)
    Image.fromarray((a[..., None] * np.array([90, 200, 255.])).astype('u1')).save(path)

def beam_texture(path):
    y = np.linspace(1, 0, 256)[:, None]; x = np.linspace(0, 1, 256)[None]
    a = (1 - y) ** 0 * (y ** 2.2)  # bright at the bottom row
    a = np.flipud(a) if False else a
    a = a * (.72 + .28 * np.cos(x * 2 * np.pi * 24) ** 8)
    im = np.zeros((256, 256, 4)); im[..., :3] = (120, 215, 255); im[..., 3] = a * 120
    Image.fromarray(im.astype('u1')).save(path)
