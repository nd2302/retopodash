# Working from a 3D scan

![Side fairing cut out of a bike scan](images/r1-cut-panel.png)

## 1. Bring it in at the right size

Most scanners export millimetres. If the dimensions read like 1020 x 1540 x 1610 for a
motorbike, pick the scan as the Reference (eyedropper in the RetopoDash panel) and run
**Prepare Scan...** with *Imported In: Millimetres* (it can also centre the scan).

## 2. Cut the panel out

A scan is one fused surface: the panel you want is joined to its neighbours, the frame and
whatever else was in view. Put the 3D cursor on the panel (**Shift+right-click**), select the
scan and run **Cut Panel from Scan**. It grows outwards from the cursor and stops where the
surface folds into a panel gap, a step or a sharp crease.

![Where the scan folds: green is smooth, red is a gap or crease](images/r1-gap-map.png)

Tune it in the **Adjust Last Operation** panel (bottom left):

| Setting | Use it when |
| --- | --- |
| **Sensitivity** | Lower it if the region leaks into the next panel; raise it if it stops short on a noisy scan |
| **Gap Width** | About the width of the panel gaps on your scan (6 mm is typical for bikes) |
| **Stay on This Side / Max Turn** | Keeps returns and flanges that wrap round the back out of the panel |
| **Trim Slivers** | Trims ragged strips narrower than about twice this off the edge |

Holes inside the panel (vents, badges, spots the scanner missed) are capped with smooth
patches. The cut panel becomes the reference; the scan is hidden, not changed.

## 3. Lay the cage

- **Auto Quads** lays an all-quad cage over the whole panel in one go. Good for awkward,
  organic outlines. Narrow tips can be left uncovered: extend them with Surface Extrude.
- For a deliberate edge flow (character lines you will reshape, openings you will cut),
  create a **New Retopo Object** and lay the lines yourself. *Find Creases* with *Noise
  Smoothing* 2 to 6 and *Crease Angle* 15 to 25 gives cleaner guides on scans.

## 4. Fit and measure

**Fit to Subdivision** with its default *Ignore Facets* of 0.5 keeps scanner noise out of the
cage while following the real shape. Logos and bolt dimples are smoothed over, which is what
you want for a body-kit base. **Measure Gap** then tells you how close you are.

![The scan panel (left) and the rebuilt, fitted panel (right)](images/r1-before-after.png)

## Tips

- Scans of glossy or black parts have holes and noise: a light spray of scanning powder
  helps more than any setting.
- If the panel gaps did not scan, *Cut Panel from Scan* has nothing to stop at. Lay a strip
  along the gap by hand instead and fill from there.
- For fitment, scan the mounting points as well as the visible surface.
