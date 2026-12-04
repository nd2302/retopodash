# Scripting API

Every RetopoDash tool is a plain Python function in `retopodash.api`. Positions go
in and come out in world space; distances are in scene units (metres by default).
Functions raise `OpError` with a readable message when something cannot be done.

```python
import sys
# installed extensions live under bl_ext.<repository>
rd = sys.modules[next(n for n in sys.modules if n.endswith("retopodash.api"))]
```

_This page is generated from the docstrings by `scripts/gen_api_docs.py`._

## Reference

### `extract_panel(source, point, name=None, weld=0.0003, cap_holes=True, max_hole=None)`

Copy one panel of a downloaded model into its own clean reference object.

point: a world position on the panel (the mesh island under it is taken). The copy is
welded (game and render models split vertices along every seam), and holes inside the
panel (badges, lights, cameras) are capped with smooth patches so a retopo laid over
them is not pulled in. The outer border is left open. ``max_hole`` (metres of rim
length) leaves bigger openings open. The source object is not changed.
Returns the new object.

### `extract_region(source, point, gap_width=0.004, threshold=0.04, max_distance=None, name=None, cap_holes=True, max_hole=None, max_turn=None, opening=0.0)`

Cut one panel out of a scan (or any mesh where the panel is joined to its
neighbours) by growing from ``point`` until it meets a panel gap, step or sharp crease.

The surface is tested for how much its normals spread within ``gap_width`` (metres) of
each point: a gently curved panel, even a noisy scan of one, hardly spreads, while the
walls of a panel gap do. ``threshold`` (0 to 1, the shortfall of the mean normal) sets
where growth stops: lower it if the region leaks into the next panel, raise it if it
stops short on a noisy scan. max_distance: optional limit (m) from the seed. Holes inside
the region (vents, badges, unscanned spots) are capped smoothly like ``extract_panel``.
max_turn: optional limit (degrees) on how far the surface may turn away from the way it
faces at the seed, to keep returns and flanges round the back of a panel out.
opening: trims slivers and ragged flaps narrower than about twice this (metres) off the
region's edge, leaving a cleaner outline to retopologise.
Returns the new reference object (``retopodash_region_faces`` says how many faces were
taken).

### `feature_lines(reference=None, angle_deg=30.0, smoothing=0, min_length=0.03, boundary=True)`

Detect creases on the reference and (re)build the guide object. Returns it.

angle_deg: minimum angle between faces; smoothing: normal smoothing passes for noisy
scans (2-6); min_length: drop crease lines shorter than this fraction of the part size.

### `reference_of(obj)`

