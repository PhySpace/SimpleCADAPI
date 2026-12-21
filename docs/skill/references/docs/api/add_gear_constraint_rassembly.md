# add_gear_constraint_rassembly

## API Definition

```python
def add_gear_constraint_rassembly(assembly, constraint_id, connector_a, connector_b, pitch_radius_a, pitch_radius_b, phase_offset=None, name=None, *, op_id: Optional[str] = None)
```

*Source: operators/product.py*

## Import Surface

- top-level: `from simplecadapi import add_gear_constraint_rassembly`

## Description

Couple two revolute axes as meshing gears with inverse rotation.
