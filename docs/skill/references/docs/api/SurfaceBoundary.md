# SurfaceBoundary

## Class Definition

```python
class SurfaceBoundary(edge, continuity='C0', support=None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import SurfaceBoundary`

## Description

One boundary of a patch or face blend. G0 (stored as C0) fixes position. G1 also matches the tangent plane, and G2 matches curvature. G1 and G2 require an edge of the specified support face.
