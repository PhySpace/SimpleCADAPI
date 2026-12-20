# OperationResultMixin

## Class Definition

```python
class OperationResultMixin
```

*Source: op_handler.py*

## Import Surface

- top-level: `from simplecadapi import OperationResultMixin`

## Description

Capability implemented by values returned from recorded operations.

The value is still the native result type.  This mixin does not add mutable
handler state to a shape.  ``op_handler`` reads the producing node and
constructs an immutable value object on demand.
