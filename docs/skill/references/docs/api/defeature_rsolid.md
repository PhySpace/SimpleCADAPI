# defeature_rsolid

## API Definition

```python
def defeature_rsolid(body, faces, *, result_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import defeature_rsolid`

## Description

Remove a feature and close the resulting gap by extending neighbouring faces.
Select the complete feature, including all bands and corner faces of a round.
The source solid stays unchanged. Use open_shell_rshell when a new patch will
replace the removed faces.

## Parameters

### body

- **Type**: `Solid`
- **Description**: Original closed body.

### faces

- **Type**: `Sequence[Face] | ShapeSelector`
- **Description**: Distinct member faces to remove. Include all walls and the floor of a blind pocket.

### result_tag

- **Type**: `str | None`
- **Description**: Optional tag for the returned shape.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

One healed Solid. Removed faces have a deletion event in topology history.

## Raises

- **SimpleCADError**: The selection is invalid, the kernel skips a removal or the remaining faces cannot form a valid solid.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 40)
rail = next(e for e in s.ql.edges().resolve(stock)
            if e.get_center().x > 19 and e.get_center().z > 39)
rounded = s.fillet_rsolid(stock, [rail], 2, end_radius=6, generated_faces_tag="round")
rounds = s.ql.faces().where(s.ql.tag("round"))
restored = s.defeature_rsolid(rounded, rounds, op_id="heal")
assert abs(restored.get_volume() - stock.get_volume()) < 1e-6
assert rounded.get_volume() < stock.get_volume()
```
