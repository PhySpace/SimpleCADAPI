# ref.faces

## API Definition

```python
def ref.faces(*refs: Union[ElementRef, Sequence[ElementRef]], policy: ResolutionPolicy = DEFAULT_POLICY) -> Any
```

*Source: ref.py*

## Import Surface

- stable references: `import simplecadapi as scad` then `scad.ref.faces(...)`

## Description

The selection of the faces the references name: ``ql.faces().where(ql.ref(r1) | ql.ref(r2) ...)``.

Pass it where an operation takes faces, for example ``shell_rsolid(faces_to_remove=...)`` or
``apply_tag_rselection``. The operation resolves each reference against its input. A lost reference
or a policy rejection raises ``ElementRefError``. The default accepts merges and requires a choice
for splits. To take all fragments of a contact while refusing merges, pass
``policy=scad.ResolutionPolicy(split="all", merge="reject")``.

## Examples

```python
>>> opening = scad.ref.faces(scad.ref.face("base", "make_box_rsolid", role="box.top"))
>>> cup = scad.shell_rsolid(base, faces_to_remove=opening, thickness=1.0)
```
