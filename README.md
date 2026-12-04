# RetopoDash

**Rebuild scans and downloaded models as clean quad panels you can reshape into body kits,
aero parts and printed accessories.** A Blender add-on by [Dash Welt](https://dashwelt.com),
with an optional Claude skill that drives it for you.

![A stock car boot lid (left) and its RetopoDash rebuild, smoothed (right)](docs/images/z4-boot-lid-before-after.png)

![The stock mesh, mostly triangles (left), and the all-quad cage RetopoDash laid over it (right)](docs/images/z4-boot-lid-topology.png)

Rebuilding a part from a scan usually means placing vertices one by one, extruding along
the surface, nudging everything back onto it and filling faces, again and again. RetopoDash
does that work on the surface for you:

- **Cut the panel out.** Pick a panel on a scan or a downloaded model and get it as a clean
  reference: grown up to its panel gaps on a scan, welded and hole-capped on a game or render
  model.
- **Lay clean quads.** Draw strips along feature lines, extrude rows that stay on the
  surface and weld into each other, grid-fill and bridge between them, or lay an automatic
  all-quad cage over an awkward panel in one click.
- **Make it match once smoothed.** *Fit to Subdivision* moves the cage off the surface so the
  subdivided result lands on the stock shape instead of shrinking and rounding off, and
  *Measure Gap* tells you how close you are in millimetres.
- **Take it further.** Finalise for free reshaping, thicken for 3D printing, or export the
  wireframe as DXF lines for CAD.

Works on Blender 4.2 LTS and newer (tested on 4.2, 5.1, 5.2 and 5.3).

## Install

1. Download `retopodash-x.y.z.zip` from the [latest release](https://github.com/nd2302/retopodash/releases/latest).
2. In Blender: **Edit > Preferences > Get Extensions**, open the drop-down at the top right,
   choose **Install from Disk** and pick the zip. (Or drag the zip into Blender.)
3. Open the sidebar in the 3D viewport (**N**) and find the **RetopoDash** tab.

## Quick start

### From a 3D scan

1. Import the scan. If it reads 200 x 260 x 110 it is in millimetres: pick it as the
   Reference (eyedropper) and click **Prepare Scan...** to scale and centre it.
2. Put the 3D cursor on the panel you want (**Shift+right-click**), select the scan and click
   **Cut Panel from Scan**. It grows from the cursor until it meets panel gaps or sharp
   creases. Leaking into the next panel? Lower *Sensitivity* in the Adjust Last Operation
   panel.
3. Click **Auto Quads** for a quick all-quad cage, or **New Retopo Object** to lay your own
   lines (see below).
4. **Finish > Fit to Subdivision**, then **Measure Gap**.

### From a downloaded model

1. Put the 3D cursor on the panel (**Shift+right-click**), select the model and click
   **Cut Panel from Model**. The panel is copied, welded, and its badge and lamp holes are
   capped smoothly. The model's shading normals come with it, so the fit follows the smooth
   surface you see rather than its facets.
2. Lay the cage (Auto Quads, or by hand) and **Fit to Subdivision**.

### Laying your own lines (best edge flow)

1. Select the reference and click **New Retopo Object**: an empty mesh with Mirror,
   Shrinkwrap, In Front and surface snapping, already in Edit Mode.
2. **Draw Strip** (Ctrl+Shift+D) along a feature line: a panel edge, a crease, the outline
   of an opening.
3. Select an open edge and **Surface Extrude** (Ctrl+Shift+E): move the mouse to set the
   distance, Ctrl+Wheel for more rows. Rows land on the surface and weld onto what they meet.
4. **Grid Fill** (Ctrl+Shift+F) closed holes, **Bridge** facing chains.
5. **Check Topology** flags n-gons, bad poles, stretched or flipped faces and anything off
   the surface.
6. **Fit to Subdivision**, **Finalise Mesh**, then **Thicken for Print** or **Export DXF Lines**.

![A side fairing cut out of a bike scan and rebuilt as a quad cage](docs/images/r1-fairing-cage.png)

More detail: [Getting started](docs/getting-started.md) ·
[Scans](docs/scans.md) · [Downloaded models](docs/models.md) ·
[CAD and printing](docs/cad-and-printing.md) · [Troubleshooting](docs/troubleshooting.md)

## Let Claude do it

RetopoDash ships with a Claude skill. With Blender connected to Claude through an MCP server
(the official Blender connector from Blender Lab, or the community *blender-mcp*), you can
say *"rebuild the side fairing on this scan as a clean panel I can print"* and Claude
inspects the scene, cuts the panel, lays and fits the cage, checks the topology, and shows
you screenshots and the gap in millimetres as it goes. You stay in control: it never saves
or deletes your objects without asking.

Set-up: [docs/claude.md](docs/claude.md). The skill itself: [skill/retopodash](skill/retopodash).

## Scripting

Every tool is also a Python function, in world coordinates, usable from your own scripts:

```python
import bpy, sys
# installed extensions live under bl_ext.<repository>, so look the module up by name
rd = sys.modules[next(n for n in sys.modules if n.endswith("retopodash.api"))]
scan = bpy.data.objects["Scan"]
ref = rd.extract_region(scan, bpy.context.scene.cursor.location)
cage = rd.auto_quads(ref, edge_length=0.016)
rd.fit_subdivision(cage)
print(rd.deviation(cage))
```

Reference: [docs/api.md](docs/api.md).

## Good topology, built in

The tools follow the rules in the classic hard-surface topology guides: quads everywhere,
faces of similar size, poles away from highlights, matching vertex counts before bridging,
support loops or creases on sharp panel edges, and one half modelled with a mirror. The
**Topology Tips** panel keeps them in front of you.

## Limits

- Draw Strip, Surface Extrude and Trace Guide are interactive and need the 3D viewport.
- Auto Quads uses Blender's built-in QuadriFlow. It is quick and all-quad, but its edge flow
  is automatic; for a deliberate layout, lay the main lines yourself. Narrow tips of a panel
  can be left uncovered: extend them with Surface Extrude.
- Cut Panel from Scan needs the panel gaps to show on the scan. Where panels are scanned as
  one smooth surface, place a few strips along the gap by hand instead.

## Development

```bash
pip install bpy==4.2.0 ezdxf      # Python 3.11; newer bpy versions need newer Python
python tests/run_all.py           # unit and workflow tests, a few seconds each
python scripts/build.py           # extension zip and the skill package into dist/
```

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Support

Found a bug or have an idea? [Open an issue](https://github.com/nd2302/retopodash/issues).
If RetopoDash saves you time, you can support its development by buying it on
[Superhive](https://superhivemarket.com) (link coming soon). The code stays free and open.

## Licence

GPL-3.0-or-later, like Blender itself. See [LICENSE](LICENSE). © 2026 Dash Welt.
