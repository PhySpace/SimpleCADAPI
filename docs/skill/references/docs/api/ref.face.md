# ref.face

## API Definition

```python
def ref.face(feature: str = '', op: Operation = '', *, op_id: Optional[str] = None, graph_id: Optional[str] = None, from_input: Optional[str] = None, source_role: Optional[str] = None, source: Optional[ElementRef] = None, role: Optional[str] = None, ordinal: Optional[int] = None, topo: Optional[str] = None, occurrence: int = 0, slot: Optional[int] = None, piece: Optional[int] = None, follow: Follow = 'identity', guard: Optional[Guard] = None, digest: Optional[str] = None, naming: int = 1) -> ElementRef
```

*Source: ref.py*

## Import Surface

- stable references: `import simplecadapi as scad` then `scad.ref.face(...)`

## Description

A face at an operation output, optionally identified by a contributing input.

Use a unique output role, or pair ``from_input`` with a source when selecting a contribution.
If several tools have the same side role, pass ``source`` for the intended tool. A named role
matching several entities at the operation is ambiguous even if a later step removes all but one.

## Parameters

### feature

- **Description**: The feature (cell) the face was made in: the editor's feature slug, or the cell's namespace.

### op

- **Description**: A named operation, output or role handle, or the recorded operation type for a literal reference.

### graph_id

- **Description**: The model graph to rebind in, required with a literal op_id. A handle supplies both.

### op_id

- **Description**: The explicit operation id, scoped by graph_id. Missing ids fail closed.

### from_input

- **Description**: Match the contribution of an input such as ``"tool"`` or ``"profile"`` at this operation.

### source_role

- **Description**: Match this kernel role of the contributing parent, such as ``"cylinder.side"``.

### source

- **Description**: Alternatively, match a single input element reference, such as a profile edge.

### role

- **Description**: Its kernel role (``"box.top"``, ``"extrusion.end"``); ``ordinal`` says which when several share it.

### ordinal

- **Description**: Zero-based position. Omit to require a unique named match. Legacy keys default to zero.

### topo

- **Description**: For a face without a role: its position in the op's output (``"face_5"``); give a ``guard`` with it.

### occurrence

- **Description**: Which of the feature's *op* operations feeding the shape (0: the first).

### slot

- **Description**: The output of that operation (an operation that makes several solids has one per solid).

### piece

- **Description**: The chosen piece once the face has been split (in the order the split error lists them).

### follow

- **Description**: ``"identity"``; ``"derived"`` also follows into what the face generated.

### guard

- **Description**: ``(geometry type, (x, y, z), area[, normal])`` of the face when it was picked.

### digest

- **Description**: The operation's parameter digest, only when two operations share its name in the feature.

### naming

- **Description**: The naming version the reference was made under (1).

## Returns

ElementRef: The reference; resolve it with ``.one(shape)`` / ``.all(shape)`` / ``.resolve(shape)``.

## Examples

```python
>>> top = scad.ref.face(op=stock.op_handler, role="box.top")
>>> wall = scad.ref.face(op=cut.op_handler, from_input="tool", source_role="cylinder.side")
>>> wall.one(part).get_area()
```
