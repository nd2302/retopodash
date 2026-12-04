# SPDX-License-Identifier: GPL-3.0-or-later
"""Scripting API (used by the Claude skill through the Blender MCP connection, or your own
scripts). Every function works in Object or Edit mode and takes explicit objects, so nothing
depends on which viewport has focus.

    import sys
    rd = sys.modules[next(n for n in sys.modules if n.endswith("retopodash.api"))]
    ret = rd.setup(bpy.data.objects["Scan"])
    rd.strip(ret, [(0.2, -2.1, 0.7), (0.5, -2.1, 0.72), (0.8, -2.05, 0.7)], width=0.05)

Coordinates passed in and returned are world space unless the name says otherwise.
"""

import bpy
from mathutils import Vector

from . import ops_check, ops_finish, ops_setup
from .common import GUIDE_TAG, RETOPO_TAG
from .core import dxf, mesh_ops
from .core.bm_utils import (Mirror, OpError, edge_chains, is_open_edge, object_bmesh,
                            select_only)
from .core.surface import Surface

__all__ = [
    "setup", "reference_of", "surface", "strip", "extrude", "fill", "bridge", "relax", "space",
    "project", "trace_guide", "feature_lines", "check", "open_loops", "select", "export_dxf",
    "summary", "points_on_surface", "line_on_surface", "view", "OpError", "fit_subdivision",
    "deviation", "crease", "chain_edges", "extract_panel", "extract_region", "auto_quads",
]


def reference_of(obj):
    """The reference a retopo object was set up on (or the scene's reference), or None."""
    name = obj.get(RETOPO_TAG)
    if name and name in bpy.data.objects:
        return bpy.data.objects[name]
    for m in obj.modifiers:
        if m.type == 'SHRINKWRAP' and m.target is not None:
            return m.target
    scene_ref = getattr(bpy.context.scene, "retopodash", None)
    if scene_ref is not None and scene_ref.reference is not None:
        return scene_ref.reference
    raise OpError("%s has no reference" % obj.name)


def surface(obj, reference=None):
    """A surface query helper (nearest point, ray, projection) for ``obj`` against its
    reference, in ``obj``'s local space. Mostly for your own tools built on RetopoDash."""
    ref = reference or reference_of(obj)
    return Surface(ref, obj, bpy.context.evaluated_depsgraph_get())


def _mirror(obj, bm, surf, sample_points=None):
    return Mirror.from_object(obj, bm, size_hint=surf.diagonal, sample_points=sample_points)


def _local(obj, pts):
    inv = obj.matrix_world.inverted_safe()
    return [inv @ Vector(p) for p in pts]


def _edges_from(bm, edge_indices):
    bm.edges.ensure_lookup_table()
    if edge_indices is None:
        return [e for e in bm.edges if e.select]
    return [bm.edges[i] for i in edge_indices]


def _settings():
    return bpy.context.scene.retopodash


# --------------------------------------------------------------------------- setup

def setup(reference, name="", axis='X', symmetry='WORLD', wrap='NEAREST', subdivision=False,
          in_front=True, edge_length=None, snapping=True):
    """Create a retopo object on ``reference``. Returns the new object (left in Object mode).

    symmetry: 'WORLD' | 'REFERENCE' | 'CURSOR' (where the mirror plane goes).
    """
    scene = bpy.context.scene
    s = scene.retopodash
    s.reference = reference
    ops_setup.apply_size_defaults(s, reference, force=True)
    if edge_length:
        s.edge_length = edge_length
        s.strip_width = edge_length
    origin = ops_setup.symmetry_origin(scene, reference, symmetry)
    coll = reference.users_collection[0] if reference.users_collection else scene.collection
    obj = ops_setup.build_retopo_object(scene, coll, reference, name, axis, origin, wrap,
                                        0.0004, subdivision, in_front)
    if snapping:
        ops_setup.configure_snapping(scene, True)
    return obj


# --------------------------------------------------------------------------- building

def strip(obj, points, width=None, spacing=None, cross=1, closed=None, exact=False,
          segments=None):
    """Lay a strip (width > 0) or edge chain (width == 0) along world-space ``points``.

    segments: force the number of segments along the stroke (so two chains that will be
    bridged or filled against each other get matching counts)."""
    s = _settings()
    width = s.strip_width if width is None else width
    spacing = s.edge_length if spacing is None else spacing
    surf = surface(obj)
    pts = _local(obj, points)
    with object_bmesh(obj) as bm:
        mirror = _mirror(obj, bm, surf, sample_points=pts)
        res = mesh_ops.build_strip(bm, surf, pts, width, spacing=spacing, segments=segments,
                                   cross=cross, closed=closed, mirror=mirror, exact=exact)
        bm.normal_update()
        out = {"verts": len(res["verts"]), "faces": len(res["faces"]),
               "segments": res["segments"], "closed": res["closed"]}
    return out


def extrude(obj, edge_indices=None, distance=None, rows=1, flip=False, toward=None,
            auto_merge=None):
    """Surface Extrude the given open edges (default: the selected ones)."""
    s = _settings()
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        edges = [e for e in _edges_from(bm, edge_indices) if is_open_edge(e)]
        mirror = _mirror(obj, bm, surf)
        tw = _local(obj, [toward])[0] if toward is not None else None
        res = mesh_ops.surface_extrude(
            bm, surf, edges, distance=distance, rows=rows, flip=flip, toward=tw, mirror=mirror,
            auto_merge=s.auto_merge if auto_merge is None else auto_merge)
        bm.normal_update()
        bm.edges.index_update()
        out = {"faces": len(res["faces"]), "merged": res["merged"],
               "open_edges": [e.index for e in res["edges"]], "distance": res["distance"]}
    return out


