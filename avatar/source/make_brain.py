"""Makes avatar/brain.glb, APPOLO's body, from published brain anatomy. Only needed to change the model.

    pip install numpy scipy nibabel scikit-image trimesh fast-simplification
    python -I avatar/source/make_brain.py <folder> avatar/brain.glb

<folder> holds these files from the nilearn package, nilearn/datasets/data/ (see avatar/brain-LICENSE.txt):
    fsaverage5/{pial,sulc}_{left,right}.gii.gz    the folded surface of each half of the cerebrum
    mni_icbm152_{gm,wm}_tal_nlin_sym_09a_converted.nii.gz    a volume, for the cerebellum and the brainstem

Colours carry data for the shader in frontend/src/avatar/brain.ts, not colours:
    surface: red = depth in the folds (1 is deepest), green = part (0 cerebrum, 0.5 cerebellum, 1 brainstem), blue = how sharp the crest is
    fibres:  red = its own random number, green = how far along it, blue = 1
"""
import json
import struct
import sys
from pathlib import Path

import fast_simplification
import nibabel as nib
import numpy as np
import scipy.ndimage as nd
import trimesh
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree
from skimage import measure

ORIGIN = np.array([-98.0, -134, -72])  # of the volume, in mm
LONG = 0.42  # from front to back in the scene
folder, target = Path(sys.argv[1]), Path(sys.argv[2])


def halves():
    for side in ("left", "right"):
        points, faces = (np.asarray(a.data) for a in nib.load(folder / f"pial_{side}.gii.gz").darrays)
        yield points.astype(float), faces, np.asarray(nib.load(folder / f"sulc_{side}.gii.gz").darrays[0].data)


def largest(mask):
    parts, _ = nd.label(mask)
    size = np.bincount(parts.ravel())
    size[0] = 0
    return parts == size.argmax()


def surface(mask, smooth, faces):
    v, f, _, _ = measure.marching_cubes(np.pad(nd.gaussian_filter(mask.astype(float), smooth), 1), 0.5)
    v, f = fast_simplification.simplify((v - 1 + ORIGIN).astype(np.float32), f.astype(np.int32), target_count=faces)
    mesh = trimesh.Trimesh(v, f)
    trimesh.repair.fix_normals(mesh)
    return np.asarray(mesh.vertices), np.asarray(mesh.faces)


def below(cerebrum):
    """The cerebellum and the brainstem: what is outside the cerebrum's surface and under it."""
    gm, wm = (np.asarray(nib.load(folder / f"mni_icbm152_{k}_tal_nlin_sym_09a_converted.nii.gz").dataobj) / 255.0 for k in ("gm", "wm"))
    x, y, z = np.meshgrid(*(np.arange(n) + o for n, o in zip(gm.shape, ORIGIN)), indexing="ij")
    box = (z < -2) & (y < 0) & (y > -105) & (abs(x) < 62)
    points = np.stack([x[box], y[box], z[box]], 1)
    surface_points = np.concatenate([p for p, _, _ in cerebrum])
    normals = np.concatenate([trimesh.Trimesh(p, f, process=False).vertex_normals for p, f, _ in cerebrum])
    far, at = cKDTree(surface_points).query(points)
    outside = np.zeros(gm.shape, bool)
    outside[box] = (np.einsum("ij,ij->i", points - surface_points[at], normals[at]) > 0.5) | (far > 14)
    whole = largest(nd.binary_opening(outside & (gm + wm > 0.5) & (z < np.where(y < -40, -9 - 0.12 * (-40 - y), -6)), iterations=2))
    stem = largest(nd.binary_opening(whole & (abs(x) < 17) & (y > -46) & (y > -44 + np.clip(-z - 45, 0, 40) * 0.12), iterations=2))
    cerebellum = largest(nd.binary_opening(whole & ~nd.binary_dilation(stem), iterations=2))
    return surface(cerebellum, 1.0, 9000), surface(stem, 1.3, 2200)


def even(values, low=3, high=97):
    a, b = np.percentile(values, [low, high])
    return np.clip((values - a) / (b - a), 0, 1)


cerebrum = list(halves())
cerebellum, stem = below(cerebrum)
position, normal, colour, index, count = [], [], [], [], 0
for n, (points, faces, *depth) in enumerate([*cerebrum, cerebellum, stem]):
    mesh = trimesh.Trimesh(points, faces, process=False)
    around = csr_matrix((np.ones(len(mesh.edges_unique) * 2), np.concatenate([mesh.edges_unique, mesh.edges_unique[:, ::-1]]).T), (len(points),) * 2)
    middle = around @ points / np.asarray(around.sum(1))
    crest = np.einsum("ij,ij->i", points - middle, mesh.vertex_normals)
    crest = 0.5 * crest + 0.5 * (around @ crest) / np.asarray(around.sum(1)).ravel()
    data = np.stack([even(depth[0]) if depth else 1 - even(crest), np.full(len(points), [0, 0, 0.5, 1][n]), even(crest)], 1)
    position.append(points), normal.append(mesh.vertex_normals), colour.append(data), index.append(faces + count)
    count += len(points)

