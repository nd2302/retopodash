# SPDX-License-Identifier: GPL-3.0-or-later
"""Getting a clean reference out of a model or scan, quick automatic cages and gap reports.

The panel is picked with the 3D cursor: Shift+right-click on the panel, then run the tool.
"""

import math

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from . import api
from .common import report_error, settings
from .core.bm_utils import OpError


def _object_mode(context):
    if context.mode != 'OBJECT' and context.active_object is not None:
        bpy.ops.object.mode_set(mode='OBJECT')


def _make_active(context, obj):
    for o in context.selected_objects:
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


class RETOPODASH_OT_extract_panel(bpy.types.Operator):
    """Copy the panel under the 3D cursor out of a downloaded model into a clean reference:
    welded, shading normals kept, holes (badges, lamps) capped smoothly. Place the cursor on
    the panel first (Shift+right-click)"""
    bl_idname = "retopodash.extract_panel"
    bl_label = "Cut Panel from Model"
    bl_options = {'REGISTER', 'UNDO'}

    cap_holes: BoolProperty(name="Cap Holes", default=True)
    weld: FloatProperty(name="Weld Distance", default=0.0003, min=0.0, subtype='DISTANCE',
                        description="Merge vertices this close (models split them at seams)")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        _object_mode(context)
        src = context.active_object
        try:
            ref = api.extract_panel(src, tuple(context.scene.cursor.location),
                                    name=src.name + "_panel", weld=self.weld,
                                    cap_holes=self.cap_holes)
        except OpError as exc:
            return report_error(self, exc)
        settings(context).reference = ref
        src.hide_set(True)
        _make_active(context, ref)
        self.report({'INFO'}, "Panel copied to '%s' (%d holes capped); it is now the reference"
                    % (ref.name, ref.get("retopodash_panel_caps", 0)))
        return {'FINISHED'}


class RETOPODASH_OT_extract_region(bpy.types.Operator):
    """Cut the panel under the 3D cursor out of a scan, growing until it meets panel gaps,
    steps or sharp creases. Place the cursor on the panel first (Shift+right-click)"""
    bl_idname = "retopodash.extract_region"
    bl_label = "Cut Panel from Scan"
    bl_options = {'REGISTER', 'UNDO'}

    gap_width: FloatProperty(name="Gap Width", default=0.006, min=0.0005, max=0.05,
                             subtype='DISTANCE',
                             description="About the width of the panel gaps on the scan")
    threshold: FloatProperty(name="Sensitivity", default=0.03, min=0.002, max=0.5,
                             precision=3,
                             description="Lower if the region leaks into the next panel, "
                                         "higher if it stops short on a noisy scan")
    use_max_turn: BoolProperty(name="Stay on This Side", default=True,
                               description="Stop where the surface turns away round the back")
    max_turn: FloatProperty(name="Max Turn", default=math.radians(60.0), min=math.radians(10),
                            max=math.radians(150), subtype='ANGLE')
    opening: FloatProperty(name="Trim Slivers", default=0.012, min=0.0, max=0.05,
                           subtype='DISTANCE',
                           description="Trims ragged flaps narrower than about twice this")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH'

    def execute(self, context):
        _object_mode(context)
        src = context.active_object
        try:
            ref = api.extract_region(
                src, tuple(context.scene.cursor.location), gap_width=self.gap_width,
                threshold=self.threshold, opening=self.opening,
                max_turn=math.degrees(self.max_turn) if self.use_max_turn else None,
                name=src.name + "_panel")
        except OpError as exc:
            return report_error(self, exc)
        settings(context).reference = ref
        src.hide_set(True)
        _make_active(context, ref)
        self.report({'INFO'}, "Cut %d faces into '%s'; it is now the reference. Too much or "
                    "too little? Adjust Sensitivity in the Adjust Last Operation panel"
                    % (ref.get("retopodash_region_faces", 0), ref.name))
        return {'FINISHED'}


class RETOPODASH_OT_auto_quads(bpy.types.Operator):
    """Lay an all-quad cage over the whole reference in one go (QuadriFlow on a copy, border
    snapped to the outline). Quick for awkward shapes; for a deliberate edge flow, lay the
    main lines yourself"""
    bl_idname = "retopodash.auto_quads"
    bl_label = "Auto Quads"
    bl_options = {'REGISTER', 'UNDO'}

    edge_length: FloatProperty(name="Quad Size", default=0.0, min=0.0, subtype='DISTANCE',
                               description="0 uses the Edge Length setting")
    axis: EnumProperty(name="Mirror", items=(('NONE', "None", ""), ('X', "X", ""),
                                             ('Y', "Y", ""), ('Z', "Z", "")), default='NONE')

    @classmethod
    def poll(cls, context):
        return settings(context).reference is not None

    def execute(self, context):
        _object_mode(context)
        ref = settings(context).reference
        try:
            obj = api.auto_quads(ref, edge_length=self.edge_length or None, axis=self.axis)
        except OpError as exc:
            return report_error(self, exc)
        _make_active(context, obj)
        self.report({'INFO'}, "%d quads. Next: Fit to Subdivision" % len(obj.data.polygons))
        return {'FINISHED'}


class RETOPODASH_OT_measure(bpy.types.Operator):
    """Measure how far the retopo is from the reference, both ways (with its modifiers, or
    as it would look subdivided)"""
    bl_idname = "retopodash.measure"
    bl_label = "Measure Gap"
    bl_options = {'REGISTER'}

    subdivided: BoolProperty(name="As Subdivided", default=False,
                             description="Measure as if a level 2 Subdivision were added")

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == 'MESH' and settings(context).reference is not None

    def execute(self, context):
        _object_mode(context)
        try:
            d = api.deviation(context.active_object, levels=2 if self.subdivided else None)
        except OpError as exc:
            return report_error(self, exc)
        mm = 1000.0
        self.report({'INFO'}, "Retopo to reference: mean %.2f mm, 95%% %.2f mm, max %.2f mm. "
                    "Reference to retopo: mean %.2f mm, 95%% %.2f mm, max %.2f mm"
                    % (d["to_ref"]["mean"] * mm, d["to_ref"]["p95"] * mm, d["to_ref"]["max"] * mm,
                       d["from_ref"]["mean"] * mm, d["from_ref"]["p95"] * mm,
                       d["from_ref"]["max"] * mm))
        return {'FINISHED'}


classes = (
    RETOPODASH_OT_extract_panel,
    RETOPODASH_OT_extract_region,
    RETOPODASH_OT_auto_quads,
    RETOPODASH_OT_measure,
)
