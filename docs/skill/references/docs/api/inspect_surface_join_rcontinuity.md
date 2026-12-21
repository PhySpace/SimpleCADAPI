# inspect_surface_join_rcontinuity

## API Definition

```python
def inspect_surface_join_rcontinuity(support, edge, target, target_edge=None, *, samples=51, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import inspect_surface_join_rcontinuity`

## Description

Sample one trimmed support edge against a target edge, including both ends. Omit target_edge to match a complete boundary by position. Returns samples with t, point, gap, angle_deg, transverse_jump and curvature_jump and the maximum of each metric prefixed with max_. Distances use model units. The angle compares tangent planes in degrees. Curvature uses the Frobenius norm of the difference of the second fundamental forms in aligned orthonormal frames, in inverse model units. Values describe sampled points, without recording a modelling node.
