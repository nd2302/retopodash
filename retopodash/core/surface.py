# SPDX-License-Identifier: GPL-3.0-or-later
"""Surface queries against the reference mesh.

All public methods take and return coordinates in the *target* (retopo) object's local
space, so mesh operators never have to think about object transforms. Internally the BVH
lives in the reference object's local space and queries are transformed on the fly.
"""

import math

from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

# Cache of BVH trees keyed by reference object name. Invalidated by a depsgraph handler
# (see ``invalidate_cache``) whenever the reference geometry changes.
_BVH_CACHE = {}


def invalidate_cache(name=None):
    if name is None:
        _BVH_CACHE.clear()
    else:
        _BVH_CACHE.pop(name, None)
        _BVH_CACHE.pop((name, "pn"), None)


def _corner_normals(me):
    """Per-corner (split) normals, custom normals included, across Blender versions."""
    if hasattr(me, "corner_normals"):  # 4.1+
        return [Vector(n.vector) for n in me.corner_normals]
    me.calc_normals_split()
    return [Vector(l.normal) for l in me.loops]


class _PNData:
    """Triangles of the reference with their corner normals, for curved point-normal
    (PN) triangle evaluation: the smooth surface the model's shading describes, rather than
    its flat facets."""

    def __init__(self, ref, depsgraph):
        ev = ref.evaluated_get(depsgraph)
        me = ev.to_mesh()
        try:
            me.calc_loop_triangles()
            normals = _corner_normals(me)
            co = [v.co.copy() for v in me.vertices]
            self.tris = []
            self.poly = [lt.polygon_index for lt in me.loop_triangles]
            for lt in me.loop_triangles:
                vi = tuple(lt.vertices)
                li = tuple(lt.loops)
                self.tris.append((tuple(co[i] for i in vi), tuple(normals[l] for l in li)))
            self.bvh = BVHTree.FromPolygons(co, [tuple(lt.vertices) for lt in me.loop_triangles])
        finally:
            ev.to_mesh_clear()

    def evaluate(self, idx, hit):
        (p1, p2, p3), (n1, n2, n3) = self.tris[idx]
        # barycentric coordinates of the flat hit point
        v0, v1, v2 = p2 - p1, p3 - p1, hit - p1
        d00, d01, d11 = v0.dot(v0), v0.dot(v1), v1.dot(v1)
        d20, d21 = v2.dot(v0), v2.dot(v1)
        den = d00 * d11 - d01 * d01
        if abs(den) < 1e-20:
            return hit, n1
        b = (d11 * d20 - d01 * d21) / den
        c = (d00 * d21 - d01 * d20) / den
        a = 1.0 - b - c

        def w(pi, pj, ni):
            return (pj - pi).dot(ni)
        b210 = (2 * p1 + p2 - w(p1, p2, n1) * n1) / 3
        b120 = (2 * p2 + p1 - w(p2, p1, n2) * n2) / 3
        b021 = (2 * p2 + p3 - w(p2, p3, n2) * n2) / 3
        b012 = (2 * p3 + p2 - w(p3, p2, n3) * n3) / 3
        b102 = (2 * p3 + p1 - w(p3, p1, n3) * n3) / 3
        b201 = (2 * p1 + p3 - w(p1, p3, n1) * n1) / 3
        e = (b210 + b120 + b021 + b012 + b102 + b201) / 6
        v = (p1 + p2 + p3) / 3
        b111 = e + (e - v) / 2
        p = (p1 * a ** 3 + p2 * b ** 3 + p3 * c ** 3
             + b210 * 3 * a * a * b + b120 * 3 * a * b * b + b201 * 3 * a * a * c
             + b021 * 3 * b * b * c + b102 * 3 * a * c * c + b012 * 3 * b * c * c
             + b111 * 6 * a * b * c)
        n = n1 * a + n2 * b + n3 * c
        if n.length_squared == 0.0:
            n = (p2 - p1).cross(p3 - p1)
        return p, n.normalized()


