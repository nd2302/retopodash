# SPDX-License-Identifier: GPL-3.0-or-later
"""Geometry helpers that do not touch Blender data (polylines, patches, corner picking)."""

import math

from mathutils import Vector


def polyline_length(pts, closed=False):
    n = len(pts)
    if n < 2:
        return 0.0
    total = sum((pts[i + 1] - pts[i]).length for i in range(n - 1))
    if closed:
        total += (pts[0] - pts[-1]).length
    return total


def dedupe(pts, eps):
    out = []
    for p in pts:
        p = Vector(p)
        if not out or (p - out[-1]).length > eps:
            out.append(p)
    return out


def resample(pts, count, closed=False):
    """Resample a polyline to ``count`` points evenly spaced by arc length.

    Open: first and last points are kept, ``count`` >= 2.
    Closed: ``count`` points around the loop (the start point is kept).
    """
    pts = [Vector(p) for p in pts]
    if closed:
        pts = pts + [pts[0]]
    seg = [(pts[i + 1] - pts[i]).length for i in range(len(pts) - 1)]
    total = sum(seg)
    if total <= 0.0 or len(pts) < 2:
        return [pts[0].copy() for _ in range(count)]
    steps = count if closed else count - 1
    out = []
    i = 0
    acc = 0.0
    for k in range(count):
        target = total * k / steps if steps else 0.0
        while i < len(seg) - 1 and acc + seg[i] < target:
            acc += seg[i]
            i += 1
        t = 0.0 if seg[i] == 0.0 else (target - acc) / seg[i]
        t = min(max(t, 0.0), 1.0)
        out.append(pts[i].lerp(pts[i + 1], t))
    if not closed:
        out[-1] = pts[-1].copy()
    return out


def smooth_polyline(pts, iterations=2, factor=0.5, closed=False):
    pts = [Vector(p) for p in pts]
    n = len(pts)
    if n < 3:
        return pts
    for _ in range(iterations):
        new = [p.copy() for p in pts]
        rng = range(n) if closed else range(1, n - 1)
        for i in rng:
            a = pts[i - 1]
            b = pts[(i + 1) % n]
            new[i] = pts[i].lerp((a + b) * 0.5, factor)
        pts = new
    return pts


def tangents(pts, closed=False):
    n = len(pts)
    out = []
    for i in range(n):
        if closed:
            t = pts[(i + 1) % n] - pts[i - 1]
        elif i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        out.append(t.normalized() if t.length_squared > 0.0 else Vector((1.0, 0.0, 0.0)))
    return out


def turning_angle(prev, cur, nxt, normal=None):
    """Unsigned turning angle at ``cur`` (0 = straight). If a normal is given, the edges
    are first flattened into the tangent plane."""
    a = cur - prev
    b = nxt - cur
    if normal is not None:
        a = a - normal * a.dot(normal)
        b = b - normal * b.dot(normal)
    if a.length_squared == 0.0 or b.length_squared == 0.0:
        return 0.0
    return a.angle(b, 0.0)


