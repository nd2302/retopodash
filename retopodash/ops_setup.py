# SPDX-License-Identifier: GPL-3.0-or-later
"""Setup operators: pick the reference, prepare a scan, create the retopo object."""

import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from mathutils import Matrix, Vector

from . import common
from .common import GUIDE_TAG, RETOPO_TAG
from .core.surface import invalidate_cache

MAT_NAME = "RetopoDash"


def _world_bounds(obj):
    pts = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def _nice(x):
    """Round to two significant figures so default sizes read cleanly in the UI."""
    if x <= 0.0:
        return x
    p = 10 ** (math.floor(math.log10(x)) - 1)
    return round(x / p) * p


def configure_snapping(scene, enable=True):
    """Face Project snapping on every element, never onto the mesh being edited."""
    ts = scene.tool_settings
    ts.use_snap = enable
    if not enable:
        return
    try:
        ts.snap_elements = {'FACE_PROJECT'}
    except TypeError:
        try:
            ts.snap_elements = {'FACE'}
        except TypeError:
            pass
    for attr, val in (("use_snap_self", False), ("use_snap_edit", True),
                      ("use_snap_nonedit", True), ("use_snap_selectable", False),
                      ("use_snap_backface_culling", False), ("use_snap_align_rotation", False),
                      ("use_snap_translate", True)):
        if hasattr(ts, attr):
            try:
                setattr(ts, attr, val)
            except (AttributeError, TypeError):
                pass


def _retopo_material():
    mat = bpy.data.materials.get(MAT_NAME)
    if mat is None:
        mat = bpy.data.materials.new(MAT_NAME)
        mat.diffuse_color = (0.18, 0.78, 0.70, 1.0)
        mat.roughness = 0.55
        mat.metallic = 0.0
    return mat


def add_modifier_stack(obj, ref, axis="X", wrap="NEAREST", offset=0.0, subdivision=False):
    """Mirror -> (Subdivision) -> Shrinkwrap, the usual retopology stack."""
    for m in list(obj.modifiers):
        if m.type in {'MIRROR', 'SUBSURF', 'SHRINKWRAP'}:
            obj.modifiers.remove(m)
    diag = (Vector(ref.dimensions)).length or 1.0
    if axis != 'NONE':
        mir = obj.modifiers.new("Mirror", 'MIRROR')
        mir.use_axis = (axis == 'X', axis == 'Y', axis == 'Z')
        mir.use_clip = True
        mir.use_mirror_merge = True
        mir.merge_threshold = max(1e-5, min(0.001, diag * 0.002))
        mir.show_on_cage = False
        mir.show_in_editmode = True
    if subdivision:
        sub = obj.modifiers.new("Subdivision", 'SUBSURF')
        sub.levels = 1
        sub.render_levels = 2
        sub.show_on_cage = False
        sub.show_in_editmode = True
    sw = obj.modifiers.new("Shrinkwrap", 'SHRINKWRAP')
    sw.target = ref
    sw.show_in_editmode = True
    sw.show_on_cage = False
    if wrap == 'PROJECT':
        sw.wrap_method = 'PROJECT'
        sw.use_negative_direction = True
        sw.use_positive_direction = True
        sw.cull_face = 'OFF'
        sw.wrap_mode = 'ON_SURFACE'
    elif wrap == 'TARGET_PROJECT':
        sw.wrap_method = 'TARGET_PROJECT'
        sw.wrap_mode = 'ABOVE_SURFACE'
    else:
        sw.wrap_method = 'NEAREST_SURFACEPOINT'
        sw.wrap_mode = 'ABOVE_SURFACE'
    sw.offset = offset
    return sw


def place_subdivision(obj, enable=True):
    """Add or toggle a Subdivision modifier and keep it above the Shrinkwrap."""
    sub = next((m for m in obj.modifiers if m.type == 'SUBSURF'), None)
    if sub is None:
        if not enable:
            return None
        sub = obj.modifiers.new("Subdivision", 'SUBSURF')
        sub.levels = 1
        sub.render_levels = 2
        sub.show_on_cage = False
    else:
        sub.show_viewport = enable
    sw_index = next((i for i, m in enumerate(obj.modifiers) if m.type == 'SHRINKWRAP'), None)
    sub_index = list(obj.modifiers).index(sub)
    if sw_index is not None and sub_index > sw_index:
        try:
            obj.modifiers.move(sub_index, sw_index)
        except AttributeError:  # Blender < 3.5
            pass
    return sub


def apply_size_defaults(s, ref, force=False):
    """Edge length about 1/50 of the part, tolerance about 1/2000 (2 mm on a car, 0.15 mm on
    a helmet)."""
    diag = Vector(ref.dimensions).length
    if diag <= 0.0:
        return
    if force or s.edge_length <= 0.0 or s.edge_length > diag / 5.0:
        s.edge_length = _nice(diag / 50.0)
        s.strip_width = s.edge_length
        s.check_tolerance = _nice(diag / 2000.0)


