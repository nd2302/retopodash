"""Corner hints for fill, and forced segment counts for strip."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import sys
import bpy
from retopodash import api
import retopodash
from retopodash.core.bm_utils import OpError

retopodash.register()
fails = []
def check(c, m):
    print(("PASS " if c else "FAIL ") + m)
    if not c:
        fails.append(m)

bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_grid_add(x_subdivisions=40, y_subdivisions=40, size=2.0, location=(0, 0, 0))
ref = bpy.context.active_object
ret = api.setup(ref, symmetry='WORLD')
mod = next(m for m in ret.modifiers if m.type == 'MIRROR'); mod.show_viewport = False
ret.modifiers.remove(mod)

# rectangle 0.2..0.8 x 0.2..0.5, 12 x 6 segments, as one closed exact loop
pts = []
for i in range(12): pts.append((0.2 + 0.05 * i, 0.2, 0))
for j in range(6): pts.append((0.8, 0.2 + 0.05 * j, 0))
for i in range(12): pts.append((0.8 - 0.05 * i, 0.5, 0))
for j in range(6): pts.append((0.2, 0.5 - 0.05 * j, 0))
api.strip(ret, pts, width=0, exact=True, closed=True)
check(len(ret.data.vertices) == 36, "closed loop has 36 verts (%d)" % len(ret.data.vertices))
edges = [e.index for e in ret.data.edges]
r = api.fill(ret, edges, corners=[(0.2, 0.2, 0), (0.8, 0.2, 0), (0.8, 0.5, 0), (0.2, 0.5, 0)])
info = r["info"][0]
check(info.get("corners") == "hint", "hint used")
check(sorted(info["grid"]) == [6, 12], "grid 12 x 6 (%s)" % (info["grid"],))
c = api.check(ret)
check(c["faces"] == 72 and c["quads"] == 72, "72 quads (%d)" % c["faces"])

# mismatched hints raise
for o in list(bpy.data.objects):
    if o is not ref: bpy.data.objects.remove(o)
ret = api.setup(ref, symmetry='WORLD')
ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
api.strip(ret, pts, width=0, exact=True, closed=True)
try:
    api.fill(ret, [e.index for e in ret.data.edges],
             corners=[(0.2, 0.2, 0), (0.6, 0.2, 0), (0.8, 0.5, 0), (0.2, 0.5, 0)])
    check(False, "mismatched hints raise")
except OpError as exc:
    check("opposite sides" in str(exc), "mismatched hints raise: %s" % exc)

# hints far from the loop fall back to automatic corners
for o in list(bpy.data.objects):
    if o is not ref: bpy.data.objects.remove(o)
ret = api.setup(ref, symmetry='WORLD')
ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
api.strip(ret, pts, width=0, exact=True, closed=True)
r = api.fill(ret, [e.index for e in ret.data.edges],
             corners=[(-0.9, -0.9, 0), (-0.8, -0.9, 0), (-0.8, -0.8, 0), (-0.9, -0.8, 0)])
check(r["info"][0].get("corners") == "auto", "far hints ignored")

# forced segment count on a stroke
for o in list(bpy.data.objects):
    if o is not ref: bpy.data.objects.remove(o)
ret = api.setup(ref, symmetry='WORLD')
ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
api.strip(ret, [(0.2, -0.5, 0), (0.9, -0.5, 0)], width=0, segments=17)
check(len(ret.data.edges) == 17, "segments=17 gives 17 edges (%d)" % len(ret.data.edges))

print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
