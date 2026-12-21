# constrain_point_on_rsketch

## API Definition

```python
def constrain_point_on_rsketch(sketch, point, entity, *, constraint_id=None, op_id: Optional[str] = None)
```

*Source: operators/sketch.py*

## Import Surface

- top-level: `from simplecadapi import constrain_point_on_rsketch`

## Description

Constrain a sketch point to lie on a line, circle, circular arc, ellipse or (non-periodic) B-spline.
