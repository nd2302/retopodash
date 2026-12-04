# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit a cage so its Catmull-Clark (Subdivision Surface) limit surface lies on the reference.

A retopo mesh whose vertices sit exactly on the scan looks right flat-shaded, but once it is
subdivided the surface shrinks inwards and rounds every edge off: that is why a finished
panel looks softer and smaller than the stock part. Here the cage is moved off the surface
(outwards on convex areas, inwards on concave ones) until the subdivided surface matches.

Limit stencils (quads):
  interior vertex, valence n:  (n^2 V + 4 sum(edge neighbours) + sum(face diagonals)) / (n (n + 5))
  boundary or creased curve:   (A + 4 V + B) / 6
  corner:                      V
This matches Blender's Subdivision Surface modifier with Boundary Smooth = Keep Corners.
"""

from mathutils import Vector

from .bm_utils import is_open_edge


def _crease_layer(bm):
    for name in ("crease_edge", "crease"):
        lay = bm.edges.layers.float.get(name)
        if lay is not None:
            return lay
    try:  # Blender < 4.0
        return bm.edges.layers.crease.verify() if bm.edges.layers.crease else None
    except AttributeError:
        return None


def _reflect(co, axes):
    c = Vector(co)
    for a in axes:
        c[a] = -c[a]
    return c


class _Stencil:
    __slots__ = ("kind", "self_w", "terms", "axes")

    def __init__(self, kind, self_w=1.0, terms=(), axes=()):
        self.kind = kind          # "fixed", "curve" or "smooth"
        self.self_w = self_w
        self.terms = terms        # (vert, weight, reflect?)
        self.axes = axes


def _vert_crease_layer(bm):
    return bm.verts.layers.float.get("crease_vert")


def mark_boundary_corners(bm, angle_deg=30.0, mirror=None):
    """Give sharp corners of the open border a vertex crease of 1, so the Subdivision
    Surface keeps them pointed instead of rounding them off. Returns how many were marked."""
    import math
    lay = _vert_crease_layer(bm) or bm.verts.layers.float.new("crease_vert")
    limit = math.radians(angle_deg)
    count = 0
    for v in bm.verts:
        if mirror is not None and mirror.active and mirror.on_plane_axes(v.co):
            continue
        nb = [e.other_vert(v) for e in v.link_edges if is_open_edge(e)]
        if len(nb) != 2:
            continue
        a, b = nb[0].co - v.co, nb[1].co - v.co
        if a.length_squared == 0.0 or b.length_squared == 0.0:
            continue
        turn = math.pi - a.angle(b)
        if turn >= limit and v[lay] < 1.0:
            v[lay] = 1.0
            count += 1
    return count


def build_stencils(bm, mirror=None):
    """Limit-point stencil for every vertex. Mirror-plane vertices see the reflected half."""
    crease = _crease_layer(bm)
    vcrease = _vert_crease_layer(bm)

    def sharp(e):
        if is_open_edge(e):
            return True
        return crease is not None and e[crease] >= 0.999

    stencils = {}
    for v in bm.verts:
        axes = mirror.on_plane_axes(v.co) if (mirror is not None and mirror.active) else []
        if len(axes) > 1 or not v.link_edges or (vcrease is not None and v[vcrease] >= 0.999):
            stencils[v] = _Stencil("fixed")
            continue
        on_plane = bool(axes)

        def is_seam(e):
            return on_plane and all(abs(x.co[axes[0]]) <= mirror.eps for x in e.verts)

        # neighbourhood in the full (mirrored) mesh
        edges = []      # (other vert, reflect, sharp)
        for e in v.link_edges:
            w = e.other_vert(v)
            if is_seam(e):
                creased = crease is not None and e[crease] >= 0.999
                edges.append((w, False, creased))
            else:
                s = sharp(e)
                edges.append((w, False, s))
                if on_plane:
                    edges.append((w, True, s))
        sharp_nb = [(w, r) for w, r, s in edges if s]
        n = len(edges)
        boundary_corner = (not on_plane and n == 2 and len(sharp_nb) == 2)
        if len(sharp_nb) > 2 or boundary_corner:
            stencils[v] = _Stencil("fixed")
            continue
        if len(sharp_nb) == 2:
            (a, ra), (b, rb) = sharp_nb
            stencils[v] = _Stencil("curve", 4.0 / 6.0,
                                   ((a, 1.0 / 6.0, ra), (b, 1.0 / 6.0, rb)), tuple(axes))
            continue
        # smooth vertex: needs all-quad surroundings for the exact stencil
        diag = []
        ok = True
        for f in v.link_faces:
            if len(f.verts) != 4:
                ok = False
                break
            loop = next(l for l in f.loops if l.vert == v)
            d = loop.link_loop_next.link_loop_next.vert
            diag.append((d, False))
            if on_plane:
                diag.append((d, True))
        if not ok or len(diag) != n or n < 3:
            # open fan or n-gons: fall back to a plain neighbour average blend
            terms = tuple((w, 0.5 / n, r) for w, r, _s in edges)
            stencils[v] = _Stencil("smooth", 0.5, terms, tuple(axes))
            continue
        den = float(n * (n + 5))
        terms = tuple((w, 4.0 / den, r) for w, r, _s in edges) + \
            tuple((d, 1.0 / den, r) for d, r in diag)
        stencils[v] = _Stencil("smooth", n * n / den, terms, tuple(axes))
    return stencils


def limit_point(v, st):
    if st.kind == "fixed":
        return v.co.copy()
    p = v.co * st.self_w
    for w, wt, r in st.terms:
        p += (_reflect(w.co, st.axes) if r else w.co) * wt
    return p


def fit(bm, surf, mirror=None, iterations=20, verts=None, step=1.0, smooth=0.5, ignore=None):
    """Move cage vertices so their limit points land on the surface.

    smooth (0 to 1): low-pass the corrections over the cage (up to 8 neighbour-blend passes)
    before applying them. Broad shape is still fitted, but facets and noise of a low-poly or
    scanned reference are not copied into the cage (they would show up as ripples once
    subdivided). Slower to converge, so give it more iterations.
    ignore: optional callable(point, poly_index) -> True for reference areas the cage should
    bridge over smoothly instead of following (capped holes, recessed lamps, badges).
    Returns dict(before=max_err, after=max_err, mean=mean_err) in object units.
    """
    stencils = build_stencils(bm, mirror)
    movable = [v for v in (verts if verts is not None else bm.verts) if v.is_valid]
    err0 = None
    last = (0.0, 0.0)
    for _it in range(max(1, iterations)):
        moves = {}
        errs = []
        bridge = []
        for v in movable:
            lp = limit_point(v, stencils[v])
            near = surf.nearest_poly(lp) if ignore is not None else surf.nearest(lp)
            if near is None:
                continue
            if ignore is not None and ignore(near[0], near[3]):
                bridge.append(v)
                continue
            d = near[0] - lp
            errs.append(d.length)
            moves[v] = d
        # bridged vertices are faired towards their neighbours instead of fitted
        for v in bridge:
            nb = [e.other_vert(v) for e in v.link_edges]
            if nb:
                avg = Vector()
                for w in nb:
                    avg += w.co
                moves[v] = (avg / len(nb) - v.co) * 0.5
        if err0 is None:
            err0 = max(errs) if errs else 0.0
        # low-pass the corrections: repeated half-and-half blends with the neighbours never
        # flip the sign of a correction (a plain heavier blend would, and diverge)
        for _p in range(int(round(max(0.0, min(1.0, smooth)) * 8))):
            blended = {}
            for v, d in moves.items():
                nb = [moves[w] for w in (e.other_vert(v) for e in v.link_edges) if w in moves]
                if nb:
                    avg = Vector()
                    for x in nb:
                        avg += x
                    blended[v] = (d + avg / len(nb)) * 0.5
                else:
                    blended[v] = d
            moves = blended
        for v, d in moves.items():
            co = v.co + d * step
            if mirror is not None and mirror.active:
                axes = mirror.on_plane_axes(v.co)
                co = mirror.snap(co)
                for a in axes:
                    co[a] = 0.0
            v.co = co
        last = (max(errs) if errs else 0.0, sum(errs) / len(errs) if errs else 0.0)
    # final residual
    errs = []
    for v in movable:
        lp = limit_point(v, stencils[v])
        near = surf.nearest_poly(lp) if ignore is not None else surf.nearest(lp)
        if near is not None and not (ignore is not None and ignore(near[0], near[3])):
            errs.append(near[2])
    return {"before": err0 or 0.0,
            "after": max(errs) if errs else last[0],
            "mean": (sum(errs) / len(errs)) if errs else last[1]}