def _reference_pn(ref, depsgraph):
    key = (ref.name, "pn")
    stamp = (len(ref.data.vertices), len(ref.data.polygons), tuple(round(v, 6) for v in ref.dimensions))
    hit = _BVH_CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    data = _PNData(ref, depsgraph)
    _BVH_CACHE[key] = (stamp, data)
    return data


def _reference_bvh(ref, depsgraph):
    key = ref.name
    stamp = (len(ref.data.vertices), len(ref.data.polygons), tuple(round(v, 6) for v in ref.dimensions))
    hit = _BVH_CACHE.get(key)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    eval_ref = ref.evaluated_get(depsgraph)
    bvh = BVHTree.FromObject(eval_ref, depsgraph)
    _BVH_CACHE[key] = (stamp, bvh)
    return bvh


class SurfaceError(RuntimeError):
    pass


class Surface:
    """Nearest-point and ray queries on a reference mesh, expressed in a target object's space."""

    def __init__(self, reference, target, depsgraph, use_cache=True, smooth=False):
        if reference is None:
            raise SurfaceError("No reference object set")
        if reference.type != 'MESH':
            raise SurfaceError("Reference '%s' is not a mesh" % reference.name)
        if target is not None and reference == target:
            raise SurfaceError("The reference cannot be the retopo object itself")
        if use_cache:
            self.bvh = _reference_bvh(reference, depsgraph)
        else:
            self.bvh = BVHTree.FromObject(reference.evaluated_get(depsgraph), depsgraph)
        if self.bvh is None:
            raise SurfaceError("Could not build a search tree for '%s'" % reference.name)
        # smooth=True: nearest points land on the curved surface implied by the reference's
        # normals (custom normals of game/render models), not on its flat facets
        self.pn = _reference_pn(reference, depsgraph) if smooth else None
        self.reference = reference
        tgt_mat = target.matrix_world.copy() if target is not None else Matrix.Identity(4)
        ref_mat = reference.matrix_world.copy()
        # point transforms
        self.to_ref = ref_mat.inverted_safe() @ tgt_mat
        self.to_tgt = self.to_ref.inverted_safe()
        # direction transforms
        self.dir_to_ref = self.to_ref.to_3x3()
        self.dir_to_tgt = self.to_tgt.to_3x3()
        # normal transforms (inverse transpose)
        self.nrm_to_tgt = self.to_ref.to_3x3().transposed()
        self.nrm_to_ref = self.to_tgt.to_3x3().transposed()
        # size of the reference in target space, used for sensible defaults
        bb = [self.to_tgt @ Vector(c) for c in reference.bound_box]
        lo = Vector((min(p.x for p in bb), min(p.y for p in bb), min(p.z for p in bb)))
        hi = Vector((max(p.x for p in bb), max(p.y for p in bb), max(p.z for p in bb)))
        self.bounds_min, self.bounds_max = lo, hi
        self.diagonal = max((hi - lo).length, 1e-9)

    # ------------------------------------------------------------------ queries
    def _n_out(self, n_ref):
        n = self.nrm_to_tgt @ n_ref
        if n.length_squared == 0.0:
            return Vector((0.0, 0.0, 1.0))
        return n.normalized()

    def nearest(self, co, max_dist=None):
        """Closest point on the surface. Returns (co, normal, dist) or None."""
        q = self.to_ref @ Vector(co)
        tree = self.pn.bvh if self.pn is not None else self.bvh
        if max_dist is None:
            hit, nrm, _idx, _d = tree.find_nearest(q)
        else:
            hit, nrm, _idx, _d = tree.find_nearest(q, max_dist)
        if hit is None:
            return None
        if self.pn is not None:
            hit, nrm = self.pn.evaluate(_idx, hit)
        p = self.to_tgt @ hit
        return p, self._n_out(nrm), (p - Vector(co)).length

    def nearest_poly(self, co):
        """Like nearest, plus the reference polygon index: (co, normal, dist, poly) or None."""
        q = self.to_ref @ Vector(co)
        if self.pn is not None:
            hit, nrm, idx, _d = self.pn.bvh.find_nearest(q)
            if hit is None:
                return None
            poly = self.pn.poly[idx]
            hit, nrm = self.pn.evaluate(idx, hit)
        else:
            hit, nrm, poly, _d = self.bvh.find_nearest(q)
            if hit is None:
                return None
        p = self.to_tgt @ hit
        return p, self._n_out(nrm), (p - Vector(co)).length, poly

    def ray(self, origin, direction, max_dist=None):
        """First hit along a ray. Returns (co, normal, dist) or None."""
        o = self.to_ref @ Vector(origin)
        d = self.dir_to_ref @ Vector(direction)
        if d.length_squared == 0.0:
            return None
        d.normalize()
        if max_dist is None:
            hit, nrm, _idx, _dist = self.bvh.ray_cast(o, d)
        else:
            # convert the distance limit into reference space
            scale = (self.dir_to_ref @ (Vector(direction).normalized() * max_dist)).length
            hit, nrm, _idx, _dist = self.bvh.ray_cast(o, d, scale)
        if hit is None:
            return None
        p = self.to_tgt @ hit
        return p, self._n_out(nrm), (p - Vector(origin)).length

    def project(self, co, hint=None, max_dist=None):
        """Put a point on the surface.

        With a ``hint`` direction the point is projected along that line (both ways, closest
        hit wins), which keeps vertices on the intended side of thin features. Falls back to
        the nearest surface point when the line misses, so a vertex never shoots off into
        space.
        Returns (co, normal).
        """
        co = Vector(co)
        if hint is not None and Vector(hint).length_squared > 0.0:
            h = Vector(hint).normalized()
            limit = max_dist if max_dist is not None else self.diagonal * 0.25
            best = None
            for d in (h, -h):
                r = self.ray(co, d, limit)
                if r is not None and (best is None or r[2] < best[2]):
                    best = r
            near = self.nearest(co)
            if best is not None:
                # Guard: a ray can slip through a crack and land far away while the true
                # surface is right next to us. Prefer the nearest point in that case.
                if near is not None and best[2] > 4.0 * near[2] + 1e-9 and best[2] > 1e-6:
                    return near[0], near[1]
                if self.pn is not None:
                    smooth = self.nearest(best[0])
                    if smooth is not None:
                        return smooth[0], smooth[1]
                return best[0], best[1]
            if near is not None:
                return near[0], near[1]
            return co, h
        near = self.nearest(co)
        if near is None:
            return co, Vector((0.0, 0.0, 1.0))
        return near[0], near[1]

    def normal_at(self, co, radius=None):
        """Averaged surface normal around ``co``. Smoother than a single face normal on
        noisy scans."""
        co = Vector(co)
        near = self.nearest(co)
        if near is None:
            return Vector((0.0, 0.0, 1.0))
        if not radius:
            return near[1]
        q = self.to_ref @ near[0]
        r_ref = (self.dir_to_ref @ Vector((radius, 0.0, 0.0))).length
        acc = Vector()
        hits = self.bvh.find_nearest_range(q, r_ref)
        if len(hits) > 400:
            hits = hits[:: max(1, len(hits) // 400)]
        ref_n = self.nrm_to_ref @ near[1]
        for _p, n, _i, _d in hits:
            # keep both sides of a sharp crease, drop the far wall of thin shells
            if n is not None and n.dot(ref_n) > -0.3 * n.length * ref_n.length:
                acc += n
        if acc.length_squared == 0.0:
            return near[1]
        return self._n_out(acc)

    def distance(self, co):
        near = self.nearest(co)
        return math.inf if near is None else near[2]
