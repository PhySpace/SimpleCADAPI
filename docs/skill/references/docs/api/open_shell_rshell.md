# open_shell_rshell

## API Definition

```python
def open_shell_rshell(body, faces, *, result_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import open_shell_rshell`

## Description

Return the connected open skin remaining after omitting faces of a Solid or Shell. Pass a sequence or a QL face selector. The original faces and their boundaries are retained without offsetting. Use defeature_rsolid when the neighbours should be extended to close a solid.
