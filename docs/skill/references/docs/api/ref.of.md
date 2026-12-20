# ref.of

## API Definition

```python
def ref.of(entity: Any, shape: Any, *, follow: Follow = 'identity', guard: bool = True) -> ElementRef
```

*Source: ref.py*

## Import Surface

- stable references: `import simplecadapi as scad` then `scad.ref.of(...)`

## Description

Capture the birth of a face, edge, vertex or solid in recorded topology history.

A picked hole wall can trace back to its cylinder tool. Use ``ref.face(op=cut.op_handler,
from_input="tool", source_role="cylinder.side")`` to follow the cut when the tool changes.
An explicit id on the producer anchors the reference in its model graph across rebuilds.
An edge uses its incident faces when they identify it, and its own birth otherwise.

## Parameters

### entity

- **Description**: The picked face, edge, vertex or solid.

### shape

- **Description**: A recorded shape (made inside a ``GraphSession`` or a notebook cell) it belongs to.

### follow

- **Description**: Stored in the reference (see :func:`face`).

### guard

- **Description**: Store the entity's geometric fingerprint (the default; needed for an entity without a kernel role).

## Returns

ElementRef: ``repr()`` is the code that makes the same reference.

## Raises

- **ValueError**: *shape* was not recorded, or *entity* is not part of a recorded output upstream of it.
