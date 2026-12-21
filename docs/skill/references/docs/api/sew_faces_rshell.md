# sew_faces_rshell

## API Definition

```python
def sew_faces_rshell(faces, *, tolerance=1e-06, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import sew_faces_rshell`

## Description

Join incident faces and shells into one shell. Sewing can change trims.
Use an assembly tolerance appropriate for the measured gaps and smaller
than details that must stay distinct. Recheck the joined edges afterwards.

## Parameters

### faces

- **Type**: `Sequence[Face | Shell]`
- **Description**: Connected collection of faces or shells, for example a retained skin and its replacement faces.

### tolerance

- **Type**: `float`
- **Description**: Positive finite sewing tolerance in model units.

### tag_prefix

- **Type**: `str | None`
- **Description**: Prefix for the result tag, followed by a dot and the shape kind.

### op_id

- **Type**: `str | None`
- **Description**: Stable operation ID for replay and selection. Use a distinct ID for each modelling step.

## Returns

One connected Shell, which can still be open. Check free_boundaries_rwirelist before solidifying.

## Raises

- **SimpleCADError**: The tolerance is invalid or sewing cannot produce a single shell.

## Examples

```python
import simplecadapi as s
stock = s.make_box_rsolid(40, 25, 10)
lid = s.ql.faces().where(s.ql.output_role("box.top")).exactly(1)
skin = s.open_shell_rshell(stock, lid, op_id="open")
closed = s.sew_faces_rshell([skin, lid.resolve(stock)[0]], tolerance=1e-6)
assert not s.free_boundaries_rwirelist(closed)
```
