# Working from a downloaded model

Game and render models are usually one big triangulated body with split vertices along
every seam, holes for badges and lamps, and smooth shading faked with custom normals. Editing
them directly folds and tears; RetopoDash rebuilds a panel on top instead.

## 1. Cut the panel out

Put the 3D cursor on the panel (**Shift+right-click**), select the model and run **Cut Panel
from Model**. You get a copy of the connected panel under the cursor:

- **Welded**, so seams no longer split it.
- **Holes capped** with patches that carry on the panel's curvature, so nothing sinks into a
  badge or camera hole.
- **Shading normals kept**, so Fit to Subdivision follows the smooth surface you see in the
  viewport, not the flat facets underneath.

The copy becomes the reference; the model is hidden, not changed.

## 2. Lay the cage

Panels such as boot lids, bonnets and bumpers have clear character lines. Split the panel
along them into four-sided patches, give opposite sides the same number of segments and grid
fill each patch. A lip or ducktail gets rows bunched towards it if you fill with *adapt*
(scripting) or extrude a couple of closely spaced rows by hand.

For awkward outlines, **Auto Quads** is the quick route.

## 3. Fit and measure

**Fit to Subdivision**, then **Measure Gap**. On a boot lid rebuilt this way the smoothed
result sat 0.3 to 0.6 mm from the stock surface on average, against 1 to 2 mm (and up to
12 mm at the lip) for the same cage left on the surface and subdivided.

## Respect the source

Many downloadable models, especially ones taken from games, may not be used commercially.
Check the model's licence before you sell parts or renders based on it.
