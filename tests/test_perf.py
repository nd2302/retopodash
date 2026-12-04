import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import sys, time, math
import bpy, bmesh
from mathutils import Vector, noise

import scenes, retopodash
from retopodash import api
retopodash.register()
scenes.clear_scene()
t = time.time()
me = bpy.data.meshes.new("dense")
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=1400, v_segments=700, radius=1.0)
for v in bm.verts:
    v.co = Vector((v.co.x * 0.10, v.co.y * 0.13, v.co.z * 0.09))
bmesh.ops.triangulate(bm, faces=bm.faces[:])
bm.to_mesh(me); bm.free()
scan = bpy.data.objects.new("dense", me); bpy.context.scene.collection.objects.link(scan)
print("tris", len(me.polygons), "build %.1fs" % (time.time() - t))
t = time.time(); ret = api.setup(scan); print("setup %.2fs" % (time.time() - t))
s = bpy.context.scene.retopodash
t = time.time(); surf = api.surface(ret); print("BVH (first) %.2fs" % (time.time() - t))
t = time.time(); surf = api.surface(ret); print("BVH (cached) %.4fs" % (time.time() - t))
ys = [-0.11 + i * 0.01 for i in range(23)]
pts = scenes.top_points(scan, [0.012] * 23, ys)
t = time.time(); api.strip(ret, pts, width=0.012); print("strip %.2fs" % (time.time() - t))
bm = bmesh.new(); bm.from_mesh(ret.data); bm.edges.index_update()
from retopodash.core.bm_utils import is_open_edge
idx = [e.index for e in bm.edges if is_open_edge(e) and all(v.co.x > 0.009 for v in e.verts)]
bm.free()
s.noisy_reference = True
t = time.time(); r = api.extrude(ret, idx, rows=6); print("extrude 6 rows %.2fs, faces %d" % (time.time() - t, r["faces"]))
t = time.time(); n = api.relax(ret, iterations=10); print("relax %d verts x10 %.2fs" % (n, time.time() - t))
t = time.time(); c = api.check(ret); print("check %.2fs" % (time.time() - t))
t = time.time(); g = api.feature_lines(scan, angle_deg=20, smoothing=3, min_length=0.05); print("feature lines %.2fs (%d edges)" % (time.time() - t, len(g.data.edges)))
