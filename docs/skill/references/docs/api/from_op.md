# from_op

## API Definition

```python
def from_op(handle=None, graph_id: 'str' = '', node_id: 'str' = '', output_slot=None, *, op_id=None)
```

*Source: ql.py*

## Import Surface

- submodule: `from simplecadapi.ql import from_op` or `simplecadapi.ql.from_op`

## Description

Match topology directly produced by an operation handle or operation id.

``OperationHandle`` carries the graph and node identity, so callers normally
write ``ql.from_op(result.op_handler)``.  A plain string remains supported
for graph-level tooling and may be narrowed with ``graph_id`` or ``node_id``.
