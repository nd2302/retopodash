# SPDX-License-Identifier: GPL-3.0-or-later
"""Sidebar panels (View3D > Sidebar > RetopoDash), context menu and hotkeys."""

import bpy

from . import common
from .common import RETOPO_TAG
from .core import analysis
from .ops_check import REPORTS


class RETOPODASH_PT_main(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "RetopoDash"

    def draw(self, context):
        layout = self.layout
        s = common.settings(context)
        obj = context.active_object
        col = layout.column(align=True)
        row = col.row(align=True)
        row.prop(s, "reference", text="")
        row.operator("retopodash.set_reference", text="", icon='EYEDROPPER')
        if s.reference is not None:
            d = s.reference.dimensions
            col.label(text="%.3g x %.3g x %.3g" % (d.x, d.y, d.z), icon='MESH_DATA')
        col = layout.column(align=True)
        is_retopo = obj is not None and obj.get(RETOPO_TAG) is not None
        if not is_retopo:
            col.scale_y = 1.4
            col.operator("retopodash.setup", icon='MOD_SHRINKWRAP')
            col.scale_y = 1.0
            layout.operator("retopodash.prepare_reference", text="Prepare Scan...", icon='OBJECT_ORIGIN')
        col = layout.column(align=True)
        col.prop(s, "edge_length")
        col.prop(s, "strip_width")
        col.prop(s, "strip_cross")
        row = layout.row(align=True)
        ts = context.scene.tool_settings
        row.operator("retopodash.snapping", text="Snap", icon='SNAP_ON' if ts.use_snap else 'SNAP_OFF',
                     depress=ts.use_snap).enable = not ts.use_snap
        sub = None
        if obj is not None and obj.type == 'MESH':
            sub = next((m for m in obj.modifiers if m.type == 'SUBSURF'), None)
        row.operator("retopodash.subdivision_preview", text="SubD", icon='MOD_SUBSURF',
                     depress=bool(sub and sub.show_viewport))
        ref = s.reference
        row.operator("retopodash.lock_reference", text="Lock",
                     icon='RESTRICT_SELECT_ON' if (ref and ref.hide_select) else 'RESTRICT_SELECT_OFF',
                     depress=bool(ref and ref.hide_select))
        layout.prop(s, "noisy_reference")


class RETOPODASH_PT_reference(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Reference"
    bl_parent_id = "RETOPODASH_PT_main"

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        col.label(text="Shift+right-click the panel, then:", icon='CURSOR')
        col.operator("retopodash.extract_panel", icon='MOD_EDGESPLIT')
        col.operator("retopodash.extract_region", icon='MOD_REMESH')
        col = layout.column(align=True)
        col.operator("retopodash.auto_quads", icon='MESH_GRID')


class RETOPODASH_PT_build(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Build"
    bl_parent_id = "RETOPODASH_PT_main"

    def draw(self, context):
        layout = self.layout
        if context.mode != 'EDIT_MESH':
            layout.label(text="Enter Edit Mode on the retopo object", icon='INFO')
            return
        col = layout.column(align=True)
        col.scale_y = 1.3
        col.operator("retopodash.draw_strip", icon='GREASEPENCIL')
        col.operator("retopodash.surface_extrude", icon='EXPORT')
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator("retopodash.fill", text="Grid Fill", icon='MESH_GRID')
        row.operator("retopodash.bridge", text="Bridge", icon='MOD_LATTICE')
        col.operator("retopodash.poly_build", icon='MESH_DATA')
        layout.operator("retopodash.strips_from_annotations", icon='OUTLINER_DATA_GREASEPENCIL')
        s = common.settings(context)
        layout.prop(s, "auto_merge")


class RETOPODASH_PT_guides(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Crease Guides"
    bl_parent_id = "RETOPODASH_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        s = common.settings(context)
        row = layout.row(align=True)
        row.operator("retopodash.feature_lines", text="Find Creases", icon='EDGESEL')
        row.operator("retopodash.trace_guide", text="Trace", icon='CURVE_PATH')
        col = layout.column(align=True)
        col.prop(s, "feature_angle")
        col.prop(s, "feature_smoothing")
        col.prop(s, "feature_min_length")
        col.prop(s, "feature_boundary")


class RETOPODASH_PT_tidy(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Tidy"
    bl_parent_id = "RETOPODASH_PT_main"

    @classmethod
    def poll(cls, context):
        return context.mode == 'EDIT_MESH'

    def draw(self, context):
        layout = self.layout
        s = common.settings(context)
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator("retopodash.relax", text="Relax", icon='MOD_SMOOTH')
        row.prop(s, "relax_iterations", text="")
        col.operator("retopodash.space", icon='ALIGN_JUSTIFY')
        col.operator("retopodash.project", icon='SNAP_FACE')
        col.operator("retopodash.centre_line", icon='MOD_MIRROR')
        col.operator("retopodash.orient_normals", icon='NORMALS_FACE')


class RETOPODASH_PT_check(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Check"
    bl_parent_id = "RETOPODASH_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        layout = self.layout
        s = common.settings(context)
        obj = context.active_object
        row = layout.row(align=True)
        row.operator("retopodash.check", icon='VIEWZOOM')
        row.prop(s, "check_tolerance", text="Tol")
        rep = REPORTS.get(obj.name) if obj else None
        if not rep:
            return
        c = rep["counts"]
        layout.label(text="%d faces, %.0f%% quads" % (c["faces"], c["quad_ratio"] * 100.0))
        layout.label(text="Deviation max %.3g, mean %.3g" % (c["max_deviation"], c["mean_deviation"]))
        col = layout.column(align=True)
        for key, label, _desc in analysis.CATEGORIES:
            n = c.get(key, 0)
            row = col.row(align=True)
            icon = 'CHECKMARK' if n == 0 else ('INFO' if key in {"POLES", "TRIS", "LOOSE"} else 'ERROR')
            row.label(text="%s: %d" % (label, n), icon=icon)
            if n and context.mode == 'EDIT_MESH':
                row.operator("retopodash.select_issues", text="", icon='RESTRICT_SELECT_OFF').category = key


class RETOPODASH_PT_finish(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Finish"
    bl_parent_id = "RETOPODASH_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.operator("retopodash.fit_subdivision", icon='MOD_SUBSURF')
        col.operator("retopodash.measure", icon='DRIVER_DISTANCE')
        col.operator("retopodash.finalise", icon='CHECKMARK')
        col.operator("retopodash.thicken", icon='MOD_SOLIDIFY')
        col.operator("retopodash.export_dxf", icon='EXPORT')


class RETOPODASH_PT_tips(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RetopoDash"
    bl_label = "Topology Tips"
    bl_parent_id = "RETOPODASH_PT_main"
    bl_options = {'DEFAULT_CLOSED'}

    TIPS = (
        "Quads everywhere; a triangle is fine, an n-gon is not.",
        "Keep faces the same size: set Edge Length once per part.",
        "Trace feature lines first, then extrude and fill between them.",
        "Put poles (3 or 5 edges) on flat areas, away from highlights.",
        "Match vertex counts before Bridge or Grid Fill (even loops).",
        "Use 3 vertices across curved spans if the lines go to CAD (arcs).",
        "Sharp panel edges: add a support loop or crease before subdividing.",
        "Check often: Check Topology flags n-gons, stretched and flipped faces.",
    )

    def draw(self, context):
        col = self.layout.column(align=True)
        for t in self.TIPS:
            col.label(text=t)


def context_menu(self, context):
    if context.mode != 'EDIT_MESH':
        return
    layout = self.layout
    layout.separator()
    layout.menu("RETOPODASH_MT_edit", icon='MOD_SHRINKWRAP')


class RETOPODASH_MT_edit(bpy.types.Menu):
    bl_label = "RetopoDash"

    def draw(self, context):
        layout = self.layout
        layout.operator("retopodash.draw_strip")
        layout.operator("retopodash.surface_extrude")
        layout.operator("retopodash.fill")
        layout.operator("retopodash.bridge")
        layout.separator()
        layout.operator("retopodash.relax")
        layout.operator("retopodash.space")
        layout.operator("retopodash.project")
        layout.operator("retopodash.centre_line")
        layout.separator()
        layout.operator("retopodash.trace_guide")
        layout.operator("retopodash.check")


classes = (
    RETOPODASH_PT_main,
    RETOPODASH_PT_reference,
    RETOPODASH_PT_build,
    RETOPODASH_PT_guides,
    RETOPODASH_PT_tidy,
    RETOPODASH_PT_check,
    RETOPODASH_PT_finish,
    RETOPODASH_PT_tips,
    RETOPODASH_MT_edit,
)

_keymaps = []

HOTKEYS = (
    ("retopodash.draw_strip", 'D'),
    ("retopodash.surface_extrude", 'E'),
    ("retopodash.fill", 'F'),
)


def register_keymaps():
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon
    if kc is None:
        return
    km = kc.keymaps.new(name="Mesh", space_type='EMPTY')
    for idname, key in HOTKEYS:
        kmi = km.keymap_items.new(idname, key, 'PRESS', ctrl=True, shift=True)
        _keymaps.append((km, kmi))


def unregister_keymaps():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except (ReferenceError, RuntimeError):
            pass
    _keymaps.clear()


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.append(context_menu)
    register_keymaps()


def unregister():
    unregister_keymaps()
    bpy.types.VIEW3D_MT_edit_mesh_context_menu.remove(context_menu)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
