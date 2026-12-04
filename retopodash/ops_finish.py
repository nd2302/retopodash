# SPDX-License-Identifier: GPL-3.0-or-later
"""Finishing: apply the stack, thicken for printing, export DXF lines for CAD."""

import os

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy_extras.io_utils import ExportHelper

from .common import get_surface, report_error
from .core import dxf
from .core import fit as fitcore
from .core.bm_utils import Mirror, OpError, object_bmesh


def _ensure_object_mode(context):
    if context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


def apply_modifiers(context, obj, types):
    """Bake the listed modifier types (in stack order) into the mesh without bpy.ops context."""
    keep_state = {}
    for m in obj.modifiers:
        keep_state[m.name] = m.show_viewport
        if m.type not in types:
            m.show_viewport = False
    applied_names = [m.name for m in obj.modifiers if m.type in types and keep_state[m.name]]
    # Modifiers below the last applied one must not be baked either
    dg = context.evaluated_depsgraph_get()
    dg.update()
    obj_eval = obj.evaluated_get(dg)
    new_me = bpy.data.meshes.new_from_object(obj_eval, preserve_all_data_layers=True,
                                             depsgraph=dg)
    old_me = obj.data
    new_me.materials.clear()
    for mat in old_me.materials:
        new_me.materials.append(mat)
    obj.data = new_me
    name = old_me.name
    if old_me.users == 0:
        bpy.data.meshes.remove(old_me)
    new_me.name = name
    for m in list(obj.modifiers):
        if m.name in applied_names:
            obj.modifiers.remove(m)
        else:
            m.show_viewport = keep_state.get(m.name, True)
    return applied_names


class RETOPODASH_OT_finalise(bpy.types.Operator):
    """Finish retopology: bake the mirror (and optionally subdivision), and take the Shrinkwrap
    off so your shape changes are no longer pulled back onto the old surface. A hidden
    editable copy is kept"""
    bl_idname = "retopodash.finalise"
    bl_label = "Finalise Mesh"
    bl_options = {'REGISTER', 'UNDO'}

    backup: BoolProperty(name="Keep Editable Copy", default=True)
    mirror: BoolProperty(name="Apply Mirror", default=True)
    subdivision: BoolProperty(name="Apply Subdivision", default=False)
    shrinkwrap: EnumProperty(
        name="Shrinkwrap",
        items=(('REMOVE', "Remove", "Free the mesh for reshaping (body kit work)"),
               ('APPLY', "Apply", "Bake the projection (use with Apply Subdivision)"),
               ('KEEP', "Keep", "Leave the modifier as it is")),
        default='REMOVE')

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        _ensure_object_mode(context)
        obj = context.active_object
        if self.backup:
            copy = obj.copy()
            copy.data = obj.data.copy()
            copy.name = obj.name + "_editable"
            for coll in obj.users_collection:
                coll.objects.link(copy)
            copy.hide_set(True)
            copy.hide_render = True
        types = set()
        if self.mirror:
            types.add('MIRROR')
        if self.subdivision:
            types.add('SUBSURF')
        if self.shrinkwrap == 'APPLY':
            types.add('SHRINKWRAP')
        # stop at the first modifier we were not asked to apply, so order is preserved
        stack = list(obj.modifiers)
        chosen = set()
        for m in stack:
            if m.type in types:
                chosen.add(m.type)
            elif m.show_viewport:
                break
        names = apply_modifiers(context, obj, chosen) if chosen else []
        removed = []
        if self.shrinkwrap == 'REMOVE':
            for m in list(obj.modifiers):
                if m.type == 'SHRINKWRAP':
                    removed.append(m.name)
                    obj.modifiers.remove(m)
        msg = "Applied: %s" % (", ".join(names) or "nothing")
        if removed:
            msg += "; removed %s, the mesh is free to reshape" % ", ".join(removed)
        self.report({'INFO'}, msg)
        return {'FINISHED'}


def prepare_subdivision(obj, levels=2):
    """Remove the Shrinkwrap (it would pull the fitted cage back), make sure a Subdivision
    Surface modifier follows the Mirror, and shade smooth. Returns the Subsurf modifier."""
    for m in list(obj.modifiers):
        if m.type == 'SHRINKWRAP':
            obj.modifiers.remove(m)
    sub = next((m for m in obj.modifiers if m.type == 'SUBSURF'), None)
    if sub is None:
        sub = obj.modifiers.new("Subdivision", 'SUBSURF')
    sub.levels = levels
    sub.render_levels = max(levels, sub.render_levels)
    sub.show_viewport = True
    try:
        sub.boundary_smooth = 'PRESERVE_CORNERS'
    except (AttributeError, TypeError):
        pass
    # Subsurf directly after the Mirror (before Solidify and the like)
    names = [m.name for m in obj.modifiers]
    want = 0
    for i, m in enumerate(obj.modifiers):
        if m.type == 'MIRROR':
            want = i + 1
    cur = names.index(sub.name)
    if cur != want:
        try:
            obj.modifiers.move(cur, want)
        except Exception:  # noqa: older Blender without modifiers.move
            pass
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return sub


