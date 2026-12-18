"""Factor a source affine transform into native SolidWorks body features."""

import math

import numpy as np


def _axis_angles(rotation):
    """Angles in degrees for a sequence of world X, Y and Z rotations."""
    xy = math.hypot(rotation[0, 0], rotation[1, 0])
    if xy > 1e-12:
        roll = math.atan2(rotation[2, 1], rotation[2, 2])
        yaw = math.atan2(rotation[1, 0], rotation[0, 0])
    else:
        roll = 0.
        yaw = math.atan2(-rotation[0, 1], rotation[1, 1])
    return [math.degrees(value) for value in (roll, math.atan2(-rotation[2, 0], xy), yaw)]


def factor_affine_transform(matrix, context):
    matrix = np.asarray(matrix, dtype=float)
    origin = np.asarray(context.get('origin', (0., 0., 0.)))
    basis = np.column_stack([context.get(key, value) for key, value in
                            zip(('x_axis', 'y_axis', 'z_axis'), np.eye(3), strict=True)])
    linear = basis @ matrix[:3, :3] @ basis.T
    offset = origin + basis @ matrix[:3, 3] - linear @ origin
    before = np.eye(3)
    after = np.eye(3)
    if np.allclose(linear, np.diag(linear.diagonal()), rtol=0., atol=1e-12):
        scale = linear.diagonal().copy()
    elif np.allclose(linear.T @ linear, np.eye(3), rtol=0., atol=1e-12):
        scale = np.array([1., 1., np.linalg.det(linear)])
        after = linear @ np.diag(np.sign(scale))
    else:
        after, scale, before = np.linalg.svd(linear)
        for rotation, index in ((after, (slice(None), -1)), (before, (-1, slice(None)))):
            if np.linalg.det(rotation) < 0.:
                rotation[index] *= -1.
                scale[-1] *= -1.
    return {'before': _axis_angles(before), 'scale': scale.tolist(),
            'after': _axis_angles(after), 'translation': offset.tolist()}
