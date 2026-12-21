# make_surface_patch_rface

## API Definition

```python
def make_surface_patch_rface(boundaries, *, points=[], settings=None, holes=[], tag_prefix=None, strategy_graph_patch=False, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_surface_patch_rface`

## Description

Fill a boundary loop with one face. Set a separate continuity level on
each SurfaceBoundary. The default plate solver fits the boundaries and can
also use interior points. A fit can change the edge curves. Check the joins
before and after sewing. For one intact inner loop on a carrier, use
make_patch_from_hole_rface. For a shared profile and guide network, see
make_gordon_surface_rface.

The optional graph patch uses a degree-8 variational surface trimmed by the
projected loop. It needs one ordered closed loop of 3 to 64 edges and a support
for every edge. The loop must project onto a single plane without folding.
Planar supports can be matched exactly. On curved supports the kernel checks
position within 1e-3 mm, normals within 1e-3 radians for G1 and G2, and a
5% curvature criterion for G2. The resulting edge tolerances account for
the residual gap. This strategy is included in the SDK build of OCCT 8.0.2.

## Parameters

### boundaries

- **Type**: `Sequence[SurfaceBoundary]`
- **Description**: Boundary edges with individual G0, G1 or G2 constraints. Use the owning face as support for G1 and G2.

### points

- **Type**: `Sequence[tuple[float, float, float]]`
- **Description**: Optional interior position constraints in model coordinates.

### settings

- **Type**: `SurfaceFillingSettings | None`
- **Description**: Controls for the default plate solver.

### holes

- **Type**: `Sequence[Wire]`
- **Description**: Inner trimming wires on the fitted face.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### strategy_graph_patch

- **Type**: `bool`
- **Description**: Use the graph patch solver. Leave points, settings and holes unset.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

One fitted Face. The supporting faces remain separate and unchanged.

## Raises

- **SimpleCADError**: A required support is missing, constraints are incompatible or the solver cannot represent the loop.

## Examples

```python
import simplecadapi as s
plate = s.cut_rsolid(s.make_box_rsolid(40, 40, 5), s.make_box_rsolid(10, 10, 9, (0, 0, -2)))
top = max(s.ql.faces().resolve(plate), key=lambda f: f.get_center().z)
rim = [e for e in s.ql.edges().resolve(top)
       if max(abs(e.get_center().x), abs(e.get_center().y)) < 6]
assert len(rim) == 4
orders = ("G0", "G1", "G2", "G1")
loop = [s.SurfaceBoundary(e, order, top) for e, order in zip(rim, orders)]
patch = s.make_surface_patch_rface(loop, op_id="cap")
assert abs(patch.get_area() - 100) < 1e-5
```
