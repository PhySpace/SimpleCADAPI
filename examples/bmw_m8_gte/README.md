# BMW M8 GTE exterior study

Open [index.html](index.html) locally in a current Chromium browser. Drag to orbit, scroll to zoom
and use the view and finish controls. Open **图层与测量** for individual layers, measured joins,
a colored STEP, a native BREP and the measurements file. The page includes all its data.

## Rebuild

From a working checkout with the SimpleCADAPI native extension installed, run

```sh
uv run --no-sync --with scipy python examples/bmw_m8_gte/build.py
```

The builder writes the model files and measurements in `examples/bmw_m8_gte/out/` and regenerates
the page. SciPy is local to this example. Use `--page-only` to restyle the existing output.
The script builds a mixed set of solid and surface objects. The product notebook format expects
a single solid per part. Export here uses the SDK's bundled OCCT XCAF bindings so the separate
sheet surfaces and material groups can travel together.

## Geometry and limits

The reference is the 2017 IAA launch car. [BMW's launch specifications](https://www.press.bmwgroup.com/canada/article/detail/T0274518EN/innovative-technology-for-a-new-legend%3A-the-new-bmw-m8-gte?language=en)
give a length of 4,980 mm excluding the wing, 2,046 mm width across the body, 2,224 mm across
mirrors, a variable height of 1,212 mm and a 2,880 mm wheelbase. Front and rear tire sizes follow
the published 30/68 and 31/71 R18 designations. Section shapes, track, shut lines, mirror housings,
lights, wheels and aero details are estimates from [launch photos](https://www.whichcar.com.au/news/frankfurt-motor-show/2017-frankfurt-motor-show-bmw-m8-gte-previews-halo-road-cars-looks).
The study reconstructs the exterior only. It contains no manufacturer CAD data. Racing graphics
are procedural viewport shading. Small fittings and overlaps are illustrative. This model does
not specify panel thicknesses, manufacturing geometry, mechanical travel or homologation.

- `body.py` defines transverse profiles at 17 longitudinal stations. Interpolating homologous
  poles creates cubic Bezier spans. The main body closes as a solid before wheel and duct cuts.
- `glasshouse.py`, `nose.py` and `details.py` add the cabin, headlight guides, shutters and trim.
  `wheels.py` builds revolved tires, wheels and brakes. `tail.py` builds a diffuser and uses
  `make_face_blend_rface` between two wing supports with G2 boundary conditions.
- `build.py` checks the envelope, static wheel clearance, positive main body volume and exact
  BRep validity. Ten sampled joins cover selected longitudinal body and glazing sections
  before trimming, and the wing blend. These measurements cannot certify continuity of the entire vehicle.
- `exchange.py` reopens the BREP at native tolerances. The colored STEP passes the standard OCCT
  check with matching face and solid counts. STEP import resets some edge tolerances. In the supplied
  build 74 faces on the main solid fail OCCT's exact check at those imported tolerances.
  The largest discrepancy sampled on those trims is about 0.0000273 mm. A separate in-memory copy
  passes the exact check at the file's 0.001 mm exchange precision. The test leaves the exported
  files unchanged. Use the native BREP when original per-edge tolerances matter.
