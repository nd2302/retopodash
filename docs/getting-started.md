# Getting started

RetopoDash builds a new, clean mesh (the *retopo* or *cage*) on top of a *reference*: a 3D
scan or a part of a downloaded model. Everything happens in the **RetopoDash** tab of the 3D
viewport sidebar (**N**).

## The panels

| Panel | What it is for |
| --- | --- |
| **RetopoDash** | The reference, New Retopo Object, Prepare Scan, edge length and strip settings, snapping, SubD preview, Lock (stops you clicking the reference by accident) |
| **Reference** | Cut Panel from Model, Cut Panel from Scan, Auto Quads. Place the 3D cursor on the panel first (Shift+right-click) |
| **Build** (Edit Mode) | Draw Strip, Surface Extrude, Grid Fill, Bridge, Poly Build, Strokes to Strips |
| **Crease Guides** | Find Creases (orange lines on panel gaps and character lines) and Trace Guide |
| **Tidy** | Relax on Surface, Space Evenly, Snap to Surface, Fix Centre Line, Normals Outward |
| **Check** | Check Topology and select each kind of problem |
| **Finish** | Fit to Subdivision, Measure Gap, Finalise Mesh, Thicken for Print, Export DXF Lines |
| **Topology Tips** | The rules worth keeping in mind |

Hotkeys in Edit Mode: **Ctrl+Shift+D** Draw Strip, **Ctrl+Shift+E** Surface Extrude,
**Ctrl+Shift+F** Grid Fill. All tools are also in the right-click menu under *RetopoDash*.

## Settings worth knowing

- **Edge Length**: the size of your quads. It defaults to about 1/50 of the reference; set it
  once per part so faces stay even. Smaller for detailed parts.
- **Strip Width / Cross**: how wide a drawn strip is and how many quads across.
- **Auto Merge**: new rows weld onto open vertices they meet, closing gaps on their own.
- **Noisy Scan**: steadier normals on rough scans.

## A first part, step by step

1. **Get a clean reference.** For a scan: *Prepare Scan...* if it came in millimetres, then
   *Cut Panel from Scan*. For a downloaded model: *Cut Panel from Model*. Either way the cut
   panel becomes the reference, and the original is hidden, not changed.
2. **Decide the layout.** *Find Creases* shows panel gaps and character lines in orange.
   Good layouts put an edge loop on each of them, on the outline and around every opening.
3. **Build.** Either *Auto Quads* for a quick cage over the whole panel, or *New Retopo
   Object* and lay lines yourself: Draw Strip or Trace Guide along the lines, Surface Extrude
   away from them, Grid Fill and Bridge between them.
4. **Check.** *Check Topology* after every few steps; fix n-gons, flipped faces and 6+ poles
   first.
5. **Fit.** *Fit to Subdivision* when the layout is done. *Measure Gap* reports how far the
   result is from the reference in millimetres (mean, 95th percentile and maximum, both ways).
6. **Finish.** *Finalise Mesh* applies the mirror and removes the Shrinkwrap, so you can reshape
   freely. *Thicken for Print* gives it a wall. *Export DXF Lines* sends the lines to CAD.

## Symmetric parts

*New Retopo Object* adds a Mirror (X by default) with clipping. Build only one half; vertices
near the centre line snap onto it, and *Fix Centre Line* catches strays. If the part is not
centred on X = 0, choose *Reference* or *3D Cursor* for the mirror centre when you create the
retopo object.
