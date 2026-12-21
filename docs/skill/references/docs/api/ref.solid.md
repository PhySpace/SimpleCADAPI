# ref.solid

## API Definition

```python
def ref.solid(feature: str = '', op: Operation = '', *, op_id: Optional[str] = None, graph_id: Optional[str] = None, topo: str = 'solid_0', occurrence: int = 0, slot: Optional[int] = None, piece: Optional[int] = None, guard: Optional[Guard] = None, digest: Optional[str] = None, naming: int = 1) -> ElementRef
```

*Source: ref.py*

## Import Surface

- stable references: `import simplecadapi as scad` then `scad.ref.solid(...)`

## Description

A solid (body) at an operation output. Use ``op=body.op_handler`` for a named producer.

A solid has no kernel role: it is named by its position in the output of the operation that made it (``slot``: a
cut that splits a body outputs its pieces in order, by centre then size) and checked by its ``guard``
(``("SOLID", centre, volume)``).  Through later operations it is followed like a face: a fillet, a shell or a move
continues it, a union merges it, a cut that splits it splits it (``piece`` then says which piece is meant).  Resolve
it in a solid, or in the pieces of a split body (a list of solids).

## Examples

```python
>>> left = scad.ref.solid("slot", "make_cut_rsolid_list", slot=0, guard=("SOLID", (-10.5, 0, 5), 1900))
>>> left.one(pieces)            # the solid of the pieces it names
```
