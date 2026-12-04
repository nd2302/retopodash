# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit-mode operators: surface extrude, fill, bridge, relax, space, project, centre line."""

import bmesh
import bpy
from bpy.props import BoolProperty, FloatProperty, FloatVectorProperty, IntProperty
from bpy_extras import view3d_utils
from mathutils import Vector, geometry

from . import common
from .core import mesh_ops
from .core.bm_utils import OpError, average_edge_length, edge_chains, is_open_edge, select_only
from .draw import Preview


def _finish_edit(obj, bm):
    bm.normal_update()
    bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)


def view_region_under_mouse(context, event):
    """The 3D viewport region under the mouse, its RegionView3D and the mouse position in
    region coordinates. Works when the tool was started from the sidebar too (then
    context.region is the sidebar, not the viewport), and in quad view."""
    area = context.area
    if area is None or area.type != 'VIEW_3D':
        return None, None, None
    mx, my = event.mouse_x, event.mouse_y
    best = None
    for region in area.regions:
        if region.type != 'WINDOW':
            continue
        if region.x <= mx < region.x + region.width and region.y <= my < region.y + region.height:
            return region, region.data, (mx - region.x, my - region.y)
        if best is None:
            best = region
    return None, None, None


def mouse_ray_local(context, event, obj):
    region, rv3d, coord = view_region_under_mouse(context, event)
    if region is None or rv3d is None:
        return None, None
    origin = view3d_utils.region_2d_to_origin_3d(region, rv3d, coord)
    direction = view3d_utils.region_2d_to_vector_3d(region, rv3d, coord)
    inv = obj.matrix_world.inverted_safe()
    return inv @ origin, (inv.to_3x3() @ direction).normalized()


def _point_segment_distance(p, a, b):
    ab = b - a
    if ab.length_squared == 0.0:
        return (p - a).length
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


