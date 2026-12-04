"""Headless functional test on a car-nose-like reference (body kit workflow)."""
import os
import sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import math
import os
import sys
import time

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


def open_edges_where(obj, pred):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.edges.index_update()
    mw = obj.matrix_world
    idx = [e.index for e in bm.edges if is_open_edge(e)
           and not all(abs(v.co.x) < 1e-6 for v in e.verts)
           and all(pred(mw @ v.co) for v in e.verts)]
    bm.free()
    return idx


def stats(obj, ref):
    surf = api.surface(obj)
    me = obj.data
    dev = max((surf.distance(v.co) for v in me.vertices), default=0.0)
    plane = [v.co.x for v in me.vertices if abs(v.co.x) < 1e-4]
    return dev, plane


retopodash.register()
scenes.clear_scene()
ref = scenes.car_front()
print("reference tris:", len(ref.data.polygons), "dims", tuple(round(d, 3) for d in ref.dimensions))
t0 = time.time()
ret = api.setup(ref)
s = bpy.context.scene.retopodash
print("edge length", s.edge_length)
check(ret.modifiers[0].type == 'MIRROR' and ret.modifiers[-1].type == 'SHRINKWRAP', "modifier stack Mirror..Shrinkwrap")

# 1. strip along the top of the grille opening, starting at the centre line
xs = [i * 0.05 for i in range(0, 13)]
pts = scenes.ray_points(ref, xs, [0.04] * len(xs))
check(len(pts) == len(xs), "ray points on front face")
res = api.strip(ret, pts, width=s.edge_length)
print("strip:", res)
check(res["faces"] > 5, "strip made quads")
dev, plane = stats(ret, ref)
check(dev < 1e-4, "strip on surface (max dev %.2g)" % dev)
check(len(plane) >= 2 and all(x == 0.0 for x in plane), "strip end pinned to mirror plane (%d verts)" % len(plane))

# 2. extrude the upper side 4 rows (up and over onto the bonnet)
zc = sum((ret.matrix_world @ v.co).z for v in ret.data.vertices) / len(ret.data.vertices)
up = open_edges_where(ret, lambda p: p.z > zc + 1e-4)
check(len(up) >= 5, "found upper open edges (%d)" % len(up))
r = api.extrude(ret, up, rows=4)
print("extrude up:", {k: v for k, v in r.items() if k != 'open_edges'})
check(r["faces"] >= 4 * len(up), "extruded 4 rows")
# 3. extrude the lower side 3 rows (down into the grille recess)
low = open_edges_where(ret, lambda p: p.z < zc - 1e-4 and p.y < -0.3)
r2 = api.extrude(ret, low, rows=3)
print("extrude down:", {k: v for k, v in r2.items() if k != 'open_edges'})
dev, plane = stats(ret, ref)
check(dev < 1e-4, "extruded rows on surface (max dev %.2g)" % dev)
check(all(x == 0.0 for x in plane), "centre line exact")
rep = api.check(ret, tolerance=0.001)
print("report:", rep)
check(rep["ngons"] == 0, "no n-gons")
check(rep["FLIPPED"] == 0, "no flipped faces")
check(rep["quad_ratio"] == 1.0, "all quads")
check(rep["CROSSED"] == 0, "nothing on the wrong side of the mirror")
check(rep["NONMANIFOLD"] == 0, "manifold")

# 4. a closed outline (width 0) on the side of the nose, then grid fill
ang = [i * 2 * math.pi / 40 for i in range(40)]
origins = [(5.0, -0.15 + 0.12 * math.cos(a), 0.0 + 0.08 * math.sin(a)) for a in ang]
side_pts = scenes.ray_points_generic(ref, origins, (-1, 0, 0))
check(len(side_pts) == 40, "side outline points")
res = api.strip(ret, side_pts, width=0.0)
print("outline:", res)
check(res["closed"], "outline detected as closed loop")
before = len(ret.data.polygons)
loops = api.open_loops(ret)
closed = [l for l in loops if l["closed"]]
check(len(closed) >= 1, "open_loops finds the closed outline")
f = api.fill(ret, closed[0]["edge_indices"])
print("fill:", f)
check(f["faces"] > 4, "grid fill made faces")
rep = api.check(ret, tolerance=0.001)
check(rep["ngons"] == 0 and rep["FLIPPED"] == 0, "fill: no n-gons, none flipped")
print("report after fill:", rep)

