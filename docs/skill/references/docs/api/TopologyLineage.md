# TopologyLineage

## Class Definition

```python
class TopologyLineage(hops: Sequence[Dict[str, Any]], targets: Sequence[Dict[str, Any]])
```

*Source: topology/element_ref.py*

## Import Surface

- top-level: `from simplecadapi import TopologyLineage`

## Description

Recorded steps and targets reached during this resolution, including branches.

Each hop includes a runtime ``node_id`` and its operation type ``op``. A named step also
reports its explicit ``op_id``. The ``from`` and ``to`` lists hold local topology addresses.