class RETOPODASH_OT_surface_extrude(bpy.types.Operator):
    """Extrude the selected open edges along the reference surface. New vertices land on the
    surface, keep the row's spacing, and weld onto nearby open vertices to close gaps.
    Interactive: move the mouse to set the distance, Ctrl+Wheel for more rows, F to flip a
    loose chain, click to confirm"""
    bl_idname = "retopodash.surface_extrude"
    bl_label = "Surface Extrude"
    bl_options = {'REGISTER', 'UNDO'}

    distance: FloatProperty(name="Distance", description="Step per row (0 = match edge length)",
                            default=0.0, min=0.0, subtype='DISTANCE', unit='LENGTH', precision=4)
    rows: IntProperty(name="Rows", default=1, min=1, max=200)
    flip: BoolProperty(name="Flip Side", description="Extrude a loose chain to the other side",
                       default=False)
    auto_merge: FloatProperty(name="Auto Merge", default=0.3, min=0.0, max=0.9, subtype='FACTOR')
    keep_spacing: BoolProperty(name="Keep Spacing", default=True,
                               description="New row copies the spacing of the source row")
    use_toward: BoolProperty(default=False, options={'HIDDEN'})
    toward: FloatVectorProperty(size=3, options={'HIDDEN'})
    interactive: BoolProperty(name="Interactive", default=True, options={'SKIP_SAVE'},
                              description="Set the distance with the mouse")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    # ------------------------------------------------------------------ execute
    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            edges = [e for e in bm.edges if e.select and is_open_edge(e)]
            if not edges:
                raise OpError("Select open edges (a boundary or a loose chain) to extrude")
            mirror = common.get_mirror(obj, bm, surf)
            res = mesh_ops.surface_extrude(
                bm, surf, edges, distance=self.distance or None, rows=self.rows, flip=self.flip,
                toward=Vector(self.toward) if self.use_toward else None, mirror=mirror,
                auto_merge=self.auto_merge, keep_spacing=self.keep_spacing,
                normal_radius=common.normal_radius(context))
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        if res["merged"]:
            self.report({'INFO'}, "Extruded, welded %d vertices" % res["merged"])
        return {'FINISHED'}

    # ------------------------------------------------------------------ interactive
    def invoke(self, context, event):
        if not self.interactive or context.area is None or context.area.type != 'VIEW_3D':
            return self.execute(context)
        obj = context.active_object
        self.auto_merge = common.settings(context).auto_merge
        try:
            self._surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            bm.edges.index_update()
            edges = [e for e in bm.edges if e.select and is_open_edge(e)]
            if not edges:
                raise OpError("Select open edges (a boundary or a loose chain) to extrude")
            self._mirror = common.get_mirror(obj, bm, self._surf)
            self._edges_idx = [e.index for e in edges]
            self._base = average_edge_length(edges, self._surf.diagonal / 60.0)
            self._wire = any(not e.link_faces for e in edges)
            self._chains = [[v.co.copy() for v in verts] + ([verts[0].co.copy()] if closed else [])
                            for verts, _es, closed in edge_chains(edges)]
            self._compute_dirs(bm)
        except OpError as exc:
            return common.report_error(self, exc)
        if self.distance <= 0.0:
            self.distance = self._base
        self._obj = obj
        self._preview = Preview()
        self._preview.start()
        self._update_preview()
        context.window_manager.modal_handler_add(self)
        self._header(context)
        return {'RUNNING_MODAL'}

    def _compute_dirs(self, bm):
        bm.edges.ensure_lookup_table()
        edges = [bm.edges[i] for i in self._edges_idx]
        toward = Vector(self.toward) if self.use_toward else None
        data, chains = mesh_ops.extrude_directions(
            bm, self._surf, edges, flip=self.flip, toward=toward, mirror=self._mirror)
        self._data = [(v.co.copy(), d) for v, d in data.items()]
        self._chain_verts = [[v.co.copy() for v in verts] + ([verts[0].co.copy()] if closed else [])
                             for verts, _es, closed in chains]
        self._index = {tuple(round(c, 7) for c in co): i for i, (co, _d) in enumerate(self._data)}

    def _targets(self, rows):
        out = []
        for co, d in self._data:
            pts = []
            for r in range(1, rows + 1):
                p = co + d["dir"] * (self.distance * d["scale"] * r)
                p, _n = self._surf.project(p, d["normal"])
                pts.append(p)
            out.append(pts)
        return out

    def _update_preview(self):
        mw = self._obj.matrix_world
        rows = min(self.rows, 25)
        tg = self._targets(rows)
        lines, new_lines = [], []
        for (co, _d), pts in zip(self._data, tg):
            prev = co
            for p in pts:
                lines.append((mw @ prev, mw @ p))
                prev = p
        for chain in self._chain_verts:
            for r in range(rows):
                for a, b in zip(chain[:-1], chain[1:]):
                    ia = self._index.get(tuple(round(c, 7) for c in a))
                    ib = self._index.get(tuple(round(c, 7) for c in b))
                    if ia is None or ib is None:
                        continue
                    new_lines.append((mw @ tg[ia][r], mw @ tg[ib][r]))
        self._preview.lines = lines
        self._preview.new_lines = new_lines

    def _header(self, context):
        txt = ("Surface Extrude  distance %.4g  rows %d  |  Move: distance  Ctrl+Wheel: rows  "
               "%sLMB/Enter: confirm  RMB/Esc: cancel" % (self.distance, self.rows,
                                                           "F: flip side  " if self._wire else ""))
        context.area.header_text_set(txt)

    def _cleanup(self, context):
        self._preview.stop()
        if context.area:
            context.area.header_text_set(None)
            context.area.tag_redraw()

    def _distance_from_mouse(self, context, event):
        o, d = mouse_ray_local(context, event, self._obj)
        if o is None:
            return None, None
        hit = self._surf.ray(o, d)
        if hit is not None:
            h = hit[0]
        else:
            pts = [co for co, _ in self._data]
            c = sum(pts, Vector()) / len(pts)
            h = geometry.intersect_line_plane(o, o + d, c, d)
            if h is None:
                return None, None
        best = None
        for chain in self._chains:
            if len(chain) == 1:
                dist = (h - chain[0]).length
            else:
                dist = min(_point_segment_distance(h, a, b) for a, b in zip(chain[:-1], chain[1:]))
            best = dist if best is None else min(best, dist)
        return best, h

    def modal(self, context, event):
        if context.area:
            context.area.tag_redraw()
        if event.type == 'MOUSEMOVE':
            dist, h = self._distance_from_mouse(context, event)
            if dist is not None:
                self.distance = max(dist, self._base * 0.05)
                if self._wire and not self.flip:
                    self.use_toward = True
                    self.toward = h
                    bm = bmesh.from_edit_mesh(self._obj.data)
                    self._compute_dirs(bm)
                self._update_preview()
                self._header(context)
            return {'RUNNING_MODAL'}
        if event.type in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and event.ctrl:
            self.rows = max(1, self.rows + (1 if event.type == 'WHEELUPMOUSE' else -1))
            self._update_preview()
            self._header(context)
            return {'RUNNING_MODAL'}
        if event.type in {'NUMPAD_PLUS', 'PAGE_UP'} and event.value == 'PRESS':
            self.rows += 1
            self._update_preview()
            self._header(context)
            return {'RUNNING_MODAL'}
        if event.type in {'NUMPAD_MINUS', 'PAGE_DOWN'} and event.value == 'PRESS':
            self.rows = max(1, self.rows - 1)
            self._update_preview()
            self._header(context)
            return {'RUNNING_MODAL'}
        if event.type == 'F' and event.value == 'PRESS' and self._wire:
            self.flip = not self.flip
            self.use_toward = False
            bm = bmesh.from_edit_mesh(self._obj.data)
            self._compute_dirs(bm)
            self._update_preview()
            return {'RUNNING_MODAL'}
        if event.type in {'LEFTMOUSE', 'RET', 'NUMPAD_ENTER', 'SPACE'} and event.value == 'PRESS':
            self._cleanup(context)
            return self.execute(context)
        if event.type in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS':
            self._cleanup(context)
            return {'CANCELLED'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN',
                          'TRACKPADZOOM', 'NDOF_MOTION'} or event.type.startswith('NUMPAD'):
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}


