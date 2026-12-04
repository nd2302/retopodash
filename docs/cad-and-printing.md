# CAD and 3D printing

## Finalise first

**Finalise Mesh** applies the Mirror and removes the Shrinkwrap so your shape changes are no longer
pulled back onto the old surface. It keeps a hidden editable copy unless you turn that off.

## 3D printing

**Thicken for Print** adds a Solidify modifier:

- **Inward** keeps the outer surface exactly on the reference (body panels that must fit).
- **Outward** builds on top of it (lips, splitters and other add-on parts).
- **Centred** puts half each way.

Typical walls are 2 to 3 mm for PETG, ASA or nylon parts. Apply the modifiers and export STL
or 3MF as usual. Large parts often need splitting to fit the printer bed; cut along a flat
area, away from highlights.

## CAD (Fusion, SolidWorks, Onshape and others)

**Export DXF Lines** writes the retopo wireframe as DXF R12, which every CAD package reads.

| Option | Choices |
| --- | --- |
| **Units** | Millimetres (default), centimetres, metres or inches |
| **Entities** | *Lines* (one entity per edge) or *3D Polylines* (chains of edges, easier to pick in CAD) |
| **Modifiers** | *Half* exports what you modelled (mirror it in CAD), *Both Halves* applies the Mirror, *As Displayed* applies every visible modifier |

For CAD surfacing, keep at least three vertices across every curved span so the CAD user can
draw arcs through them.
