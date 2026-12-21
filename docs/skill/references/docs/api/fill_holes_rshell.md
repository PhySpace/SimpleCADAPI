# fill_holes_rshell

## API Definition

```python
def fill_holes_rshell(shell, hole_indices=None, *, tolerance=1e-06, settings=None, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import fill_holes_rshell`

## Description

Fill selected closed free boundaries and return a sewn Shell.
