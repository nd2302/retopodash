# Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| "Set a Reference object" | Pick the reference in the RetopoDash panel, or select it and click the eyedropper |
| A drawn stroke is refused: "mirrored side" | You drew on the other half; draw on the half you are building |
| Grid Fill refuses: "outer border" | That loop surrounds existing faces. Extrude it outwards instead, or pick the hole's own border |
| Grid Fill twists a patch | It picked the wrong corners. Make opposite sides the same length in segments, or (scripting) pass `corners=` |
| Rows bunch up or fan out | Run Space Evenly on the border, or lower the extrude distance. On rough scans tick Noisy Scan |
| Too many or no orange guides | Raise or lower Crease Angle; on scans raise Noise Smoothing; raise Min Length to drop speckles |
| The retopo flickers through the reference | Increase the Shrinkwrap offset slightly, or turn on In Front |
| Shape changes snap back | The Shrinkwrap is still on: Finalise Mesh, or turn the modifier off |
| The subdivided part looks shrunk or soft | Run Fit to Subdivision |
| Ripples after fitting a game model | The model's facets are showing: cut the panel with Cut Panel from Model (it keeps the shading normals), and keep Ignore Facets at 0.5 or above |
| Cut Panel from Scan takes the whole scan | The gaps are too shallow for the setting: lower Sensitivity, widen Gap Width, or keep Stay on This Side on |
| Cut Panel from Scan stops after a small patch | Raise Sensitivity, or turn Trim Slivers down |
| Auto Quads fails: "needs a clean, manifold surface" | Cut the panel again with Trim Slivers on; very thin or self-touching regions confuse QuadriFlow |
| Auto Quads leaves a narrow tip bare | Extend it with Surface Extrude from the cage's border |
| The grid shows in Object Mode | The retopo object's Wireframe display is on by design; untick it in Object Properties > Viewport Display |

Still stuck? [Open an issue](https://github.com/nd2302/retopodash/issues) with your Blender
version, what you clicked and a screenshot.
