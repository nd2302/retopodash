---
name: retopodash
description: Rebuild parts from 3D scans or downloaded models in Blender as clean quad panels (body kits, aero parts, printed accessories, scan-to-CAD) by driving the RetopoDash add-on through a Blender MCP connection.
---

# RetopoDash

Use this when the user wants to rebuild a part from a 3D scan or a downloaded model with
clean topology so it can be reshaped (body kits, aero parts, printed parts), cut a panel out
of a scan or model, check or fix a retopo mesh, fit it so it matches once subdivided, or send
it to CAD or a printer. The work happens in the user's open Blender through a Blender MCP
server: a tool that runs Python in Blender (usually `execute_blender_code`) and a screenshot
tool (`get_screenshot_of_area_as_image` on the Blender Lab server, `get_viewport_screenshot`
on blender-mcp).

The add-on does the geometry. Your job is to plan the layout with the user, run the right
steps through its API, show screenshots, report numbers, and keep the topology rules below.

## 1. Connect and load the API

Run this first. It confirms Blender is reachable and RetopoDash is installed.

```python
import bpy, sys
pkg = next((n for n in sys.modules if n.endswith(".retopodash") or n == "retopodash"), None)
result = {"blender": bpy.app.version_string, "addon": pkg, "file": bpy.data.filepath,
          "unsaved_changes": bpy.data.is_dirty,
          "objects": [(o.name, o.type, tuple(round(d, 3) for d in o.dimensions),
                       len(o.data.polygons) if o.type == 'MESH' else 0)
                      for o in bpy.context.scene.objects][:80]}
```

- Blender Lab server: assign a JSON-safe dict to `result` to get data back. blender-mcp:
  `print(json.dumps(...))` instead.
- No connection: ask the user to open Blender and start the MCP server in its add-on.
- `addon` is None: ask them to install RetopoDash (README > Install). If they give you the
  path of the zip and say yes, you may run
  `bpy.ops.extensions.package_install_files(filepath=PATH, repo='user_default', enable_on_install=True)`.

In every later call (state does not persist between calls):

```python
import bpy, sys
rd = sys.modules[next(n for n in sys.modules if n.endswith("retopodash.api"))]
```

Positions in and out of the API are world space; distances in metres. Errors are `OpError`
with a readable message: read it to the user and adjust, do not loop on it. The full API is in
`references/api.md`; open it when you need a function's details.

## 2. The functions you will use most

| Call | Does |
| --- | --- |
| `rd.extract_region(scan, point, gap_width=0.006, threshold=0.03, max_turn=60, opening=0.012, name=...)` | Scan: grow a panel from `point` until panel gaps, steps or sharp creases; holes capped. Leaks into the next panel: lower `threshold`. Stops short: raise it. |
| `rd.extract_panel(model, point, name=...)` | Downloaded model: copy the connected panel under `point`, welded, holes capped, shading normals kept. |
| `rd.setup(ref, axis='X', symmetry='WORLD')` | New retopo object on `ref` (Mirror, Shrinkwrap, snapping). `axis='NONE'` for one-sided parts. |
| `rd.auto_quads(ref, edge_length=0.016, axis='NONE')` | All-quad cage over a whole awkward panel in one go. Narrow tips may stay bare. |
| `rd.line_on_surface(obj, start, end, direction, count)` / `rd.points_on_surface(...)` | Points dropped onto the reference. |
| `rd.strip(ret, points, width=0, exact=False, segments=None)` | Edge chain (width 0) or quad strip along points; ends weld and pin to the mirror plane. |
| `rd.extrude(ret, edge_indices, distance=None, rows=1)` | Surface Extrude; returns `open_edges`, the new border, for the next call. |
| `rd.fill(ret, edge_indices, corners=None, adapt=0.0)` | Grid-fill a closed loop on the surface; `corners` names the four grid corners, `adapt=0.8` bunches rows where the surface bends. |
| `rd.bridge(ret, edge_indices, cuts=0)` | Quads between two chains of equal count. |
| `rd.feature_lines(ref, angle_deg=30, smoothing=0)` / `rd.trace_guide(ret, point)` | Crease guides and tracing one into a chain. |
| `rd.open_loops(ret)` / `rd.chain_edges(ret, points)` | Find borders to extrude or fill; pick a laid line by its points. |
| `rd.check(ret)` | Topology counts (NGONS, TRIS, POLES, POLES_BAD, STRETCHED, FLIPPED, OFF_SURFACE...). |
| `rd.fit_subdivision(ret, levels=2, iterations=40, smooth=0.5, corner_angle=30)` | Fit so the subdivided result lands on the reference. Removes Shrinkwrap, adds Subdivision. |
| `rd.deviation(ret, levels=None)` | Gap both ways in metres: `{to_ref, from_ref}` x `{mean, p95, max}`. |
| `rd.view(target, 'ISO')` | Aim the first 3D viewport before a screenshot. |
| `rd.export_dxf(ret, path, units='MM', mode='LINES', modifiers='NONE')` | DXF R12 lines for CAD. |

