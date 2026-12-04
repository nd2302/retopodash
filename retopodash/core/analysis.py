# SPDX-License-Identifier: GPL-3.0-or-later
"""Topology checks for the retopo mesh and crease ("feature line") detection on the reference."""

import math
import statistics

import numpy as np

from .bm_utils import is_open_edge


# --------------------------------------------------------------------------- topology report

CATEGORIES = (
    ("NGONS", "N-gons", "Faces with more than four sides: break subdivision, shading and loop cuts"),
    ("TRIS", "Triangles", "Acceptable when needed, but avoid on visible curved panels"),
    ("POLES_BAD", "6+ poles", "Interior vertices with six or more edges: pinching under subdivision"),
    ("POLES", "3/5 poles", "Normal for edge-flow changes; keep them off highlights and sharp creases"),
    ("STRETCHED", "Stretched", "Long, thin faces (poor polygon consistency)"),
    ("SIZE", "Size outliers", "Faces far larger or smaller than the typical face"),
    ("FLIPPED", "Flipped", "Face normals pointing into the reference"),
    ("OFF_SURFACE", "Off surface", "Vertices further from the reference than the tolerance"),
    ("NONMANIFOLD", "Non-manifold", "Edges shared by more than two faces, or stray vertices"),
    ("LOOSE", "Loose edges", "Outline chains not filled yet (fine while working)"),
    ("CROSSED", "Wrong side", "Vertices on the far side of the mirror plane"),
)


def _effective(v, mirror):
    """Valence and boundary state of a vertex after the mirror modifier is applied."""
    plane_axes = mirror.on_plane_axes(v.co) if (mirror is not None and mirror.active) else []
    if not plane_axes:
        return len(v.link_edges), any(is_open_edge(e) for e in v.link_edges), False

    def in_plane(e):
        return all(abs(x.co[a]) <= mirror.eps for x in e.verts for a in plane_axes)

    ep = [e for e in v.link_edges if in_plane(e)]
    eo = [e for e in v.link_edges if not in_plane(e)]
    valence = len(ep) + 2 * len(eo)
    boundary = any(is_open_edge(e) for e in eo)
    return valence, boundary, True


def topology_report(bm, surf=None, mirror=None, stretch_limit=3.5, size_ratio=4.0, tolerance=None):
    faces = [f for f in bm.faces]
    res = {key: [] for key, _l, _d in CATEGORIES}
    res["counts"] = {}
    quads = tris = ngons = 0
    areas = []
    for f in faces:
        n = len(f.verts)
        if n == 4:
            quads += 1
        elif n == 3:
            tris += 1
            res["TRIS"].append(f.index)
        else:
            ngons += 1
            res["NGONS"].append(f.index)
        areas.append(f.calc_area())
    med = statistics.median(areas) if areas else 0.0
    for f, area in zip(faces, areas):
        lens = [e.calc_length() for e in f.edges]
        lo = min(lens) if lens else 0.0
        hi = max(lens) if lens else 0.0
        if lo <= 1e-12 or hi / lo > stretch_limit:
            res["STRETCHED"].append(f.index)
        if med > 0.0 and (area > med * size_ratio or area < med / size_ratio):
            res["SIZE"].append(f.index)
    for v in bm.verts:
        if not v.link_edges:
            res["NONMANIFOLD"].append(("V", v.index))
            continue
        valence, boundary, _on = _effective(v, mirror)
        if boundary:
            continue
        if not v.link_faces:
            continue
        if valence >= 6:
            res["POLES_BAD"].append(v.index)
        elif valence in (3, 5):
            res["POLES"].append(v.index)
    for e in bm.edges:
        if len(e.link_faces) > 2:
            res["NONMANIFOLD"].append(("E", e.index))
        elif not e.link_faces:
            res["LOOSE"].append(e.index)
    if mirror is not None and mirror.active:
        for v in bm.verts:
            if mirror.crosses(v.co):
                res["CROSSED"].append(v.index)
    dev = []
    if surf is not None:
        for f in faces:
            near = surf.nearest(f.calc_center_median())
            if near is not None and f.normal.length_squared and f.normal.dot(near[1]) < 0.0:
                res["FLIPPED"].append(f.index)
        for v in bm.verts:
            d = surf.distance(v.co)
            if math.isfinite(d):
                dev.append(d)
                if tolerance is not None and d > tolerance:
                    res["OFF_SURFACE"].append(v.index)
    total = len(faces)
    res["counts"] = {
        "faces": total, "quads": quads, "tris": tris, "ngons": ngons,
        "verts": len(bm.verts),
        "quad_ratio": (quads / total) if total else 0.0,
        "median_face_area": med,
        "max_deviation": max(dev) if dev else 0.0,
        "mean_deviation": (sum(dev) / len(dev)) if dev else 0.0,
    }
    for key, _l, _d in CATEGORIES:
        res["counts"][key] = len(res[key])
    return res


