# free_boundaries_rwirelist

## API Definition

```python
def free_boundaries_rwirelist(shell, *, tolerance=1e-06, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import free_boundaries_rwirelist`

## Description

Find the open and closed wires formed by free edges of a shell.
Use the same tolerance for discovery and fill_holes_rshell so that the
indices refer to the same boundaries. Recompute indices after edits.

## Parameters

### shell

- **Type**: `Shell`
- **Description**: Input shell. The operation leaves it unchanged.

### tolerance

- **Type**: `float`
- **Description**: Positive finite boundary analysis tolerance in model units.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

A list of unique Wire objects. An empty list means there are no free boundaries. Solidification also checks validity and orientation.

## Raises

- **SimpleCADError**: The shell or the boundary analysis tolerance is invalid.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 10)
lid = s.ql.faces().where(s.ql.output_role("box.top")).exactly(1)
skin = s.open_shell_rshell(stock, lid, op_id="open")
openings = s.free_boundaries_rwirelist(skin)
assert len(openings) == 1 and openings[0].is_closed()
```
