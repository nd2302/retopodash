import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import sys, math
import bpy, bmesh
from mathutils import Vector

import scenes, retopodash
from retopodash import api
from retopodash.core.bm_utils import is_open_edge
retopodash.register()
fails = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c: fails.append(m)

def open_where(obj, pred):
    bm = bmesh.new(); bm.from_mesh(obj.data); bm.edges.index_update()
    r = [e.index for e in bm.edges if is_open_edge(e) and all(pred(v.co) for v in e.verts)]
    bm.free(); return r

# --- 1. wrap over a sharp 90 degree crease (box, triangulated, no mirror)
scenes.clear_scene()
me = bpy.data.meshes.new("box"); bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)
bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=20, use_grid_fill=True)
bmesh.ops.triangulate(bm, faces=bm.faces[:]); bm.to_mesh(me); bm.free()
box = bpy.data.objects.new("box", me); bpy.context.scene.collection.objects.link(box)
ret = api.setup(box, axis='NONE')
s = bpy.context.scene.retopodash
pts = scenes.ray_points(box, [-0.3 + i * 0.05 for i in range(13)], [0.3] * 13)
api.strip(ret, pts, width=0.05, spacing=0.05)
up = open_where(ret, lambda c: c.z > 0.3)
r = api.extrude(ret, up, rows=6)
rep = api.check(ret)
dev = max(api.surface(ret).distance(v.co) for v in ret.data.vertices)
zs = [v.co.z for v in ret.data.vertices]; ys = [v.co.y for v in ret.data.vertices]
check(max(zs) > 0.499 and max(ys) > -0.45, "rows wrapped over the crease onto the top (max y %.2f)" % max(ys))
check(rep["FLIPPED"] == 0 and rep["ngons"] == 0 and dev < 1e-5, "no folding at the crease: %s dev %.1g" % ({k: rep[k] for k in ("FLIPPED","STRETCHED","SIZE")}, dev))

# --- 2. zip: extrude a row towards a parallel strip one step away -> welds, gap closed
scenes.clear_scene()
ref = scenes.car_front()
ret = api.setup(ref)
s = bpy.context.scene.retopodash
L = s.edge_length
xs = [0.1 + i * 0.045 for i in range(9)]
a = scenes.ray_points(ref, xs, [0.10] * 9)
b = scenes.ray_points(ref, xs, [0.10 + 2 * L] * 9)
api.strip(ret, a, width=0.0, spacing=L)
api.strip(ret, b, width=0.0, spacing=L)
lower = open_where(ret, lambda c: c.z < 0.11)
r = api.extrude(ret, lower, rows=1, toward=(0.3, -0.5, 0.2), distance=L)
r2 = api.extrude(ret, r["open_edges"], rows=1, distance=L)
rep = api.check(ret)
print("zip merged", r2["merged"], rep["faces"], rep["NONMANIFOLD"], rep["LOOSE"])
check(r2["merged"] >= 8 and rep["LOOSE"] == 0, "second row welded onto the other chain (merged %d, loose %d)" % (r2["merged"], rep["LOOSE"]))
check(rep["NONMANIFOLD"] == 0 and rep["FLIPPED"] == 0, "zip result manifold")

# --- 3. rail: extrude part of a border next to an L corner, end follows the existing edge
scenes.clear_scene()
ref = scenes.car_front()
ret = api.setup(ref)
s = bpy.context.scene.retopodash
xs = [0.1 + i * L for i in range(10)]
api.strip(ret, scenes.ray_points(ref, xs, [0.05] * 10), width=L, spacing=L)
upper = open_where(ret, lambda c: c.z > 0.05)
r = api.extrude(ret, upper, rows=3)
# now extrude the right-hand side column (vertical border) outwards by 3 rows
right = open_where(ret, lambda c: c.x > 0.1 + 9 * L - 0.01)
r = api.extrude(ret, right, rows=2)
rep = api.check(ret)
check(rep["ngons"] == 0 and rep["NONMANIFOLD"] == 0 and rep["FLIPPED"] == 0, "L-shape extrusion clean %s" % {k: rep[k] for k in ("POLES","STRETCHED","SIZE")})
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