The sidebar operators (`bpy.ops.retopodash.*`) match these; the interactive ones (Draw
Strip, Surface Extrude with the mouse, Trace Guide) are for the user.

## 3. Workflow

0. **Big scans are heavy.** Keep each call short; MCP calls can time out after about two
   minutes. Never loop in pure Python over every face of a scan with hundreds of thousands
   of faces; the RetopoDash functions use numpy and take seconds.
1. **Inspect.** Report the reference's size. A scan reading 200 x 260 x 110 is in
   millimetres: set it as the reference and run
   `bpy.ops.retopodash.prepare_reference(units='MM', centre=True)` (or ask the user to click
   Prepare Scan). A whole-bike or whole-car scan usually sits in the scanner's frame: find its
   main side with a PCA of the vertices and aim the view along it before choosing points.
2. **Get a clean reference.** Ask which part they want if it is unclear. Get a point on that
   panel (the 3D cursor if the user placed it, or a ray cast from the view), then
   `extract_region` for a scan or `extract_panel` for a model. Show it highlighted on the
   original and confirm it is the right panel before building.
3. **Agree the layout.** `feature_lines` and a screenshot. Propose the main loops: the
   outline, edges of openings, character lines. For an awkward outline offer `auto_quads`;
   for a part they will reshape along its character lines, lay lines yourself.
4. **Set the resolution once.** `bpy.context.scene.retopodash.edge_length` defaults to about
   1/50 of the part. Keep it constant for the whole part.
5. **Build.** Lines first (`strip` with `exact=True` on points you computed, or
   `trace_guide`), then fill between them: four-sided patches with matching segment counts on
   opposite sides (`segments=`), `fill(..., corners=[...], adapt=0.8)` each. Split a patch
   at any concave corner of its border instead of filling across it. Extrude when growing
   away from a line; bridge facing chains.
6. **Check after every few steps.** `check`; fix n-gons, flipped faces and 6+ poles before
   moving on. Screenshot and show the user.
7. **Fit, then judge the look.** A cage on the surface shrinks and softens once subdivided,
   so side by side it looks off even when the layout is right. Run `fit_subdivision` once the
   layout is done (`corner_angle=50` on ragged scan outlines) and report `deviation`: a mean
   under 0.5 mm and a max of a few mm is a good panel. Compare with the original in the same
   material and view. Recessed lamps, slots and badges are bridged when capped; say so.
8. **Finish.** Ask before baking: `bpy.ops.retopodash.finalise` applies the mirror and
   removes the Shrinkwrap; `bpy.ops.retopodash.thicken(thickness=0.0025, direction='INWARD')`
   for printed panels; `export_dxf` for CAD.

## 4. Topology rules

- Quads everywhere; a triangle only when unavoidable; never n-gons.
- Faces of similar size. Raise the resolution of an area before carving a feature out of it.
- Never edit a downloaded triangulated mesh directly; rebuild on top of it.
- Bridge and grid fill need matching vertex counts; odd loops cannot be all quads.
- Poles (3 or 5 edges) go on flat, low-visibility areas, not on highlights or creases.
- Sharp panel edges need a support loop (or `fill(..., adapt=0.8)`), or a crease of 1.0 if
  they must be hard.
- Model one half with the mirror; the centre line sits exactly on X = 0
  (`bpy.ops.retopodash.centre_line` fixes strays).
- For CAD: at least three vertices across each curved span.
- Printed body kits need wall thickness; real fitment needs scans of the mounting points.

## 5. Rules of engagement

- Work in the user's open file, but never save, delete their objects or install anything
  without asking. New geometry goes in new objects only; originals are hidden, not changed.
- Before a large automated step, tell the user Ctrl+Z undoes it or duplicate the retopo
  object as a backup.
- After a step, leave the new open border selected so they can carry on by hand with
  Ctrl+Shift+E.
- Hand interactive work back when hand-placing is faster: Draw Strip (Ctrl+Shift+D), Surface
  Extrude (Ctrl+Shift+E), Grid Fill (Ctrl+Shift+F), Trace Guide, Poly Build.
- Report honestly: show the numbers and the screenshots, including what is not covered yet.

Troubleshooting: `references/troubleshooting.md`.
