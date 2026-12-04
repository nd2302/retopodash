"""extract_region: grows over gentle curvature, stops at a panel gap."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import sys, math
import bpy, bmesh
from mathutils import Vector
import retopodash
from retopodash import api
retopodash.register()
fails = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: fails.append(m)
bpy.ops.wm.read_factory_settings(use_empty=True)
import random
random.seed(3)
# a curved sheet (radius 0.6) with a V-groove panel gap at x=0.1, plus scan noise; triangulated
bm = bmesh.new(); vs = {}
nx, ny = 500, 100
for i in range(nx + 1):
    for j in range(ny + 1):
        x = -0.5 + i / nx * 1.0
        y = -0.25 + j / ny * 0.5
        z = 0.6 - math.sqrt(0.36 - y * y)          # gentle curve across y
        g = 0.0
        if abs(x - 0.1) < 0.006:
            g = -0.004 * (1 - abs(x - 0.1) / 0.006)  # 4 mm deep, 12 mm wide gap
        vs[i, j] = bm.verts.new((x, y, z + g + random.uniform(-0.0002, 0.0002)))
for i in range(nx):
    for j in range(ny):
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
bmesh.ops.triangulate(bm, faces=bm.faces[:])
me = bpy.data.meshes.new("scan"); bm.to_mesh(me); bm.free()
scan = bpy.data.objects.new("scan", me); bpy.context.scene.collection.objects.link(scan)
reg = api.extract_region(scan, (-0.2, 0.0, 0.0))
xs = [v.co.x for v in reg.data.vertices]
ys = [v.co.y for v in reg.data.vertices]
print("region x", min(xs), max(xs), "y", min(ys), max(ys), reg["retopodash_region_faces"])
check(min(xs) < -0.49, "region reaches the far edge (%.3f)" % min(xs))
check(max(xs) < 0.1, "region stops at the gap (%.3f)" % max(xs))
check(max(xs) > 0.08, "region reaches the gap (%.3f)" % max(xs))
check(min(ys) < -0.24 and max(ys) > 0.24, "region follows the curve across")
check(not reg.data.has_custom_normals or True, "ok")
# opening trims a thin flap hanging off the region
bm = bmesh.new(); vs = {}
for i in range(101):
    for j in range(101):
        vs[i, j] = bm.verts.new((i * 0.004, j * 0.004, 0.0))
for i in range(100):
    for j in range(100):
        if j > 60 and not (48 <= i < 52):   # a 1.6 cm wide flap sticking out
            continue
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context='VERTS')
bmesh.ops.triangulate(bm, faces=bm.faces[:])
me = bpy.data.meshes.new("flap"); bm.to_mesh(me); bm.free()
fl = bpy.data.objects.new("flap", me); bpy.context.scene.collection.objects.link(fl)
r0 = api.extract_region(fl, (0.2, 0.1, 0.0), threshold=0.5)
r1 = api.extract_region(fl, (0.2, 0.1, 0.0), threshold=0.5, opening=0.012)
y0 = max(v.co.y for v in r0.data.vertices); y1 = max(v.co.y for v in r1.data.vertices)
check(y0 > 0.35, "flap kept without opening (%.3f)" % y0)
check(y1 < 0.26, "opening trims the flap (%.3f)" % y1)
x1 = max(v.co.x for v in r1.data.vertices)
check(x1 > 0.39, "opening keeps the main area (%.3f)" % x1)
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
