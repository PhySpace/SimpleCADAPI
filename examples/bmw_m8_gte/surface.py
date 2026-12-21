"""Shared construction tools for the full-scale M8 GTE surface study. Units are mm."""
from collections import defaultdict
from dataclasses import dataclass

import numpy as np
from scipy.interpolate import CubicSpline
import simplecadapi as s

LENGTH = 4980
WIDTH = 2046
HEIGHT = 1212
WHEELBASE = 2880
FRONT = 920
REAR = FRONT + WHEELBASE
SIDES = (-1, 1)


def side(sign):
    return "port" if sign < 0 else "starboard"


def bezier(net, name, weights=None):
    return s.make_bezier_surface_rface(
        control_points=np.asarray(net, dtype=float).tolist(), weights=weights, op_id=name,
    )


def cubics(stations, rows, *, periodic=False):
    """Interpolate homologous control points together, preserving shared rails."""
    t = np.asarray(stations, float)
    values = np.asarray(rows, float)
    curve = CubicSpline(t, values, axis=0, bc_type="periodic" if periodic else "natural")
    tangents = curve(t, 1)
    for i, span in enumerate(np.diff(t)):
        yield np.array([values[i], values[i] + tangents[i] * span / 3,
                        values[i+1] - tangents[i+1] * span / 3, values[i+1]])


def cubic(points, u):
    v = 1 - u
    return np.einsum('i,i...->...', [v**3, 3*u*v*v, 3*v*u*u, u**3], points)


def section(rows, u):
    """Evaluate a chain of cubic Bezier curves at a parameter in [0, number of spans]."""
    k = max(0, min(len(rows)-1, int(u)))
    return cubic(rows[k], u-k)


def join_report(first, other, target, samples=49):
    """Pick the boundary nearest a known point on its rail and measure on the actual surfaces."""
    edge = min(s.ql.edges().resolve(scope=first),
               key=lambda e: np.linalg.norm(np.asarray(tuple(e.get_center())) - target))
    data = s.inspect_surface_join_rcontinuity(support=first, edge=edge, target=other, samples=samples)
    return {k: float(data[k]) for k in ("max_gap", "max_angle_deg", "max_curvature_jump")}


def skin(name, nets):
    return [bezier(net, f"{name}.{i}") for i, net in enumerate(nets)]


def sew(faces, name):
    return s.sew_faces_rshell(faces=faces, tolerance=2e-5, op_id=name)


def close(faces, name):
    shell = sew(faces, name + ".sew")
    free = s.free_boundaries_rwirelist(shell=shell, tolerance=2e-5)
    if free:
        raise ValueError(f"{name} has {len(free)} free boundaries")
    return s.make_solid_from_shell_rsolid(shell=shell, op_id=name + ".solid")


def cylinder(name, center, axis, radius, length):
    return s.make_cylinder_rsolid(
        radius=radius, height=length, bottom_face_center=tuple(center), axis=tuple(axis), op_id=name,
    )


def block(name, center, dims, radius=0):
    w, h, d = dims
    x, y, z = center
    shape = s.make_box_rsolid(width=w, height=h, depth=d, bottom_face_center=(x, y, z-d/2),
                               op_id=name + ".blank")
    if radius:
        return s.fillet_rsolid(solid=shape, edges=s.ql.edges(), radius=radius, op_id=name + ".round")
    return shape


def periodic(points):
    points = np.asarray(points, dtype=float)
    loop = np.concatenate([points, points[:1]])
    return list(cubics(np.r_[0., np.cumsum(np.linalg.norm(np.diff(loop, axis=0), axis=1))],
                       loop, periodic=True))


def ribbon(name, a, b, loop=False):
    """A pair of rails sampled at corresponding stations, open or periodic."""
    rows = np.stack((a, b), axis=1)
    if loop:
        rows = np.concatenate([rows, rows[:1]])
    lengths = np.linalg.norm(np.diff(rows.mean(axis=1), axis=0), axis=1)
    return skin(name, cubics(np.r_[0, np.cumsum(lengths)], rows, periodic=loop))


def rod(name, p, q, radius):
    diff = np.subtract(q, p)
    distance = np.linalg.norm(diff)
    return cylinder(name, p, diff / distance, radius, distance)


@dataclass
class Item:
    group: str
    material: str
    shapes: list


class Model:
    def __init__(self):
        self.items = []
        self.joins = {}
        self.checks = {}
        self.layers = defaultdict(list)

    def add(self, group, material, shapes):
        if not isinstance(shapes, (list, tuple)):
            shapes = [shapes]
        if not shapes:
            raise ValueError(group)
        self.items.append(Item(group, material, list(shapes)))
        self.layers[group].extend(shapes)
