"""auto_quads (QuadriFlow) + fit, and extract_region max_turn."""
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
bm = bmesh.new(); vs = {}
n = 80
for i in range(n + 1):
    for j in range(n + 1):
        x, y = -0.4 + 0.8 * i / n, -0.3 + 0.6 * j / n
        vs[i, j] = bm.verts.new((x, y, 0.25 * math.cos(2 * x) * math.cos(2 * y)))
for i in range(n):
    for j in range(n):
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
bmesh.ops.triangulate(bm, faces=bm.faces[:])
me = bpy.data.meshes.new("dome"); bm.to_mesh(me); bm.free()
ref = bpy.data.objects.new("dome", me); bpy.context.scene.collection.objects.link(ref)
for axis in ('NONE', 'X'):
    ret = api.auto_quads(ref, edge_length=0.05, axis=axis)
    c = api.check(ret)
    print(axis, {k: c[k] for k in ("faces", "quads", "TRIS", "NGONS", "FLIPPED", "POLES_BAD")})
    check(c["faces"] > 50 and c["quads"] == c["faces"], "%s: all quads (%d)" % (axis, c["faces"]))
    check(c["FLIPPED"] == 0, "%s: none flipped" % axis)
    if axis == 'X':
        xs = [v.co.x for v in ret.data.vertices]
        check(min(xs) > -1e-5, "X: only the positive half (%.4f)" % min(xs))
        check(sum(1 for x in xs if abs(x) < 1e-6) >= 4, "X: centre verts on the plane")
    api.fit_subdivision(ret, levels=2, iterations=30)
    d = api.deviation(ret, reference=ref)
    print(axis, d)
    check(d["to_ref"]["mean"] < 0.002, "%s: fitted mean gap under 2 mm" % axis)
# max_turn keeps a folded return out
bm = bmesh.new(); vs = {}
for i in range(81):
    for j in range(41):
        x = -0.4 + 0.01 * i
        y = 0.01 * j
        if x <= 0.3:
            co = (x, y, 0.0)
        else:  # bends down 90 degrees over a 3 cm radius then continues
            t = min((x - 0.3) / 0.047, 1.0) * math.pi / 2
            extra = max(0.0, x - 0.347)
            co = (0.3 + 0.03 * math.sin(t), y, -0.03 * (1 - math.cos(t)) - extra)
        vs[i, j] = bm.verts.new(co)
for i in range(80):
    for j in range(40):
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
bmesh.ops.triangulate(bm, faces=bm.faces[:])
me = bpy.data.meshes.new("fold"); bm.to_mesh(me); bm.free()
fold = bpy.data.objects.new("fold", me); bpy.context.scene.collection.objects.link(fold)
r1 = api.extract_region(fold, (0.0, 0.2, 0.0), gap_width=0.02, threshold=0.5)
r2 = api.extract_region(fold, (0.0, 0.2, 0.0), gap_width=0.02, threshold=0.5, max_turn=45)
z1 = min(v.co.z for v in r1.data.vertices); z2 = min(v.co.z for v in r2.data.vertices)
check(z1 < -0.06, "without max_turn the return is included (%.3f)" % z1)
check(z2 > -0.03, "max_turn stops before the return (%.3f)" % z2)
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