def fill(obj, edge_indices=None, relax_iterations=8, corners=None, adapt=0.0):
    """Grid-fill closed loop(s). corners: optional four world points naming the grid corners.
    adapt (0 to 1.5): gather rows where the surface bends (support loops at lips and creases)
    instead of spacing them evenly."""
    surf = surface(obj)
    hint = _local(obj, corners) if corners else None
    with object_bmesh(obj) as bm:
        edges = [e for e in _edges_from(bm, edge_indices) if is_open_edge(e)]
        mirror = _mirror(obj, bm, surf)
        res = mesh_ops.fill(bm, surf, edges, mirror=mirror, relax_iterations=relax_iterations,
                            corners=hint, adapt=adapt)
        bm.normal_update()
        out = {"faces": len(res["faces"]), "loops": res["loops"], "info": res["info"]}
    return out


def bridge(obj, edge_indices=None, cuts=0, relax_iterations=3):
    """Rows of quads between two edge chains or loops (default: the selected edges), lying
    on the surface. Both need the same vertex count. cuts: extra rows in between."""
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        edges = _edges_from(bm, edge_indices)
        mirror = _mirror(obj, bm, surf)
        res = mesh_ops.bridge(bm, surf, edges, cuts=cuts, mirror=mirror,
                              relax_iterations=relax_iterations)
        bm.normal_update()
        out = {"faces": len(res["faces"]), "uneven": res["uneven"]}
    return out


def relax(obj, vert_indices=None, iterations=6, strength=0.5, keep_boundary=True):
    """Even out vertex spacing without leaving the surface (default: all vertices).
    Returns how many vertices moved."""
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        bm.verts.ensure_lookup_table()
        verts = list(bm.verts) if vert_indices is None else [bm.verts[i] for i in vert_indices]
        mirror = _mirror(obj, bm, surf)
        n = mesh_ops.relax(bm, surf, verts, iterations=iterations, strength=strength,
                           keep_boundary=keep_boundary, mirror=mirror)
        bm.normal_update()
    return n


def space(obj, edge_indices=None):
    """Space the vertices of edge chains evenly along themselves, on the surface."""
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        edges = _edges_from(bm, edge_indices)
        mirror = _mirror(obj, bm, surf)
        n = mesh_ops.space(bm, surf, edges, mirror=mirror)
    return n


def project(obj, vert_indices=None):
    """Put vertices back on the reference surface (default: all of them)."""
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        bm.verts.ensure_lookup_table()
        verts = list(bm.verts) if vert_indices is None else [bm.verts[i] for i in vert_indices]
        mirror = _mirror(obj, bm, surf)
        n = mesh_ops.project_verts(bm, surf, verts, mirror=mirror)
    return n


# --------------------------------------------------------------------------- guides

def feature_lines(reference=None, angle_deg=30.0, smoothing=0, min_length=0.03, boundary=True):
    """Detect creases on the reference and (re)build the guide object. Returns it.

    angle_deg: minimum angle between faces; smoothing: normal smoothing passes for noisy
    scans (2-6); min_length: drop crease lines shorter than this fraction of the part size.
    """
    s = _settings()
    if reference is not None:
        s.reference = reference
    s.feature_angle = angle_deg * 3.141592653589793 / 180.0
    s.feature_smoothing = smoothing
    s.feature_min_length = min_length
    s.feature_boundary = boundary
    guide, _n = ops_check.build_guides(bpy.context, s.reference, angle_deg, smoothing,
                                       min_length, boundary)
    return guide


def trace_guide(obj, world_point, width=0.0, spacing=None, stop_at_corners=False):
    """Turn the guide line nearest to ``world_point`` into retopo geometry."""
    s = _settings()
    ref = reference_of(obj)
    guide = next((o for o in bpy.context.scene.objects
                  if o.get(GUIDE_TAG) == ref.name), None)
    if guide is None:
        raise OpError("Run feature_lines() first")
    surf = surface(obj)
    with object_bmesh(obj) as bm:
        made = ops_check.trace_chain(bpy.context, obj, bm, surf, guide, Vector(world_point),
                                     width, spacing or s.edge_length, stop_at_corners)
        bm.normal_update()
        out = [{"verts": len(m["verts"]), "faces": len(m["faces"]), "closed": m["closed"]}
               for m in made]
    return out


# --------------------------------------------------------------------------- inspection

def check(obj, tolerance=None):
    """Topology report: faces, quads, quad_ratio, max_deviation and counts per issue:
    NGONS, TRIS, POLES (3 or 5 edges), POLES_BAD (6+), STRETCHED, SIZE (outliers), FLIPPED,
    OFF_SURFACE (beyond ``tolerance``), NONMANIFOLD, LOOSE and CROSSED."""
    s = _settings()
    if tolerance is not None:
        s.check_tolerance = tolerance
    rep = ops_check.run_report(bpy.context, obj)
    return dict(rep["counts"])


def open_loops(obj):
    """Open borders of the retopo mesh as chains: list of dicts with world-space points,
    edge indices and whether they are closed loops. Helps decide what to extrude or fill."""
    mw = obj.matrix_world
    with object_bmesh(obj, write=False) as bm:
        bm.edges.index_update()
        bm.verts.index_update()
        surf = None
        try:
            surf = surface(obj)
        except OpError:
            pass
        mirror = _mirror(obj, bm, surf) if surf else Mirror()
        edges = [e for e in bm.edges if is_open_edge(e)]
        if mirror.active:
            # borders lying on the symmetry plane are closed by the mirror
            edges = [e for e in edges
                     if not all(abs(v.co[a]) <= mirror.eps for v in e.verts for a in mirror.axes)]
        out = []
        for verts, es, closed in edge_chains(edges):
            out.append({
                "closed": closed,
                "loose": all(not e.link_faces for e in es),
                "vert_count": len(verts),
                "edge_indices": [e.index for e in es],
                "points": [tuple(round(c, 5) for c in (mw @ v.co)) for v in verts],
            })
    return out


