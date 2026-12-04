"""Fit to Subdivision and adaptive fill."""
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
    if not c:
        fails.append(m)

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)

# --- 1. sphere: cage on the surface shrinks when subdivided; fit brings it back
reset()
bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0)
ref = bpy.context.active_object
ret = api.setup(ref, symmetry='WORLD')
# a quad cage: subdivided cube projected onto the sphere, positive X half only
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1.0)
bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=3, use_grid_fill=True)
for v in bm.verts:
    v.co = v.co.normalized()
bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0),
                       plane_no=(1, 0, 0), clear_inner=True)
bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
bm.to_mesh(ret.data); bm.free()
for m in list(ret.modifiers):
    if m.type == 'SHRINKWRAP':
        ret.modifiers.remove(m)
d0 = api.deviation(ret, levels=2)
print("unfitted", d0)
rep = api.fit_subdivision(ret, levels=2, iterations=25)
print("fit", rep)
d1 = api.deviation(ret)
print("fitted", d1)
check(d0["to_ref"]["mean"] > 0.01, "unfitted subdivided cage shrinks (%.4f)" % d0["to_ref"]["mean"])
check(d1["to_ref"]["mean"] < d0["to_ref"]["mean"] * 0.15, "fit reduces mean gap (%.4f -> %.4f)" % (d0["to_ref"]["mean"], d1["to_ref"]["mean"]))
check(d1["to_ref"]["max"] < 0.01, "fitted max gap under 1 cm (%.4f)" % d1["to_ref"]["max"])
check(not any(m.type == 'SHRINKWRAP' for m in ret.modifiers), "shrinkwrap removed")
check(any(m.type == 'SUBSURF' for m in ret.modifiers), "subsurf added")
check(all(p.use_smooth for p in ret.data.polygons), "smooth shading")
xs = [v.co.x for v in ret.data.vertices]
check(min(xs) >= -1e-6, "cage stays on its half (min x %.6f)" % min(xs))
plane = [v for v in ret.data.vertices if abs(v.co.x) < 1e-5]
check(len(plane) > 5, "centre verts kept on the plane (%d)" % len(plane))

# --- 2. adaptive fill gathers rows at a fold
reset()
bm = bmesh.new()
# an L-shaped bent sheet: flat top (z=0, y<0) folding down at y=0 with a 1 cm radius
prof = []
for k in range(40):
    prof.append((-0.4 + 0.4 * k / 39, 0.0))
for k in range(1, 12):
    a = (math.pi / 2) * k / 11
    prof.append((0.01 * math.sin(a), -0.01 + 0.01 * math.cos(a)))
for k in range(1, 40):
    prof.append((0.01, -0.01 - 0.3 * k / 39))
rows = []
for xi in range(21):
    x = -0.5 + xi * 0.05
    rows.append([bm.verts.new((x, y, z)) for y, z in prof])
for i in range(20):
    for j in range(len(prof) - 1):
        bm.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1]))
me = bpy.data.meshes.new("fold"); bm.to_mesh(me); bm.free()
ref = bpy.data.objects.new("fold", me); bpy.context.scene.collection.objects.link(ref)
for adapt in (0.0, 1.0, 1.5):
    for o in list(bpy.data.objects):
        if o is not ref:
            bpy.data.objects.remove(o)
    ret = api.setup(ref, symmetry='WORLD')
    ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
    # loop: x from -0.3..0.3 (12 segs), profile path from y=-0.3 to z=-0.25 (14 segs)
    path = [Vector((0, y, z)) for y, z in prof if not (y < -0.3) and not (z < -0.26)]
    def along(x):
        return [Vector((x, p.y, p.z)) for p in path]
    def rs(pts, n):
        from retopodash.core import geom
        return [tuple(p) for p in geom.resample(pts, n + 1)]
    left = rs(along(-0.3), 14); right = rs(along(0.3), 14)
    top = [(-0.3 + 0.05 * i, left[0][1], left[0][2]) for i in range(13)]
    bot = [(-0.3 + 0.05 * i, left[-1][1], left[-1][2]) for i in range(13)]
    loop = top + right[1:] + list(reversed(bot))[1:] + list(reversed(left))[1:-1]
    api.strip(ret, loop, width=0, exact=True, closed=True)
    r = api.fill(ret, [e.index for e in ret.data.edges],
                 corners=[top[0], top[-1], bot[-1], bot[0]], adapt=adapt)
    # distance from the middle column's vertices to the fold line (y=0.0,z=-0.003 approx)
    mid = [v.co for v in ret.data.vertices if abs(v.co.x) < 1e-4]
    dists = sorted(((c - Vector((0, 0.007, -0.007))).length for c in mid))
    near = sum(1 for d in dists if d < 0.03)
    print("adapt", adapt, "verts within 3 cm of fold:", near, r["info"], [round(d,3) for d in dists[:6]])
    if adapt == 0.0:
        near0 = near
    else:
        check(near > near0, "adapt gathers rows at the fold (%d > %d)" % (near, near0))
    c = api.check(ret)
    check(c["FLIPPED"] == 0 and c["CROSSED"] == 0, "adapt %.1f: no flipped or crossed faces" % adapt)
