# ref.vertex

## API Definition

```python
def ref.vertex(feature: str = '', op: Operation = '', *, op_id: Optional[str] = None, graph_id: Optional[str] = None, from_input: Optional[str] = None, source_role: Optional[str] = None, source: Optional[ElementRef] = None, role: Optional[str] = None, ordinal: Optional[int] = None, topo: Optional[str] = None, occurrence: int = 0, slot: Optional[int] = None, piece: Optional[int] = None, guard: Optional[Guard] = None, digest: Optional[str] = None, naming: int = 1) -> ElementRef
```

*Source: ref.py*

## Import Surface

- stable references: `import simplecadapi as scad` then `scad.ref.vertex(...)`

## Description

A reference to a vertex born in *feature* by *op* (the arguments are :func:`face`'s).
