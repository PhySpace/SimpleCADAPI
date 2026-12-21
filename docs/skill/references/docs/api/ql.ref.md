# ql.ref

## API Definition

```python
def ql.ref(reference: 'Union[ElementRef, Mapping[str, Any], str]', *, policy: 'ResolutionPolicy' = ResolutionPolicy(split='reject', merge='accept')) -> 'Any'
```

*Source: ql.py*

## Import Surface

- submodule: `from simplecadapi.ql import ref` or `simplecadapi.ql.ref`

## Description

A stable reference as a ``ql`` predicate (``scad.ql.ref``): keeps the entities it names in the scope.

The query resolves each reference once against its input shape. A lost reference raises ``ElementRefError``.
By default a split needs an explicit piece and a merge is accepted. The predicate preserves both the
reference and any alternative policy on replay.

## Parameters

### policy

- **Description**: The consuming query's split and merge rules, preserved on replay.

### reference

- **Description**: An :class:`ElementRef`, its record (``to_dict()``) or its code (``'scad.ref.face(...)'``).

## Returns

SerializablePredicate: Use it in ``where(...)`` of a selector resolved against one shape.

## Examples

```python
>>> top = scad.ref.face("base", "make_box_rsolid", role="box.top")
>>> scad.ql.faces().where(scad.ql.ref(top)).exactly(1).resolve(part)
```
