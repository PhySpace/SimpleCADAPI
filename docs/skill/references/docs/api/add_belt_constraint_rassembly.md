# add_belt_constraint_rassembly

## API Definition

```python
def add_belt_constraint_rassembly(assembly, constraint_id, connector_a, connector_b, pulley_radius_a, pulley_radius_b, phase_offset=None, name=None, *, op_id: Optional[str] = None)
```

*Source: operators/product.py*

## Import Surface

- top-level: `from simplecadapi import add_belt_constraint_rassembly`

## Description

Couple two revolute axes as belt-linked pulleys with same-direction rotation.
