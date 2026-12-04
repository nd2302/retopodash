# SPDX-License-Identifier: GPL-3.0-or-later
"""Quality checks and crease guides."""

import math

import bmesh
import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, FloatProperty
from mathutils import Vector

from . import common
from .core import analysis, geom, mesh_ops
from .core.mesh_ops import cut_at_plane
from .core.bm_utils import OpError, object_bmesh, select_only
from .draw import Preview
from .ops_edit import view_region_under_mouse
from .common import GUIDE_TAG

REPORTS = {}  # object name -> report dict (last run)


def run_report(context, obj):
    s = common.settings(context)
    surf = None
    try:
        surf = common.get_surface(context, obj)
    except OpError:
        pass
    with object_bmesh(obj, write=False) as bm:
        bm.verts.index_update()
        bm.edges.index_update()
        bm.faces.index_update()
        bm.normal_update()
        mirror = common.get_mirror(obj, bm, surf)
        rep = analysis.topology_report(bm, surf, mirror, tolerance=s.check_tolerance)
    REPORTS[obj.name] = rep
    return rep


class RETOPODASH_OT_check(bpy.types.Operator):
    """Check topology against the usual hard-surface rules: quads, poles, polygon consistency,
    normals and distance from the reference"""
    bl_idname = "retopodash.check"
    bl_label = "Check Topology"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        rep = run_report(context, obj)
        c = rep["counts"]
        issues = sum(c[k] for k, _l, _d in analysis.CATEGORIES if k not in ("POLES", "TRIS", "LOOSE"))
        self.report({'INFO'} if issues == 0 else {'WARNING'},
                    "%d faces, %.0f%% quads, %d n-gons, %d tris, %d bad poles, %d stretched, "
                    "%d flipped, max deviation %.3g" % (
                        c["faces"], c["quad_ratio"] * 100.0, c["ngons"], c["tris"],
                        c["POLES_BAD"], c["STRETCHED"], c["FLIPPED"], c["max_deviation"]))
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
        return {'FINISHED'}


class RETOPODASH_OT_select_issues(bpy.types.Operator):
    """Select the elements in one check category"""
    bl_idname = "retopodash.select_issues"
    bl_label = "Select Issues"
    bl_options = {'REGISTER', 'UNDO'}

    category: EnumProperty(items=[(k, l, d) for k, l, d in analysis.CATEGORIES])

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        rep = run_report(context, obj)
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        items = rep[self.category]
        verts, edges, faces = [], [], []
        if self.category in {"NGONS", "TRIS", "STRETCHED", "SIZE", "FLIPPED"}:
            faces = [bm.faces[i] for i in items]
        elif self.category == "LOOSE":
            edges = [bm.edges[i] for i in items]
        elif self.category == "NONMANIFOLD":
            for kind, i in items:
                (verts if kind == "V" else edges).append(bm.verts[i] if kind == "V" else bm.edges[i])
        else:
            verts = [bm.verts[i] for i in items]
        select_only(bm, verts=verts, edges=edges, faces=faces)
        bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
        self.report({'INFO'}, "Selected %d" % len(items))
        return {'FINISHED'}


# --------------------------------------------------------------------------- guides

def build_guides(context, ref, angle_deg, smoothing, min_length_factor, boundary=True):
    """Detect creases on ``ref`` and (re)build its guide object. Returns (guide, edge_count)."""
    dg = context.evaluated_depsgraph_get()
    ref_eval = ref.evaluated_get(dg)
    mesh = ref_eval.to_mesh()
    try:
        diag = Vector(ref.dimensions).length
        verts, edges = analysis.feature_edges(
            mesh, ref.matrix_world, angle_deg, smoothing, min_length_factor * diag, boundary,
            lift=diag * 0.0006)
    finally:
        ref_eval.to_mesh_clear()
    name = ref.name + "_guides"
    guide = next((o for o in bpy.data.objects if o.get(GUIDE_TAG) == ref.name), None)
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts.tolist(), edges.tolist(), [])
    me.update()
    if guide is not None:
        old_me = guide.data
        guide.data = me
        if old_me.users == 0:
            bpy.data.meshes.remove(old_me)
    else:
        guide = bpy.data.objects.new(name, me)
        coll = ref.users_collection[0] if ref.users_collection else context.scene.collection
        coll.objects.link(guide)
    guide.matrix_world = guide.matrix_world.Identity(4)
    guide[GUIDE_TAG] = ref.name
    guide.show_in_front = True
    guide.hide_select = True
    guide.display_type = 'WIRE'
    guide.hide_render = True
    return guide, len(edges)


