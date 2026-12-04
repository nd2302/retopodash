"""The sidebar operators for panels: Cut Panel from Model/Scan, Auto Quads, Fit, Measure."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import math
import bpy, bmesh
import retopodash
retopodash.register()
fails = []


def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        fails.append(m)


bpy.ops.wm.read_factory_settings(use_empty=True)
# a model with two panels split by a gap, plus a badge hole in one of them
bm = bmesh.new()
vs = {}
for i in range(61):
    for j in range(41):
        x, y = -0.3 + 0.01 * i, -0.2 + 0.01 * j
        vs[i, j] = bm.verts.new((x, y, 0.15 * math.cos(2 * x) * math.cos(2 * y)))
for i in range(60):
    for j in range(40):
        if i == 30:
            continue  # gap between the panels
        if 10 <= i < 13 and 18 <= j < 21:
            continue  # badge hole
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
me = bpy.data.meshes.new("model")
bm.to_mesh(me)
bm.free()
model = bpy.data.objects.new("model", me)
bpy.context.scene.collection.objects.link(model)
bpy.context.view_layer.objects.active = model
model.select_set(True)
bpy.context.scene.cursor.location = (-0.15, 0.0, 0.14)
check(bpy.ops.retopodash.extract_panel() == {'FINISHED'}, "Cut Panel from Model runs")
ref = bpy.context.scene.retopodash.reference
check(ref is not None and ref is not model, "panel becomes the reference")
xs = [v.co.x for v in ref.data.vertices]
check(max(xs) < 0.0 + 1e-6, "only the panel under the cursor (max x %.3f)" % max(xs))
check(ref.get("retopodash_panel_caps") == 1, "badge hole capped")

bpy.context.view_layer.objects.active = model
model.hide_set(False)
model.select_set(True)
check(bpy.ops.retopodash.extract_region(threshold=0.3) == {'FINISHED'}, "Cut Panel from Scan runs")
ref2 = bpy.context.scene.retopodash.reference
check(ref2 is not None and len(ref2.data.polygons) > 100, "scan region becomes the reference")

check(bpy.ops.retopodash.auto_quads(edge_length=0.03) == {'FINISHED'}, "Auto Quads runs")
ret = bpy.context.active_object
check(ret is not None and all(len(p.vertices) == 4 for p in ret.data.polygons), "cage is all quads")
check(bpy.ops.retopodash.fit_subdivision() == {'FINISHED'}, "Fit to Subdivision runs")
check(bpy.ops.retopodash.measure(subdivided=False) == {'FINISHED'}, "Measure Gap runs")
print("FAILURES:", fails)
sys.stdout.flush()
os._exit(1 if fails else 0)
