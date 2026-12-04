# SPDX-License-Identifier: GPL-3.0-or-later
"""Glue between Blender context and the geometry core."""

import bpy

from .core.bm_utils import Mirror, OpError
from .core.surface import Surface, SurfaceError

RETOPO_TAG = "retopodash_reference"  # custom property on retopo objects naming their reference
GUIDE_TAG = "retopodash_guide"  # custom property on crease-guide objects naming their reference


def settings(context):
    return context.scene.retopodash


def find_reference(context, obj=None):
    """Reference for ``obj``: the one stored on the object at setup, else the scene setting."""
    obj = obj or context.active_object
    if obj is not None:
        name = obj.get(RETOPO_TAG)
        if name and name in bpy.data.objects:
            ref = bpy.data.objects[name]
            if ref.type == 'MESH' and ref != obj:
                return ref
        # a Shrinkwrap modifier targeting a mesh is a good hint too
        for m in obj.modifiers:
            if m.type == 'SHRINKWRAP' and m.target is not None and m.target != obj:
                return m.target
    ref = settings(context).reference
    if ref is not None and ref != obj:
        return ref
    return None


def get_surface(context, obj=None, smooth=False):
    obj = obj or context.active_object
    ref = find_reference(context, obj)
    if ref is None:
        raise OpError("Set a Reference object in the Retopo panel first")
    try:
        return Surface(ref, obj, context.evaluated_depsgraph_get(), smooth=smooth)
    except SurfaceError as exc:
        raise OpError(str(exc))


def get_mirror(obj, bm=None, surf=None, sample_points=None):
    size = surf.diagonal if surf is not None else None
    return Mirror.from_object(obj, bm, size_hint=size, sample_points=sample_points)


def normal_radius(context):
    s = settings(context)
    return s.edge_length * 0.5 if s.noisy_reference else None


def edit_mesh_poll(context):
    obj = context.active_object
    return obj is not None and obj.type == 'MESH' and obj.mode == 'EDIT'


def report_error(op, exc):
    op.report({'ERROR'}, str(exc))
    return {'CANCELLED'}


def view3d_area(context):
    """Return (window, area, region) of a 3D viewport if one exists."""
    wm = context.window_manager
    for win in getattr(wm, "windows", []):
        for area in win.screen.areas:
            if area.type == 'VIEW_3D':
                for region in area.regions:
                    if region.type == 'WINDOW':
                        return win, area, region
    return None, None, None
