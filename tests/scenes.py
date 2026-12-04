"""Synthetic references for headless tests."""
import math
import random

import bpy
import bmesh
from mathutils import Vector, noise


def clear_scene():
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    for m in list(bpy.data.meshes):
        bpy.data.meshes.remove(m)


def _triangulate(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces[:], quad_method='BEAUTY', ngon_method='BEAUTY')
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def downloaded_model(levels=2):
    """Suzanne, subdivided and triangulated: symmetric in X with creases (eyes, brows)."""
    me = bpy.data.meshes.new("Suzanne_ref")
    bm = bmesh.new()
    bmesh.ops.create_monkey(bm)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Suzanne_ref", me)
    bpy.context.scene.collection.objects.link(obj)
    mod = obj.modifiers.new("sub", 'SUBSURF')
    mod.levels = levels
    dg = bpy.context.evaluated_depsgraph_get()
    new_me = bpy.data.meshes.new_from_object(obj.evaluated_get(dg))
    obj.modifiers.clear()
    obj.data = new_me
    _triangulate(obj)
    return obj


def car_front():
    """A car-nose-like panel: rounded box, symmetric in X, open at the back, with a recessed
    grille. About 1.8 x 1.0 x 0.6 m."""
    me = bpy.data.meshes.new("CarFront_ref")
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2.0)
    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=28, use_grid_fill=True)
    for v in bm.verts:
        p = v.co.copy()
        v.co = p.lerp(p.normalized() * 1.25, 0.35)          # rounded box
    for v in bm.verts:
        x, y, z = v.co
        z = z * 0.3 - 0.10 * (0.5 - y * 0.5) * max(z, 0.0)  # bonnet slopes down to the nose
        v.co = Vector((x * 0.9, y * 0.5, z))
    bm.normal_update()
    back = [f for f in bm.faces if f.calc_center_median().y > 0.40]
    bmesh.ops.delete(bm, geom=back, context='FACES')
    for v in bm.verts:
        if v.co.y < -0.40 and abs(v.co.x) < 0.5 and -0.16 < v.co.z < 0.0:
            v.co.y += 0.05
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("CarFront_ref", me)
    bpy.context.scene.collection.objects.link(obj)
    _triangulate(obj)
    return obj


def noisy_scan(seed=3):
    """Helmet-like ellipsoid shell, dense and noisy like a structured-light scan (~0.2 m)."""
    random.seed(seed)
    me = bpy.data.meshes.new("Helmet_scan")
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=128, v_segments=64, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * 0.10, v.co.y * 0.13, v.co.z * 0.09))
    # cut away the bottom half (open shell like a helmet)
    bottom = [f for f in bm.faces if f.calc_center_median().z < -0.02]
    bmesh.ops.delete(bm, geom=bottom, context='FACES')
    bm.normal_update()
    for v in bm.verts:
        n = v.normal
        amp = 0.0004 * noise.noise(v.co * 400.0) + random.uniform(-0.00015, 0.00015)
        # a groove along the centre line (like the helmet's ridge)
        groove = -0.002 * math.exp(-((abs(v.co.x) - 0.03) / 0.004) ** 2)
        v.co += n * (amp + groove)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new("Helmet_scan", me)
    bpy.context.scene.collection.objects.link(obj)
    _triangulate(obj)
    return obj


def ray_points(obj, xs, zs, y_from=-5.0, direction=(0, 1, 0)):
    """Hit points on ``obj`` from rays fired along +Y (front view), world space."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(obj.evaluated_get(dg), dg)
    mw = obj.matrix_world
    inv = mw.inverted()
    out = []
    for x, z in zip(xs, zs):
        o = inv @ Vector((x, y_from, z))
        d = (inv.to_3x3() @ Vector(direction)).normalized()
        hit = bvh.ray_cast(o, d)[0]
        if hit is not None:
            out.append(mw @ hit)
    return out


def top_points(obj, xs, ys, z_from=5.0):
    return ray_points_generic(obj, [(x, y, z_from) for x, y in zip(xs, ys)], (0, 0, -1))


def ray_points_generic(obj, origins, direction):
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    bvh = BVHTree.FromObject(obj.evaluated_get(dg), dg)
    mw = obj.matrix_world
    inv = mw.inverted()
    out = []
    for o in origins:
        hit = bvh.ray_cast(inv @ Vector(o), (inv.to_3x3() @ Vector(direction)).normalized())[0]
        if hit is not None:
            out.append(mw @ hit)
    return out
