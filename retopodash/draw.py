# SPDX-License-Identifier: GPL-3.0-or-later
"""Viewport previews for the interactive tools."""

import bpy
import gpu
from gpu_extras.batch import batch_for_shader

LINE_COLOR = (1.0, 0.62, 0.12, 0.95)
NEW_COLOR = (0.25, 0.95, 0.85, 0.9)
POINT_COLOR = (1.0, 1.0, 1.0, 1.0)


def _shader(name):
    try:
        return gpu.shader.from_builtin(name)
    except (ValueError, SystemError):
        return None


class Preview:
    """Collects world-space lines/points and draws them on top of the viewport."""

    def __init__(self):
        self.lines = []        # list of (p0, p1)
        self.new_lines = []    # list of (p0, p1) drawn in the second colour
        self.points = []
        self.handle = None
        self.width = 2.0

    def start(self):
        if self.handle is None:
            self.handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW',
                                                                 'POST_VIEW')

    def stop(self):
        if self.handle is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
            self.handle = None

    def clear(self):
        self.lines = []
        self.new_lines = []
        self.points = []

    def _draw_lines(self, segs, color):
        if not segs:
            return
        coords = [tuple(p) for seg in segs for p in seg]
        sh = _shader('POLYLINE_UNIFORM_COLOR')
        if sh is not None:
            batch = batch_for_shader(sh, 'LINES', {"pos": coords})
            sh.bind()
            vp = gpu.state.viewport_get()
            sh.uniform_float("viewportSize", (vp[2], vp[3]))
            sh.uniform_float("lineWidth", self.width)
            sh.uniform_float("color", color)
            batch.draw(sh)
            return
        sh = _shader('UNIFORM_COLOR')
        if sh is None:
            return
        batch = batch_for_shader(sh, 'LINES', {"pos": coords})
        sh.bind()
        sh.uniform_float("color", color)
        batch.draw(sh)

    def _draw(self):
        try:
            gpu.state.blend_set('ALPHA')
            gpu.state.depth_test_set('NONE')
            self._draw_lines(self.lines, LINE_COLOR)
            self._draw_lines(self.new_lines, NEW_COLOR)
            if self.points:
                sh = _shader('UNIFORM_COLOR')
                if sh is not None:
                    gpu.state.point_size_set(6.0)
                    batch = batch_for_shader(sh, 'POINTS', {"pos": [tuple(p) for p in self.points]})
                    sh.bind()
                    sh.uniform_float("color", POINT_COLOR)
                    batch.draw(sh)
        finally:
            gpu.state.blend_set('NONE')


# --------------------------------------------------------------------------- guide overlay

GUIDE_COLOR = (1.0, 0.45, 0.05, 0.95)
_guide_batches = {}
_guide_handle = None


def invalidate_guides(name=None):
    if name is None:
        _guide_batches.clear()
    else:
        _guide_batches.pop(name, None)


def _guide_batch(obj, shader):
    me = obj.data
    key = (len(me.vertices), len(me.edges), tuple(round(x, 6) for x in obj.matrix_world.translation))
    hit = _guide_batches.get(obj.name)
    if hit is not None and hit[0] == key:
        return hit[1]
    mw = obj.matrix_world
    coords = [tuple(mw @ me.vertices[i].co) for e in me.edges for i in e.vertices]
    batch = batch_for_shader(shader, 'LINES', {"pos": coords})
    _guide_batches[obj.name] = (key, batch)
    return batch


def _draw_guides():
    from .common import GUIDE_TAG
    context = bpy.context
    scene = getattr(context, "scene", None)
    if scene is None:
        return
    guides = [o for o in scene.objects if o.get(GUIDE_TAG) and o.type == 'MESH']
    if not guides:
        return
    sh = _shader('POLYLINE_UNIFORM_COLOR')
    if sh is None:
        return
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('LESS_EQUAL')
        vp = gpu.state.viewport_get()
        for obj in guides:
            if not obj.visible_get():
                continue
            batch = _guide_batch(obj, sh)
            sh.bind()
            sh.uniform_float("viewportSize", (vp[2], vp[3]))
            sh.uniform_float("lineWidth", 2.0)
            sh.uniform_float("color", GUIDE_COLOR)
            batch.draw(sh)
    except ReferenceError:
        pass
    finally:
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def register_overlay():
    global _guide_handle
    if _guide_handle is None and not bpy.app.background:
        _guide_handle = bpy.types.SpaceView3D.draw_handler_add(_draw_guides, (), 'WINDOW',
                                                               'POST_VIEW')


def unregister_overlay():
    global _guide_handle
    if _guide_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_guide_handle, 'WINDOW')
        _guide_handle = None
    _guide_batches.clear()
