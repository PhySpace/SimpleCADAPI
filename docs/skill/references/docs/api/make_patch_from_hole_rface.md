# make_patch_from_hole_rface

## API Definition

```python
def make_patch_from_hole_rface(support, rim_edge, *, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_patch_from_hole_rface`

## Description

Restore the exact patch bounded by an inner loop of one support face. Any rim edge identifies the entire loop. The result reuses the surface and edges, with the opposite wire orientation. Use make_surface_patch_rface for a gap between different support faces.
