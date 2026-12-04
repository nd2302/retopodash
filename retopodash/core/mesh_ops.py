# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface-aware mesh building operations (pure bmesh, no operator context needed).

Every function works in the retopo object's local space and takes a ``Surface`` for
projection plus an optional ``Mirror`` constraint.
"""

import math

import bmesh
from mathutils import Vector
from mathutils.kdtree import KDTree

from . import geom
from .bm_utils import (OpError, average_edge_length, edge_chains, is_open_edge,
                       select_only)


# --------------------------------------------------------------------------- helpers

def _snap(mirror, co, eps=None):
    return mirror.snap(co, eps) if mirror is not None and mirror.active else Vector(co)


def _project(surf, co, hint=None, mirror=None, plane_axes=()):
    p, n = surf.project(co, hint)
    if plane_axes:
        p = Vector(p)
        for a in plane_axes:
            p[a] = 0.0
    p = _snap(mirror, p)
    return p, n


def orient_to_surface(bm, surf, faces):
    """Make face winding consistent per island and point normals the same way as the
    reference surface (outwards)."""
    faces = [f for f in faces if f.is_valid]
    if not faces:
        return 0
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    remaining = set(faces)
    flipped = 0
    while remaining:
        seed = remaining.pop()
        island = [seed]
        stack = [seed]
        while stack:
            f = stack.pop()
            for e in f.edges:
                for g in e.link_faces:
                    if g in remaining:
                        remaining.discard(g)
                        island.append(g)
                        stack.append(g)
        vote = 0.0
        for f in island:
            c = f.calc_center_median()
            near = surf.nearest(c)
            if near is None:
                continue
            vote += f.normal.dot(near[1]) * max(f.calc_area(), 1e-12)
        if vote < 0.0:
            bmesh.ops.reverse_faces(bm, faces=island)
            flipped += len(island)
    return flipped


def _auto_merge(bm, new_verts, protected, radius):
    """Weld freshly created vertices onto nearby open (boundary/loose) vertices."""
    if radius <= 0.0:
        return {}
    new_set = set(v for v in new_verts if v.is_valid)
    cands = [v for v in bm.verts
             if v not in new_set and v not in protected and v.is_valid
             and (not v.link_faces or any(is_open_edge(e) for e in v.link_edges))]
    if not cands:
        return {}
    kd = KDTree(len(cands))
    for i, v in enumerate(cands):
        kd.insert(v.co, i)
    kd.balance()
    pairs = []
    for v in new_set:
        co, idx, dist = kd.find(v.co)
        if idx is not None and dist <= radius:
            pairs.append((dist, v, cands[idx]))
    pairs.sort(key=lambda t: t[0])
    targetmap = {}
    taken = set()
    for _d, v, w in pairs:
        if w in taken or v in targetmap:
            continue
        # never weld two vertices that already share an edge (would collapse a face)
        if any(e.other_vert(v) == w for e in v.link_edges):
            continue
        targetmap[v] = w
        taken.add(w)
    if targetmap:
        bmesh.ops.weld_verts(bm, targetmap=targetmap)
    return targetmap


def _vertex_normals(surf, verts, radius):
    return {v: surf.normal_at(v.co, radius) for v in verts}


# --------------------------------------------------------------------------- strip

def cut_at_plane(pts, closed, mirror):
    """Keep the working side of a polyline; insert points exactly on the mirror plane."""
    if mirror is None or not mirror.active:
        return [pts], closed
    a = mirror.axes[0]
    side = mirror.side[a]

    def inside(p):
        return p[a] * side >= -mirror.eps

    if all(inside(p) for p in pts):
        return [[mirror.snap(p) for p in pts]], closed
    if not any(inside(p) for p in pts):
        return [], False
    seq = list(pts)
    if closed:
        # start the walk on the far side so no piece wraps around the end of the list
        k = next(i for i, p in enumerate(seq) if not inside(p))
        seq = seq[k:] + seq[:k]
        seq.append(seq[0])
    pieces, cur = [], []
    for i, p in enumerate(seq):
        if i > 0:
            q = seq[i - 1]
            if inside(p) != inside(q):
                t = q[a] / (q[a] - p[a]) if q[a] != p[a] else 0.0
                x = q.lerp(p, t)
                x[a] = 0.0
                cur.append(x)
                if not inside(p):
                    pieces.append(cur)
                    cur = []
        if inside(p):
            cur.append(mirror.snap(p))
    if cur:
        pieces.append(cur)
    return [pc for pc in pieces if len(pc) >= 2], False



def build_strip(bm, surf, points, width, spacing=None, segments=None, cross=1,
                closed=None, mirror=None, connect_radius=None, smooth=2, exact=False):
    """Create a quad strip (or an edge chain when width == 0) following ``points``.

    points: stroke positions in local space (need not be on the surface yet).
    width: strip width. 0 creates a loose edge chain.
    spacing: target edge length along the stroke (defaults to width).
    segments: force a number of segments along the stroke.
    cross: number of quads across the strip.
    Returns dict(verts=[...], faces=[...], closed=bool).
    """
    if len(points) < 2:
        raise OpError("Stroke too short")
    step = spacing if spacing and spacing > 0 else (width if width > 0 else surf.diagonal / 60.0)
    pts = [surf.project(p)[0] for p in points]
    pts = geom.dedupe(pts, step * 0.02)
    if len(pts) < 2:
        raise OpError("Stroke too short")
    if mirror is not None and mirror.active and not exact:
        # a stroke that wanders over the mirror plane keeps only its longest piece on the
        # working side, ending exactly on the plane
        pieces, cut_closed = cut_at_plane(pts, bool(closed), mirror)
        if not pieces:
            raise OpError("Stroke is on the mirrored side; draw on the other half")
        if len(pieces) > 1 or cut_closed != bool(closed) or len(pieces[0]) != len(pts):
            pts = max(pieces, key=lambda pc: geom.polyline_length(pc))
            closed = False
    length = geom.polyline_length(pts)
    if length < step * 0.3:
        raise OpError("Stroke shorter than one segment")
    if closed is None:
        gap = (pts[0] - pts[-1]).length
        closed = gap < max(width, step) * 0.75 and length > 3.0 * max(width, step)
    if closed and (pts[0] - pts[-1]).length < step * 0.5:
        pts = pts[:-1]
    if exact:
        # points are already where the vertices should go (traced guides keep corners)
        centre = pts
        segments = len(centre) if closed else len(centre) - 1
        count = len(centre)
    else:
        # smooth the hand-drawn stroke, then put it back on the surface
        pts = geom.resample(pts, max(8, int(length / (step * 0.25)) + 1), closed=closed)
        pts = geom.smooth_polyline(pts, iterations=smooth, closed=closed)
        pts = [surf.project(p)[0] for p in pts]
        length = geom.polyline_length(pts, closed)
        if segments is None or segments < 1:
            segments = max(3 if closed else 1, int(round(length / step)))
        count = segments if closed else segments + 1
        centre = geom.resample(pts, count, closed=closed)

    plane_eps = max(width, step) * 0.5
    proj = []
    for c in centre:
        p, n = surf.project(c)
        proj.append((p, n))
    centre = [p for p, _ in proj]
    normals = [n for _, n in proj]
    tang = geom.tangents(centre, closed)

    # Mirror handling: open strip ends that start near the symmetry plane are pinned to it.
    pin_rows = {}
    if mirror is not None and mirror.active and not closed:
        for row in (0, count - 1):
            axes = [a for a in mirror.axes if abs(centre[row][a]) <= plane_eps]
            if axes:
                pin_rows[row] = axes

    rows = []
    cross = max(1, int(cross))
    for i, c in enumerate(centre):
        n = normals[i]
        t = tang[i]
        side = n.cross(t)
        if side.length_squared == 0.0:
            side = t.orthogonal()
        side.normalize()
        axes = pin_rows.get(i, ())
        if axes:
            # keep the end row inside the symmetry plane
            for a in axes:
                side[a] = 0.0
            if side.length_squared == 0.0:
                side = n.cross(Vector([1.0 if k == axes[0] else 0.0 for k in range(3)]))
            side.normalize()
        row = []
        if width <= 0.0:
            p, _ = _project(surf, c, n, mirror, axes)
            row.append(p)
        else:
            for k in range(cross + 1):
                f = (k / cross) - 0.5
                p = c + side * (width * f)
                p, _ = _project(surf, p, n, mirror, axes)
                row.append(p)
        rows.append(row)

    existing = set(bm.verts)
    vrows = [[bm.verts.new(p) for p in row] for row in rows]
    new_verts = [v for row in vrows for v in row]
    new_faces = []
    new_edges = []
    nrows = len(vrows)
    pairs = list(range(nrows - 1)) + ([nrows - 1] if closed else [])
    for i in pairs:
        a = vrows[i]
        b = vrows[(i + 1) % nrows]
        if width <= 0.0:
            new_edges.append(bm.edges.new((a[0], b[0])))
            continue
        for k in range(len(a) - 1):
            quad = (a[k], a[k + 1], b[k + 1], b[k])
            if len(set(quad)) == 4:
                new_faces.append(bm.faces.new(quad))
    bm.edges.index_update()

    # Connect the ends of an open strip to geometry that is already there.
    if not closed and existing:
        radius = connect_radius if connect_radius is not None else max(width, step) * 0.45
        end_verts = vrows[0] + vrows[-1]
        protected = set(new_verts) - set(end_verts)
        _connect_to_existing(bm, end_verts, existing, radius, protected)

    if new_faces:
        orient_to_surface(bm, surf, new_faces)
    keep_v = [v for v in new_verts if v.is_valid]
    select_only(bm, verts=keep_v, edges=[e for e in new_edges if e.is_valid],
                faces=[f for f in new_faces if f.is_valid])
    return {"verts": keep_v, "faces": [f for f in new_faces if f.is_valid],
            "edges": [e for e in new_edges if e.is_valid], "closed": closed,
            "segments": segments}


def _connect_to_existing(bm, verts, existing, radius, protected):
    cands = [v for v in existing if v.is_valid and v not in protected]
    if not cands or radius <= 0:
        return {}
    kd = KDTree(len(cands))
    for i, v in enumerate(cands):
        kd.insert(v.co, i)
    kd.balance()
    pairs = []
    for v in verts:
        if not v.is_valid:
            continue
        for co, idx, dist in kd.find_n(v.co, 3):
            if dist <= radius:
                w = cands[idx]
                open_bonus = 0.0 if (not w.link_faces or any(is_open_edge(e) for e in w.link_edges)) else radius
                pairs.append((dist + open_bonus, v, w))
    pairs.sort(key=lambda t: t[0])
    targetmap, taken = {}, set()
    for _d, v, w in pairs:
        if v in targetmap or w in taken:
            continue
        if any(e.other_vert(v) == w for e in v.link_edges):
            continue
        targetmap[v] = w
        taken.add(w)
    if targetmap:
        bmesh.ops.weld_verts(bm, targetmap=targetmap)
    return targetmap


# --------------------------------------------------------------------------- extrude

def _outward(e, surf_n=None):
    """Direction pointing away from the face of a boundary edge, perpendicular to it."""
    v1, v2 = e.verts
    t = v2.co - v1.co
    if t.length_squared == 0.0:
        return None
    t.normalize()
    if e.link_faces:
        f = e.link_faces[0]
        m = (v1.co + v2.co) * 0.5
        d = m - f.calc_center_median()
        d -= t * d.dot(t)
        if d.length_squared > 0.0:
            return d.normalized()
        d = t.cross(f.normal)
        return d.normalized() if d.length_squared else None
    if surf_n is None:
        return None
    d = surf_n.cross(t)
    return d.normalized() if d.length_squared else None


def extrudable_edges(edges, mirror=None):
    """Open edges that can be extruded. Boundary edges lying on the symmetry plane are
    skipped: the Mirror modifier already closes them."""
    edges = [e for e in edges if e.is_valid and is_open_edge(e)]
    if mirror is not None and mirror.active:
        edges = [e for e in edges if not (e.link_faces and any(
            all(abs(v.co[a]) <= mirror.eps for v in e.verts) for a in mirror.axes))]
    return edges


def extrude_directions(bm, surf, edges, flip=False, toward=None, mirror=None, normal_radius=None):
    """Compute per-vertex extrusion data for a set of open edges.

    Returns (data, chains) where data[v] = dict(dir, scale, normal, rail, plane_axes).
    """
    edges = extrudable_edges(edges, mirror)
    if not edges:
        raise OpError("Select boundary or loose edges to extrude")
    chains = edge_chains(edges)
    verts = {v for e in edges for v in e.verts}
    normals = _vertex_normals(surf, verts, normal_radius)
    edge_dir = {}
    for verts_c, edges_c, closed in chains:
        wire = all(not e.link_faces for e in edges_c)
        dirs = {}
        for e in edges_c:
            mid_n = (normals[e.verts[0]] + normals[e.verts[1]]).normalized()
            dirs[e] = _outward(e, mid_n)
        if wire:
            # loose chain: choose a side, either towards the cursor or by the flip flag
            sign = 1.0
            if toward is not None:
                acc = 0.0
                for e, d in dirs.items():
                    if d is None:
                        continue
                    m = (e.verts[0].co + e.verts[1].co) * 0.5
                    acc += d.dot(Vector(toward) - m)
                sign = -1.0 if acc < 0.0 else 1.0
            if flip:
                sign = -sign
            dirs = {e: (d * sign if d is not None else None) for e, d in dirs.items()}
        edge_dir.update(dirs)

    sel_edges_of = {}
    for e in edges:
        for v in e.verts:
            sel_edges_of.setdefault(v, []).append(e)

    data = {}
    for v, es in sel_edges_of.items():
        ds = [edge_dir[e] for e in es if edge_dir.get(e) is not None]
        if not ds:
            continue
        n = normals[v]
        raw = Vector()
        for x in ds:
            raw += x
        if raw.length_squared == 0.0:
            raw = ds[0].copy()
        d = raw - n * raw.dot(n)
        if d.length_squared < 0.09 * raw.length_squared:
            # pointing straight off the surface (e.g. sitting on a sharp crease): keep the
            # face direction and let the projection fold it over the edge
            d = raw.copy()
        if d.length_squared == 0.0:
            continue
        d.normalize()
        # even offset: push corners further so the new row stays parallel
        m = min(max(d.dot(x), 0.35) for x in ds)
        scale = min(1.0 / m, 2.5)
        plane_axes = []
        if mirror is not None and mirror.active:
            on = mirror.on_plane_axes(v.co)
            for a in on:
                # a chain lying entirely in the plane is allowed to leave it
                in_plane = all(abs(e.other_vert(v).co[a]) <= mirror.eps for e in es)
                if not in_plane:
                    plane_axes.append(a)
            for a in plane_axes:
                d[a] = 0.0
            if plane_axes:
                if d.length_squared == 0.0:
                    continue
                d.normalize()
        rail = None
        if len(es) == 1:
            # chain end: follow an existing open edge if it heads the same way ("zip")
            best = None
            for oe in v.link_edges:
                if oe in es or not is_open_edge(oe):
                    continue
                w = oe.other_vert(v)
                if w in verts:
                    continue
                dw = w.co - v.co
                if dw.length_squared == 0.0:
                    continue
                c = dw.normalized().dot(d)
                if c > 0.5 and (best is None or c > best[0]):
                    best = (c, w)
            if best is not None:
                rail = best[1]
        data[v] = {"dir": d, "scale": scale, "normal": n, "rail": rail, "plane_axes": plane_axes}
    return data, chains


def surface_extrude(bm, surf, edges, distance=None, rows=1, flip=False, toward=None,
                    mirror=None, auto_merge=0.3, keep_spacing=True, normal_radius=None):
    """Extrude open edges along the reference surface, one or more rows.

    distance: step per row (default: average length of the extruded edges, which keeps
    faces square and polygon size consistent).
    Returns dict(faces=[...], edges=[...] (final open row), merged=int).
    """
    edges = extrudable_edges(edges, mirror)
    if not edges:
        raise OpError("Select boundary or loose edges to extrude")
    if distance is None or distance <= 0.0:
        distance = average_edge_length(edges, surf.diagonal / 60.0)
    if normal_radius is None:
        # averaging the normal over half a step lets rows fold over sharp creases
        normal_radius = distance * 0.5
    all_faces = []
    all_new_verts = []
    merged = 0
    current = edges
    for _row in range(max(1, rows)):
        data, chains = extrude_directions(bm, surf, current, flip=flip, toward=toward,
                                          mirror=mirror, normal_radius=normal_radius)
        if not data:
            raise OpError("Could not work out an extrusion direction")
        src_verts = set(data.keys())
        ext = bmesh.ops.extrude_edge_only(bm, edges=current)
        geom_new = ext["geom"]
        new_verts = [g for g in geom_new if isinstance(g, bmesh.types.BMVert)]
        new_faces = [g for g in geom_new if isinstance(g, bmesh.types.BMFace)]
        # map each new vertex back to its source
        src_of = {}
        for nv in new_verts:
            for e in nv.link_edges:
                o = e.other_vert(nv)
                if o in src_verts:
                    src_of[nv] = o
                    break
        targets = {}
        for nv, sv in src_of.items():
            d = data.get(sv)
            if d is None:
                # no direction of its own (degenerate edge): borrow from its neighbours
                acc = Vector()
                for e in sv.link_edges:
                    dd = data.get(e.other_vert(sv))
                    if dd is not None:
                        acc += dd["dir"]
                if acc.length_squared == 0.0:
                    continue
                near = surf.nearest(sv.co)
                d = {"dir": acc.normalized(), "scale": 1.0,
                     "normal": near[1] if near else None, "rail": None, "plane_axes": []}
            rail = d["rail"]
            if rail is not None and rail.is_valid:
                rl = (rail.co - sv.co).length
                if 0.5 * distance <= rl <= 2.0 * distance:
                    targets[nv] = rail.co.copy()
                    continue
            raw = sv.co + d["dir"] * (distance * d["scale"])
            p, _n = _project(surf, raw, d["normal"], mirror, d["plane_axes"])
            if (p - sv.co).length < 0.3 * distance:
                # the projection pulled us back onto the source (stepping off a convex edge):
                # take the nearest surface point instead, or stay in the air as a last resort
                q, _n = _project(surf, raw, None, mirror, d["plane_axes"])
                p = q if (q - sv.co).length >= 0.3 * distance else _snap(mirror, raw)
            targets[nv] = p
        for nv, p in targets.items():
            nv.co = p
        # keep the spacing of the source row (removes bunching on concave curves)
        if keep_spacing:
            _match_spacing(surf, chains, src_of, mirror)
        all_faces.extend(new_faces)
        all_new_verts.extend(new_verts)
        # weld onto nearby open vertices (closes gaps, "zips" corners)
        protected = set(src_verts)
        tm = _auto_merge(bm, [v for v in new_verts if v.is_valid], protected,
                         auto_merge * distance)
        merged += len(tm)
        valid_new = {v for v in new_verts if v.is_valid}
        welded_targets = {w for w in tm.values() if w.is_valid}
        frontier = valid_new | welded_targets
        # weld_verts may rebuild edges, so collect the new open row from the vertices
        cur = set()
        for v in valid_new:
            for e in v.link_edges:
                if is_open_edge(e) and e.other_vert(v) in frontier:
                    cur.add(e)
        current = list(cur)
        if not current:
            break
    face_set = {f for f in all_faces if f.is_valid}
    for v in all_new_verts:
        if v.is_valid:
            face_set.update(v.link_faces)
    all_faces = list(face_set)
    orient_to_surface(bm, surf, all_faces)
    select_only(bm, edges=current)
    return {"faces": all_faces, "edges": current, "merged": merged, "distance": distance}


def _match_spacing(surf, chains, src_of, mirror):
    new_of = {s: n for n, s in src_of.items()}
    for verts_c, _edges_c, closed in chains:
        if len(verts_c) < 3:
            continue
        src = [v.co.copy() for v in verts_c]
        new = [new_of.get(v) for v in verts_c]
        if any(n is None or not n.is_valid for n in new):
            continue
        # fractional arc-length positions of the source row
        d = [0.0]
        loop = src + ([src[0]] if closed else [])
        for i in range(1, len(loop)):
            d.append(d[-1] + (loop[i] - loop[i - 1]).length)
        tot = d[-1]
        if tot <= 0.0:
            continue
        frac = [x / tot for x in d]
        pts = [n.co.copy() for n in new]
        cum = [0.0]
        lp = pts + ([pts[0]] if closed else [])
        for i in range(1, len(lp)):
            cum.append(cum[-1] + (lp[i] - lp[i - 1]).length)
        ntot = cum[-1]
        if ntot <= 0.0:
            continue
        rng = range(len(pts)) if closed else range(1, len(pts) - 1)
        for i in rng:
            target = frac[i] * ntot
            j = 0
            while j < len(cum) - 2 and cum[j + 1] < target:
                j += 1
            seg = cum[j + 1] - cum[j]
            t = 0.0 if seg == 0.0 else (target - cum[j]) / seg
            p = lp[j].lerp(lp[j + 1], t)
            hint = surf.nearest(new[i].co)
            p, _n = surf.project(p, hint[1] if hint else None)
            # keep vertices that sit on the symmetry plane there
            if mirror is not None and mirror.active:
                for a in mirror.on_plane_axes(new[i].co):
                    p[a] = 0.0
                p = mirror.snap(p)
            new[i].co = p


# --------------------------------------------------------------------------- fill

def _closed_loops(edges):
    loops = []
    for verts, es, closed in edge_chains(edges):
        if closed:
            loops.append((verts, es))
    return loops


def _make_even(bm, surf, verts, es):
    """Odd loops cannot be filled with quads only. Split one loop edge; prefer loose edges or
    edges whose outer face is a triangle, so the outer side stays clean."""
    def priority(e):
        faces = list(e.link_faces)
        if not faces:
            return (0, -e.calc_length())
        if len(faces[0].verts) == 3:
            return (1, -e.calc_length())
        return (2, -e.calc_length())
    e = min(es, key=priority)
    a, b = e.verts
    outer = list(e.link_faces)
    _new_e, nv = bmesh.utils.edge_split(e, a, 0.5)
    nv.co = surf.project(nv.co)[0]
    tri_added = False
    if outer:
        f = outer[0]
        fv = list(f.verts)
        if len(fv) == 5:
            k = fv.index(nv)
            opp = fv[(k + 2) % 5]
            bmesh.ops.connect_verts(bm, verts=[nv, opp])
            tri_added = True
    # rebuild the loop order with the new vertex inserted
    i = verts.index(a)
    j = verts.index(b)
    n = len(verts)
    if (i + 1) % n == j:
        verts.insert(i + 1, nv)
    else:
        verts.insert(j + 1, nv)
    return verts, tri_added


def _corner_layout(verts, corners):
    """Grid layout (offset, a, b) from four corner hints (local positions), or None when the
    hints do not match the loop (fewer than four distinct corners, or opposite sides with
    different vertex counts)."""
    n = len(verts)
    reach = 2.0 * sum((verts[k].co - verts[k - 1].co).length for k in range(n)) / n
    idx = []
    for c in corners:
        c = Vector(c)
        i = min(range(n), key=lambda k: (verts[k].co - c).length_squared)
        if (verts[i].co - c).length > reach:
            return None  # hints belong to another loop
        if i not in idx:
            idx.append(i)
    if len(idx) != 4:
        return None
    idx.sort()
    sides = [(idx[(k + 1) % 4] - idx[k]) % n for k in range(4)]
    if sides[0] != sides[2] or sides[1] != sides[3]:
        raise OpError("Corner hints give sides of %d, %d, %d and %d edges; opposite sides need "
                      "the same count" % tuple(sides))
    return idx[0], sides[0], sides[1]


def _dense_line(surf, cos, per_seg=8):
    """Points along a polyline of vertices, put back on the surface between vertices.
    Returns (points, seg_index_of_each_point)."""
    pts, seg = [], []
    for k in range(len(cos) - 1):
        a, b = cos[k], cos[k + 1]
        for t in range(per_seg):
            q = a.lerp(b, t / per_seg)
            if t:
                near = surf.nearest(q)
                if near is not None:
                    q = near[0]
            pts.append(Vector(q))
            seg.append(k)
    pts.append(Vector(cos[-1]))
    seg.append(len(cos) - 2)
    return pts, seg


def _feature_params(surf, cos, strength):
    """Arc-length fractions (0..1) at which the vertices of a grid line should sit so that
    they gather where the surface bends (support loops near a lip, rows on a crease)."""
    pts, _seg = _dense_line(surf, cos)
    m = len(pts)
    ds = [0.0] + [(pts[k] - pts[k - 1]).length for k in range(1, m)]
    plain = [0.0]
    for k in range(1, m):
        plain.append(plain[-1] + ds[k])
    total = plain[-1]
    if total <= 0.0:
        return None
    beta = strength * total / max(1, len(cos) - 1)
    # measure bending over about one grid step, so facets of a low-poly reference do not
    # register as creases
    win = 6
    weighted = [0.0]
    for k in range(1, m):
        i0, i1 = max(0, k - 1 - win), min(m - 1, k + win)
        t0 = pts[k - 1] - pts[i0] if k - 1 > i0 else pts[k] - pts[k - 1]
        t1 = pts[i1] - pts[k] if i1 > k else pts[k] - pts[k - 1]
        ang = t0.angle(t1, 0.0) if t0.length_squared and t1.length_squared else 0.0
        # turning per dense step, spread over the window it was measured on
        turn = ang * ds[k] / max(1e-12, (pts[i1] - pts[i0]).length)
        weighted.append(weighted[-1] + ds[k] + beta * turn)
    wt = weighted[-1]
    n = len(cos) - 1
    out = []
    k = 0
    for j in range(n + 1):
        target = wt * j / n
        while k < m - 2 and weighted[k + 1] < target:
            k += 1
        w0, w1 = weighted[k], weighted[k + 1]
        f = 0.0 if w1 <= w0 else (target - w0) / (w1 - w0)
        out.append((plain[k] + f * (plain[k + 1] - plain[k])) / total)
    out[0], out[-1] = 0.0, 1.0
    return out, pts, plain


def _place_at(pts, plain, u):
    total = plain[-1]
    target = u * total
    lo, hi = 0, len(plain) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if plain[mid] < target:
            lo = mid
        else:
            hi = mid
    a, b = plain[lo], plain[hi]
    f = 0.0 if b <= a else (target - a) / (b - a)
    return pts[lo].lerp(pts[hi], f)


def adapt_grid(surf, gv, strength=0.6, mirror=None, smooth=6):
    """Redistribute the interior vertices of a structured grid gv[i][j] (boundary fixed)
    along both grid directions so rows follow the bends of the surface."""
    a, b = len(gv) - 1, len(gv[0]) - 1
    for pass_dir in (0, 1):
        if pass_dir == 0:
            lines = [[gv[i][j] for j in range(b + 1)] for i in range(a + 1)]
        else:
            lines = [[gv[i][j] for i in range(a + 1)] for j in range(b + 1)]
        if len(lines) < 3 or len(lines[0]) < 3:
            continue
        data = []
        for line in lines:
            r = _feature_params(surf, [v.co.copy() for v in line], strength)
            data.append(r)
        if any(r is None for r in data):
            continue
        # smooth the parameters across neighbouring lines so rows stay tidy
        params = [list(r[0]) for r in data]
        for _ in range(smooth):
            new = [list(p) for p in params]
            for i in range(1, len(params) - 1):
                for j in range(1, len(params[i]) - 1):
                    new[i][j] = 0.5 * params[i][j] + 0.25 * (params[i - 1][j] + params[i + 1][j])
            params = new
        for i in range(1, len(lines) - 1):
            line = lines[i]
            _p, pts, plain = data[i]
            us = params[i]
            # keep order strictly increasing
            for j in range(1, len(us) - 1):
                us[j] = min(max(us[j], us[j - 1] + 1e-4), 1.0 - 1e-4 * (len(us) - j))
            for j in range(1, len(line) - 1):
                q = _place_at(pts, plain, us[j])
                near = surf.nearest(q)
                q = near[0] if near is not None else q
                line[j].co = _snap(mirror, q)


def untangle(bm, surf, faces, mirror=None, rounds=6):
    """Relax the neighbourhood of folded faces (a grid squeezed into a concave corner of its
    border) until none face against the surface. Returns how many folded faces remain."""
    faces = [f for f in faces if f.is_valid]

    def folded(fs, ref_sign):
        out = []
        for f in fs:
            near = surf.nearest(f.calc_center_median())
            if near is not None and f.normal.dot(near[1]) * ref_sign < 0.0:
                out.append(f)
        return out
    if not faces:
        return 0
    # which way the patch faces overall (winding is fixed afterwards by orient_to_surface)
    vote = 0.0
    for f in faces:
        near = surf.nearest(f.calc_center_median())
        if near is not None:
            vote += f.normal.dot(near[1]) * f.calc_area()
    sign = 1.0 if vote >= 0.0 else -1.0
    bad = folded(faces, sign)
    for r in range(rounds):
        if not bad:
            break
        ring = set()
        for f in bad:
            for v in f.verts:
                ring.add(v)
                for g in v.link_faces:
                    ring.update(g.verts)
        relax(bm, surf, list(ring), iterations=4 + 2 * r, strength=0.6, mirror=mirror)
        for f in faces:
            if f.is_valid:
                f.normal_update()
        bad = folded(faces, sign)
    return len(bad)


def fill_loop(bm, surf, loop_verts, mirror=None, relax_iterations=8, normal_radius=None,
              corners=None, adapt=0.0):
    """Fill one closed loop with a quad grid lying on the surface. Returns new faces.

    corners: optional four positions (local space) naming the grid corners; the nearest loop
    vertices become the corners instead of the automatic choice."""
    verts = list(loop_verts)
    n = len(verts)
    if n < 3:
        return [], {}
    if n <= 4:
        try:
            f = bm.faces.new(verts)
        except ValueError:
            return [], {}
        return [f], {"tris": 1 if n == 3 else 0}
    info = {"tris": 0}
    loop_edges = []
    for i in range(n):
        e = bm.edges.get((verts[i], verts[(i + 1) % n]))
        loop_edges.append(e)
    if n % 2 == 1:
        verts, tri = _make_even(bm, surf, verts, [e for e in loop_edges if e is not None])
        info["tris"] += 1 if tri else 0
        info["split"] = True
        n = len(verts)
    pts = [v.co.copy() for v in verts]
    nrms = [surf.nearest(p)[1] for p in pts]
    layout = _corner_layout(verts, corners) if corners else None
    off, a, b = layout if layout else geom.pick_grid_corners(pts, nrms)
    info["corners"] = "hint" if layout else "auto"
    idx = [(off + k) % n for k in range(n)]
    ordered = [verts[i] for i in idx]
    # sides (inclusive of corners): bottom 0..a, right a..a+b, top a+b..2a+b, left 2a+b..n
    bottom = ordered[0:a + 1]
    right = ordered[a:a + b + 1]
    top = list(reversed(ordered[a + b:2 * a + b + 1]))
    left = list(reversed(ordered[2 * a + b:] + [ordered[0]]))
    grid_co = geom.coons_grid([v.co for v in bottom], [v.co for v in right],
                              [v.co for v in top], [v.co for v in left])
    avg_n = Vector()
    for x in nrms:
        avg_n += x
    avg_n = avg_n.normalized() if avg_n.length_squared else None
    gv = [[None] * (b + 1) for _ in range(a + 1)]
    for i in range(a + 1):
        for j in range(b + 1):
            if j == 0:
                gv[i][j] = bottom[i]
            elif j == b:
                gv[i][j] = top[i]
            elif i == 0:
                gv[i][j] = left[j]
            elif i == a:
                gv[i][j] = right[j]
            else:
                p, _ = surf.project(grid_co[i][j], avg_n)
                gv[i][j] = bm.verts.new(_snap(mirror, p))
    faces = []
    for i in range(a):
        for j in range(b):
            q = (gv[i][j], gv[i + 1][j], gv[i + 1][j + 1], gv[i][j + 1])
            if len(set(q)) < 4:
                continue
            try:
                faces.append(bm.faces.new(q))
            except ValueError:
                pass
    interior = [gv[i][j] for i in range(1, a) for j in range(1, b)]
    if interior and relax_iterations:
        relax(bm, surf, interior, iterations=relax_iterations, mirror=mirror,
              normal_radius=normal_radius)
    if interior and adapt > 0.0:
        adapt_grid(surf, gv, strength=adapt, mirror=mirror)
        info["adapt"] = adapt
    if interior:
        left = untangle(bm, surf, faces, mirror=mirror)
        if left:
            info["folded"] = left
    info["grid"] = (a, b)
    return faces, info


def _encloses_existing_faces(verts):
    """True when a loop is the outer border of existing faces (filling it would put a second
    layer on top of them) rather than the rim of a hole."""
    n = len(verts)
    c = Vector()
    for v in verts:
        c += v.co
    c /= n
    inside = outside = 0
    for i in range(n):
        a, b = verts[i], verts[(i + 1) % n]
        e = next((x for x in a.link_edges if x.other_vert(a) == b), None)
        if e is None or len(e.link_faces) != 1:
            continue
        m = (a.co + b.co) * 0.5
        to_face = e.link_faces[0].calc_center_median() - m
        to_centre = c - m
        if to_face.dot(to_centre) > 0.0:
            inside += 1
        else:
            outside += 1
    return inside > outside


def fill(bm, surf, edges, mirror=None, relax_iterations=8, normal_radius=None, corners=None,
         adapt=0.0):
    loops = _closed_loops([e for e in edges if e.is_valid])
    if not loops:
        raise OpError("Select a closed loop of edges around the hole (Alt+click a boundary)")
    faces = []
    infos = []
    skipped = 0
    for verts, _es in loops:
        if _encloses_existing_faces(verts):
            skipped += 1
            continue
        f, info = fill_loop(bm, surf, verts, mirror, relax_iterations, normal_radius,
                            corners=corners, adapt=adapt)
        faces += f
        infos.append(info)
    if skipped and not infos:
        raise OpError("That loop is the outer border of existing faces, not a hole. Extrude it "
                      "outwards instead")
    faces = [f for f in faces if f.is_valid]
    orient_to_surface(bm, surf, faces)
    select_only(bm, faces=faces)
    return {"faces": faces, "loops": len(infos), "info": infos, "skipped": skipped}


# --------------------------------------------------------------------------- bridge

def bridge(bm, surf, edges, cuts=0, mirror=None, relax_iterations=0):
    chains = [c for c in edge_chains([e for e in edges if e.is_valid]) if len(c[0]) >= 2]
    if len(chains) != 2:
        raise OpError("Select exactly two separate edge chains or loops to bridge")
    (va, _ea, ca), (vb, _eb, cb) = chains
    if ca != cb:
        raise OpError("Cannot bridge a closed loop with an open chain")
    closed = ca
    if len(va) != len(vb):
        res = bmesh.ops.bridge_loops(bm, edges=[e for e in edges if e.is_valid])
        faces = [f for f in res.get("faces", []) if f.is_valid]
        orient_to_surface(bm, surf, faces)
        select_only(bm, faces=faces)
        return {"faces": faces, "uneven": True}
    rev, off = geom.best_loop_alignment([v.co for v in va], [v.co for v in vb], closed)
    vb = list(reversed(vb)) if rev else list(vb)
    n = len(va)
    vb = [vb[(i + off) % n] for i in range(n)]
    rows = [va]
    for r in range(1, cuts + 1):
        t = r / (cuts + 1)
        row = []
        for i in range(n):
            p = va[i].co.lerp(vb[i].co, t)
            hint = surf.nearest(p)
            p, _ = surf.project(p, hint[1] if hint else None)
            axes = []
            if mirror is not None and mirror.active:
                axes = [a for a in mirror.axes
                        if abs(va[i].co[a]) <= mirror.eps and abs(vb[i].co[a]) <= mirror.eps]
                for a in axes:
                    p[a] = 0.0
                p = mirror.snap(p)
            row.append(bm.verts.new(p))
        rows.append(row)
    rows.append(vb)
    faces = []
    for r in range(len(rows) - 1):
        a_row, b_row = rows[r], rows[r + 1]
        rng = range(n) if closed else range(n - 1)
        for i in rng:
            j = (i + 1) % n
            q = (a_row[i], a_row[j], b_row[j], b_row[i])
            if len(set(q)) < 4:
                continue
            try:
                faces.append(bm.faces.new(q))
            except ValueError:
                pass
    if relax_iterations and cuts:
        relax(bm, surf, [v for row in rows[1:-1] for v in row], iterations=relax_iterations,
              mirror=mirror)
    orient_to_surface(bm, surf, faces)
    select_only(bm, faces=faces)
    return {"faces": faces, "uneven": False}


# --------------------------------------------------------------------------- relax / space

def relax(bm, surf, verts, iterations=5, strength=0.5, keep_boundary=True, mirror=None,
          normal_radius=None):
    """Smooth vertices across the surface without shrinking off it."""
    verts = [v for v in verts if v.is_valid]
    if not verts:
        return 0
    boundary = {v for v in verts if any(is_open_edge(e) for e in v.link_edges) or not v.link_faces}
    plane = {}
    if mirror is not None and mirror.active:
        for v in verts:
            axes = mirror.on_plane_axes(v.co)
            if axes:
                plane[v] = axes
    movable = []
    for v in verts:
        if v in boundary:
            if keep_boundary:
                # a boundary vertex lying on the mirror plane is really interior after
                # mirroring: let it slide along the plane
                if v in plane and len(v.link_faces) >= 2:
                    movable.append((v, "plane"))
                continue
            movable.append((v, "boundary"))
        else:
            movable.append((v, "interior"))
    if not movable:
        return 0
    for _it in range(max(1, iterations)):
        new = {}
        for v, kind in movable:
            if kind == "boundary":
                nb = [e.other_vert(v) for e in v.link_edges if is_open_edge(e)]
                if len(nb) != 2:
                    continue
                # do not round off sharp boundary corners
                if geom.turning_angle(nb[0].co, v.co, nb[1].co) > math.radians(55.0):
                    continue
            elif kind == "plane":
                nb = [e.other_vert(v) for e in v.link_edges
                      if all(abs(x.co[a]) <= mirror.eps for x in e.verts for a in plane[v])]
                if len(nb) != 2:
                    continue
            else:
                nb = [e.other_vert(v) for e in v.link_edges]
            if not nb:
                continue
            avg = Vector()
            for w in nb:
                avg += w.co
            avg /= len(nb)
            near = surf.nearest(v.co)
            nrm = near[1] if near else None
            delta = (avg - v.co) * strength
            if nrm is not None:
                delta -= nrm * delta.dot(nrm)
            p = v.co + delta
            p, _ = surf.project(p, nrm)
            if v in plane:
                for a in plane[v]:
                    p[a] = 0.0
            if mirror is not None and mirror.active:
                p = mirror.snap(p)
            new[v] = p
        for v, p in new.items():
            v.co = p
    return len(movable)


def space(bm, surf, edges, mirror=None):
    """Distribute vertices evenly along the selected chains (LoopTools Space, on the surface)."""
    chains = edge_chains([e for e in edges if e.is_valid])
    moved = 0
    for verts, _es, closed in chains:
        if len(verts) < 3:
            continue
        pts = [v.co.copy() for v in verts]
        new = geom.resample(pts, len(pts), closed=closed)
        rng = range(len(verts)) if closed else range(1, len(verts) - 1)
        for i in rng:
            near = surf.nearest(verts[i].co)
            p, _ = surf.project(new[i], near[1] if near else None)
            if mirror is not None and mirror.active:
                for a in mirror.on_plane_axes(verts[i].co):
                    p[a] = 0.0
                p = mirror.snap(p)
            verts[i].co = p
            moved += 1
    return moved


def project_verts(bm, surf, verts, mirror=None, use_normals=True):
    verts = [v for v in verts if v.is_valid]
    for v in verts:
        hint = v.normal if (use_normals and v.link_faces and v.normal.length_squared) else None
        axes = mirror.on_plane_axes(v.co) if (mirror is not None and mirror.active) else []
        p, _ = _project(surf, v.co, hint, mirror, axes)
        v.co = p
    return len(verts)


def fix_centre_line(bm, mirror, threshold):
    """Snap vertices close to the symmetry plane exactly onto it and report the ones that
    crossed to the other side."""
    if mirror is None or not mirror.active:
        raise OpError("The retopo object has no Mirror modifier")
    snapped = 0
    crossed = []
    for v in bm.verts:
        for a in mirror.axes:
            if abs(v.co[a]) <= threshold and v.co[a] != 0.0:
                v.co[a] = 0.0
                snapped += 1
            elif v.co[a] * mirror.side[a] < -threshold:
                crossed.append(v)
    return snapped, crossed
