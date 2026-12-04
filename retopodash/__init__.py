# SPDX-License-Identifier: GPL-3.0-or-later
"""RetopoDash by Dash Welt: rebuild parts from 3D scans and downloaded models as clean quad
panels you can reshape into body kits and aero parts.

Tools: Draw Strip, Surface Extrude, Grid Fill, Bridge, Relax/Space on the surface, crease
guides with Trace Guide, topology checks, Fit to Subdivision, Finalise, Thicken for print and
DXF export for CAD. The scripting API (``retopodash.api``) adds panel extraction from scans
and models, automatic quad cages and deviation reports, and drives the RetopoDash Claude
skill.
"""

bl_info = {
    "name": "RetopoDash",
    "author": "Dash Welt",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > RetopoDash",
    "description": "Rebuild scans and models as clean quad panels for body kits",
    "category": "Mesh",
}

import bpy
from bpy.app.handlers import persistent

from . import draw, ops_check, ops_draw, ops_edit, ops_extract, ops_finish, ops_setup, props, ui
from . import api  # noqa: F401  (scripting API, used by the Claude skill)
from .core.surface import invalidate_cache

_OP_MODULES = (ops_setup, ops_edit, ops_draw, ops_check, ops_finish, ops_extract)


@persistent
def _on_depsgraph_update(scene, depsgraph):
    for upd in depsgraph.updates:
        idb = upd.id
        if isinstance(idb, bpy.types.Object) and upd.is_updated_geometry:
            name = idb.original.name if idb.original else idb.name
            invalidate_cache(name)
            draw.invalidate_guides(name)


@persistent
def _on_load(_dummy):
    invalidate_cache()
    draw.invalidate_guides()


def register():
    props.register()
    for mod in _OP_MODULES:
        for cls in mod.classes:
            bpy.utils.register_class(cls)
    ui.register()
    draw.register_overlay()
    if _on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_on_depsgraph_update)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_on_depsgraph_update)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    draw.unregister_overlay()
    ui.unregister()
    for mod in reversed(_OP_MODULES):
        for cls in reversed(mod.classes):
            bpy.utils.unregister_class(cls)
    props.unregister()
    invalidate_cache()
