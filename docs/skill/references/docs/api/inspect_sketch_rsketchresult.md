# inspect_sketch_rsketchresult

## API Definition

```python
def inspect_sketch_rsketchresult(sketch, *, require_fully_constrained=False, strict=True, tolerance=1e-07, max_iterations=80, op_id: Optional[str] = None)
```

*Source: operators/sketch.py*

## Import Surface

- top-level: `from simplecadapi import inspect_sketch_rsketchresult`

## Description

Inspect sketch constraints by running the solver without recording graph nodes.
