"""Run every operator through bpy.ops (non-interactive paths) on the helmet scan and Suzanne."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import math
import os
import sys
import time
import traceback

import bpy
import bmesh
from mathutils import Vector

import scenes
import retopodash
from retopodash import api
from retopodash.core.bm_utils import is_open_edge

import tempfile
OUT = tempfile.mkdtemp(prefix="retopodash_tests_")
os.makedirs(OUT, exist_ok=True)
failures = []


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        failures.append(msg)


def op(name, **kw):
    fn = getattr(bpy.ops.retopodash, name)
    try:
        r = fn('EXEC_DEFAULT', **kw)
    except Exception as exc:  # noqa
        print("EXC in", name, exc)
        traceback.print_exc()
        failures.append("exception " + name)
        return None
    return r


def edit_bm(obj):
    return bmesh.from_edit_mesh(obj.data)


def select_open_where(obj, pred):
    bm = edit_bm(obj)
    for e in bm.edges:
        e.select_set(False)
    for v in bm.verts:
        v.select_set(False)
    mw = obj.matrix_world
    n = 0
    for e in bm.edges:
        if is_open_edge(e) and all(pred(mw @ v.co) for v in e.verts) \
                and not all(abs(v.co.x) < 1e-7 for v in e.verts):
            e.select_set(True)
            n += 1
    bm.select_flush_mode()
    bmesh.update_edit_mesh(obj.data)
    return n


retopodash.register()
version = bpy.app.version_string
print("Blender", version)

# ------------------------------------------------------------------ helmet scan workflow
scenes.clear_scene()
t = time.time()
scan = scenes.noisy_scan()
print("scan tris", len(scan.data.polygons), "built in %.1fs" % (time.time() - t))
# imported at millimetre scale like the video (scanner exports mm)
scan.data.transform(__import__("mathutils").Matrix.Scale(1000.0, 4))
scan.location = (35.0, -10.0, 50.0)
bpy.context.view_layer.objects.active = scan
scan.select_set(True)
check(op("set_reference") == {'FINISHED'}, "set_reference")
check(op("prepare_reference", units='MM', centre=True, floor=True, smooth=True) == {'FINISHED'},
      "prepare_reference")
d = scan.dimensions
check(abs(d.x - 0.2) < 0.01 and abs(d.y - 0.26) < 0.01, "scan scaled to metres (%.3f x %.3f)" % (d.x, d.y))
lo = min((scan.matrix_world @ v.co).z for v in scan.data.vertices)
check(abs(lo) < 1e-5, "sits on the floor (%.2g)" % lo)
s = bpy.context.scene.retopodash
s.noisy_reference = True
check(op("setup", axis='X', symmetry_origin='WORLD', wrap='TARGET_PROJECT') == {'FINISHED'}, "setup operator")
ret = bpy.context.active_object
check(ret.mode == 'EDIT' and ret.name.endswith("_retopo"), "retopo in edit mode")
ts = bpy.context.scene.tool_settings
check(ts.use_snap and 'FACE_PROJECT' in ts.snap_elements and not ts.use_snap_self, "snapping configured")
print("edge length", s.edge_length, "tolerance", s.check_tolerance)

# annotation strokes: one along the top centre line from front to back, starting on the plane
data = getattr(bpy.context.scene, "annotation", None)
if hasattr(bpy.data, "annotations"):
    data = bpy.data.annotations.new("Annotations")
    bpy.context.scene.annotation = data
else:
    data = bpy.data.grease_pencils.new("Annotations")
    bpy.context.scene.grease_pencil = data
layer = data.layers.new("Note")
frame = layer.frames.new(1)
ys = [-0.11 + i * 0.01 for i in range(23)]
pts = scenes.top_points(scan, [0.012] * len(ys), ys)
if hasattr(frame.strokes, "new"):
    stroke = frame.strokes.new()
    stroke.points.add(len(pts))
    for p, q in zip(stroke.points, pts):
        p.co = q + Vector((0, 0, 0.002))
    check(op("strips_from_annotations", width=0.012, cross=1, clear=True) == {'FINISHED'},
          "strokes to strips")
    remaining = sum(len(f.strokes) for f in layer.frames)
    check(remaining == 0, "strokes cleared")
else:
    print("SKIP annotation creation not scriptable in", version)
    bpy.ops.object.mode_set(mode='OBJECT')
    api.strip(ret, [q + Vector((0, 0, 0.002)) for q in pts], width=0.012)
    bpy.ops.object.mode_set(mode='EDIT')
nf = len(ret.data.polygons)
bm = edit_bm(ret)
nf = len(bm.faces)
print("strip faces", nf)
check(nf >= 15, "annotation strip made faces (%d)" % nf)

# extrude outward (+x side) 4 rows, non-interactive
n = select_open_where(ret, lambda p: p.x > 0.009)
check(n >= 10, "selected outer edge row (%d)" % n)
r = op("surface_extrude", rows=4, interactive=False)
check(r == {'FINISHED'}, "surface_extrude operator")
bm = edit_bm(ret)
print("faces after extrude", len(bm.faces))
check(len(bm.faces) >= nf + 4 * n, "rows added")
# grid fill of a hole: make a ring then fill (draw closed outline on the side)
ang = [i * 2 * math.pi / 36 for i in range(36)]
origins = [(5.0, 0.0 + 0.035 * math.cos(a), 0.05 + 0.025 * math.sin(a)) for a in ang]
side = scenes.ray_points_generic(scan, origins, (-1, 0, 0))
inv = ret.matrix_world.inverted()
bpy.ops.object.mode_set(mode='OBJECT')
api.strip(ret, side, width=0.0, spacing=0.01)
bpy.ops.object.mode_set(mode='EDIT')
loops = api.open_loops(ret)
closed = [l for l in loops if l["closed"] and l["loose"]]
check(len(closed) == 1, "one closed outline (%d loops total)" % len([l for l in loops if l["closed"]]))
# filling the outer border of the existing patch must be refused
outer = [l for l in loops if l["closed"] and not l["loose"]]
if outer:
    api.select(ret, edges=outer[0]["edge_indices"])
    try:
        bpy.ops.retopodash.fill('EXEC_DEFAULT')
        failures.append("outer border fill was not refused")
        print("FAIL outer border fill was not refused")
    except RuntimeError as exc:
        print("PASS outer border refused:", str(exc)[:80])
api.select(ret, edges=closed[0]["edge_indices"])
check(op("fill", relax_iterations=10) == {'FINISHED'}, "fill operator")
check(op("relax", iterations=4) == {'FINISHED'}, "relax operator")
bm = edit_bm(ret)
for e in bm.edges:
    e.select_set(False)
bm.select_flush_mode()
check(op("project") == {'FINISHED'}, "project operator")
check(op("centre_line") == {'FINISHED'}, "centre line operator")
check(op("orient_normals") == {'FINISHED'}, "orient normals operator")
check(op("check") == {'FINISHED'}, "check operator")
from retopodash.ops_check import REPORTS
rep = REPORTS[ret.name]["counts"]
print("helmet report", rep)
check(rep["ngons"] == 0 and rep["FLIPPED"] == 0 and rep["NONMANIFOLD"] == 0, "helmet topology clean")
check(rep["max_deviation"] < s.check_tolerance, "helmet on surface (max %.2g)" % rep["max_deviation"])
for cat in ("STRETCHED", "POLES", "TRIS"):
    check(op("select_issues", category=cat) == {'FINISHED'}, "select_issues " + cat)
check(op("subdivision_preview") == {'FINISHED'}, "subdivision preview")
names = [m.type for m in ret.modifiers]
check(names.index('SUBSURF') < names.index('SHRINKWRAP'), "subsurf above shrinkwrap: %s" % names)
check(op("feature_lines", angle=math.radians(20), smoothing=4, min_length=0.05) == {'FINISHED'},
      "feature lines on noisy scan")
g = bpy.data.objects.get(scan.name + "_guides")
print("helmet guide edges", len(g.data.edges) if g else None)
bpy.ops.object.mode_set(mode='OBJECT')
check(op("export_dxf", filepath=OUT + "/helmet.dxf", units='MM', mode='POLYLINES') == {'FINISHED'},
      "export dxf operator")
check(op("thicken", thickness=0.0005, direction='INWARD') == {'FINISHED'}, "thicken")
check(op("finalise", backup=True, mirror=True) == {'FINISHED'}, "finalise")
check(not any(m.type == 'MIRROR' for m in ret.modifiers), "mirror applied")
check(bpy.data.objects.get(ret.name + "_editable") is not None, "backup kept")
xs = [v.co.x for v in ret.data.vertices]
check(min(xs) < -0.01 and max(xs) > 0.01, "both halves present after finalise")
check(op("lock_reference") == {'FINISHED'} and scan.hide_select, "lock reference")
check(op("snapping", enable=False) == {'FINISHED'} and not ts.use_snap, "snapping off")

# ------------------------------------------------------------------ Suzanne (downloaded model)
scenes.clear_scene()
monkey = scenes.downloaded_model(2)
print("monkey tris", len(monkey.data.polygons))
bpy.context.view_layer.objects.active = monkey
monkey.select_set(True)
check(op("setup", axis='X', symmetry_origin='REFERENCE', wrap='PROJECT') == {'FINISHED'}, "setup on monkey")
ret = bpy.context.active_object
bpy.ops.object.mode_set(mode='OBJECT')
g = api.feature_lines(monkey, angle_deg=30, smoothing=1, min_length=0.05)
print("monkey guides", len(g.data.edges))
# trace the brow ridge / eye socket rim near the left eye
eye = scenes.ray_points(monkey, [0.35], [0.25])[0]
tr = api.trace_guide(ret, eye, width=0.0)
print("trace", tr)
check(sum(t["verts"] for t in tr) >= 6, "trace on monkey")
rep = api.check(ret)
check(rep["CROSSED"] == 0, "trace stays on its side of the mirror")

print("FAILURES:", failures)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if failures else 0)