# Fibres: shortest ways over the crests of the folds between far-apart places.
random = np.random.default_rng(7)
lines, line_normals, line_data = [], [], []
for points, faces, depth in cerebrum:
    mesh = trimesh.Trimesh(points, faces, process=False)
    a, b = mesh.edges_unique.T
    cost = np.linalg.norm(points[a] - points[b], axis=1) * (1 + 5 * (even(depth)[a] + even(depth)[b]))
    graph = csr_matrix((np.r_[cost, cost], (np.r_[a, b], np.r_[b, a])), (len(points),) * 2)
    starts = random.choice(len(points), 26, replace=False)
    far, before = dijkstra(graph, indices=starts, return_predecessors=True)
    for i, start in enumerate(starts):
        ends = np.flatnonzero((np.linalg.norm(points - points[start], axis=1) > 45) & (np.linalg.norm(points - points[start], axis=1) < 85) & (abs(points[:, 0]) > 8))
        at, way = random.choice(ends), []
        while at != start and at >= 0:
            way.append(at)
            at = before[i][at]
        way.append(start)
        way = np.array(way)
        path = points[way] + mesh.vertex_normals[way] * 0.9
        path[1:-1] = (path[:-2] + 2 * path[1:-1] + path[2:]) / 4
        steps, own = np.linspace(0, 1, len(way)), random.random()
        for k in range(len(way) - 1):
            lines += [path[k], path[k + 1]]
            line_normals += [mesh.vertex_normals[way[k]], mesh.vertex_normals[way[k + 1]]]
            line_data += [[own, steps[k], 1], [own, steps[k + 1], 1]]

everything = np.concatenate(position)
middle, size = (everything.max(0) + everything.min(0)) / 2, LONG / np.ptp(everything[:, 1])


def turned(points):  # right, front, up becomes the scene's x, z, y, without mirroring it
    return np.stack([-points[:, 0], points[:, 2], points[:, 1]], 1)


blob, views, accessors = b"", [], []


def add(values, kind, component, purpose, normalised=False, limits=False):
    global blob
    raw = values.tobytes()
    views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(raw), "target": purpose, **({"byteStride": values.shape[1] * values.itemsize} if purpose == 34962 else {})})
    blob += raw + b"\0" * (-len(raw) % 4)
    count = len(values) if kind != "SCALAR" else values.size
    accessors.append({"bufferView": len(views) - 1, "componentType": component, "count": count, "type": kind, **({"normalized": True} if normalised else {}),
                      **({"min": values[:, :3].min(0).tolist(), "max": values[:, :3].max(0).tolist()} if limits else {})})
    return len(accessors) - 1


def primitive(points, normals, data, faces=None):
    """Whole numbers instead of fractions make the file half as big (KHR_mesh_quantization)."""
    pad = lambda v: np.concatenate([v, np.zeros((len(v), 4 - v.shape[1]), v.dtype)], 1)
    p = np.round(turned((points - middle) * size) / LONG * 32767).astype("<i2")
    made = {"attributes": {"POSITION": add(pad(p), "VEC3", 5122, 34962, True, True), "NORMAL": add(pad(np.round(turned(normals) * 127).astype("i1")), "VEC3", 5120, 34962, True),
                           "COLOR_0": add(pad(np.round(data * 255).astype("u1")), "VEC3", 5121, 34962, True)}, "mode": 4 if faces is not None else 1}
    if faces is not None:
        made["indices"] = add(faces.astype("<u2").reshape(-1, 1), "SCALAR", 5123, 34963)
    return made


meshes = [{"name": "brain", "primitives": [primitive(everything, np.concatenate(normal), np.concatenate(colour), np.concatenate(index))]},
          {"name": "fibres", "primitives": [primitive(np.array(lines), np.array(line_normals), np.array(line_data))]}]
document = {"asset": {"version": "2.0", "generator": "make_brain.py", "copyright": "See avatar/brain-LICENSE.txt"}, "extensionsUsed": ["KHR_mesh_quantization"], "extensionsRequired": ["KHR_mesh_quantization"],
            "scene": 0, "scenes": [{"nodes": [0, 1]}], "nodes": [{"name": m["name"], "mesh": i, "scale": [LONG] * 3} for i, m in enumerate(meshes)], "meshes": meshes,
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
text = json.dumps(document, separators=(",", ":")).encode()
text += b" " * (-len(text) % 4)
target.write_bytes(struct.pack("<III", 0x46546C67, 2, 28 + len(text) + len(blob)) + struct.pack("<II", len(text), 0x4E4F534A) + text + struct.pack("<II", len(blob), 0x004E4942) + blob)
print(f"{len(everything)} points, {sum(map(len, index))} triangles, {len(lines) // 2} fibre pieces, {target.stat().st_size // 1024} KB")