class RETOPODASH_OT_fill(bpy.types.Operator):
    """Fill the selected closed edge loop(s) with a quad grid that lies on the reference.
    Corners are picked at the sharpest turns; odd loops get one extra vertex"""
    bl_idname = "retopodash.fill"
    bl_label = "Grid Fill on Surface"
    bl_options = {'REGISTER', 'UNDO'}

    relax_iterations: IntProperty(name="Relax", default=8, min=0, max=100)

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            edges = [e for e in bm.edges if e.select and is_open_edge(e)]
            mirror = common.get_mirror(obj, bm, surf)
            res = mesh_ops.fill(bm, surf, edges, mirror=mirror,
                                relax_iterations=self.relax_iterations,
                                normal_radius=common.normal_radius(context))
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        grids = [i.get("grid") for i in res["info"] if i.get("grid")]
        tris = sum(i.get("tris", 0) for i in res["info"])
        msg = "Filled %d loop(s), %d faces" % (res["loops"], len(res["faces"]))
        if grids:
            msg += ", grid " + ", ".join("%dx%d" % g for g in grids)
        if tris:
            msg += ". Odd vertex count: %d triangle(s) added" % tris
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class RETOPODASH_OT_bridge(bpy.types.Operator):
    """Bridge two selected edge chains or loops with rows of quads on the reference"""
    bl_idname = "retopodash.bridge"
    bl_label = "Bridge on Surface"
    bl_options = {'REGISTER', 'UNDO'}

    auto_cuts: BoolProperty(name="Auto Rows", default=True,
                            description="Choose the number of rows from the gap and edge length")
    cuts: IntProperty(name="Rows Between", default=1, min=0, max=200)
    relax_iterations: IntProperty(name="Relax", default=3, min=0, max=100)

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            edges = [e for e in bm.edges if e.select]
            mirror = common.get_mirror(obj, bm, surf)
            cuts = self.cuts
            if self.auto_cuts:
                chains = edge_chains(edges)
                if len(chains) == 2 and len(chains[0][0]) == len(chains[1][0]):
                    a = [v.co for v in chains[0][0]]
                    b = [v.co for v in chains[1][0]]
                    gap = min(sum((x - y).length for x, y in zip(a, b)),
                              sum((x - y).length for x, y in zip(a, reversed(b)))) / len(a)
                    step = average_edge_length(edges, common.settings(context).edge_length)
                    cuts = max(0, int(round(gap / max(step, 1e-9))) - 1)
                    self.cuts = cuts
            res = mesh_ops.bridge(bm, surf, edges, cuts=cuts, mirror=mirror,
                                  relax_iterations=self.relax_iterations)
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        if res.get("uneven"):
            self.report({'WARNING'}, "Different vertex counts: bridged without extra rows "
                                     "(expect triangles)")
        return {'FINISHED'}


