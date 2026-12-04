# SPDX-License-Identifier: GPL-3.0-or-later
"""Small bmesh helpers shared by the operators."""

from contextlib import contextmanager

import bmesh
from mathutils import Vector


class OpError(RuntimeError):
    """Raised by core functions with a message meant for the user."""


@contextmanager
def object_bmesh(obj, write=True):
    """Yield a BMesh for ``obj`` in either Object or Edit mode and write it back."""
    if obj.mode == 'EDIT':
        bm = bmesh.from_edit_mesh(obj.data)
        bm.verts.ensure_lookup_table()
        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        yield bm
        if write:
            bmesh.update_edit_mesh(obj.data, loop_triangles=True, destructive=True)
        return
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    ok = False
    try:
        yield bm
        ok = True
    finally:
        if ok and write:
            bm.to_mesh(obj.data)
            obj.data.update()
        bm.free()


class Mirror:
    """Symmetry constraint that mimics a Mirror modifier with clipping.

    ``axes`` are local axis indices (0, 1, 2). ``side`` holds +1/-1 per axis: the half of the
    model that is being built.
    """

    def __init__(self, axes=(), eps=1e-4, side=None, clip=True):
        self.axes = tuple(axes)
        self.eps = eps
        self.side = dict(side or {a: 1.0 for a in self.axes})
        self.clip = clip

    @property
    def active(self):
        return bool(self.axes)

    @classmethod
    def from_object(cls, obj, bm=None, size_hint=None, sample_points=None):
        """Read the first Mirror modifier. The working side is taken from the existing
        vertices, or from ``sample_points`` (e.g. a stroke) when the mesh is still empty."""
        mod = next((m for m in obj.modifiers if m.type == 'MIRROR' and m.show_viewport), None)
        if mod is None or mod.mirror_object is not None:
            return cls()
        axes = [i for i in range(3) if mod.use_axis[i]]
        eps = max(float(mod.merge_threshold), 1e-6)
        if size_hint:
            eps = min(eps, size_hint * 2e-3)
        side = {}
        for a in axes:
            s = 0.0
            if bm is not None:
                for v in bm.verts:
                    s += v.co[a]
            if abs(s) <= eps and sample_points:
                s = sum(p[a] for p in sample_points)
            side[a] = -1.0 if s < 0.0 else 1.0
        return cls(axes, eps, side, bool(mod.use_clip))

    def on_plane_axes(self, co, eps=None):
        e = self.eps if eps is None else eps
        return [a for a in self.axes if abs(co[a]) <= e]

    def snap(self, co, eps=None):
        """Return a copy of ``co`` snapped/clipped against the mirror plane(s)."""
        co = Vector(co)
        e = self.eps if eps is None else eps
        for a in self.axes:
            if abs(co[a]) <= e:
                co[a] = 0.0
            elif self.clip and co[a] * self.side[a] < 0.0:
                co[a] = 0.0
        return co

    def crosses(self, co):
        return any(co[a] * self.side[a] < -self.eps for a in self.axes)


def edge_chains(edges):
    """Split a set of edges into chains.

    Returns a list of (verts, edges, closed). Vertices with more than two selected edges
    break chains (they become chain ends).
    """
    edges = [e for e in edges if e.is_valid]
    eset = set(edges)
    adj = {}
    for e in edges:
        for v in e.verts:
            adj.setdefault(v, []).append(e)
    used = set()
    chains = []

    def walk(start_v, start_e):
        verts = [start_v]
        elist = []
        v, e = start_v, start_e
        while e is not None and e not in used:
            used.add(e)
            elist.append(e)
            v = e.other_vert(v)
            verts.append(v)
            nxt = [x for x in adj.get(v, ()) if x not in used and x in eset]
            if len(adj.get(v, ())) != 2:
                break
            e = nxt[0] if nxt else None
        return verts, elist

    ends = [v for v, es in adj.items() if len(es) != 2]
    for v in ends:
        for e in adj[v]:
            if e in used:
                continue
            verts, elist = walk(v, e)
            chains.append((verts, elist, False))
    for e in edges:
        if e in used:
            continue
        v0 = e.verts[0]
        verts, elist = walk(v0, e)
        closed = len(verts) > 2 and verts[0] == verts[-1]
        if closed:
            verts = verts[:-1]
        chains.append((verts, elist, closed))
    return chains


def select_only(bm, verts=(), edges=(), faces=()):
    for f in bm.faces:
        f.select_set(False)
    for e in bm.edges:
        e.select_set(False)
    for v in bm.verts:
        v.select_set(False)
    for v in verts:
        if v.is_valid:
            v.select_set(True)
    for e in edges:
        if e.is_valid:
            e.select_set(True)
    for f in faces:
        if f.is_valid:
            f.select_set(True)
    bm.select_flush_mode()


def selected(bm):
    verts = [v for v in bm.verts if v.select]
    edges = [e for e in bm.edges if e.select]
    faces = [f for f in bm.faces if f.select]
    return verts, edges, faces


def is_open_edge(e):
    return len(e.link_faces) <= 1


def average_edge_length(edges, default=None):
    edges = [e for e in edges if e.is_valid]
    if not edges:
        return default
    return sum(e.calc_length() for e in edges) / len(edges)


def mesh_average_edge_length(bm, default=None):
    if not bm.edges:
        return default
    return sum(e.calc_length() for e in bm.edges) / len(bm.edges)
