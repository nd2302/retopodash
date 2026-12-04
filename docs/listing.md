# Listing copy

Text ready to paste into the Blender Extensions platform and Superhive. Keep the two in step
when features change.

## Blender Extensions platform (extensions.blender.org)

Upload `dist/retopodash-x.y.z.zip` (built with `scripts/build.py --blender ...`). The name,
tagline, tags, licence and permissions come from `blender_manifest.toml`.

**Description**

RetopoDash rebuilds parts from 3D scans and downloaded models as clean quad panels you can
reshape into body kits, aero parts and printed accessories.

- Cut a panel out of a scan (it grows to the panel gaps) or out of a downloaded model
  (welded, holes capped, shading normals kept).
- Draw strips along feature lines, extrude rows that stay on the surface and weld into each
  other, grid-fill and bridge between them, or lay an all-quad cage in one click.
- Fit to Subdivision makes the smoothed result match the original instead of shrinking and
  rounding off; Measure Gap reports how close it is in millimetres.
- Check Topology, Finalise, Thicken for Print and Export DXF Lines for CAD.

Every tool is also a Python function, and a Claude skill on GitHub lets Claude drive the
whole workflow through a Blender MCP connection.

**Permissions:** Files: export DXF line drawings for CAD (only when you export).

**Links:** Source and documentation: https://github.com/nd2302/retopodash ·
Issues: https://github.com/nd2302/retopodash/issues

**Screenshots:** `docs/images/z4-boot-lid-before-after.png`,
`docs/images/z4-boot-lid-topology.png`, `docs/images/r1-cut-panel.png`,
`docs/images/r1-fairing-cage.png`, `docs/images/r1-before-after.png`,
`docs/images/r1-gap-map.png`.

## Superhive

**Title:** RetopoDash: scan and model to clean quad panels

**Short description (one line):** Cut panels out of scans and models, lay clean quads on the
surface and fit them so the smoothed part matches the original.

**Product page**

> Rebuilding a part from a scan used to mean placing vertices one at a time, extruding,
> nudging them back onto the surface and filling faces, over and over. RetopoDash does that
> on the surface for you, and then makes the result match when it is smoothed.

*Made for*: body kits, aero parts, motorbike fairings, helmet accessories, replacement trims
and anything else you scan, reshape and print or send to CAD.

*What you get*

- **Cut Panel from Scan**: pick a panel on a fused scan and get just that panel, grown to its
  panel gaps, ragged edges trimmed, holes capped.
- **Cut Panel from Model**: take one panel from a game or render model, welded, with badge
  and lamp holes capped and its smooth shading kept.
- **Surface tools**: Draw Strip, Surface Extrude, Grid Fill, Bridge and Trace Guide all work
  on the surface, keep faces even and weld as they go. Mirror-aware.
- **Auto Quads**: an all-quad cage over an awkward panel in one click.
- **Fit to Subdivision**: the smoothed part lands on the original instead of shrinking.
  Typical result on a car boot lid: 0.3 to 0.6 mm average gap.
- **Measure Gap, Check Topology**: numbers, not guesswork.
- **Finish**: Finalise, Thicken for Print, Export DXF Lines for Fusion, SolidWorks and
  Onshape.
- **Claude skill**: ask Claude to rebuild a panel and watch it work in your Blender (needs a
  Blender MCP connection).

*Included*: the Blender extension (4.2 LTS and newer), the Claude skill, and the user guide.
Free updates for version 1.

*Licence*: GPL-3.0-or-later, like Blender. Buying supports development; the source is also on
GitHub.

**Tags:** retopology, scan, 3D scanning, body kit, hard surface, modelling, subdivision,
3D printing, CAD, DXF

**Gallery images:** the same as the Extensions screenshots, boot lid pair first.

**Product files to upload:** `retopodash-x.y.z.zip`, `retopodash-skill.zip`, and a PDF of the
docs (print `docs/` to PDF, or link to GitHub).
