# SPDX-License-Identifier: GPL-3.0-or-later
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty, PointerProperty


def _mesh_poll(_self, obj):
    return obj.type == 'MESH'


class RETOPODASH_Settings(bpy.types.PropertyGroup):
    reference: PointerProperty(
        name="Reference",
        type=bpy.types.Object,
        poll=_mesh_poll,
        description="The scan or downloaded model you are rebuilding on top of",
    )
    edge_length: FloatProperty(
        name="Edge Length",
        description="Target edge length for new geometry. Keep it constant across a part for "
                    "polygon consistency",
        default=0.05, min=1e-6, soft_max=10.0, subtype='DISTANCE', unit='LENGTH', precision=4,
    )
    strip_width: FloatProperty(
        name="Strip Width",
        description="Width of strips drawn with Draw Strip. 0 draws a loose edge chain "
                    "(an outline you can extrude or fill later)",
        default=0.05, min=0.0, soft_max=10.0, subtype='DISTANCE', unit='LENGTH', precision=4,
    )
    strip_cross: IntProperty(
        name="Across",
        description="Number of quads across a drawn strip",
        default=1, min=1, max=16,
    )
    auto_merge: FloatProperty(
        name="Auto Merge",
        description="Weld new vertices onto open vertices closer than this fraction of a step. "
                    "Closes gaps when a new row meets existing geometry",
        default=0.3, min=0.0, max=0.9, subtype='FACTOR',
    )
    relax_iterations: IntProperty(
        name="Relax Iterations", default=6, min=1, max=100,
    )
    noisy_reference: BoolProperty(
        name="Noisy Scan",
        description="Average surface normals over a small area. Turn on for raw 3D scans so "
                    "extrusion directions are not thrown off by scan noise",
        default=False,
    )
    # feature lines
    feature_angle: FloatProperty(
        name="Crease Angle", description="Minimum angle between faces to count as a crease",
        default=0.523599, min=0.0174533, max=3.0, subtype='ANGLE',
    )
    feature_smoothing: IntProperty(
        name="Noise Smoothing",
        description="Smooth reference normals this many times before measuring creases. "
                    "Use 2-6 on scans, 0 on clean models",
        default=0, min=0, max=30,
    )
    feature_min_length: FloatProperty(
        name="Min Length",
        description="Ignore crease lines shorter than this (fraction of the reference size)",
        default=0.03, min=0.0, max=1.0, subtype='FACTOR',
    )
    feature_boundary: BoolProperty(
        name="Open Borders", description="Also include open borders of the reference",
        default=True,
    )
    # check
    check_tolerance: FloatProperty(
        name="Tolerance", description="Allowed distance from the reference surface",
        default=0.001, min=0.0, subtype='DISTANCE', unit='LENGTH', precision=4,
    )
    show_help: BoolProperty(name="Show Tips", default=False)


classes = (RETOPODASH_Settings,)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.retopodash = PointerProperty(type=RETOPODASH_Settings)


def unregister():
    del bpy.types.Scene.retopodash
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