class RETOPODASH_OT_feature_lines(bpy.types.Operator):
    """Find creases and panel gaps on the reference and show them as orange guide lines you
    can trace (Trace Guide) or snap to"""
    bl_idname = "retopodash.feature_lines"
    bl_label = "Find Creases"
    bl_options = {'REGISTER', 'UNDO'}

    angle: FloatProperty(name="Crease Angle", default=-1.0, subtype='ANGLE',
                         options={'SKIP_SAVE'})
    smoothing: bpy.props.IntProperty(name="Noise Smoothing", default=-1, min=-1, max=30,
                                     options={'SKIP_SAVE'})
    min_length: FloatProperty(name="Min Length", default=-1.0, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return common.settings(context).reference is not None

    def execute(self, context):
        s = common.settings(context)
        angle = s.feature_angle if self.angle < 0 else self.angle
        smoothing = s.feature_smoothing if self.smoothing < 0 else self.smoothing
        minl = s.feature_min_length if self.min_length < 0 else self.min_length
        _guide, n = build_guides(context, s.reference, math.degrees(angle), smoothing, minl,
                                 s.feature_boundary)
        self.report({'INFO'}, "%d guide edges. Raise Crease Angle or Noise Smoothing if it is "
                              "too busy" % n)
        return {'FINISHED'}


def _guide_object(context):
    ref = common.find_reference(context)
    for o in context.scene.objects:
        if o.get(GUIDE_TAG) and (ref is None or o.get(GUIDE_TAG) == ref.name):
            return o
    return None


def guide_graph(guide):
    me = guide.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    m = np.array(guide.matrix_world)
    co = co @ m[:3, :3].T + m[:3, 3]
    ev = np.empty(len(me.edges) * 2, dtype=np.int64)
    me.edges.foreach_get("vertices", ev)
    ev = ev.reshape(-1, 2)
    adj = {}
    for a, b in ev.tolist():
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    return co, ev, adj


def walk_chain(co, adj, a, b, stop_angle=None):
    """Walk the guide graph from edge (a, b) in both directions through degree-2 vertices.
    Returns (vertex indices, closed)."""
    def turn(p, c, n):
        return geom.turning_angle(Vector(co[p]), Vector(co[c]), Vector(co[n]))

    def go(prev, cur, start):
        out = [cur]
        seen = {prev, cur}
        while True:
            nb = adj.get(cur, [])
            if len(nb) != 2:
                return out, False
            nxt = nb[0] if nb[0] != prev else nb[1]
            if nxt == start:
                return out, True
            if nxt in seen:
                return out, False
            if stop_angle is not None and turn(prev, cur, nxt) > stop_angle:
                return out, False
            prev, cur = cur, nxt
            seen.add(cur)
            out.append(cur)

    fwd, looped = go(a, b, a)
    if looped and (stop_angle is None or turn(fwd[-1], a, b) <= stop_angle):
        return [a] + fwd, True
    back, _ = go(b, a, b)
    return list(reversed(back)) + fwd, False


def resample_keep_corners(pts, step, closed, corner_angle=math.radians(35.0)):
    """Resample to ~``step`` spacing while keeping sharp corners exactly."""
    n = len(pts)
    if n < 3:
        return pts
    corners = [0] if not closed else []
    for i in range(n):
        if not closed and (i == 0 or i == n - 1):
            continue
        t = geom.turning_angle(pts[i - 1], pts[i], pts[(i + 1) % n])
        if t > corner_angle:
            corners.append(i)
    if not closed:
        corners.append(n - 1)
    if closed and not corners:
        cnt = max(3, int(round(geom.polyline_length(pts, True) / step)))
        return geom.resample(pts, cnt, closed=True)
    out = []
    spans = list(zip(corners[:-1], corners[1:]))
    if closed:
        spans.append((corners[-1], corners[0] + n))
    for s0, s1 in spans:
        seg = [pts[i % n] for i in range(s0, s1 + 1)]
        cnt = max(1, int(round(geom.polyline_length(seg) / step)))
        rs = geom.resample(seg, cnt + 1)
        out.extend(rs[:-1])
    if not closed:
        out.append(pts[-1])
    return out


def trace_chain(context, obj, bm, surf, guide, world_point, width, step, stop_corners=False):
    """Build retopo geometry along the guide chain closest to ``world_point``."""
    co, ev, adj = guide_graph(guide)
    if len(ev) == 0:
        raise OpError("The guide object is empty")
    p = np.array(world_point)
    a = co[ev[:, 0]]
    b = co[ev[:, 1]]
    ab = b - a
    t = np.clip(np.einsum("ij,ij->i", p - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-20),
                0.0, 1.0)
    d = np.linalg.norm(a + ab * t[:, None] - p, axis=1)
    k = int(np.argmin(d))
    i0, i1 = ev[k].tolist()
    chain, closed = walk_chain(co, adj, i0, i1, math.radians(60.0) if stop_corners else None)
    inv = obj.matrix_world.inverted_safe()
    pts = [inv @ Vector(co[i]) for i in chain]
    mirror = common.get_mirror(obj, bm, surf, sample_points=[inv @ Vector(world_point)])
    pieces, closed = cut_at_plane(pts, closed, mirror)
    made = []
    for piece in pieces:
        rs = resample_keep_corners(piece, step, closed)
        if len(rs) < 2:
            continue
        res = mesh_ops.build_strip(bm, surf, rs, width, spacing=step, closed=closed,
                                   mirror=mirror, exact=True)
        made.append(res)
    if not made:
        raise OpError("That guide line is on the mirrored side")
    return made


class RETOPODASH_OT_trace_guide(bpy.types.Operator):
    """Click a guide line (from Find Creases) to turn it into a clean edge chain, or a
    strip when Strip Width is above 0. Corners are kept, spacing follows Edge Length"""
    bl_idname = "retopodash.trace_guide"
    bl_label = "Trace Guide"
    bl_options = {'REGISTER', 'UNDO'}

    stop_at_corners: BoolProperty(name="Stop at Corners", default=False,
                                  description="Only trace up to the next sharp corner")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context) and context.area is not None \
            and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        self._guide = _guide_object(context)
        if self._guide is None:
            self.report({'ERROR'}, "Run Find Creases first")
            return {'CANCELLED'}
        try:
            self._surf = common.get_surface(context)
        except OpError as exc:
            return common.report_error(self, exc)
        co, ev, _adj = guide_graph(self._guide)
        self._co = co
        self._ev = ev
        self._done = 0
        self._preview = Preview()
        self._preview.width = 4.0
        self._preview.start()
        context.window_manager.modal_handler_add(self)
        context.area.header_text_set("Trace Guide  LMB: trace line under cursor  C: stop at "
                                     "corners [%s]  RMB/Esc: done" % ("on" if self.stop_at_corners else "off"))
        return {'RUNNING_MODAL'}

    def _closest_edge_2d(self, context, event):
        region, rv3d, coord = view_region_under_mouse(context, event)
        if region is None or rv3d is None:
            return None
        pm = np.array(rv3d.perspective_matrix)
        co = self._co
        h = np.hstack((co, np.ones((len(co), 1)))) @ pm.T
        w = h[:, 3:4]
        valid = (w[:, 0] > 1e-6)
        ndc = h[:, :2] / np.where(np.abs(w) < 1e-9, 1e-9, w)
        px = np.empty_like(ndc)
        px[:, 0] = (ndc[:, 0] + 1.0) * 0.5 * region.width
        px[:, 1] = (ndc[:, 1] + 1.0) * 0.5 * region.height
        m = np.array(coord, dtype=float)
        a = px[self._ev[:, 0]]
        b = px[self._ev[:, 1]]
        ab = b - a
        t = np.clip(np.einsum("ij,ij->i", m - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-9),
                    0.0, 1.0)
        d = np.linalg.norm(a + ab * t[:, None] - m, axis=1)
        ok = valid[self._ev[:, 0]] & valid[self._ev[:, 1]]
        d = np.where(ok, d, np.inf)
        k = int(np.argmin(d))
        if not np.isfinite(d[k]) or d[k] > 25.0:
            return None
        pa, pb = co[self._ev[k, 0]], co[self._ev[k, 1]]
        return Vector(pa + (pb - pa) * t[k])

    def modal(self, context, event):
        context.area.tag_redraw()
        if event.type == 'MOUSEMOVE':
            p = self._closest_edge_2d(context, event)
            self._preview.points = [p] if p is not None else []
            return {'RUNNING_MODAL'}
        if event.type == 'C' and event.value == 'PRESS':
            self.stop_at_corners = not self.stop_at_corners
            context.area.header_text_set("Trace Guide  LMB: trace line under cursor  C: stop at "
                                         "corners [%s]  RMB/Esc: done" % ("on" if self.stop_at_corners else "off"))
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            p = self._closest_edge_2d(context, event)
            if p is None:
                self.report({'WARNING'}, "No guide line under the cursor")
                return {'RUNNING_MODAL'}
            s = common.settings(context)
            obj = context.active_object
            bm = bmesh.from_edit_mesh(obj.data)
            try:
                trace_chain(context, obj, bm, self._surf, self._guide, p, s.strip_width,
                            s.edge_length, self.stop_at_corners)
            except OpError as exc:
                self.report({'WARNING'}, str(exc))
                return {'RUNNING_MODAL'}
            bm.normal_update()
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
            self._done += 1
            try:
                bpy.ops.ed.undo_push(message="Trace Guide")
            except RuntimeError:
                pass
            return {'RUNNING_MODAL'}
        if event.type in {'RIGHTMOUSE', 'ESC', 'RET', 'NUMPAD_ENTER'} and event.value == 'PRESS':
            self._preview.stop()
            context.area.header_text_set(None)
            return {'FINISHED'} if self._done else {'CANCELLED'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN',
                          'TRACKPADZOOM'} or event.type.startswith('NUMPAD') \
                or event.type.startswith('NDOF'):
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}


classes = (
    RETOPODASH_OT_check,
    RETOPODASH_OT_select_issues,
    RETOPODASH_OT_feature_lines,
    RETOPODASH_OT_trace_guide,
)
