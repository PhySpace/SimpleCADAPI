# SurfaceFillingSettings

## Class Definition

```python
class SurfaceFillingSettings(degree=3, points_per_curve=15, iterations=2, anisotropic=False, tolerance_2d=1e-05, tolerance_3d=0.0001, angular_tolerance=0.01, curvature_tolerance=0.1, max_degree=8, max_segments=9)
```

*Source: operators/geometry.py*

## Import Surface

- top-level: `from simplecadapi import SurfaceFillingSettings`

## Description

Set the OCCT plate solver and spline approximation controls used by
make_surface_patch_rface and fill_holes_rshell. These are fitting targets.
Measure the final trims with inspect_surface_join_rcontinuity, especially
after sewing. Graph patches and face blends use separate controls.

## Parameters

### degree

- **Type**: `int`
- **Description**: Plate energy degree, at least 1.

### points_per_curve

- **Type**: `int`
- **Description**: Initial discretization count for each boundary, at least 2.

### iterations

- **Type**: `int`
- **Description**: Number of solver iterations, at least 1.

### anisotropic

- **Type**: `bool`
- **Description**: Allow anisotropic plate fitting.

### tolerance_2d

- **Type**: `float`
- **Description**: Positive tolerance in surface parameter space.

### tolerance_3d

- **Type**: `float`
- **Description**: Positive positional tolerance in model units.

### angular_tolerance

- **Type**: `float`
- **Description**: Positive angular target in radians for tangency constraints.

### curvature_tolerance

- **Type**: `float`
- **Description**: Positive OCCT curvature criterion for G2 constraints.

### max_degree

- **Type**: `int`
- **Description**: Spline degree limit, at least degree.

### max_segments

- **Type**: `int`
- **Description**: Maximum number of approximation segments, at least 1.

## Returns

Read-only SurfaceFillingSettings. Use as_dict() to inspect the effective controls.

## Raises

- **ValueError**: A count or degree is outside its range or a tolerance is nonpositive or nonfinite.

## Examples

```python
import simplecadapi as s
settings = s.SurfaceFillingSettings(
    degree=4, points_per_curve=61, iterations=5,
    tolerance_3d=1e-7, tolerance_2d=1e-7,
    angular_tolerance=1e-5, max_degree=14, max_segments=64,
)
assert settings.as_dict()["max_degree"] == 14
```