def select(obj, verts=(), edges=(), faces=()):
    """Select exactly these vertex, edge and face indices (handy to hand work back to the
    user in Edit Mode)."""
    with object_bmesh(obj) as bm:
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        select_only(bm, [bm.verts[i] for i in verts], [bm.edges[i] for i in edges],
                    [bm.faces[i] for i in faces])


def summary(obj):
    """Counts of vertices, edges, faces and open edges, plus the modifier stack."""
    with object_bmesh(obj, write=False) as bm:
        n_open = sum(1 for e in bm.edges if is_open_edge(e))
        out = {"name": obj.name, "verts": len(bm.verts), "edges": len(bm.edges),
               "faces": len(bm.faces), "open_edges": n_open, "mode": obj.mode,
               "modifiers": [(m.name, m.type) for m in obj.modifiers]}
    try:
        out["reference"] = reference_of(obj).name
    except OpError:
        out["reference"] = None
    return out


def export_dxf(obj, path, units='MM', mode='LINES', modifiers='NONE'):
    pts, edges = ops_finish._export_mesh_data(bpy.context, obj, modifiers)
    us = bpy.context.scene.unit_settings
    scale = us.scale_length if us.system != 'NONE' else 1.0
    return dxf.write_dxf(path, pts, edges, unit=units, mode=mode, metres_per_bu=scale)


# --------------------------------------------------------------------------- helpers for planning

def points_on_surface(obj, points, direction=None):
    """Put world-space points on the reference of ``obj`` (a retopo object or the reference
    itself). With ``direction`` (e.g. (0, 1, 0) = looking from the front) each point is
    projected along that line, like clicking in that view; otherwise the nearest surface
    point is used. Returns world-space points (misses are dropped)."""
    ref = obj if obj.get(RETOPO_TAG) is None and not any(
        m.type == 'SHRINKWRAP' for m in obj.modifiers) else reference_of(obj)
    surf = Surface(ref, None, bpy.context.evaluated_depsgraph_get())
    out = []
    for p in points:
        p = Vector(p)
        if direction is not None:
            d = Vector(direction).normalized()
            hit = surf.ray(p - d * surf.diagonal * 2.0, d)
            if hit is None:
                continue
            out.append(tuple(hit[0]))
        else:
            near = surf.nearest(p)
            if near is not None:
                out.append(tuple(near[0]))
    return out


def line_on_surface(obj, start, end, direction=None, count=24):
    """``count`` points from ``start`` to ``end`` (world space) dropped onto the reference.
    Typical use: line_on_surface(ret, (0, -3, 0.7), (0.8, -3, 0.68), direction=(0, 1, 0))
    traces what you would draw across the front of a car in Front view."""
    a, b = Vector(start), Vector(end)
    pts = [a.lerp(b, i / max(1, count - 1)) for i in range(count)]
    return points_on_surface(obj, pts, direction)


def view(target=None, direction='ISO', zoom=1.0, perspective=True):
    """Point the first 3D viewport at ``target`` (object or (x, y, z)). direction: FRONT,
    BACK, LEFT, RIGHT, TOP, BOTTOM or ISO. Handy before taking a screenshot."""
    import math
    from mathutils import Euler
    win = bpy.context.window or bpy.context.window_manager.windows[0]
    area = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None)
    if area is None:
        raise OpError("No 3D viewport open")
    rv3d = area.spaces.active.region_3d
    if target is None:
        target = bpy.context.active_object
    if hasattr(target, "matrix_world"):
        corners = [target.matrix_world @ Vector(c) for c in target.bound_box]
        centre = sum(corners, Vector()) / 8.0
        size = max((max(c[i] for c in corners) - min(c[i] for c in corners)) for i in range(3))
    else:
        centre, size = Vector(target), 1.0
    rot = {
        'FRONT': (math.radians(90), 0, 0), 'BACK': (math.radians(90), 0, math.radians(180)),
        'RIGHT': (math.radians(90), 0, math.radians(90)),
        'LEFT': (math.radians(90), 0, math.radians(-90)),
        'TOP': (0, 0, 0), 'BOTTOM': (math.radians(180), 0, 0),
        'ISO': (math.radians(65), 0, math.radians(-35)),
    }[direction.upper()]
    rv3d.view_rotation = Euler(rot, 'XYZ').to_quaternion()
    rv3d.view_location = centre
    rv3d.view_distance = max(size, 1e-3) * 1.6 / max(zoom, 1e-3)
    rv3d.view_perspective = 'PERSP' if perspective else 'ORTHO'
    area.tag_redraw()
    return {"centre": tuple(centre), "distance": rv3d.view_distance}


# --------------------------------------------------------------------------- smooth result

def fit_subdivision(obj, levels=2, iterations=30, corner_angle=30.0, smooth=0.5,
                    use_normals=True, cap_margin=0.015, ignore=None):
    """Fit the cage so its Subdivision Surface result lies on the reference (removes the
    Shrinkwrap, adds Subdivision, shades smooth, creases border corners sharper than
    ``corner_angle`` degrees). ``smooth`` (0 to 0.95) keeps reference facets and scan noise
    out of the cage. ``use_normals`` fits to the smooth surface the reference's normals
    describe (custom normals of game models) instead of its facets.
    Holes capped by ``extract_panel`` (and the recess within ``cap_margin`` of them) are
    bridged smoothly instead of followed; ``ignore`` adds world-space spheres
    [((x, y, z), radius), ...] to bridge over as well (badges, lamps, grooves).
    Returns {before, after, mean, corners} in metres."""
    return ops_finish.fit_cage(bpy.context, obj, levels=levels, iterations=iterations,
                               corner_angle=corner_angle, smooth=smooth,
                               use_normals=use_normals, cap_margin=cap_margin, ignore=ignore)


