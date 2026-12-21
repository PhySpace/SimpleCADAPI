# open_shell_rshell

## API Definition

```python
def open_shell_rshell(body, faces, *, result_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import open_shell_rshell`

## Description

Remove selected faces from a solid or shell and keep one connected open shell.
The surviving faces keep their surfaces and trims. This operation adds no thickness
and leaves the source unchanged. Topology references to removed faces record deletion.
Use defeature_rsolid to extend the neighbours and recover a solid.

## Parameters

### body

- **Type**: `Solid | Shell`
- **Description**: Source of the faces to keep.

### faces

- **Type**: `Sequence[Face] | ShapeSelector`
- **Description**: Nonempty selection of distinct faces belonging to body. Leave at least one face and one connected skin.

### result_tag

- **Type**: `str | None`
- **Description**: Optional tag for the returned shape.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

Shell with the selected faces omitted. Inspect its openings with free_boundaries_rwirelist.

## Raises

- **SimpleCADError**: The selection is invalid, removes every face or leaves disconnected components.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 10)
lid = s.ql.faces().where(s.ql.output_role("box.top")).exactly(1)
skin = s.open_shell_rshell(stock, lid, op_id="open")
assert len(s.ql.faces().resolve(stock)) == 6
assert len(s.ql.faces().resolve(skin)) == 5
assert len(s.free_boundaries_rwirelist(skin)) == 1
```