# --- 3. a concave border corner keeps its point
reset()
def lshape(n=8, size=1.0):
    bm = bmesh.new(); vs = {}
    h = size / n
    for i in range(n + 1):
        for j in range(n + 1):
            if i > n // 2 and j > n // 2:
                continue
            vs[i, j] = bm.verts.new((i * h, j * h, 0.0))
    for i in range(n):
        for j in range(n):
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            if all(k in vs for k in q) and not (i >= n // 2 and j >= n // 2):
                bm.faces.new([vs[k] for k in q])
    return bm
bm = lshape(32); me = bpy.data.meshes.new("Lref"); bm.to_mesh(me); bm.free()
ref = bpy.data.objects.new("Lref", me); bpy.context.scene.collection.objects.link(ref)
ret = api.setup(ref, symmetry='WORLD')
for m in list(ret.modifiers):
    if m.type == 'MIRROR':
        ret.modifiers.remove(m)
bm = lshape(4); bm.to_mesh(ret.data); bm.free()
rep = api.fit_subdivision(ret, levels=2, iterations=20)
check(rep["corners"] >= 1, "border corners creased (%d)" % rep["corners"])
dg = bpy.context.evaluated_depsgraph_get(); ev = ret.evaluated_get(dg); me = ev.to_mesh()
best = min((v.co - Vector((0.5, 0.5, 0))).length for v in me.vertices)
ev.to_mesh_clear()
check(best < 1e-4, "inner corner stays pointed after subdivision (%.5f)" % best)
# --- 3b. a recessed, holed area is bridged, not followed
reset()
bm = bmesh.new(); vs = {}
n = 40
for i in range(n + 1):
    for j in range(n + 1):
        x, y = -0.5 + i / n, -0.5 + j / n
        r = math.hypot(x, y)
        z = -0.02 if r < 0.1 else 0.0   # 2 cm deep round recess
        vs[i, j] = bm.verts.new((x, y, z))
for i in range(n):
    for j in range(n):
        cx, cy = -0.5 + (i + 0.5) / n, -0.5 + (j + 0.5) / n
        if math.hypot(cx, cy) < 0.05:
            continue  # hole in the middle of the recess
        bm.faces.new((vs[i, j], vs[i + 1, j], vs[i + 1, j + 1], vs[i, j + 1]))
me = bpy.data.meshes.new("pit"); bm.to_mesh(me); bm.free()
src = bpy.data.objects.new("pit", me); bpy.context.scene.collection.objects.link(src)
panel = api.extract_panel(src, (0.3, 0.3, 0.0))
check(panel["retopodash_panel_caps"] == 1, "pit hole capped")
def cage_on(ref):
    ret = api.setup(ref, symmetry='WORLD')
    ret.modifiers.remove(next(m for m in ret.modifiers if m.type == 'MIRROR'))
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=12, y_segments=12, size=0.4)
    bm.to_mesh(ret.data); bm.free()
    return ret
res = {}
for margin in (0.0, 0.06):
    ret = cage_on(panel)
    api.fit_subdivision(ret, levels=2, iterations=40, cap_margin=margin)
    dg = bpy.context.evaluated_depsgraph_get(); ev = ret.evaluated_get(dg); m2 = ev.to_mesh()
    res[margin] = min(v.co.z for v in m2.vertices if math.hypot(v.co.x, v.co.y) < 0.03)
    ev.to_mesh_clear()
    bpy.data.objects.remove(ret)
print("pit centre z", res)
check(res[0.06] > -0.004, "recess bridged with a margin (z %.4f)" % res[0.06])
check(res[0.06] > res[0.0] + 0.003, "bridging lifts the surface over the pit (%.4f vs %.4f)" % (res[0.06], res[0.0]))

# --- 4. smooth (PN) surface from the reference's normals
reset()
bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=1.0)
low = bpy.context.active_object
for p in low.data.polygons:
    p.use_smooth = True
from retopodash.core.surface import Surface
dg = bpy.context.evaluated_depsgraph_get()
flat = Surface(low, None, dg, use_cache=False)
pn = Surface(low, None, dg, smooth=True)
import random
random.seed(1)
ef = ep = 0.0
for _ in range(400):
    d = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-0.8, 0.8)))
    if d.length < 1e-3:
        continue
    q = d.normalized() * 1.05
    ef = max(ef, abs(flat.nearest(q)[0].length - 1.0))
    ep = max(ep, abs(pn.nearest(q)[0].length - 1.0))
print("flat err", ef, "pn err", ep)
check(ep < ef * 0.35, "PN surface is much closer to the true sphere (%.4f vs %.4f)" % (ep, ef))
print("FAILURES:", fails)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if fails else 0)