def deviation(obj, reference=None, levels=None, samples=20000):
    """How far the evaluated retopo (with its modifiers, or with a temporary Subdivision at
    ``levels``) is from the reference, both ways, in metres:
    {to_ref: {mean, p95, max}, from_ref: {mean, p95, max}}. ``from_ref`` catches detail the
    retopo misses; ``to_ref`` catches retopo that floats off the surface."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    ref = reference or reference_of(obj)
    if ref is None:
        raise OpError("No reference")
    tmp = None
    state = {}
    if levels:
        for m in obj.modifiers:
            if m.type in ('SUBSURF', 'SOLIDIFY'):
                state[m.name] = m.show_viewport
                m.show_viewport = False
        tmp = obj.modifiers.new("_sr_dev", 'SUBSURF')
        tmp.levels = levels
        try:
            tmp.boundary_smooth = 'PRESERVE_CORNERS'
        except (AttributeError, TypeError):
            pass
    else:
        for m in obj.modifiers:
            if m.type == 'SOLIDIFY':
                state[m.name] = m.show_viewport
                m.show_viewport = False
    try:
        dg = bpy.context.evaluated_depsgraph_get()
        dg.update()

        def world_bm(o):
            ev = o.evaluated_get(dg)
            me = ev.to_mesh()
            bm = bmesh.new()
            bm.from_mesh(me)
            bm.transform(o.matrix_world)
            ev.to_mesh_clear()
            return bm
        bm_r, bm_f = world_bm(obj), world_bm(ref)
    finally:
        if tmp is not None:
            obj.modifiers.remove(tmp)
        for name, v in state.items():
            obj.modifiers[name].show_viewport = v
    t_r, t_f = BVHTree.FromBMesh(bm_r), BVHTree.FromBMesh(bm_f)

    def sample(bm):
        pts = [v.co.copy() for v in bm.verts] + [f.calc_center_median() for f in bm.faces]
        step = max(1, len(pts) // samples)
        return pts[::step]

    def stats(pts, tree):
        d = sorted((tree.find_nearest(p)[3] or 0.0) for p in pts)
        if not d:
            return {"mean": 0.0, "p95": 0.0, "max": 0.0}
        return {"mean": sum(d) / len(d), "p95": d[int(0.95 * (len(d) - 1))], "max": d[-1]}
    out = {"to_ref": stats(sample(bm_r), t_f), "from_ref": stats(sample(bm_f), t_r)}
    bm_r.free()
    bm_f.free()
    return out


def crease(obj, edge_indices, value=1.0):
    """Set the subdivision crease of edges (1 = sharp line, like a panel lip). Fit to
    Subdivision honours it. Returns how many edges were set."""
    with object_bmesh(obj) as bm:
        lay = bm.edges.layers.float.get("crease_edge") or bm.edges.layers.float.new("crease_edge")
        bm.edges.ensure_lookup_table()
        n = 0
        for i in edge_indices:
            bm.edges[i][lay] = value
            n += 1
    return n


def chain_edges(obj, points, tolerance=None):
    """Edge indices of the path through the vertices nearest to the world ``points``
    (consecutive points are joined by their shortest edge path). Use it to pick a line you
    laid earlier, e.g. to crease it."""
    import bmesh
    from mathutils.kdtree import KDTree
    inv = obj.matrix_world.inverted_safe()
    me = obj.data
    kd = KDTree(len(me.vertices))
    for v in me.vertices:
        kd.insert(v.co, v.index)
    kd.balance()
    ids = []
    for p in points:
        co, i, d = kd.find(inv @ Vector(p))
        if i is not None and (tolerance is None or d <= tolerance) and (not ids or ids[-1] != i):
            ids.append(i)
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    out = []
    for a, b in zip(ids[:-1], ids[1:]):
        va, vb = bm.verts[a], bm.verts[b]
        e = bm.edges.get((va, vb))
        if e is not None:
            out.append(e.index)
            continue
        # short breadth-first search for a path
        prev = {va: None}
        frontier = [va]
        found = False
        for _depth in range(8):
            nxt = []
            for v in frontier:
                for ed in v.link_edges:
                    w = ed.other_vert(v)
                    if w not in prev:
                        prev[w] = (v, ed)
                        if w is vb:
                            found = True
                            break
                        nxt.append(w)
                if found:
                    break
            if found:
                break
            frontier = nxt
        if found:
            w = vb
            while prev[w] is not None:
                v, ed = prev[w]
                out.append(ed.index)
                w = v
    bm.free()
    return sorted(set(out))


def _bulge_cap(rim, cap_verts, cap_faces):
    """A Laplacian cap is flat (a soap film). Lift it onto a quadric fitted to the panel
    around the hole so the cap carries on the panel's curvature."""
    import numpy as np
    ring = set(rim)
    for _ in range(2):
        ring |= {e.other_vert(v) for v in list(ring) for e in v.link_edges
                 if e.other_vert(v) not in cap_verts}
    pts = np.array([tuple(v.co) for v in ring])
    if len(pts) < 8:
        return
    nrm = Vector()
    for v in rim:
        for f in v.link_faces:
            if f not in cap_faces:
                nrm += f.normal
    if nrm.length_squared == 0.0:
        return
    nrm.normalize()
    o = Vector(pts.mean(axis=0))
    u = nrm.orthogonal().normalized()
    w = nrm.cross(u)
    loc = [((Vector(p) - o).dot(u), (Vector(p) - o).dot(w), (Vector(p) - o).dot(nrm)) for p in pts]
    A = np.array([[x * x, x * y, y * y, x, y, 1.0] for x, y, _z in loc])
    b = np.array([z for _x, _y, z in loc])
    coef, *_ = np.linalg.lstsq(A, b, rcond=None)
    for v in cap_verts:
        d = v.co - o
        x, y = d.dot(u), d.dot(w)
        z = float(np.dot(coef, [x * x, x * y, y * y, x, y, 1.0]))
        v.co = o + u * x + w * y + nrm * z


