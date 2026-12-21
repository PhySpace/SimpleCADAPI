# ResolutionPolicy

## Class Definition

```python
class ResolutionPolicy(split: Literal['reject', 'all'] = 'reject', merge: Literal['accept', 'reject'] = 'accept')
```

*Source: topology/resolution_policy.py*

## Import Surface

- top-level: `from simplecadapi import ResolutionPolicy`

## Description

Choose which changes a consumer accepts. Defaults retain the original SDK behaviour.

``split="all"`` accepts every surviving fragment. ``merge="reject"`` refuses any path
which absorbed unrelated topology, even if the combined face subsequently split.
