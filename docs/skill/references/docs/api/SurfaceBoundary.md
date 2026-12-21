# SurfaceBoundary

## Class Definition

```python
class SurfaceBoundary(edge, continuity='C0', support=None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import SurfaceBoundary`

## Description

Specify one edge constraint for make_surface_patch_rface or make_face_blend_rface.
G0 fixes position. G1 also matches tangent planes. G2 adds curvature matching.
When two faces share an edge, choose the support whose surface should continue
into the gap. The consuming operation checks ownership and required supports.

## Parameters

### edge

- **Type**: `Edge`
- **Description**: Trimmed boundary to follow.

### continuity

- **Type**: `str`
- **Description**: G0, C0, G1 or G2. The stored value for G0 is C0.

### support

- **Type**: `Face | None`
- **Description**: Face owning the edge. Required for G1, G2 and every edge of a graph patch.

## Returns

A constraint with read-only edge, continuity and support attributes.

## Raises

- **ValueError**: The continuity label is unsupported.

## Examples

```python
import simplecadapi as s
face = s.ql.faces().resolve(s.make_box_rsolid(10, 10, 5))[0]
edge = s.ql.edges().resolve(face)[0]
assert s.SurfaceBoundary(edge, "G0").continuity == "C0"
rail = s.SurfaceBoundary(edge, "G2", face)
assert rail.as_dict() == {"continuity": "G2", "has_support": True}
```
