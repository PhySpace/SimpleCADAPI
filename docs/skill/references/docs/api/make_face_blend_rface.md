# make_face_blend_rface

## API Definition

```python
def make_face_blend_rface(first, second, *, tension=[1.0, 1.0], reverse=None, tolerance=1e-06, angular_tolerance=0.0001, curvature_tolerance=0.0001, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_face_blend_rface`

## Description

Build a transition face across the gap between two open edges (rails).
Choose continuity independently on each side. For G1 and G2, the support
face determines how the transition leaves its trim. The rails are paired by
normalized curve parameter. Uneven parameter spacing can twist the blend.

The fitter uses degree-five cross sections and refines along the rails,
up to 257 sections. It checks intermediate samples for the requested orders.
Inspect both joins and reflected stripes before sewing. Reduce tension or
check the endpoint pairing if the surface folds.

## Parameters

### first

- **Type**: `SurfaceBoundary`
- **Description**: Regular open rail with G0, G1 or G2 continuity.

### second

- **Type**: `SurfaceBoundary`
- **Description**: Opposing open rail. Each G1 or G2 rail needs its own support face.

### tension

- **Type**: `tuple[float, float]`
- **Description**: Two positive scale factors for cross derivatives, in rail order. The local distance between rails sets the length scale.

### reverse

- **Type**: `bool | None`
- **Description**: None minimizes the sum of paired endpoint distances. True reverses the second rail and False keeps its parameter direction.

### tolerance

- **Type**: `float`
- **Description**: Positive maximum sampled position error in model units.

### angular_tolerance

- **Type**: `float`
- **Description**: Positive maximum tangent-plane angle in radians on G1 and G2 rails.

### curvature_tolerance

- **Type**: `float`
- **Description**: Positive maximum sampled curvature jump in inverse model units on G2 rails.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

A separate Face spanning both rails. The input supports keep their trims.

## Raises

- **SimpleCADError**: The rails are incompatible, a required support is missing, a scale is invalid or the fit cannot meet its tolerances.

## Examples

```python
import simplecadapi as s
def panel(xs, z):
    return s.make_bezier_surface_rface([[(x, y, z) for y in (0, 20)] for x in xs])
left, right = panel((-12, -4), 0), panel((4, 12), 2)
a = max(s.ql.edges().resolve(left), key=lambda e: e.get_center().x)
b = min(s.ql.edges().resolve(right), key=lambda e: e.get_center().x)
rails = [s.SurfaceBoundary(a, "G2", left), s.SurfaceBoundary(b, "G2", right)]
band = s.make_face_blend_rface(*rails, tension=(1.1, 0.95), op_id="shoulder")
for rail in rails:
    join = s.inspect_surface_join_rcontinuity(rail.support, rail.edge, band, samples=101)
    assert join["max_gap"] < 1e-6
    assert join["max_curvature_jump"] < 1e-4
```
