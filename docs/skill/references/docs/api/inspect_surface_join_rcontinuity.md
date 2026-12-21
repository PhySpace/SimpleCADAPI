# inspect_surface_join_rcontinuity

## API Definition

```python
def inspect_surface_join_rcontinuity(support, edge, target, target_edge=None, *, samples=51, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import inspect_surface_join_rcontinuity`

## Description

Measure one join between trimmed faces, including the endpoints.
For each source sample, find the closest point on the same finite target
edge and evaluate both surfaces there. If the edge is omitted, the function
chooses one complete target boundary using five positions in both directions.
Pass the shared edge twice when checking the two incident faces after sewing.

The smaller angle between tangent planes is insensitive to normal reversal.
Curvature compares the two second fundamental forms in aligned orthonormal
frames. The reported jump is the Frobenius norm of their difference, including
along-edge, transverse and mixed terms. Inspect the transverse term separately
to diagnose a change across the seam.

Maxima cover sampled points only. Increase the sample count near a suspected
defect. For a position-only or tangent-only join, higher-order differences
can be expected. Convert the reported degrees to radians before comparing
with angular_tolerance.

## Parameters

### support

- **Type**: `Face`
- **Description**: Face from which to sample.

### edge

- **Type**: `Edge`
- **Description**: Regular trimmed edge of support.

### target

- **Type**: `Face`
- **Description**: Opposite face, such as a patch or blend.

### target_edge

- **Type**: `Edge | None`
- **Description**: Corresponding trim on target. Specify it to disambiguate repeated boundaries.

### samples

- **Type**: `int`
- **Description**: From 3 to 4097 positions uniformly spaced in normalized source curve parameter.

### op_id

- **Type**: `str | None`
- **Description**: Accepted by the common operator signature. Inspection records no modelling node.

## Returns

Dictionary with max_gap (model units), max_angle_deg (degrees), max_transverse_jump and max_curvature_jump (inverse model units). The samples list contains t in [0, 1], point in world coordinates, gap, angle_deg, transverse_jump and curvature_jump.

## Raises

- **SimpleCADError**: A trim is invalid or ambiguous, a frame is singular or samples is outside the allowed range.

## Examples

```python
import simplecadapi as s
from math import radians
def panel(xs, z):
    return s.make_bezier_surface_rface([[(x, y, z) for y in (0, 20)] for x in xs])
left, right = panel((-12, -4), 0), panel((4, 12), 2)
a = max(s.ql.edges().resolve(left), key=lambda e: e.get_center().x)
b = min(s.ql.edges().resolve(right), key=lambda e: e.get_center().x)
rails = [s.SurfaceBoundary(a, "G2", left), s.SurfaceBoundary(b, "G2", right)]
band = s.make_face_blend_rface(*rails, tension=(1.1, 0.95), op_id="shoulder")
report = s.inspect_surface_join_rcontinuity(left, a, band, samples=101)
worst = max(report["samples"], key=lambda row: row["curvature_jump"])
assert worst["curvature_jump"] == report["max_curvature_jump"]
assert radians(report["max_angle_deg"]) < 1e-4
print(worst["point"], report["max_gap"])
```
