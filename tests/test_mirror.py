import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import sys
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
scenes.clear_scene()
ref = scenes.car_front()
ret = api.setup(ref)
s = bpy.context.scene.retopodash
# stroke crossing the mirror plane from -0.3 to +0.5
pts = scenes.ray_points(ref, [-0.3 + i * 0.04 for i in range(21)], [0.04] * 21)
r = api.strip(ret, pts, width=s.edge_length)
xs = [v.co.x for v in ret.data.vertices]
check(min(xs) >= 0.0, "crossing stroke trimmed to working side (min x %.4f)" % min(xs))
check(sum(1 for x in xs if x == 0.0) == 2, "trimmed end sits on the plane")
check(r["faces"] >= 10, "strip faces %d" % r["faces"])
# select ALL open edges (including the seam on the plane) and extrude: seam must be skipped
bm = bmesh.new(); bm.from_mesh(ret.data); bm.edges.index_update()
allopen = [e.index for e in bm.edges if is_open_edge(e)]
seam = [e.index for e in bm.edges if is_open_edge(e) and all(abs(v.co.x) < 1e-9 for v in e.verts)]
bm.free()
check(len(seam) == 1, "one seam edge on the plane")
r = api.extrude(ret, allopen, rows=1)
rep = api.check(ret)
xs = [v.co.x for v in ret.data.vertices]
check(min(xs) >= 0.0 and rep["CROSSED"] == 0, "no geometry pushed across the plane")
check(rep["ngons"] == 0 and rep["FLIPPED"] == 0 and rep["NONMANIFOLD"] == 0, "clean after extruding everything: %s" % {k: rep[k] for k in ("ngons","FLIPPED","NONMANIFOLD","STRETCHED")})
# stroke entirely on the mirrored side must be refused
pts = scenes.ray_points(ref, [-0.6 + i * 0.04 for i in range(6)], [0.0] * 6)
try:
    api.strip(ret, pts, width=s.edge_length)
    check(False, "mirrored-side stroke refused")
except api.OpError as exc:
    check(True, "mirrored-side stroke refused: %s" % exc)
# centre line wire chain along the plane, extruded sideways (allowed)
ys = [-0.3 + i * 0.05 for i in range(12)]
top = scenes.top_points(ref, [0.0] * 12, ys)
api.strip(ret, top, width=0.0)
bm = bmesh.new(); bm.from_mesh(ret.data); bm.edges.index_update()
wire = [e.index for e in bm.edges if not e.link_faces and all(abs(v.co.x) < 1e-9 for v in e.verts)]
bm.free()
check(len(wire) >= 8, "centre wire chain (%d edges)" % len(wire))
r = api.extrude(ret, wire, rows=2, toward=(0.3, 0.0, 0.3))
xs = [v.co.x for v in ret.data.vertices]
check(r["faces"] >= 16 and min(xs) >= 0.0, "centre chain extruded to the +X side (%d faces)" % r["faces"])
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
