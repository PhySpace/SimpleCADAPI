# revolve_rsolid

## API Definition

```python
def revolve_rsolid(profile, axis=(0, 0, 1), angle=360, origin=(0, 0, 0), *, tag_prefix=None, result_tag=None, start_face_tag=None, end_face_tag=None, side_faces_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import revolve_rsolid`

## Description

Create a revolved solid, with optional kernel-role-based tags.