def _ignore_test(surf, obj, ref, cap_margin, ignore_spheres):
    """Build the 'bridge over this' test: capped holes from Extract Panel (plus a margin for
    the recess around them) and any spheres given as ((x, y, z), radius) in world space."""
    from mathutils.kdtree import KDTree
    from mathutils import Vector
    polys = set()
    me = ref.data
    cap = me.attributes.get("retopodash_cap")
    if cap is not None and cap.domain == 'FACE':
        cap_polys = [i for i, d in enumerate(cap.data) if d.value]
        polys.update(cap_polys)
        if cap_polys and cap_margin > 0.0:
            rim = {vi for i in cap_polys for vi in me.polygons[i].vertices}
            kd = KDTree(len(rim))
            for vi in rim:
                kd.insert(me.vertices[vi].co, vi)
            kd.balance()
            scale = max(ref.matrix_world.to_scale())
            r = cap_margin / max(scale, 1e-9)
            for poly in me.polygons:
                if all(kd.find(me.vertices[v].co)[2] <= r for v in poly.vertices):
                    polys.add(poly.index)
    to_world = obj.matrix_world
    spheres = [(Vector(c), float(rad)) for c, rad in (ignore_spheres or ())]
    if not polys and not spheres:
        return None

    def test(p_local, poly):
        if poly in polys:
            return True
        if spheres:
            pw = to_world @ p_local
            return any((pw - c).length <= rad for c, rad in spheres)
        return False
    return test


def fit_cage(context, obj, levels=2, iterations=30, corner_angle=30.0, smooth=0.5,
             use_normals=True, cap_margin=0.015, ignore=None):
    """Fit ``obj`` so its subdivided surface lies on the reference. Sharp corners of the open
    border get a vertex crease first so they stay pointed. Returns the fit report."""
    surf = get_surface(context, obj, smooth=use_normals)
    prepare_subdivision(obj, levels)
    with object_bmesh(obj) as bm:
        mirror = Mirror.from_object(obj, bm, size_hint=surf.diagonal)
        corners = fitcore.mark_boundary_corners(bm, corner_angle, mirror) if corner_angle else 0
        test = _ignore_test(surf, obj, surf.reference, cap_margin, ignore)
        rep = fitcore.fit(bm, surf, mirror=mirror, iterations=iterations, smooth=smooth,
                          ignore=test)
    rep["corners"] = corners
    return rep


class RETOPODASH_OT_fit_subdivision(bpy.types.Operator):
    """Move the cage off the surface so that its smooth (subdivided) version matches the
    reference. Without this, a subdivided retopo shrinks and rounds every edge off. Removes
    the Shrinkwrap, adds Subdivision Surface and shades smooth. Run it when the layout is done"""
    bl_idname = "retopodash.fit_subdivision"
    bl_label = "Fit to Subdivision"
    bl_options = {'REGISTER', 'UNDO'}

    levels: bpy.props.IntProperty(name="Levels", default=2, min=1, max=4)
    iterations: bpy.props.IntProperty(name="Iterations", default=30, min=1, max=200)
    use_normals: BoolProperty(name="Follow Model Normals", default=True,
                              description="Fit to the smooth surface the reference's normals "
                                          "describe (what you see in the viewport on a game or "
                                          "render model) rather than its flat facets")
    smooth: FloatProperty(name="Ignore Facets", default=0.5, min=0.0, max=0.95,
                          description="Higher values keep the facets and noise of a low-poly "
                                      "model or scan out of the result, at the cost of a "
                                      "looser fit on small details")
    corner_angle: FloatProperty(name="Keep Corners Over", default=0.523599, min=0.0,
                                max=3.14159, subtype='ANGLE',
                                description="Border corners sharper than this get a vertex "
                                            "crease so they stay pointed (0 to switch off)")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        try:
            import math
            rep = fit_cage(context, context.active_object, self.levels, self.iterations,
                           math.degrees(self.corner_angle), self.smooth, self.use_normals)
        except OpError as exc:
            return report_error(self, exc)
        unit = 1000.0
        self.report({'INFO'}, "Fitted: largest gap %.2f mm (was %.2f mm), mean %.2f mm"
                    % (rep["after"] * unit, rep["before"] * unit, rep["mean"] * unit))
        return {'FINISHED'}