def extract_panel(source, point, name=None, weld=0.0003, cap_holes=True, max_hole=None):
    """Copy one panel of a downloaded model into its own clean reference object.

    point: a world position on the panel (the mesh island under it is taken). The copy is
    welded (game and render models split vertices along every seam), and holes inside the
    panel (badges, lights, cameras) are capped with smooth patches so a retopo laid over
    them is not pulled in. The outer border is left open. ``max_hole`` (metres of rim
    length) leaves bigger openings open. The source object is not changed.
    Returns the new object."""
    import bmesh
    from mathutils.bvhtree import BVHTree
    from mathutils.kdtree import KDTree
    from .core.surface import _corner_normals
    bm = bmesh.new()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = source.evaluated_get(dg)
    me = ev.to_mesh()
    # remember the model's shading normals per face corner, to put them back on the copy
    mw = source.matrix_world
    nmat = mw.to_3x3().inverted_safe().transposed()
    src_normals = _corner_normals(me)
    src_faces = []
    for poly in me.polygons:
        corners = [(mw @ me.vertices[me.loops[li].vertex_index].co,
                    (nmat @ src_normals[li]).normalized()) for li in poly.loop_indices]
        src_faces.append(corners)
    face_kd = KDTree(len(me.polygons))
    for poly in me.polygons:
        face_kd.insert(mw @ poly.center, poly.index)
    face_kd.balance()
    bm.from_mesh(me)
    ev.to_mesh_clear()
    bm.transform(mw)
    cap_lay = bm.faces.layers.int.new("retopodash_cap")
    if weld:
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=weld)
    bm.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(bm)
    hit = tree.find_nearest(Vector(point))
    if hit[2] is None:
        bm.free()
        raise OpError("No surface near that point")
    seed = bm.faces[hit[2]]
    keep = {seed}
    stack = [seed]
    while stack:
        f = stack.pop()
        for e in f.edges:
            for g in e.link_faces:
                if g not in keep:
                    keep.add(g)
                    stack.append(g)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f not in keep], context='FACES')
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
    capped = 0
    if cap_holes:
        loops = []
        used = set()
        for e in bm.edges:
            if not e.is_boundary or e in used:
                continue
            chain = [e]
            used.add(e)
            start, v = e.verts[0], e.verts[1]
            while v is not start:
                nx = [x for x in v.link_edges if x.is_boundary and x not in used]
                if not nx:
                    break
                used.add(nx[0])
                chain.append(nx[0])
                v = nx[0].other_vert(v)
            loops.append(chain)
        loops.sort(key=lambda l: -sum(x.calc_length() for x in l))
        holes = [ch for ch in loops[1:]
                 if max_hole is None or sum(x.calc_length() for x in ch) <= max_hole]
        # every bmesh operator touches the whole mesh, so all holes are capped in one batch
        # (a scan can have hundreds of small holes)
        rim_edges = {e for ch in holes for e in ch}
        if holes:
            faces = bmesh.ops.holes_fill(bm, edges=list(rim_edges), sides=0)["faces"]
            tri = bmesh.ops.triangulate(bm, faces=faces)["faces"] if faces else []
            inner_edges = list({e for f in tri for e in f.edges if e not in rim_edges})
            seeds = [f for f in tri if f.is_valid]
            if inner_edges:
                r2 = bmesh.ops.subdivide_edges(bm, edges=inner_edges, cuts=2,
                                               use_grid_fill=True)
                seeds += [g for g in r2["geom"] if isinstance(g, bmesh.types.BMFace)]
            # group the new faces into caps: flood without crossing a rim
            caps = []
            seen = set()
            for s0 in seeds:
                if not s0.is_valid or s0 in seen or s0 in keep:
                    continue
                cap = set()
                stack = [s0]
                while stack:
                    f = stack.pop()
                    if f in cap:
                        continue
                    cap.add(f)
                    for ed in f.edges:
                        if ed in rim_edges:
                            continue
                        for g in ed.link_faces:
                            if g not in cap and g not in keep:
                                stack.append(g)
                seen |= cap
                caps.append(cap)
            capped = len(caps)
            all_rim = {v for e in rim_edges for v in e.verts}
            cap_verts_all = [v for cap in caps for f in cap for v in f.verts if v not in all_rim]
            cap_verts_all = list(set(cap_verts_all))
            if cap_verts_all:
                for _ in range(60):
                    bmesh.ops.smooth_vert(bm, verts=cap_verts_all, factor=0.5,
                                          use_axis_x=True, use_axis_y=True, use_axis_z=True)
            for cap in caps:
                cv = {v for f in cap for v in f.verts if v not in all_rim}
                rim = {v for f in cap for v in f.verts if v in all_rim}
                if cv and len(rim) >= 3:
                    _bulge_cap(rim, cv, cap)
                for f in cap:
                    f[cap_lay] = 1
                keep |= cap
    me_new = bpy.data.meshes.new(name or (source.name + "_panel"))
    bm.to_mesh(me_new)
    bm.free()
    # carry the model's shading normals over (caps get plain smooth normals)
    caps = me_new.attributes.get("retopodash_cap")
    loop_normals = []
    for poly in me_new.polygons:
        poly.use_smooth = True
    for poly in me_new.polygons:
        is_cap = caps is not None and caps.data[poly.index].value
        src = None
        if not is_cap:
            _co, fi, _d = face_kd.find(poly.center)
            src = src_faces[fi] if fi is not None else None
        for li in poly.loop_indices:
            if src is None:
                loop_normals.append((0.0, 0.0, 0.0))
                continue
            vco = me_new.vertices[me_new.loops[li].vertex_index].co
            best = min(src, key=lambda c: (c[0] - vco).length_squared)
            loop_normals.append(tuple(best[1]))
    try:
        me_new.normals_split_custom_set(loop_normals)
    except (RuntimeError, TypeError, ValueError):
        pass
    obj = bpy.data.objects.new(me_new.name, me_new)
    coll = source.users_collection[0] if source.users_collection else bpy.context.scene.collection
    coll.objects.link(obj)
    obj["retopodash_panel_caps"] = capped
    return obj



