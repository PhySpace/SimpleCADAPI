# loft_rsolid

## API Definition

```python
def loft_rsolid(profiles, ruled=False, *, tracking_policy='full', tag_prefix=None, result_tag=None, start_face_tag=None, end_face_tag=None, side_faces_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import loft_rsolid`

## Description

Create a lofted solid, with optional kernel-role-based tags.
