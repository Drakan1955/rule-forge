# SPDX-License-Identifier: GPL-3.0-or-later
"""4x4 matrix builders for EisenScript transformations (pure numpy, no bpy).

Convention: column vectors. A transformation block { t1 t2 t3 } becomes
T = T1 @ T2 @ T3 and a child state is M_child = M_parent @ T, so the written
order is the order in which the *local frame* moves (and, read on the points,
the transformations act from right to left, as the specification says).

Rotations, scaling, mirroring and the 'm' matrix act about the centre of the
unit cube, as stated in the specification: rx about the line through
(0, 0.5, 0.5) parallel to X, s about (0.5, 0.5, 0.5), fx about the plane
x = 0.5, and so on.
"""
import math
import numpy as np

CENTER = np.array([0.5, 0.5, 0.5])


def identity():
    return np.eye(4)


def translate(x, y, z):
    m = np.eye(4)
    m[0, 3] = x
    m[1, 3] = y
    m[2, 3] = z
    return m


def _about(linear3, center):
    """Embed a 3x3 linear map acting about 'center' into a 4x4 matrix."""
    m = np.eye(4)
    m[:3, :3] = linear3
    m[:3, 3] = center - linear3 @ center
    return m


def rotate(axis, degrees):
    a = math.radians(degrees)
    c = math.cos(a)
    s = math.sin(a)
    if axis == "x":
        r = np.array([[1, 0, 0], [0, c, -s], [0, s, c]], dtype=float)
        center = np.array([0.0, 0.5, 0.5])
    elif axis == "y":
        r = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]], dtype=float)
        center = np.array([0.5, 0.0, 0.5])
    else:
        r = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], dtype=float)
        center = np.array([0.5, 0.5, 0.0])
    return _about(r, center)


def scale(sx, sy, sz):
    return _about(np.diag([sx, sy, sz]).astype(float), CENTER)


def mirror(axis):
    d = [1.0, 1.0, 1.0]
    d["xyz".index(axis)] = -1.0
    return _about(np.diag(d), CENTER)


def matrix3(values):
    """'m' operator: nine values, row by row, applied about the cube centre."""
    return _about(np.array(values, dtype=float).reshape(3, 3), CENTER)