def extract_region(source, point, gap_width=0.004, threshold=0.04, max_distance=None,
                   name=None, cap_holes=True, max_hole=None, max_turn=None, opening=0.0):
    """Cut one panel out of a scan (or any mesh where the panel is joined to its
    neighbours) by growing from ``point`` until it meets a panel gap, step or sharp crease.

    The surface is tested for how much its normals spread within ``gap_width`` (metres) of
    each point: a gently curved panel, even a noisy scan of one, hardly spreads, while the
    walls of a panel gap do. ``threshold`` (0 to 1, the shortfall of the mean normal) sets
    where growth stops: lower it if the region leaks into the next panel, raise it if it
    stops short on a noisy scan. max_distance: optional limit (m) from the seed. Holes inside
    the region (vents, badges, unscanned spots) are capped smoothly like ``extract_panel``.
    max_turn: optional limit (degrees) on how far the surface may turn away from the way it
    faces at the seed, to keep returns and flanges round the back of a panel out.
    opening: trims slivers and ragged flaps narrower than about twice this (metres) off the
    region's edge, leaving a cleaner outline to retopologise.
    Returns the new reference object (``retopodash_region_faces`` says how many faces were
    taken)."""
    import numpy as np
    dg = bpy.context.evaluated_depsgraph_get()
    ev = source.evaluated_get(dg)
    me = ev.to_mesh()
    try:
        me.calc_loop_triangles()
        nv = len(me.vertices)
        co = np.empty(nv * 3)
        me.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        nt = len(me.loop_triangles)
        tri = np.empty(nt * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("vertices", tri)
        tri = tri.reshape(-1, 3)
    finally:
        ev.to_mesh_clear()
    mw = np.array(source.matrix_world)
    co = co @ mw[:3, :3].T + mw[:3, 3]
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    fn = np.cross(b - a, c - a)
    vn = np.zeros((nv, 3))
    for k in range(3):
        np.add.at(vn, tri[:, k], fn)
    vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-30)
    e = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    e.sort(axis=1)
    ue = np.unique(e, axis=0)
    elen = np.linalg.norm(co[ue[:, 0]] - co[ue[:, 1]], axis=1)
    step = float(np.median(elen)) if elen.size else 1.0
    rings = int(min(40, max(1, round(gap_width / max(step, 1e-9)))))
    deg = np.bincount(ue.ravel(), minlength=nv).astype(float)
    # mean of the unit normals over a neighbourhood of about gap_width
    m = vn.copy()
    for _ in range(rings):
        acc = m.copy()
        np.add.at(acc, ue[:, 0], m[ue[:, 1]])
        np.add.at(acc, ue[:, 1], m[ue[:, 0]])
        m = acc / (deg[:, None] + 1.0)
    spread = 1.0 - np.linalg.norm(m, axis=1)
    wall_v = spread > threshold
    wall_f = wall_v[tri].any(axis=1)
    sfn = fn / np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-30)
    if max_turn is not None:
        # direction the panel faces around the seed (about 3 cm)
        cen0 = (a + b + c) / 3.0
        d0 = cen0 - np.array(tuple(point), dtype=float)
        near = np.einsum("ij,ij->i", d0, d0) < 0.03 ** 2
        ref_n = fn[near].sum(axis=0) if near.any() else fn[np.argmin(np.einsum("ij,ij->i", d0, d0))]
        ref_n = ref_n / max(np.linalg.norm(ref_n), 1e-30)
        tri_n = m[tri].sum(axis=1)
        tri_n /= np.maximum(np.linalg.norm(tri_n, axis=1, keepdims=True), 1e-30)
        wall_f = wall_f | (tri_n @ ref_n < np.cos(np.radians(max_turn)))
    # face adjacency through shared edges
    fid = np.concatenate([np.arange(nt)] * 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    es, fs = e[order], fid[order]
    same = np.all(es[1:] == es[:-1], axis=1)
    pa, pb = fs[:-1][same], fs[1:][same]
    pa_all, pb_all = pa, pb
    # growth passes between faces that are not on a gap wall and do not fold sharply
    cosang = np.einsum("ij,ij->i", sfn[pa], sfn[pb])
    ok = (~wall_f[pa]) & (~wall_f[pb]) & (cosang >= np.cos(np.radians(60.0)))
    pa, pb = pa[ok], pb[ok]
    # seed face: nearest triangle centre to the point
    cen = (a + b + c) / 3.0
    p = np.array(tuple(point), dtype=float)
    dist2 = np.einsum("ij,ij->i", cen - p, cen - p)
    free = np.nonzero(~wall_f)[0]
    if free.size == 0:
        raise OpError("The whole surface reads as panel gaps; raise the threshold")
    seed = int(free[np.argmin(dist2[free])])
    # breadth-first growth over the allowed adjacencies
    nbr_start = np.zeros(nt + 1, dtype=np.int64)
    src = np.concatenate([pa, pb])
    dst = np.concatenate([pb, pa])
    o2 = np.argsort(src, kind="stable")
    src, dst = src[o2], dst[o2]
    np.add.at(nbr_start, src + 1, 1)
    nbr_start = np.cumsum(nbr_start)
    inside = np.zeros(nt, dtype=bool)
    inside[seed] = True
    frontier = np.array([seed])
    lim2 = None if max_distance is None else max_distance * max_distance
    while frontier.size:
        idx = np.concatenate([dst[nbr_start[f]:nbr_start[f + 1]] for f in frontier])
        idx = np.unique(idx)
        idx = idx[~inside[idx]]
        if lim2 is not None and idx.size:
            d = cen[idx] - p
            idx = idx[np.einsum("ij,ij->i", d, d) <= lim2]
        inside[idx] = True
        frontier = idx
    k_open = int(round(opening / max(step, 1e-9))) if opening else 0
    if k_open > 0:
        grown = inside.copy()
        cur = inside.copy()
        vtot = np.bincount(tri.ravel(), minlength=nv)
        ue2, cnt = np.unique(e, axis=0, return_counts=True)
        open_v = np.zeros(nv, dtype=bool)
        open_v[ue2[cnt == 1].ravel()] = True  # the scan's own open border counts as edge
        for _ in range(k_open):  # erode: drop faces touching the region's edge
            vin = np.bincount(tri[cur].ravel(), minlength=nv)
            cur = cur & ((vin == vtot) & ~open_v)[tri].all(axis=1)
        if cur[seed]:
            for _ in range(k_open):  # dilate back, never past the original region
                touched = np.bincount(tri[cur].ravel(), minlength=nv) > 0
                cur = (cur | touched[tri].any(axis=1)) & grown
            # keep only the part still joined to the seed
            lab = np.zeros(nt, dtype=bool)
            lab[seed] = True
            fr = np.array([seed])
            ok2 = cur[pa_all] & cur[pb_all]
            qa, qb = pa_all[ok2], pb_all[ok2]
            qs = np.concatenate([qa, qb]); qd = np.concatenate([qb, qa])
            o3 = np.argsort(qs, kind="stable"); qs, qd = qs[o3], qd[o3]
            st = np.zeros(nt + 1, dtype=np.int64); np.add.at(st, qs + 1, 1); st = np.cumsum(st)
            while fr.size:
                idx = np.concatenate([qd[st[f]:st[f + 1]] for f in fr])
                idx = np.unique(idx)
                idx = idx[~lab[idx]]
                lab[idx] = True
                fr = idx
            inside = lab
    keep = np.nonzero(inside)[0]
    # build the region as its own mesh
    used = np.unique(tri[keep])
    remap = -np.ones(nv, dtype=np.int64)
    remap[used] = np.arange(used.size)
    me_new = bpy.data.meshes.new(name or (source.name + "_region"))
    me_new.from_pydata(co[used].tolist(), [], remap[tri[keep]].tolist())
    # smooth shading, so the copy carries plain smooth normals (no facet normals)
    me_new.polygons.foreach_set("use_smooth", [True] * len(me_new.polygons))
    me_new.update()
    tmp = bpy.data.objects.new(me_new.name + "_tmp", me_new)
    coll = source.users_collection[0] if source.users_collection else bpy.context.scene.collection
    coll.objects.link(tmp)
    try:
        out = extract_panel(tmp, tuple(cen[seed]), name=name or (source.name + "_region"),
                            weld=0.0, cap_holes=cap_holes, max_hole=max_hole)
    finally:
        bpy.data.objects.remove(tmp)
        if me_new.users == 0:
            bpy.data.meshes.remove(me_new)
    for poly in out.data.polygons:
        poly.use_smooth = True
    out["retopodash_region_faces"] = int(keep.size)
    if name:
        out.name = name
        out.data.name = name
    return out


def _outline_samples(reference, obj, step):
    """Points along the reference's open border (all loops), in ``obj``'s local space."""
    import bmesh
    dg = bpy.context.evaluated_depsgraph_get()
    ev = reference.evaluated_get(dg)
    me = ev.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(me)
    ev.to_mesh_clear()
    bm.transform(obj.matrix_world.inverted_safe() @ reference.matrix_world)
    pts = []
    for e in bm.edges:
        if not e.is_boundary:
            continue
        a, b = e.verts[0].co, e.verts[1].co
        n = max(1, int((b - a).length / max(step, 1e-9)))
        for k in range(n):
            pts.append(a.lerp(b, k / n))
    bm.free()
    return pts


def _manifold_clean(bm):
    """Keep the largest face island and cut bow-tie vertices down to their biggest fan."""
    import bmesh
    for _round in range(4):
        # islands
        seen = set()
        islands = []
        for f in bm.faces:
            if f in seen:
                continue
            isl = []
            stack = [f]
            seen.add(f)
            while stack:
                g = stack.pop()
                isl.append(g)
                for e in g.edges:
                    for h in e.link_faces:
                        if h not in seen:
                            seen.add(h)
                            stack.append(h)
            islands.append(isl)
        if len(islands) > 1:
            islands.sort(key=len)
            bmesh.ops.delete(bm, geom=[f for isl in islands[:-1] for f in isl], context='FACES')
        bad = []
        for v in bm.verts:
            if v.is_manifold or not v.link_faces:
                continue
            if any(not e.is_manifold and not e.is_boundary for e in v.link_edges):
                continue  # a non-manifold edge, handled below
            fans = []
            left = set(v.link_faces)
            while left:
                f0 = left.pop()
                fan = {f0}
                stack = [f0]
                while stack:
                    g = stack.pop()
                    for e in g.edges:
                        if v not in e.verts:
                            continue
                        for h in e.link_faces:
                            if h in left:
                                left.discard(h)
                                fan.add(h)
                                stack.append(h)
                fans.append(fan)
            if len(fans) > 1:
                fans.sort(key=len)
                bad.extend(f for fan in fans[:-1] for f in fan)
        bad += [f for e in bm.edges if len(e.link_faces) > 2 for f in list(e.link_faces)[2:]]
        bad = list(set(f for f in bad if f.is_valid))
        if not bad and len(islands) <= 1:
            break
        if bad:
            bmesh.ops.delete(bm, geom=bad, context='FACES')
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')


def auto_quads(reference, edge_length=None, axis='NONE', name="", outline_smooth=4,
               seed=0):
    """Lay an all-quad cage over a whole reference panel in one go (QuadriFlow, run on a
    copy), as a retopo object you can keep editing with the other tools. Quick for organic
    or awkwardly shaped panels; for a deliberate edge flow lay the main lines yourself.

    edge_length: target quad size (default: the scene setting). axis 'X'/'Y'/'Z' builds
    only the positive half and adds a Mirror. outline_smooth: passes of smoothing on the
    cage's border afterwards, so a ragged scan edge does not leave a wavy cage edge.
    Follow with ``fit_subdivision``. Returns the retopo object."""
    import bmesh
    obj = setup(reference, name=name, axis=axis)
    s = _settings()
    el = edge_length or s.edge_length
    bm = bmesh.new()
    dg = bpy.context.evaluated_depsgraph_get()
    ev = reference.evaluated_get(dg)
    me = ev.to_mesh()
    bm.from_mesh(me)
    ev.to_mesh_clear()
    bm.transform(obj.matrix_world.inverted_safe() @ reference.matrix_world)
    if axis in ('X', 'Y', 'Z'):
        k = 'XYZ'.index(axis)
        no = [0.0, 0.0, 0.0]
        no[k] = 1.0
        bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                               plane_co=(0, 0, 0), plane_no=no, clear_inner=True)
    # QuadriFlow refuses doubled vertices, slivers, bow-tie vertices, stray islands and
    # mixed normals
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-6)
    _manifold_clean(bm)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    area = sum(f.calc_area() for f in bm.faces)
    tmp_me = bpy.data.meshes.new(obj.name + "_qf")
    bm.to_mesh(tmp_me)
    bm.free()
    tmp = bpy.data.objects.new(tmp_me.name, tmp_me)
    tmp.matrix_world = obj.matrix_world.copy()
    coll = obj.users_collection[0]
    coll.objects.link(tmp)
    target = max(16, int(area / max(el * el, 1e-12)))
    try:
        win = bpy.context.window
        ctx = {"active_object": tmp, "object": tmp, "selected_objects": [tmp],
               "selected_editable_objects": [tmp]}
        if win is not None:
            area3 = next((a for a in win.screen.areas if a.type == 'VIEW_3D'), None)
            if area3 is not None:
                ctx.update(window=win, area=area3,
                           region=next(r for r in area3.regions if r.type == 'WINDOW'))
        with bpy.context.temp_override(**ctx):
            res = bpy.ops.object.quadriflow_remesh('EXEC_DEFAULT', target_faces=target,
                                                   use_preserve_boundary=True,
                                                   use_preserve_sharp=False,
                                                   use_mesh_symmetry=False, mode='FACES',
                                                   seed=seed)
        if 'FINISHED' not in res or not tmp.data.polygons or \
                any(len(p.vertices) != 4 for p in tmp.data.polygons):
            raise OpError("QuadriFlow could not remesh this reference (it needs a clean, "
                          "manifold surface)")
        old = obj.data
        obj.data = tmp.data
        obj.data.name = old.name
        for mat in old.materials:
            obj.data.materials.append(mat)
        if old.users == 0:
            bpy.data.meshes.remove(old)
    finally:
        bpy.data.objects.remove(tmp)
    with object_bmesh(obj) as bm2:
        surf = surface(obj)
        mirror = _mirror(obj, bm2, surf)
        if mirror is not None and mirror.active:
            for v in bm2.verts:
                v.co = mirror.snap(v.co)
        mesh_ops.orient_to_surface(bm2, surf, list(bm2.faces))
        # put the cage's border on the panel's outline (QuadriFlow tends to pull it in), then
        # even it out along the outline so a ragged scan edge does not leave it wavy
        import math as _m
        from mathutils.kdtree import KDTree
        ref_pts = _outline_samples(reference, obj, el * 0.1)
        kd = None
        if ref_pts:
            kd = KDTree(len(ref_pts))
            for i, q in enumerate(ref_pts):
                kd.insert(q, i)
            kd.balance()

        def on_outline(v):
            return not (mirror is not None and mirror.active and mirror.on_plane_axes(v.co))
        border = [v for v in bm2.verts if v.is_boundary and on_outline(v)]
        for _ in range(max(1, int(outline_smooth))):
            new = {}
            for v in border:
                nb = [e.other_vert(v) for e in v.link_edges if e.is_boundary]
                co = v.co.copy()
                if len(nb) == 2:
                    a1, b1 = nb[0].co - v.co, nb[1].co - v.co
                    if a1.length_squared and b1.length_squared and \
                            _m.pi - a1.angle(b1) <= _m.radians(50.0):
                        co = v.co * 0.5 + (nb[0].co + nb[1].co) * 0.25
                if kd is not None:
                    q, _i, d = kd.find(co)
                    if q is not None and d < el * 1.5:
                        co = q
                new[v] = co
            for v, co in new.items():
                v.co = co
        mesh_ops.untangle(bm2, surf, list(bm2.faces), mirror=mirror)
    obj["retopodash_auto_quads"] = target
    return obj
