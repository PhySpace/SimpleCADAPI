# Surface editing with measurable joins

Decision of 2026-12-21, on feat/ophandler after the OCCT 8.0.2 migration.

The owner asked for functional operations to remove faces, patch openings, choose continuity, round
edges and blend faces. The useful outcome is a sequence a designer can run and inspect. Zebra stripes,
the modelling steps and the actual code are primary evidence. A request for G2 alone proves nothing.
Keep construction and diagnostics separate. Keep the result of each operation available for comparison.

## Acceptance cases, planned before implementation

| Model | Build and inspect | Checks |
| --- | --- | --- |
| Three-way corner | Round intersecting edges, open the corner, rebuild a transition between the exposed edges, patch the remaining loop, sew. Step through the Python that made each stage. | Validate the body before and after, count free loops and measure all patch joins. |
| Pipe tee | Intersect the outside cylinders, round the junction, bore both passages and section the result. | Three open ports into one passage, positive material volume, wall sections and a valid solid. |
| Door skin | Bridge two crowned panels with identical rails at G0, G1 and G2. Compare the same view and light. | Check both joins independently for gap, tangent-plane angle and signed transverse normal curvature jump. Include an intentionally poor join. |
| Fading feature | Vary the height of a ridge and the surrounding surface along the panel, preserving a regular underlying surface. Show transverse sections. | Measure section heights and check the value and first two derivatives at the fade-out. |
| Repair coupons | Heal a variable round, restore a cylindrical opening on its original surface. | Unchanged sources, removed/retained face history, recovered volume, area and sewing. |

Default to view-dependent reflected stripes with independent direction and density. Keep per-face
normals separate, with a seam overlay that can be turned off. Show units, sample counts and maxima.
Do not infer global fairness or Class A certification from discrete samples or a rendering.
Use only actual SDK results in the interactive page. Keep the build reproducible and the page usable offline.

## Baseline and choices

* OCCT 8.0.2 with surfacing-6 passes the direct variable round, defeaturing and cylindrical trim
  probes in src/cpp/patches/occt/tests/surfacing.cxx. Expose them and verify at the SDK boundary.
  Change the kernel if a reproducer isolates a defect there.
* A missing patch and a healed solid have different topology. Use distinct return types and preserve
  actual history. A skipped removal or disconnected shell is a failure.
* Existing SurfaceBoundary accepts C0/G1/G2. Preserve C0 spelling, add G0, and reuse the same
  boundary abstraction for two-sided transitions. Reuse an exact underlying surface only on explicit
  request and a whole inner loop. A fitted filling can depart from that surface.
* A position-only seam test misses kinks. A normal-only test misses curvature jumps. Evaluate the
  underlying surfaces at trimmed boundaries, independently of the display mesh.

## What the examples established

The two sides of the door shoulder measured a worst normal angle of 0.00184 degrees with the
initial derivative tolerances, despite a gap below 1e-6 mm. Separate angle and curvature tolerances
brought that angle below 0.000013 degrees in the recorded example. A stricter position tolerance alone
could not address it. Expose all three and sample between fitted sections.

The rounded enclosure uses a G2 band and G1 caps. A constrained plate with degree 4 and tighter
filling controls met the corner checks. Sewing at 1e-5 mm produced a valid closed solid. Measuring the
shared trims again after sewing matters because their representations can change. The graph patch
declines this particular loop within its fit limits. These cases required no further kernel changes.

Each demo step uses the actual SDK output. The viewer samples a reflected environment from separate
per-face normals. Its plots use the analytic derivatives from the B-rep. The builder checks validity,
and the offline browser check verifies the scripts, stage selection, lighting and comparisons.

## Documentation checks

Keep the parameter descriptions and runnable examples in the SDK docstrings so the generated
API reference and Python help describe the same behaviour. Run each rendered example in isolation.
The workflow guide also rebuilds the enclosure and checks all eight final joins. This catches changes
to selection, trim ownership and tolerances that a signature comparison alone cannot detect.

## Corner stability across builds

The original 61 points per curve and five iterations sometimes made the
plate solve slow or unstable when the radius changed by a fraction of a
nanometre. A single iteration with 25 points per curve passed 21 radii from
14 − 1e-9 mm to 14 + 1e-9 mm in WSL. On the corrected kernel, the worst
sampled cap gap was below 3.26e-6 mm and the worst angle below 0.00053°.
Keep the 101 samples per join and the original acceptance thresholds.
Check the standalone caps and finished solid with the exact OCCT method.
See [the kernel record](occt-8-0-2.md) for the separate trim tolerance fix.

## Commit subjects

* DECISION: Separate open shells from healed solids and track variable edge rounds
* DECISION: Construct and measure surface transitions from their support boundaries
* DECISION: Let the modeller set separate fit tolerances for angle and curvature
* DECISION: Verify surface workflows with executable modelling examples and reflected stripes
* DECISION: Run the surface API examples and measure the finished part in the editing guide
* DECISION: Check the intersecting fillet with a stable plate fit and exact trim validation