class RETOPODASH_OT_relax(bpy.types.Operator):
    """Even out the selected vertices (or the whole mesh) while keeping them on the
    reference: LoopTools Relax that does not shrink off the surface"""
    bl_idname = "retopodash.relax"
    bl_label = "Relax on Surface"
    bl_options = {'REGISTER', 'UNDO'}

    iterations: IntProperty(name="Iterations", default=6, min=1, max=200)
    strength: FloatProperty(name="Strength", default=0.5, min=0.05, max=1.0, subtype='FACTOR')
    keep_boundary: BoolProperty(name="Pin Boundary", default=True,
                                description="Leave open borders where they are (corners always stay)")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def invoke(self, context, event):
        self.iterations = common.settings(context).relax_iterations
        return self.execute(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            verts = [v for v in bm.verts if v.select] or list(bm.verts)
            mirror = common.get_mirror(obj, bm, surf)
            n = mesh_ops.relax(bm, surf, verts, iterations=self.iterations,
                               strength=self.strength, keep_boundary=self.keep_boundary,
                               mirror=mirror, normal_radius=common.normal_radius(context))
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        self.report({'INFO'}, "Relaxed %d vertices" % n)
        return {'FINISHED'}


class RETOPODASH_OT_space(bpy.types.Operator):
    """Space the vertices of the selected edge chains evenly along the surface
    (LoopTools Space on the reference)"""
    bl_idname = "retopodash.space"
    bl_label = "Space Evenly"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            edges = [e for e in bm.edges if e.select]
            if not edges:
                raise OpError("Select one or more edge chains")
            mirror = common.get_mirror(obj, bm, surf)
            n = mesh_ops.space(bm, surf, edges, mirror=mirror)
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        self.report({'INFO'}, "Spaced %d vertices" % n)
        return {'FINISHED'}


class RETOPODASH_OT_project(bpy.types.Operator):
    """Put the selected vertices (or all) back on the reference surface"""
    bl_idname = "retopodash.project"
    bl_label = "Snap to Surface"
    bl_options = {'REGISTER', 'UNDO'}

    use_normals: BoolProperty(name="Along Normals", default=True,
                              description="Project along vertex normals (keeps thin lips on the "
                              "right side); otherwise use the nearest point")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            verts = [v for v in bm.verts if v.select] or list(bm.verts)
            mirror = common.get_mirror(obj, bm, surf)
            n = mesh_ops.project_verts(bm, surf, verts, mirror=mirror, use_normals=self.use_normals)
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        self.report({'INFO'}, "Snapped %d vertices to the surface" % n)
        return {'FINISHED'}


class RETOPODASH_OT_centre_line(bpy.types.Operator):
    """Put vertices near the mirror plane exactly on it so the halves weld cleanly, and select
    any vertex that crossed to the other side"""
    bl_idname = "retopodash.centre_line"
    bl_label = "Fix Centre Line"
    bl_options = {'REGISTER', 'UNDO'}

    threshold: FloatProperty(name="Threshold", default=0.0, min=0.0, subtype='DISTANCE',
                             unit='LENGTH', precision=5,
                             description="0 = use a quarter of the edge length")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        bm = bmesh.from_edit_mesh(obj.data)
        thr = self.threshold or common.settings(context).edge_length * 0.25
        try:
            mirror = common.get_mirror(obj, bm)
            snapped, crossed = mesh_ops.fix_centre_line(bm, mirror, thr)
        except OpError as exc:
            return common.report_error(self, exc)
        if crossed:
            select_only(bm, verts=crossed)
        _finish_edit(obj, bm)
        msg = "Snapped %d coordinates onto the mirror plane" % snapped
        if crossed:
            msg += "; %d vertices are on the wrong side (selected)" % len(crossed)
            self.report({'WARNING'}, msg)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


class RETOPODASH_OT_orient_normals(bpy.types.Operator):
    """Make all faces point away from the reference (outwards)"""
    bl_idname = "retopodash.orient_normals"
    bl_label = "Normals Outward"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        try:
            surf = common.get_surface(context, obj)
        except OpError as exc:
            return common.report_error(self, exc)
        bm = bmesh.from_edit_mesh(obj.data)
        flipped = mesh_ops.orient_to_surface(bm, surf, list(bm.faces))
        _finish_edit(obj, bm)
        self.report({'INFO'}, "Flipped %d faces" % flipped)
        return {'FINISHED'}


def annotation_strokes(context):
    """World-space point lists of visible annotation strokes (Blender 4.2 to 5.x).

    Returns (strokes, frames) where frames is a list of (layer, frame) that held them.
    """
    data = getattr(context.scene, "annotation", None)
    if data is None:
        data = getattr(context.scene, "grease_pencil", None)
    out = []
    if data is None:
        return out, []
    frames = []
    for layer in data.layers:
        if getattr(layer, "annotation_hide", False) or getattr(layer, "hide", False):
            continue
        frame = layer.active_frame
        if frame is None and len(layer.frames):
            # active_frame is only filled in after a redraw; pick the frame on screen
            cur = context.scene.frame_current
            past = [f for f in layer.frames if f.frame_number <= cur]
            frame = max(past, key=lambda f: f.frame_number) if past else layer.frames[0]
        if frame is None:
            continue
        found = False
        for s in frame.strokes:
            pts = [Vector(p.co) for p in s.points]
            if len(pts) >= 2:
                out.append(pts)
                found = True
        if found:
            frames.append((layer, frame))
    return out, frames


def clear_annotation_frames(frames):
    for layer, frame in frames:
        strokes = frame.strokes
        if hasattr(strokes, "remove"):
            for st in list(strokes):
                strokes.remove(st)
        else:
            layer.frames.remove(frame)


class RETOPODASH_OT_strips_from_annotations(bpy.types.Operator):
    """Turn annotation strokes (draw with D + left mouse, placement Surface) into quad strips
    or edge chains on the reference. Lets you sketch the panel lines first and build after"""
    bl_idname = "retopodash.strips_from_annotations"
    bl_label = "Strokes to Strips"
    bl_options = {'REGISTER', 'UNDO'}

    width: FloatProperty(name="Width", default=-1.0, min=-1.0, subtype='DISTANCE',
                         unit='LENGTH', precision=4,
                         description="Strip width (-1 = panel setting, 0 = edge chains only)")
    cross: IntProperty(name="Across", default=1, min=1, max=16)
    clear: BoolProperty(name="Delete Strokes", default=True)

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        obj = context.active_object
        s = common.settings(context)
        strokes, frames = annotation_strokes(context)
        if not strokes:
            self.report({'ERROR'}, "No annotation strokes found. Draw with the Annotate tool "
                                   "(D + LMB) with Placement set to Surface")
            return {'CANCELLED'}
        width = s.strip_width if self.width < 0.0 else self.width
        inv = obj.matrix_world.inverted_safe()
        made = 0
        try:
            surf = common.get_surface(context, obj)
            bm = bmesh.from_edit_mesh(obj.data)
            all_pts = [inv @ p for st in strokes for p in st]
            mirror = common.get_mirror(obj, bm, surf, sample_points=all_pts)
            new_v, new_e, new_f = [], [], []
            for st in strokes:
                pts = [inv @ p for p in st]
                try:
                    res = mesh_ops.build_strip(bm, surf, pts, width, spacing=s.edge_length,
                                               cross=self.cross, mirror=mirror)
                except OpError:
                    continue
                new_v += res["verts"]
                new_e += res["edges"]
                new_f += res["faces"]
                made += 1
            select_only(bm, verts=new_v, edges=new_e, faces=new_f)
        except OpError as exc:
            return common.report_error(self, exc)
        _finish_edit(obj, bm)
        if self.clear and frames:
            clear_annotation_frames(frames)
        self.report({'INFO'}, "Built %d strip(s) from %d stroke(s)" % (made, len(strokes)))
        return {'FINISHED'}


classes = (
    RETOPODASH_OT_surface_extrude,
    RETOPODASH_OT_fill,
    RETOPODASH_OT_bridge,
    RETOPODASH_OT_relax,
    RETOPODASH_OT_space,
    RETOPODASH_OT_project,
    RETOPODASH_OT_centre_line,
    RETOPODASH_OT_orient_normals,
    RETOPODASH_OT_strips_from_annotations,
)
