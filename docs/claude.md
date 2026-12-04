# Using RetopoDash with Claude

RetopoDash includes a Claude skill: written instructions that teach Claude how to plan a
panel layout, drive the add-on through its Python API, check the topology and show you the
result. With it you can ask for things like:

- "Cut the side fairing out of this scan and rebuild it as a clean quad panel I can print."
- "Rebuild the boot lid of this model so it matches the stock shape when subdivided."
- "Check my retopo, tell me what's wrong and fix the n-gons."
- "Export this panel as DXF in millimetres for Fusion."

Claude works in your open Blender file, shows screenshots as it goes and reports how far the
result is from the reference in millimetres. It never saves your file, deletes your objects or
installs anything without asking.

## What you need

1. **Blender 4.2 or newer with RetopoDash installed** (see the [README](../README.md#install)).
2. **Blender connected to Claude through an MCP server.** Either:
   - the official **Blender** connector from Blender Lab, listed in Claude's connector
     directory (set-up instructions are on its listing and at blender.org/lab), or
   - the community [blender-mcp](https://github.com/ahujasid/blender-mcp) server.

   Both let Claude run Python in your Blender session and take viewport screenshots, which
   is all the skill needs. Read the security note that comes with whichever you choose: an
   MCP server runs the code Claude writes inside Blender.
3. **The RetopoDash skill** added to Claude:
   - **Claude apps (claude.ai, desktop):** download `retopodash-skill.zip` from the
     [latest release](https://github.com/nd2302/retopodash/releases/latest), then in Claude go
     to **Customize > Skills**, click **+**, **Create skill**, **Upload a skill**, and choose
     the zip. Skills need *Code execution and file creation* turned on in Settings >
     Capabilities.
   - **Claude Code:** copy the `skill/retopodash` folder to `~/.claude/skills/retopodash`
     (or to `.claude/skills/retopodash` inside a project).

## How a session goes

1. Claude checks it can reach Blender and that RetopoDash is installed.
2. It looks at the reference (size, units, symmetry) and, on a scan or model, cuts the panel
   you asked for out into a clean reference.
3. It proposes the layout, for example the outline, the edges of openings and the character
   lines, and asks which part you want if that is unclear.
4. It builds, checks and fits, sending screenshots and the measured gap.
5. It asks before baking anything (Finalise, Thicken) and leaves the new open border selected
   so you can carry on by hand.

## Tips

- Keep the scene tidy: Claude finds parts faster when objects have sensible names.
- Big scans (over a million triangles) are fine, but each step can take a few seconds.
- With several 3D viewports open, Claude aims and screenshots the first one in the window.
