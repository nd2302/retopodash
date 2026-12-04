# Changelog

## 1.0.0 (2026-12-04)

First public release.

- **Reference tools:** Cut Panel from Model (welds, caps holes, keeps shading normals) and
  Cut Panel from Scan (grows to panel gaps and creases, trims slivers, caps holes).
- **Building on the surface:** Draw Strip, Surface Extrude with welding, Grid Fill with corner
  hints and rows that bunch where the surface bends, Bridge, Poly Build, Strokes to Strips,
  crease guides with Trace Guide.
- **Auto Quads:** an all-quad cage over a whole panel in one click (QuadriFlow), with its
  border snapped to the panel outline.
- **Fit to Subdivision:** moves the cage so the subdivided result matches the reference,
  following a model's shading normals and bridging capped holes. **Measure Gap** reports the
  distance both ways in millimetres.
- **Tidying and checks:** Relax, Space Evenly, Snap to Surface, Fix Centre Line, Normals
  Outward, Check Topology with selection of each issue.
- **Finishing:** Finalise Mesh, Thicken for Print, Export DXF Lines (R12) for CAD.
- **Scripting API** for every tool, and the **RetopoDash Claude skill**.