The reference a retopo object was set up on (or the scene's reference), or None.

### `surface(obj, reference=None)`

A surface query helper (nearest point, ray, projection) for ``obj`` against its
reference, in ``obj``'s local space. Mostly for your own tools built on RetopoDash.

## Set-up

### `setup(reference, name='', axis='X', symmetry='WORLD', wrap='NEAREST', subdivision=False, in_front=True, edge_length=None, snapping=True)`

Create a retopo object on ``reference``. Returns the new object (left in Object mode).

symmetry: 'WORLD' | 'REFERENCE' | 'CURSOR' (where the mirror plane goes).

## Building

### `strip(obj, points, width=None, spacing=None, cross=1, closed=None, exact=False, segments=None)`

Lay a strip (width > 0) or edge chain (width == 0) along world-space ``points``.

segments: force the number of segments along the stroke (so two chains that will be
bridged or filled against each other get matching counts).

### `extrude(obj, edge_indices=None, distance=None, rows=1, flip=False, toward=None, auto_merge=None)`

Surface Extrude the given open edges (default: the selected ones).

### `fill(obj, edge_indices=None, relax_iterations=8, corners=None, adapt=0.0)`

Grid-fill closed loop(s). corners: optional four world points naming the grid corners.
adapt (0 to 1.5): gather rows where the surface bends (support loops at lips and creases)
instead of spacing them evenly.

### `bridge(obj, edge_indices=None, cuts=0, relax_iterations=3)`

Rows of quads between two edge chains or loops (default: the selected edges), lying
on the surface. Both need the same vertex count. cuts: extra rows in between.

### `trace_guide(obj, world_point, width=0.0, spacing=None, stop_at_corners=False)`

Turn the guide line nearest to ``world_point`` into retopo geometry.

### `auto_quads(reference, edge_length=None, axis='NONE', name='', outline_smooth=4, seed=0)`

Lay an all-quad cage over a whole reference panel in one go (QuadriFlow, run on a
copy), as a retopo object you can keep editing with the other tools. Quick for organic
or awkwardly shaped panels; for a deliberate edge flow lay the main lines yourself.

edge_length: target quad size (default: the scene setting). axis 'X'/'Y'/'Z' builds
only the positive half and adds a Mirror. outline_smooth: passes of smoothing on the
cage's border afterwards, so a ragged scan edge does not leave a wavy cage edge.
Follow with ``fit_subdivision``. Returns the retopo object.

### `points_on_surface(obj, points, direction=None)`

Put world-space points on the reference of ``obj`` (a retopo object or the reference
itself). With ``direction`` (e.g. (0, 1, 0) = looking from the front) each point is
projected along that line, like clicking in that view; otherwise the nearest surface
point is used. Returns world-space points (misses are dropped).

### `line_on_surface(obj, start, end, direction=None, count=24)`

``count`` points from ``start`` to ``end`` (world space) dropped onto the reference.
Typical use: line_on_surface(ret, (0, -3, 0.7), (0.8, -3, 0.68), direction=(0, 1, 0))
traces what you would draw across the front of a car in Front view.

## Tidying

### `relax(obj, vert_indices=None, iterations=6, strength=0.5, keep_boundary=True)`

Even out vertex spacing without leaving the surface (default: all vertices).
Returns how many vertices moved.

### `space(obj, edge_indices=None)`

Space the vertices of edge chains evenly along themselves, on the surface.

### `project(obj, vert_indices=None)`

Put vertices back on the reference surface (default: all of them).

### `crease(obj, edge_indices, value=1.0)`

Set the subdivision crease of edges (1 = sharp line, like a panel lip). Fit to
Subdivision honours it. Returns how many edges were set.

### `chain_edges(obj, points, tolerance=None)`

Edge indices of the path through the vertices nearest to the world ``points``
(consecutive points are joined by their shortest edge path). Use it to pick a line you
laid earlier, e.g. to crease it.

## Checking

### `check(obj, tolerance=None)`

Topology report: faces, quads, quad_ratio, max_deviation and counts per issue:
NGONS, TRIS, POLES (3 or 5 edges), POLES_BAD (6+), STRETCHED, SIZE (outliers), FLIPPED,
OFF_SURFACE (beyond ``tolerance``), NONMANIFOLD, LOOSE and CROSSED.

### `open_loops(obj)`

Open borders of the retopo mesh as chains: list of dicts with world-space points,
edge indices and whether they are closed loops. Helps decide what to extrude or fill.

### `summary(obj)`

Counts of vertices, edges, faces and open edges, plus the modifier stack.

### `select(obj, verts=(), edges=(), faces=())`

Select exactly these vertex, edge and face indices (handy to hand work back to the
user in Edit Mode).

### `deviation(obj, reference=None, levels=None, samples=20000)`

How far the evaluated retopo (with its modifiers, or with a temporary Subdivision at
``levels``) is from the reference, both ways, in metres:
{to_ref: {mean, p95, max}, from_ref: {mean, p95, max}}. ``from_ref`` catches detail the
retopo misses; ``to_ref`` catches retopo that floats off the surface.

### `view(target=None, direction='ISO', zoom=1.0, perspective=True)`

Point the first 3D viewport at ``target`` (object or (x, y, z)). direction: FRONT,
BACK, LEFT, RIGHT, TOP, BOTTOM or ISO. Handy before taking a screenshot.

## Finishing

### `fit_subdivision(obj, levels=2, iterations=30, corner_angle=30.0, smooth=0.5, use_normals=True, cap_margin=0.015, ignore=None)`

Fit the cage so its Subdivision Surface result lies on the reference (removes the
Shrinkwrap, adds Subdivision, shades smooth, creases border corners sharper than
``corner_angle`` degrees). ``smooth`` (0 to 0.95) keeps reference facets and scan noise
out of the cage. ``use_normals`` fits to the smooth surface the reference's normals
describe (custom normals of game models) instead of its facets.
Holes capped by ``extract_panel`` (and the recess within ``cap_margin`` of them) are
bridged smoothly instead of followed; ``ignore`` adds world-space spheres
[((x, y, z), radius), ...] to bridge over as well (badges, lamps, grooves).
Returns {before, after, mean, corners} in metres.

### `export_dxf(obj, path, units='MM', mode='LINES', modifiers='NONE')`
