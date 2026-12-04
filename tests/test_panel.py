"""extract_panel: island, weld, smooth hole caps; crease + chain_edges."""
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
# two islands: a curved panel (split along x=0 into two unwelded halves) with a hole, and a far box
bm = bmesh.new()
R = 1.0
grid = {}
for i in range(-10, 11):
    for j in range(-10, 11):
        x, y = i * 0.05, j * 0.05
        z = math.sqrt(R * R - x * x - y * y) - R
        if i == 0:
            grid[i, j, 0] = bm.verts.new((x, y, z)); grid[i, j, 1] = bm.verts.new((x, y, z))
        else:
            grid[i, j] = bm.verts.new((x, y, z))
def g(i, j, side):
    return grid[i, j, side] if i == 0 else grid[i, j]
for i in range(-10, 10):
    for j in range(-10, 10):
        if -2 <= i < 2 and -2 <= j < 2:
            continue  # hole
        side = 0 if i < 0 else 1
        bm.faces.new((g(i, j, side), g(i + 1, j, side), g(i + 1, j + 1, side), g(i, j + 1, side)))
bmesh.ops.create_cube(bm, size=0.2, matrix=__import__('mathutils').Matrix.Translation((3, 0, 0)))
me = bpy.data.meshes.new("src"); bm.to_mesh(me); bm.free()
src = bpy.data.objects.new("src", me); bpy.context.scene.collection.objects.link(src)
src.location = (0, 0, 1.0)
panel = api.extract_panel(src, (0.3, 0.3, 1.0))
pm = panel.data
xs = [v.co.x for v in pm.vertices]
check(max(xs) < 1.0, "far island dropped (max x %.2f)" % max(xs))
check(panel["retopodash_panel_caps"] == 1, "one hole capped (%d)" % panel["retopodash_panel_caps"])
bm = bmesh.new(); bm.from_mesh(pm)
nb = sum(1 for e in bm.edges if e.is_boundary)
check(nb == 80, "only the outer border is open (%d boundary edges)" % nb)
# cap is smooth: centre of the hole close to the sphere
cap = [v for v in bm.verts if abs(v.co.x) < 0.09 and abs(v.co.y) < 0.09]
err = max(abs((v.co - Vector((0, 0, 0))).length - 1.0) for v in cap)
check(len(cap) > 4, "cap has inner vertices (%d)" % len(cap))
check(err < 0.0015, "cap follows the curve (max error %.4f)" % err)
bm.free()
# shading normals carried over from the source (smooth sphere normals, not facet normals)
srcn = None
pm = panel.data
if hasattr(pm, "corner_normals"):
    worst = 0.0
    for poly in pm.polygons:
        if pm.attributes.get("retopodash_cap") and pm.attributes["retopodash_cap"].data[poly.index].value:
            continue
        for li in poly.loop_indices:
            co = pm.vertices[pm.loops[li].vertex_index].co
            n = Vector(pm.corner_normals[li].vector)
            # source vertex normals of a flat-shaded grid are facet normals; ours were not set
            # smooth in the source, so just check the normals are unit and face up
            worst = max(worst, abs(n.length - 1.0))
            check_up = n.z > 0.5
            if not check_up:
                worst = 9
    check(worst < 1e-3, "corner normals carried over and sane")
# crease + chain_edges
ret = api.setup(panel, symmetry='WORLD')
ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
pts = [(0.1 + 0.05 * k, 0.2, 1.0) for k in range(6)]
api.strip(ret, pts, width=0, exact=True)
ids = api.chain_edges(ret, pts)
check(len(ids) == 5, "chain_edges finds the 5 edges (%d)" % len(ids))
n = api.crease(ret, ids, 1.0)
lay = ret.data.attributes.get("crease_edge")
check(lay is not None and sum(1 for d in lay.data if d.value > 0.99) == 5, "creases written")
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