def symmetry_origin(scene, ref, where):
    if where == 'REFERENCE':
        lo, hi = _world_bounds(ref)
        return (lo + hi) * 0.5
    if where == 'CURSOR':
        return scene.cursor.location.copy()
    return Vector()


def build_retopo_object(scene, collection, ref, name="", axis='X', origin=None, wrap='NEAREST',
                        offset_factor=0.0004, subdivision=False, in_front=True):
    """Create the retopo object and its modifier stack (data level, no operator context)."""
    diag = Vector(ref.dimensions).length or 1.0
    name = name or (ref.name + "_retopo")
    me = bpy.data.meshes.new(name)
    obj = bpy.data.objects.new(name, me)
    (collection or scene.collection).objects.link(obj)
    obj.location = origin if origin is not None else Vector()
    obj[RETOPO_TAG] = ref.name
    obj.data.materials.append(_retopo_material())
    add_modifier_stack(obj, ref, axis, wrap, diag * offset_factor, subdivision)
    obj.show_in_front = in_front
    obj.show_wire = True
    obj.show_all_edges = True
    invalidate_cache(ref.name)
    return obj


class RETOPODASH_OT_set_reference(bpy.types.Operator):
    """Use the active object as the reference (the scan or model to rebuild on)"""
    bl_idname = "retopodash.set_reference"
    bl_label = "Use Active as Reference"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        if obj.get(RETOPO_TAG):
            self.report({'ERROR'}, "That is a retopo object; pick the scan or model instead")
            return {'CANCELLED'}
        s = common.settings(context)
        s.reference = obj
        apply_size_defaults(s, obj, force=True)
        invalidate_cache(obj.name)
        self.report({'INFO'}, "Reference: %s (edge length %.4g)" % (obj.name, s.edge_length))
        return {'FINISHED'}


class RETOPODASH_OT_prepare_reference(bpy.types.Operator):
    """Fix the scale of an imported scan and centre it so the mirror plane is X = 0"""
    bl_idname = "retopodash.prepare_reference"
    bl_label = "Prepare Reference"
    bl_options = {'REGISTER', 'UNDO'}

    units: EnumProperty(
        name="Imported In",
        items=(
            ('KEEP', "Keep Scale", "The model already has the right size"),
            ('MM', "Millimetres", "Scanner exported millimetres (scale 0.001)"),
            ('CM', "Centimetres", "Scale 0.01"),
            ('IN', "Inches", "Scale 0.0254"),
        ),
        default='KEEP',
    )
    centre: BoolProperty(name="Centre on X/Y", default=True,
                         description="Move the bounding box centre to X = 0, Y = 0")
    floor: BoolProperty(name="Sit on Floor", default=False,
                        description="Move the lowest point to Z = 0")
    smooth: BoolProperty(name="Smooth Shading", default=True,
                         description="Scans read more clearly with smooth shading")

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and common.settings(context).reference is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ref = common.settings(context).reference
        factor = {'KEEP': 1.0, 'MM': 0.001, 'CM': 0.01, 'IN': 0.0254}[self.units]
        if factor != 1.0:
            ref.data.transform(Matrix.Scale(factor, 4))
            ref.data.update()
        if self.centre or self.floor:
            context.view_layer.update()
            lo, hi = _world_bounds(ref)
            c = (lo + hi) * 0.5
            delta = Vector((c.x if self.centre else 0.0, c.y if self.centre else 0.0,
                            lo.z if self.floor else 0.0))
            ref.location -= delta
        if self.smooth:
            try:
                ref.data.shade_smooth()
            except AttributeError:
                ref.data.polygons.foreach_set("use_smooth", [True] * len(ref.data.polygons))
                ref.data.update()
        invalidate_cache(ref.name)
        context.view_layer.update()
        apply_size_defaults(common.settings(context), ref, force=True)
        d = ref.dimensions
        self.report({'INFO'}, "%s is now %.4g x %.4g x %.4g" % (ref.name, d.x, d.y, d.z))
        return {'FINISHED'}


