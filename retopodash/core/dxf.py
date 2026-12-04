# SPDX-License-Identifier: GPL-3.0-or-later
"""Minimal AutoCAD DXF (R12, AC1009) writer for 3D wireframes.

R12 is the most widely accepted DXF flavour (Inventor, Fusion, SolidWorks, Rhino, FreeCAD,
AutoCAD). Only LINE and 3D POLYLINE entities are written.
"""

UNIT_SCALE = {  # metres -> unit
    "MM": 1000.0,
    "CM": 100.0,
    "M": 1.0,
    "IN": 1.0 / 0.0254,
}
INSUNITS = {"MM": 4, "CM": 5, "M": 6, "IN": 1}


def _num(x):
    s = "%.6f" % x
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def _pair(code, value):
    return "%d\n%s\n" % (code, value)


def _xyz(base, p):
    return (_pair(base, _num(p[0])) + _pair(base + 10, _num(p[1]))
            + _pair(base + 20, _num(p[2])))


def chains_from_edges(points, edges):
    """Split an edge graph into polylines at vertices whose degree is not two.

    Returns a list of (indices, closed).
    """
    adj = {}
    for a, b in edges:
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    used = set()

    def key(a, b):
        return (a, b) if a < b else (b, a)

    out = []
    for start, nbrs in adj.items():
        if len(nbrs) == 2:
            continue
        for nb in nbrs:
            if key(start, nb) in used:
                continue
            chain = [start]
            prev, cur = start, nb
            used.add(key(prev, cur))
            chain.append(cur)
            while len(adj[cur]) == 2:
                nxt = adj[cur][0] if adj[cur][0] != prev else adj[cur][1]
                if key(cur, nxt) in used:
                    break
                used.add(key(cur, nxt))
                prev, cur = cur, nxt
                chain.append(cur)
            out.append((chain, False))
    # remaining edges belong to closed loops
    for a, b in edges:
        if key(a, b) in used:
            continue
        chain = [a]
        prev, cur = a, b
        used.add(key(a, b))
        while cur != a:
            chain.append(cur)
            nxt = adj[cur][0] if adj[cur][0] != prev else adj[cur][1]
            if key(cur, nxt) in used:
                break
            used.add(key(cur, nxt))
            prev, cur = cur, nxt
        out.append((chain, True))
    return out


def write_dxf(path, points, edges, unit="MM", mode="LINES", layer="RETOPO", metres_per_bu=1.0):
    """Write ``edges`` (pairs of indices into ``points``, positions in Blender units).

    unit: MM, CM, M or IN. metres_per_bu: scene unit scale (scale_length).
    mode: LINES (one LINE per edge, like the Blender DXF exporter) or POLYLINES (3D polylines
    split at junctions, fewer entities and easier to pick in CAD).
    Returns the number of entities written.
    """
    k = UNIT_SCALE[unit] * metres_per_bu
    pts = [(p[0] * k, p[1] * k, p[2] * k) for p in points]
    parts = []
    parts.append(_pair(0, "SECTION") + _pair(2, "HEADER"))
    parts.append(_pair(9, "$ACADVER") + _pair(1, "AC1009"))
    parts.append(_pair(9, "$INSUNITS") + _pair(70, INSUNITS[unit]))
    parts.append(_pair(9, "$MEASUREMENT") + _pair(70, 0 if unit == "IN" else 1))
    parts.append(_pair(0, "ENDSEC"))
    parts.append(_pair(0, "SECTION") + _pair(2, "ENTITIES"))
    count = 0
    if mode == "LINES":
        for a, b in edges:
            parts.append(_pair(0, "LINE") + _pair(8, layer) + _xyz(10, pts[a]) + _xyz(11, pts[b]))
            count += 1
    else:
        for chain, closed in chains_from_edges(pts, edges):
            parts.append(_pair(0, "POLYLINE") + _pair(8, layer) + _pair(66, 1)
                         + _xyz(10, (0.0, 0.0, 0.0)) + _pair(70, 8 | (1 if closed else 0)))
            for i in chain:
                parts.append(_pair(0, "VERTEX") + _pair(8, layer) + _xyz(10, pts[i])
                             + _pair(70, 32))
            parts.append(_pair(0, "SEQEND") + _pair(8, layer))
            count += 1
    parts.append(_pair(0, "ENDSEC"))
    parts.append(_pair(0, "EOF"))
    with open(path, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("".join(parts))
    return count
