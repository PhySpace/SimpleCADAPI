# make_face_blend_rface

## API Definition

```python
def make_face_blend_rface(first, second, *, tension=[1.0, 1.0], reverse=None, tolerance=1e-06, angular_tolerance=0.0001, curvature_tolerance=0.0001, tag_prefix=None, op_id: Optional[str] = None)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import make_face_blend_rface`

## Description

Bridge two regular open rails with independent G0, G1 or G2 boundary constraints. Supply two SurfaceBoundary values. The two positive tension factors scale the cross derivatives by the local rail separation. The shorter endpoint pairing is automatic unless reverse explicitly flips the second rail or keeps it. Both rails are traversed by normalized curve parameter. The fit checks sampled positions against tolerance, normal angles against angular_tolerance in radians for G1 and G2, and curvature jumps against curvature_tolerance in inverse model units for G2. Folds and incompatible rails can fail. Inspect both joins before sewing.