# 5. bridge: two parallel chains on the bonnet, then bridge with auto rows
ys1 = [-0.1 + i * 0.04 for i in range(8)]
c1 = scenes.top_points(ref, [0.55] * 8, ys1)
c2 = scenes.top_points(ref, [0.75] * 8, ys1)
api.strip(ret, c1, width=0.0, spacing=0.04)
api.strip(ret, c2, width=0.0, spacing=0.04)
loops = api.open_loops(ret)
wires = []
bm = bmesh.new()
bm.from_mesh(ret.data)
bm.edges.index_update()
for e in bm.edges:
    if not e.link_faces:
        wires.append(e.index)
bm.free()
check(len(wires) >= 12, "two wire chains (%d edges)" % len(wires))
b = api.bridge(ret, wires, cuts=4)
print("bridge:", b)
check(b["faces"] >= 7 * 5 and not b["uneven"], "bridge rows")
dev, plane = stats(ret, ref)
check(dev < 1e-4, "everything on surface (max dev %.2g)" % dev)

# 6. relax and space keep things on the surface
n = api.relax(ret, iterations=5)
dev, plane = stats(ret, ref)
check(dev < 1e-4, "relax keeps vertices on surface (%d moved, dev %.2g)" % (n, dev))
rep = api.check(ret, tolerance=0.001)
print("final report:", rep)
check(rep["ngons"] == 0 and rep["FLIPPED"] == 0 and rep["NONMANIFOLD"] == 0, "final topology clean")

# 7. guides + trace
g = api.feature_lines(ref, angle_deg=25.0, smoothing=0, min_length=0.05)
print("guide edges:", len(g.data.edges))
check(len(g.data.edges) > 10, "feature lines found")
# trace the grille recess edge near (0.3, -0.45, -0.16)
before_v = len(ret.data.vertices)
tr = api.trace_guide(ret, (0.3, -0.45, -0.16), width=0.0)
print("trace:", tr)
check(len(ret.data.vertices) > before_v, "trace added vertices")

# 8. DXF (read back and audited with ezdxf when it is installed)
try:
    import ezdxf
except ImportError:
    ezdxf = None
    print("ezdxf not installed: checking the DXF files without auditing them")
for mode in ("LINES", "POLYLINES"):
    path = OUT + "/car_%s.dxf" % mode.lower()
    n = api.export_dxf(ret, path, units='MM', mode=mode, modifiers='MIRROR')
    if ezdxf is None:
        text = open(path).read()
        check(n > 0 and text.startswith("0\nSECTION") and text.rstrip().endswith("EOF"),
              "DXF %s written (%d entities)" % (mode, n))
        continue
    doc = ezdxf.readfile(path)
    auditor = doc.audit()
    ents = list(doc.modelspace())
    check(len(ents) == n and len(auditor.errors) == 0,
          "DXF %s: %d entities, %d audit errors" % (mode, len(ents), len(auditor.errors)))
    if mode == "LINES":
        xs = [e.dxf.start.x for e in ents]
        check(min(xs) < -100 and max(xs) > 100, "DXF in millimetres and mirrored (x %.0f..%.0f)" % (min(xs), max(xs)))

print("time %.1fs" % (time.time() - t0))
print("FAILURES:", failures)
# exit straight away: bpy-as-a-module can crash while tearing down
sys.stdout.flush()
os._exit(1 if failures else 0)