class RETOPODASH_OT_setup(bpy.types.Operator):
    """Create a retopo mesh on the reference: mirror on the symmetry plane, shrinkwrap,
    contrasting colour, in front, and face snapping. Replaces the manual
    plane/collapse/origin/mirror/shrinkwrap routine"""
    bl_idname = "retopodash.setup"
    bl_label = "New Retopo Object"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Name", default="")
    axis: EnumProperty(
        name="Mirror",
        items=(('X', "X", "Mirror across the YZ plane (cars, helmets)"),
               ('Y', "Y", ""), ('Z', "Z", ""),
               ('NONE', "None", "No symmetry")),
        default='X',
    )
    symmetry_origin: EnumProperty(
        name="Symmetry Plane At",
        items=(('WORLD', "World Origin", "Models from Sketchfab and prepared scans are centred here"),
               ('REFERENCE', "Reference Centre", "Centre of the reference bounding box"),
               ('CURSOR', "3D Cursor", "Place the cursor on the centre line first")),
        default='WORLD',
    )
    wrap: EnumProperty(
        name="Shrinkwrap",
        items=(('NEAREST', "Nearest Point", "Robust default, never shoots off into space"),
               ('PROJECT', "Project", "Project along normals both ways (good for thin parts)"),
               ('TARGET_PROJECT', "Target Normal Project", "Smoothest; slower on big scans")),
        default='NEAREST',
    )
    offset_factor: FloatProperty(
        name="Offset", description="Gap kept above the reference, as a fraction of its size "
        "(stops the two surfaces flickering)", default=0.0004, min=0.0, max=0.05,
        precision=5)
    subdivision: BoolProperty(name="Subdivision Preview", default=False,
                              description="Add a level 1 Subdivision Surface above the Shrinkwrap")
    in_front: BoolProperty(name="In Front", default=True)
    snapping: BoolProperty(name="Face Snapping", default=True,
                           description="Snap moved vertices onto the reference (Face Project)")
    lock_reference: BoolProperty(name="Lock Reference", default=False,
                                 description="Make the reference unselectable so clicks only "
                                 "hit the retopo mesh (snapping still works)")
    retopology_overlay: BoolProperty(name="Retopology Overlay", default=True)
    enter_edit: BoolProperty(name="Start Editing", default=True)

    @classmethod
    def poll(cls, context):
        return context.mode in {'OBJECT', 'EDIT_MESH'}

    def execute(self, context):
        s = common.settings(context)
        active = context.active_object
        ref = s.reference
        active_is_candidate = (
            active is not None and active.type == 'MESH' and context.mode == 'OBJECT'
            and active.select_get() and not active.get(RETOPO_TAG)
            and active.get(GUIDE_TAG) is None)
        if active_is_candidate:
            ref = active
        if ref is None:
            self.report({'ERROR'}, "Select the scan or model first (or set a Reference)")
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        changed = s.reference != ref
        s.reference = ref
        apply_size_defaults(s, ref, force=changed)

        origin = symmetry_origin(context.scene, ref, self.symmetry_origin)
        obj = build_retopo_object(context.scene, context.collection, ref, self.name, self.axis,
                                  origin, self.wrap, self.offset_factor, self.subdivision,
                                  self.in_front)
        if self.lock_reference:
            ref.hide_select = True

        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        if self.snapping:
            configure_snapping(context.scene, True)
        if self.retopology_overlay:
            screen = getattr(context, "screen", None)
            for area in (screen.areas if screen else []):
                if area.type == 'VIEW_3D':
                    ov = area.spaces.active.overlay
                    if hasattr(ov, "show_retopology"):
                        ov.show_retopology = True
        invalidate_cache(ref.name)
        if self.enter_edit:
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.select_mode(type='VERT')
        self.report({'INFO'}, "Created %s on %s. Draw Strip (Ctrl+Shift+D) to start" % (obj.name, ref.name))
        return {'FINISHED'}


class RETOPODASH_OT_snapping(bpy.types.Operator):
    """Turn surface snapping (Face Project, excluding the retopo mesh itself) on or off"""
    bl_idname = "retopodash.snapping"
    bl_label = "Surface Snapping"
    bl_options = {'REGISTER', 'UNDO'}

    enable: BoolProperty(default=True)

    def execute(self, context):
        configure_snapping(context.scene, self.enable)
        return {'FINISHED'}


class RETOPODASH_OT_subdivision_preview(bpy.types.Operator):
    """Add or toggle a Subdivision Surface preview, kept above the Shrinkwrap so the smoothed
    result still hugs the reference"""
    bl_idname = "retopodash.subdivision_preview"
    bl_label = "Subdivision Preview"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        obj = context.active_object
        sub = next((m for m in obj.modifiers if m.type == 'SUBSURF'), None)
        enable = True if sub is None else not sub.show_viewport
        place_subdivision(obj, enable)
        return {'FINISHED'}


class RETOPODASH_OT_lock_reference(bpy.types.Operator):
    """Toggle whether the reference can be selected by clicking (snapping is unaffected)"""
    bl_idname = "retopodash.lock_reference"
    bl_label = "Lock Reference"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return common.settings(context).reference is not None

    def execute(self, context):
        ref = common.settings(context).reference
        ref.hide_select = not ref.hide_select
        if ref.hide_select:
            context.scene.tool_settings.use_snap_selectable = False
        return {'FINISHED'}


class RETOPODASH_OT_poly_build(bpy.types.Operator):
    """Switch to Blender's Poly Build tool (Ctrl+click adds vertices and quads; with surface
    snapping on they land on the reference)"""
    bl_idname = "retopodash.poly_build"
    bl_label = "Poly Build Tool"

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context)

    def execute(self, context):
        configure_snapping(context.scene, True)
        try:
            bpy.ops.wm.tool_set_by_id(name="builtin.poly_build")
        except RuntimeError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}
        return {'FINISHED'}


classes = (
    RETOPODASH_OT_set_reference,
    RETOPODASH_OT_prepare_reference,
    RETOPODASH_OT_setup,
    RETOPODASH_OT_snapping,
    RETOPODASH_OT_subdivision_preview,
    RETOPODASH_OT_lock_reference,
    RETOPODASH_OT_poly_build,
)
