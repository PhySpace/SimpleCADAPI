# fill_holes_rshell

## API Definition

```python
def fill_holes_rshell(shell, hole_indices=None, *, tolerance=1e-06, settings=None, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import fill_holes_rshell`

## Description

Fit a position-constrained face to each selected free loop and sew the result.
Use make_surface_patch_rface when particular edges need G1 or G2 support.
Use make_patch_from_hole_rface to restore an inner loop on its exact carrier.

## Parameters

### shell

- **Type**: `Shell`
- **Description**: Input shell. The operation leaves it unchanged.

### hole_indices

- **Type**: `Sequence[int] | None`
- **Description**: Zero-based indices into free_boundaries_rwirelist, with negative indexing from the end. None selects every boundary. Each selected wire must be closed.

### tolerance

- **Type**: `float`
- **Description**: Positive finite tolerance in model units for extracting boundaries and sewing.

### settings

- **Type**: `SurfaceFillingSettings | None`
- **Description**: Optional plate solver controls for each fill. The effective 3D tolerance is the smaller of tolerance_3d and the sewing tolerance.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

Valid sewn Shell. Other openings may remain when filling only selected loops.

## Raises

- **SimpleCADError**: A selected wire is open, an index is invalid or a fill cannot be fitted and sewn.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 10)
lid = s.ql.faces().where(s.ql.output_role("box.top")).exactly(1)
skin = s.open_shell_rshell(stock, lid, op_id="open")
assert len(s.free_boundaries_rwirelist(skin)) == 1
closed = s.fill_holes_rshell(skin, hole_indices=[0])
assert not s.free_boundaries_rwirelist(closed)
```
