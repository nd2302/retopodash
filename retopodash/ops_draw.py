# SPDX-License-Identifier: GPL-3.0-or-later
"""Draw Strip: paint quad strips (or edge chains) straight onto the reference."""

import bmesh
import bpy
from bpy.props import BoolProperty, FloatProperty, IntProperty

from . import common
from .core import mesh_ops
from .core.bm_utils import OpError
from .draw import Preview
from .ops_edit import mouse_ray_local


class RETOPODASH_OT_draw_strip(bpy.types.Operator):
    """Draw on the reference to lay down a strip of quads that follows your stroke. Start or
    end a stroke on an existing open vertex to connect to it; strokes that end where they
    started make a closed ring. Width 0 draws an outline chain you can extrude or fill"""
    bl_idname = "retopodash.draw_strip"
    bl_label = "Draw Strip"
    bl_options = {'REGISTER', 'UNDO'}

    width: FloatProperty(name="Width", default=-1.0, min=-1.0, subtype='DISTANCE', unit='LENGTH',
                         precision=4, options={'SKIP_SAVE'},
                         description="-1 uses the panel setting")
    spacing: FloatProperty(name="Spacing", default=-1.0, min=-1.0, subtype='DISTANCE',
                           unit='LENGTH', precision=4, options={'SKIP_SAVE'},
                           description="Edge length along the stroke (-1 = panel edge length)")
    cross: IntProperty(name="Across", default=0, min=0, max=16, options={'SKIP_SAVE'},
                       description="Quads across (0 = panel setting)")
    single: BoolProperty(name="Single Stroke", default=False, options={'SKIP_SAVE'},
                         description="Leave the tool after one stroke")

    @classmethod
    def poll(cls, context):
        return common.edit_mesh_poll(context) and context.area is not None \
            and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        obj = context.active_object
        s = common.settings(context)
        try:
            self._surf = common.get_surface(context, obj)
        except OpError as exc:
            return common.report_error(self, exc)
        self._obj = obj
        self._w = s.strip_width if self.width < 0.0 else self.width
        self._step = s.edge_length if self.spacing <= 0.0 else self.spacing
        self._cross = s.strip_cross if self.cross <= 0 else self.cross
        self._drawing = False
        self._stroke = []
        self._last_px = None
        self._strokes_done = 0
        self._preview = Preview()
        self._preview.width = 3.0
        self._preview.start()
        context.window_manager.modal_handler_add(self)
        self._header(context)
        return {'RUNNING_MODAL'}

    def _header(self, context):
        mode = "outline chain" if self._w <= 0.0 else "width %.4g, %d across" % (self._w, self._cross)
        context.area.header_text_set(
            "Draw Strip  [%s, spacing %.4g]  LMB drag: draw  Ctrl+Wheel: width  Shift+Wheel: "
            "across  Alt+Wheel: spacing  W: outline/strip  RMB/Esc/Enter: done"
            % (mode, self._step))

    def _sample(self, context, event):
        px = (event.mouse_x, event.mouse_y)
        if self._last_px is not None:
            dx = px[0] - self._last_px[0]
            dy = px[1] - self._last_px[1]
            if dx * dx + dy * dy < 16:
                return
        o, d = mouse_ray_local(context, event, self._obj)
        if o is None:
            return
        hit = self._surf.ray(o, d)
        if hit is None:
            return
        self._last_px = px
        self._stroke.append(hit[0])
        mw = self._obj.matrix_world
        pts = [mw @ p for p in self._stroke]
        self._preview.lines = list(zip(pts[:-1], pts[1:]))
        self._preview.points = [pts[0]]

    def _commit(self, context):
        pts = self._stroke
        self._stroke = []
        self._last_px = None
        self._preview.clear()
        if len(pts) < 2:
            return
        obj = self._obj
        bm = bmesh.from_edit_mesh(obj.data)
        try:
            mirror = common.get_mirror(obj, bm, self._surf, sample_points=pts)
            mesh_ops.build_strip(bm, self._surf, pts, self._w, spacing=self._step,
                                 cross=self._cross, mirror=mirror)
        except OpError as exc:
            self.report({'WARNING'}, str(exc))
            return
        bm.normal_update()
        bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
        self._strokes_done += 1
        try:
            bpy.ops.ed.undo_push(message="Draw Strip")
        except RuntimeError:
            pass

    def _finish(self, context):
        self._preview.stop()
        if context.area:
            context.area.header_text_set(None)
            context.area.tag_redraw()
        return {'FINISHED'} if self._strokes_done else {'CANCELLED'}

    def modal(self, context, event):
        if context.area:
            context.area.tag_redraw()
        et, ev = event.type, event.value
        if et == 'LEFTMOUSE':
            if ev == 'PRESS':
                self._drawing = True
                self._stroke = []
                self._last_px = None
                self._sample(context, event)
            elif ev == 'RELEASE' and self._drawing:
                self._drawing = False
                self._commit(context)
                if self.single and self._strokes_done:
                    return self._finish(context)
            return {'RUNNING_MODAL'}
        if et in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
            if self._drawing:
                self._sample(context, event)
            return {'RUNNING_MODAL'}
        if et in {'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} and (event.ctrl or event.shift or event.alt):
            up = et == 'WHEELUPMOUSE'
            if event.ctrl:
                base = self._w if self._w > 0.0 else self._step
                self._w = base * (1.15 if up else 1 / 1.15)
            elif event.shift:
                self._cross = max(1, self._cross + (1 if up else -1))
            else:
                self._step *= (1.15 if up else 1 / 1.15)
            self._header(context)
            return {'RUNNING_MODAL'}
        if et == 'W' and ev == 'PRESS':
            s = common.settings(context)
            self._w = 0.0 if self._w > 0.0 else (s.strip_width or self._step)
            self._header(context)
            return {'RUNNING_MODAL'}
        if et in {'RIGHTMOUSE', 'ESC', 'RET', 'NUMPAD_ENTER'} and ev == 'PRESS':
            if self._drawing:
                self._drawing = False
                self._stroke = []
                self._preview.clear()
                return {'RUNNING_MODAL'}
            # remember the last used settings for next time
            s = common.settings(context)
            s.strip_width = self._w
            s.strip_cross = self._cross
            return self._finish(context)
        if et in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN',
                  'TRACKPADZOOM', 'NDOF_MOTION'} or et.startswith('NUMPAD') or et.startswith('NDOF'):
            return {'PASS_THROUGH'}
        return {'RUNNING_MODAL'}


classes = (RETOPODASH_OT_draw_strip,)
