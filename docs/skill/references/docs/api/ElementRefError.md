# ElementRefError

## Class Definition

```python
class ElementRefError(resolved: Resolution, rejection: Optional[str] = None)
```

*Source: topology/element_ref.py*

## Import Surface

- top-level: `from simplecadapi import ElementRefError`

## Description

A lost reference, unchosen split or rejection by a consumer.

``status`` and ``candidates`` describe the topology. ``resolved`` is the whole :class:`Resolution`.
``rejection`` gives any additional reason, such as ``merge_rejected`` or ``non_coplanar``.
