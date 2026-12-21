# fillet_rsolid

## API Definition

```python
def fillet_rsolid(solid, edges, radius, *, result_tag=None, generated_faces_tag=None, strategy_auto_y_patch=False, end_radius=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import fillet_rsolid`

## Description

Round edges of one solid or the pieces returned by a splitting cut.
Use radius alone for constant rolling-ball fillets. Pass end_radius for a
linear radius law on each independent open edge. Measure the ends in increasing
curve parameter order, which may differ from the traversal of a face wire.

At a nearly tangent junction of concave and convex edges, two constant-radius
bands may be unable to meet. The default keeps a valid standard fillet. If the
standard result fails the junction checks, the kernel tries a pinch corner,
then a Y transition. At the pinch the two bands taper to a common point.
They meet the supports and each other with G1 continuity, but a crease can
remain where the taper starts. On a flush post at radius 5 the concave band
can have a crease of about 17 degrees. The kernel can distribute the crease
across both bands if the layout fails or the angle exceeds 30 degrees.

For a smoother junction, strategy_auto_y_patch gives priority to two G1
ribbons. They join the stopped bands to one another and to the supports.
Other edges use the standard algorithm. The ribbons carry the same fillet.patch
role as the bands. This strategy is included in the SDK build of OCCT 8.0.2.

## Parameters

### solid

- **Type**: `Solid | Sequence[Solid]`
- **Description**: One body or a list of pieces in output order.

### edges

- **Type**: `Sequence[Edge] | ShapeSelector`
- **Description**: Member edges. A selector resolves on each piece with cardinality checked across all pieces.

### radius

- **Type**: `float`
- **Description**: Positive radius in model units, used at the start of each selected edge.

### result_tag

- **Type**: `str | None`
- **Description**: Optional tag for the returned shape.

### generated_faces_tag

- **Type**: `str | None`
- **Description**: Tag applied to faces identified by the kernel as fillet patches.

### strategy_auto_y_patch

- **Type**: `bool`
- **Description**: Prefer the Y transition at eligible concave and convex junctions. Requires constant radius.

### end_radius

- **Type**: `float | None`
- **Description**: Positive final radius in model units. Omit for closed edges, tangent chains or the Y strategy.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

Rounded Solid or a list of solids in input order. A piece with no selected edges is unchanged.

## Raises

- **SimpleCADError**: The radii or selection are invalid, a variable round spans a chain, or the kernel cannot build a valid fillet.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 40)
rail = next(e for e in s.ql.edges().resolve(stock)
            if e.get_center().x > 19 and e.get_center().z > 39)
rounded = s.fillet_rsolid(stock, [rail], 2, end_radius=6, generated_faces_tag="round")
assert rounded.get_volume() < stock.get_volume()
assert len(s.ql.faces().where(s.ql.tag("round")).resolve(rounded)) == 1
```
