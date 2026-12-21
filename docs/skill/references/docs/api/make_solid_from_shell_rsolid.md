# make_solid_from_shell_rsolid

## API Definition

```python
def make_solid_from_shell_rsolid(shell, *, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_solid_from_shell_rsolid`

## Description

Create an oriented solid from a shell enclosing one volume.
Inspect free boundaries before conversion and sew any remaining openings.
The conversion validates the shell, orients the material and checks volume.

## Parameters

### shell

- **Type**: `Shell`
- **Description**: One valid, closed shell.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

A valid Solid with positive finite volume.

## Raises

- **SimpleCADError**: The shell is open, invalid or cannot be oriented to enclose positive volume.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 10)
lid = s.ql.faces().where(s.ql.output_role("box.top")).exactly(1)
skin = s.open_shell_rshell(stock, lid, op_id="open")
closed = s.sew_faces_rshell([skin, lid.resolve(stock)[0]])
assert not s.free_boundaries_rwirelist(closed)
part = s.make_solid_from_shell_rsolid(closed, op_id="finish")
assert abs(part.get_volume() - stock.get_volume()) < 1e-6
```