class RETOPODASH_OT_thicken(bpy.types.Operator):
    """Give the shell a printable wall thickness with a Solidify modifier. Inward keeps the
    outer surface exactly on the reference (body panels); outward builds on top of it (lips,
    add-ons)"""
    bl_idname = "retopodash.thicken"
    bl_label = "Thicken for Print"
    bl_options = {'REGISTER', 'UNDO'}

    thickness: FloatProperty(name="Thickness", default=0.0025, min=0.0, subtype='DISTANCE',
                             unit='LENGTH', precision=4)
    direction: EnumProperty(
        name="Direction",
        items=(('INWARD', "Inward", "Outer face stays on the reference surface"),
               ('OUTWARD', "Outward", "Material is added on top of the reference"),
               ('CENTRE', "Centred", "Half each way")),
        default='INWARD')
    apply: BoolProperty(name="Apply", default=False,
                        description="Bake the thickness (also bakes the modifiers above it)")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        if context.mode != 'OBJECT':
            obj.update_from_editmode()
        mod = next((m for m in obj.modifiers if m.type == 'SOLIDIFY'), None)
        if mod is None:
            mod = obj.modifiers.new("Thickness", 'SOLIDIFY')
        mod.thickness = self.thickness
        mod.offset = {'INWARD': -1.0, 'OUTWARD': 1.0, 'CENTRE': 0.0}[self.direction]
        mod.use_even_offset = True
        mod.use_quality_normals = True
        mod.use_rim = True
        if self.apply:
            _ensure_object_mode(context)
            types = {m.type for m in obj.modifiers if m.show_viewport}
            apply_modifiers(context, obj, types)
        return {'FINISHED'}


def _export_mesh_data(context, obj, modifiers):
    """World-space vertex positions and edge index pairs for DXF export."""
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    state = {}
    if modifiers != 'ALL':
        for m in obj.modifiers:
            state[m.name] = m.show_viewport
            if modifiers == 'NONE' or (modifiers == 'MIRROR' and m.type != 'MIRROR'):
                m.show_viewport = False
    try:
        dg = context.evaluated_depsgraph_get()
        dg.update()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        mw = obj.matrix_world
        pts = [tuple(mw @ v.co) for v in me.vertices]
        edges = [tuple(e.vertices) for e in me.edges]
        ev.to_mesh_clear()
    finally:
        for name, val in state.items():
            m = obj.modifiers.get(name)
            if m is not None:
                m.show_viewport = val
    return pts, edges


class RETOPODASH_OT_export_dxf(bpy.types.Operator, ExportHelper):
    """Export the retopo wireframe as 3D lines for CAD (Inventor, Fusion, SolidWorks...).
    No extra add-on needed, and the units are written in the file"""
    bl_idname = "retopodash.export_dxf"
    bl_label = "Export DXF Lines"
    filename_ext = ".dxf"
    filter_glob: StringProperty(default="*.dxf", options={'HIDDEN'})

    units: EnumProperty(
        name="Units",
        items=(('MM', "Millimetres", "Usual CAD default"), ('CM', "Centimetres", ""),
               ('M', "Metres", "Blender's native unit"), ('IN', "Inches", "")),
        default='MM')
    mode: EnumProperty(
        name="Entities",
        items=(('LINES', "Lines", "One LINE per edge, like the Blender DXF exporter"),
               ('POLYLINES', "3D Polylines", "Chains of edges as 3D polylines (fewer, cleaner "
                                             "entities to pick arcs from)")),
        default='LINES')
    modifiers: EnumProperty(
        name="Modifiers",
        items=(('NONE', "Half (raw cage)", "Just what you modelled, mirror it in CAD"),
               ('MIRROR', "Both Halves", "Apply the Mirror modifier only"),
               ('ALL', "As Displayed", "Apply every visible modifier")),
        default='NONE')
    selected_only: BoolProperty(name="All Selected Objects", default=False,
                                description="Export every selected mesh, not only the active one")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        objs = [o for o in context.selected_objects if o.type == 'MESH'] if self.selected_only \
            else [context.active_object]
        pts, edges = [], []
        for o in objs:
            p, e = _export_mesh_data(context, o, self.modifiers)
            off = len(pts)
            pts += p
            edges += [(a + off, b + off) for a, b in e]
        if not edges:
            self.report({'ERROR'}, "Nothing to export (no edges)")
            return {'CANCELLED'}
        us = context.scene.unit_settings
        scale = us.scale_length if us.system != 'NONE' else 1.0
        n = dxf.write_dxf(self.filepath, pts, edges, unit=self.units, mode=self.mode,
                          metres_per_bu=scale)
        self.report({'INFO'}, "Wrote %d entities to %s (units: %s). Import into a 3D sketch "
                              "in CAD" % (n, os.path.basename(self.filepath), self.units))
        return {'FINISHED'}


classes = (
    RETOPODASH_OT_fit_subdivision,
    RETOPODASH_OT_finalise,
    RETOPODASH_OT_thicken,
    RETOPODASH_OT_export_dxf,
)
