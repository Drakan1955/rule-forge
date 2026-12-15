# SPDX-License-Identifier: GPL-3.0-or-later
"""Camera from the view settings saved in front of a script (pure numpy).

The original program writes its current view as
    set translation [tx ty tz]
    set rotation [r11 r12 r13 r21 r22 r23 r31 r32 r33]
    set pivot [px py pz]
    set scale s
(and sometimes 'set perspective-angle a'). Their meaning is not documented
in the language reference, so it was MEASURED in Structure Synth 1.5 (0.3.1):
boxes at known places, with identity and with a 90-degree rotation, a pivot
and a scale, were drawn by its viewer and their pixel positions compared with
this model (within 2 pixels on a 1109 x 576 view):

    eye = translation + scale * R @ (p - pivot)

i.e. the structure is moved to the pivot, rotated by R (nine values row by
row, the same order as the 'm' transformation), scaled, and seen by an eye at
the origin looking along -Z with +Y up, with a perspective of 22 degrees
VERTICAL field of view (the window width does not change the size). The
camera is the inverse of that map: its centre is pivot - R^T @ translation /
scale, its axes are the rows of R; the scale becomes distance (the picture is
the same). 'perspective-angle', when given, is taken as the vertical angle
(not measured).

Everything is in script coordinates (Y up); the add-on adds the same object
transform it gives the structure.
"""
import numpy as np

DEFAULTS = {"translation": [0.0, 0.0, -20.0],
            "rotation": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
            "pivot": [0.0, 0.0, 0.0],
            "scale": 1.0}


def has_camera(settings):
    cam = settings.get("camera") or {}
    return any(k in cam for k in ("translation", "rotation", "scale", "pivot"))


def _orthonormal(r):
    """Closest rotation matrix (the saved values have 6 decimals)."""
    u, _s, vt = np.linalg.svd(r)
    q = u @ vt
    if np.linalg.det(q) < 0:
        u[:, -1] *= -1
        q = u @ vt
    return q


def script_camera(settings):
    """Return {'matrix': 4x4 camera-to-script matrix, 'fov': degrees or None,
    'distance': distance from the pivot} or None if there is no camera."""
    if not has_camera(settings):
        return None
    cam = dict(DEFAULTS)
    cam.update(settings.get("camera") or {})
    t = np.array(cam["translation"], dtype=np.float64)
    r = _orthonormal(np.array(cam["rotation"], dtype=np.float64)
                     .reshape(3, 3))
    pivot = np.array(cam["pivot"], dtype=np.float64)
    s = float(cam["scale"])
    if not np.isfinite(s) or abs(s) < 1e-9:
        s = 1.0
    centre = pivot - r.T @ t / s
    m = np.eye(4)
    m[:3, :3] = r.T            # columns: camera X (right), Y (up), Z (back)
    m[:3, 3] = centre
    fov = cam.get("perspective-angle")
    return {"matrix": m, "fov": float(fov) if fov else None,
            "distance": float(np.linalg.norm(t) / abs(s))}
