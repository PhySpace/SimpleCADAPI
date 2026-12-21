# make_patch_from_hole_rface

## API Definition

```python
def make_patch_from_hole_rface(support, rim_edge, *, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_patch_from_hole_rface`

## Description

Restore one hole in a single trimmed face on its original surface.
Any one edge of the inner wire identifies the whole loop. The new patch
uses that surface, the same boundary edges and their curves in surface
parameter space, with the loop orientation reversed. There is no fit.
For a gap spanning several supports, use make_surface_patch_rface.

## Parameters

### support

- **Type**: `Face`
- **Description**: Trimmed face containing the complete hole.

### rim_edge

- **Type**: `Edge`
- **Description**: Actual edge of one closed inner wire on support. An edge of the outer wire cannot identify a hole.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

Separate Face occupying the hole. Sew it to the support to join their topology.

## Raises

- **SimpleCADError**: The edge does not identify a unique inner loop or the patch is invalid.

## Examples

```python
import simplecadapi as s
plate = s.cut_rsolid(s.make_box_rsolid(40, 40, 5), s.make_box_rsolid(10, 10, 9, (0, 0, -2)))
top = max(s.ql.faces().resolve(plate), key=lambda f: f.get_center().z)
rim = [e for e in s.ql.edges().resolve(top)
       if max(abs(e.get_center().x), abs(e.get_center().y)) < 6]
assert len(rim) == 4
cap = s.make_patch_from_hole_rface(top, rim[0], op_id="restore")
assert abs(cap.get_area() - 100) < 1e-8
for edge in rim:
    join = s.inspect_surface_join_rcontinuity(top, edge, cap, edge)
    assert join["max_gap"] < 1e-8
```
