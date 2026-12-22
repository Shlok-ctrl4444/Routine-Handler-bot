"""Shared proportions and curves. Working units: 1 unit = 41.9 mm, Z up, face towards -Y, chin at z=0."""
import numpy as np
FX0, FX1, FZ0, FZ1 = -2.7, 2.7, -.3, 6.1
EYE_X, EYE_Z, EYE_R, IRIS = 1.06, 3.23, .66, .285
EHW, EHU, EHL = .53, .235, .205        # eye opening: half width, up, down
MW = .98                                # mouth half width
def smooth(a, b, x):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def eye_up(s, d=0): s = np.clip(s, -1, 1); return (EHU + d) * (1 - np.abs(s) ** 2.3) ** .75 + .045 * s
def eye_lo(s, d=0): s = np.clip(s, -1, 1); return -(EHL + d) * (1 - np.abs(s) ** 2.3) ** .8 + .045 * s
_b = lambda s, p: 1 - np.abs(s) ** p
def open_up(s): return 1.52 - .13 * _b(s, 2)
def open_lo(s): return 1.52 - .47 * _b(s, 2.1)
def lip_up(s): return 1.53 + .085 * _b(s, 2) + .045 * np.exp(-((np.abs(s) - .2) / .13) ** 2)
def lip_lo(s): return 1.51 - .76 * _b(s, 2.3) ** .95
def mid(s): return (open_up(s) + open_lo(s)) / 2

def ell(P, c, r):
    q = (P - np.array(c)) / np.array(r); k = np.linalg.norm(q, axis=-1)
    k2 = np.linalg.norm(q / np.array(r), axis=-1) + 1e-9
    return k * (k - 1) / k2
def cap(P, a, b, ra, rb):
    a, b = np.array(a, float), np.array(b, float); ab = b - a
    t = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
    return np.linalg.norm(P - a - t[..., None] * ab, axis=-1) - (ra + (rb - ra) * t)
def smin(a, b, k):
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1); return b + (a - b) * h - k * h * (1 - h)
def head_sdf(P, nose=True):
    P = np.asarray(P, float)
    Q = P.copy(); Q[..., 0] = np.abs(Q[..., 0])
    d = ell(Q, (0, .35, 4.1), (2.22, 2.5, 2.5))
    d = smin(d, ell(Q, (0, -.38, 2.45), (2.08, 1.72, 1.9)), .5)
    d = smin(d, ell(Q, (0, -.72, 1.3), (1.55, 1.2, 1.2)), .5)       # muzzle/jaw
    d = smin(d, ell(Q, (0, -1.45, .5), (.62, .52, .47)), .45)          # chin
    d = smin(d, ell(Q, (1.12, -1.42, 2.02), (.66, .55, .55)), .4)      # smiling cheek
    d = smin(d, ell(Q, (.8, -1.62, 3.95), (.85, .34, .26)), .4)        # brow
    if nose:
        d = smin(d, cap(Q, (0, -1.93, 3.45), (0, -2.42, 2.3), .13, .24), .28)
        d = smin(d, ell(Q, (0, -2.47, 2.2), (.33, .33, .28)), .16)
        d = smin(d, ell(Q, (.32, -2.17, 2.06), (.18, .26, .19)), .12)
    return d
def ysurf(x, z, nose=True):
    x, z = np.broadcast_arrays(np.asarray(x, float), np.asarray(z, float)); y = np.full(x.shape, -4.5)
    for _ in range(90): y = np.minimum(y + head_sdf(np.stack([x, y, z], -1), nose) * .75, 2.)
    return y
