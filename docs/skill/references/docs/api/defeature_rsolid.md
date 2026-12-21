# defeature_rsolid

## API Definition

```python
def defeature_rsolid(body, faces, *, result_tag=None, op_id: Optional[str] = None)
```

*Source: operators/features.py*

## Import Surface

- top-level: `from simplecadapi import defeature_rsolid`

## Description

Return a solid with a complete feature removed by extending its neighbours. Select all faces of a hole or round with a sequence or QL selector. A skipped removal is an error. Use open_shell_rshell to leave a gap instead.