# --------------------------------------------------------------------------- feature lines

def feature_edges(mesh, matrix, angle_deg=35.0, smooth_iterations=0, min_length=0.0,
                  include_boundary=True, lift=0.0):
    """Find crease edges on an evaluated mesh.

    Returns (verts Nx3 world-space array, edges Mx2 int array) of the kept edges, with
    vertices re-indexed. Uses numpy so multi-million triangle scans stay usable.
    ``lift`` moves the guide vertices that far off the surface along the normal so the lines
    draw cleanly on top of the reference instead of flickering inside it.
    """
    nv = len(mesh.vertices)
    ne = len(mesh.edges)
    npoly = len(mesh.polygons)
    if nv == 0 or ne == 0 or npoly == 0:
        return np.zeros((0, 3)), np.zeros((0, 2), dtype=np.int64)
    co = np.empty(nv * 3, dtype=np.float64)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    m = np.array(matrix, dtype=np.float64)
    co = co @ m[:3, :3].T + m[:3, 3]
    ev = np.empty(ne * 2, dtype=np.int64)
    mesh.edges.foreach_get("vertices", ev)
    ev = ev.reshape(-1, 2)
    nl = len(mesh.loops)
    loop_edge = np.empty(nl, dtype=np.int64)
    mesh.loops.foreach_get("edge_index", loop_edge)
    ltot = np.empty(npoly, dtype=np.int64)
    mesh.polygons.foreach_get("loop_total", ltot)
    loop_face = np.repeat(np.arange(npoly), ltot)
    fn = np.empty(npoly * 3, dtype=np.float64)
    mesh.polygons.foreach_get("normal", fn)
    fn = fn.reshape(-1, 3)
    nm = np.linalg.inv(m[:3, :3]).T
    fn = fn @ nm.T
    fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-12)

    order = np.argsort(loop_edge, kind="stable")
    counts = np.bincount(loop_edge, minlength=ne)
    starts = np.concatenate(([0], np.cumsum(counts)[:-1]))
    two = np.nonzero(counts == 2)[0]
    f1 = loop_face[order[starts[two]]]
    f2 = loop_face[order[starts[two] + 1]]

    for _ in range(max(0, int(smooth_iterations))):
        acc = fn.copy()
        np.add.at(acc, f1, fn[f2])
        np.add.at(acc, f2, fn[f1])
        fn = acc / np.maximum(np.linalg.norm(acc, axis=1, keepdims=True), 1e-12)

    dots = np.clip(np.einsum("ij,ij->i", fn[f1], fn[f2]), -1.0, 1.0)
    ang = np.degrees(np.arccos(dots))
    keep = two[ang > angle_deg]
    if include_boundary:
        keep = np.concatenate((keep, np.nonzero(counts == 1)[0]))
    if keep.size == 0:
        return np.zeros((0, 3)), np.zeros((0, 2), dtype=np.int64)
    sel = ev[keep]

    if min_length > 0.0:
        sel = _filter_short_components(co, sel, min_length)
        if sel.size == 0:
            return np.zeros((0, 3)), np.zeros((0, 2), dtype=np.int64)
    used = np.unique(sel)
    remap = -np.ones(nv, dtype=np.int64)
    remap[used] = np.arange(used.size)
    out = co[used]
    if lift > 0.0:
        loop_vert = np.empty(nl, dtype=np.int64)
        mesh.loops.foreach_get("vertex_index", loop_vert)
        vn = np.zeros((nv, 3))
        np.add.at(vn, loop_vert, fn[loop_face])
        vn = vn[used]
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
        out = out + vn * lift
    return out, remap[sel]


def _filter_short_components(co, edges, min_length):
    """Drop connected groups of feature edges shorter than ``min_length`` (scan noise)."""
    n = int(edges.max()) + 1
    parent = np.arange(n)

    def find(x):
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:
            parent[x], x = root, parent[x]
        return root

    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    roots = np.array([find(a) for a in edges[:, 0]])
    lengths = np.linalg.norm(co[edges[:, 0]] - co[edges[:, 1]], axis=1)
    totals = {}
    for r, ln in zip(roots.tolist(), lengths.tolist()):
        totals[r] = totals.get(r, 0.0) + ln
    mask = np.array([totals[r] >= min_length for r in roots.tolist()], dtype=bool)
    return edges[mask]