def pick_grid_corners(loop_pts, normals=None):
    """Choose how to split a closed loop of ``n`` (even) points into a grid.

    Returns (offset, a, b) so that the four corners sit at indices
    offset, offset+a, offset+a+b, offset+2a+b (mod n) with a + b = n/2.

    Scoring: real corners (sharp turns) are preferred; side counts must match the actual
    distances across the shape (otherwise you get a long "ladder" of stretched faces); and the
    resulting cells should be close to square.
    """
    n = len(loop_pts)
    assert n % 2 == 0 and n >= 4
    half = n // 2
    pts = [Vector(p) for p in loop_pts]
    ang = []
    for i in range(n):
        nrm = normals[i] if normals else None
        ang.append(turning_angle(pts[i - 1], pts[i], pts[(i + 1) % n], nrm))
    edge = [(pts[(i + 1) % n] - pts[i]).length for i in range(n)]
    cum = [0.0]
    for e in edge + edge:
        cum.append(cum[-1] + e)
    perim = cum[n] or 1.0
    corner_thr = math.radians(25.0)

    def side_len(start, count):
        start %= n
        return cum[start + count] - cum[start]

    def side_pts(start, count):
        return [pts[(start + k) % n] for k in range(count + 1)]

    def separation(s1, s2):
        # s1 runs one way, s2 the opposite way along the facing side
        s2 = list(reversed(s2))
        return sum((x - y).length for x, y in zip(s1, s2)) / len(s1)

    # evaluating every offset is O(n^3); for long loops only try offsets at likely corners
    offsets = range(n)
    if n > 120:
        ranked = sorted(range(n), key=lambda i: -ang[i])
        offsets = sorted(set(ranked[: max(16, n // 6)]))
    best = None
    for a in range(1, half):
        b = half - a
        for off in offsets:
            idx = (off, off + a, off + a + b, off + 2 * a + b)
            sharp = sum(max(0.0, ang[i % n] - corner_thr) for i in idx)
            la = side_len(off, a)
            lb = side_len(off + a, b)
            lc = side_len(off + a + b, a)
            ld = side_len(off + 2 * a + b, b)
            mismatch = (abs(la - lc) + abs(lb - ld)) / perim
            sep_bd = separation(side_pts(off + a, b), side_pts(off + 2 * a + b, b))
            sep_ac = separation(side_pts(off, a), side_pts(off + a + b, a))
            ua = max((la + lc) * 0.5, 1e-12)
            ub = max((lb + ld) * 0.5, 1e-12)
            fit = abs(math.log(max(sep_bd, 1e-12) / ua)) + abs(math.log(max(sep_ac, 1e-12) / ub))
            cell = abs(math.log((ua / a) / (ub / b)))
            score = sharp - 0.8 * fit - 0.4 * cell - 1.5 * mismatch
            if best is None or score > best[0] + 1e-9:
                best = (score, off, a, b)
    return best[1], best[2], best[3]


def coons_grid(bottom, right, top, left):
    """Bilinearly blended Coons patch.

    bottom: a+1 points (u: 0->1) at v=0, top: a+1 points at v=1 (same u direction),
    left: b+1 points (v: 0->1) at u=0, right: b+1 points at u=1.
    Returns grid[i][j] for i in 0..a, j in 0..b. Uses arc-length parameters so uneven
    boundary spacing does not shear the interior.
    """
    a = len(bottom) - 1
    b = len(left) - 1

    def params(pts):
        d = [0.0]
        for i in range(1, len(pts)):
            d.append(d[-1] + (pts[i] - pts[i - 1]).length)
        tot = d[-1] or 1.0
        return [x / tot for x in d]

    ub, ut = params(bottom), params(top)
    vl, vr = params(left), params(right)
    p00, p10, p01, p11 = bottom[0], bottom[-1], top[0], top[-1]
    grid = [[None] * (b + 1) for _ in range(a + 1)]
    for i in range(a + 1):
        for j in range(b + 1):
            # blend the parameters of the two opposing sides
            v = vl[j] * (1.0 - i / a) + vr[j] * (i / a) if a else vl[j]
            u = ub[i] * (1.0 - j / b) + ut[i] * (j / b) if b else ub[i]
            if i == 0:
                grid[i][j] = left[j].copy()
                continue
            if i == a:
                grid[i][j] = right[j].copy()
                continue
            if j == 0:
                grid[i][j] = bottom[i].copy()
                continue
            if j == b:
                grid[i][j] = top[i].copy()
                continue
            c = (bottom[i] * (1.0 - v) + top[i] * v
                 + left[j] * (1.0 - u) + right[j] * u
                 - (p00 * (1.0 - u) * (1.0 - v) + p10 * u * (1.0 - v)
                    + p01 * (1.0 - u) * v + p11 * u * v))
            grid[i][j] = c
    return grid


def best_loop_alignment(loop_a, loop_b, closed):
    """Align loop_b to loop_a (same length). Returns (reversed, offset) minimising the summed
    distance between corresponding points."""
    n = len(loop_a)
    best = None
    for rev in (False, True):
        pts = list(reversed(loop_b)) if rev else list(loop_b)
        offsets = range(n) if closed else (0,)
        for off in offsets:
            d = sum((loop_a[i] - pts[(i + off) % n]).length for i in range(n))
            if best is None or d < best[0]:
                best = (d, rev, off)
    return best[1], best[2]
