# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh arrays from interpreter results (pure numpy, no bpy).

Every primitive kind has a small template in the unit cube; the instances of
a kind are built with numpy (one einsum for the vertices, tiled index arrays
for edges and faces). The arrays include the edges and the edge of every face
corner, so that Blender does not have to compute them (Mesh.update with
calc_edges is the slow part of building a big mesh).

SolidBuilder fills preallocated arrays in chunks: the caller can run one chunk
per timer tick and stop between chunks.

Local shapes (unit cube [0,1]^3, as in the specification):
  box       the cube itself
  grid      the 12 edges of the cube (edges, no faces)
  sphere    centre (0.5, 0.5, 0.5), radius 0.5; non-uniform scale gives an
            ellipsoid (the original program could not draw ellipsoids)
  cylinder  axis along X from (0,.5,.5) to (1,.5,.5), radius 0.5
  tube      drawn as a cylinder
  line      from (0,.5,.5) to (1,.5,.5) (edge)
  point     the origin of the local frame (vertex)
  triangle  the three points written in the script

Instances whose frame is mirrored (negative determinant, e.g. after 'fx')
get their faces reversed, so normals always point outwards.
"""
import math

import numpy as np

SOLID_KINDS = ("box", "sphere", "cylinder", "tube", "triangle")
EDGE_KINDS = ("grid", "line")
POINT_KINDS = ("point",)
CHUNK_VERTICES = 300_000        # vertices filled per step (about 30 ms)


class Template:
    def __init__(self, verts, faces, smooth):
        self.verts = np.asarray(verts, dtype=np.float32)        # (tv, 3)
        self.sizes = np.array([len(f) for f in faces], dtype=np.int32)
        self.loops = np.array([i for f in faces for i in f], dtype=np.int32)
        self.loops_rev = np.array([i for f in faces for i in reversed(f)],
                                  dtype=np.int32)
        self.smooth = np.asarray(smooth, dtype=bool)            # per face
        index = {}
        edges = []
        corner_e = []
        corner_e_rev = []
        for f in faces:
            for seq, out in ((list(f), corner_e),
                             (list(reversed(f)), corner_e_rev)):
                for k in range(len(seq)):
                    a, b = seq[k], seq[(k + 1) % len(seq)]
                    key = (a, b) if a < b else (b, a)
                    if key not in index:
                        index[key] = len(edges)
                        edges.append(key)
                    out.append(index[key])
        self.edges = np.array(edges, dtype=np.int32).reshape(-1, 2)
        self.corner_edges = np.array(corner_e, dtype=np.int32)
        self.corner_edges_rev = np.array(corner_e_rev, dtype=np.int32)

    @property
    def nv(self):
        return self.verts.shape[0]

    @property
    def ne(self):
        return self.edges.shape[0]

    @property
    def nl(self):
        return self.loops.shape[0]

    @property
    def nf(self):
        return self.sizes.shape[0]


def box_template():
    v = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0),
         (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
         (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5)]
    return Template(v, f, [False] * 6)


def sphere_template(segments=16, rings=8):
    segments = max(3, int(segments))
    rings = max(2, int(rings))
    verts = [(0.5, 0.5, 0.0)]                       # south pole
    for r in range(1, rings):
        phi = math.pi * r / rings - math.pi / 2
        z = 0.5 + 0.5 * math.sin(phi)
        rad = 0.5 * math.cos(phi)
        for s in range(segments):
            th = 2 * math.pi * s / segments
            verts.append((0.5 + rad * math.cos(th), 0.5 + rad * math.sin(th), z))
    verts.append((0.5, 0.5, 1.0))                   # north pole
    north = len(verts) - 1

    def ring(r, s):
        return 1 + (r - 1) * segments + (s % segments)

    faces = []
    for s in range(segments):
        faces.append((0, ring(1, s + 1), ring(1, s)))
    for r in range(1, rings - 1):
        for s in range(segments):
            faces.append((ring(r, s), ring(r, s + 1), ring(r + 1, s + 1),
                          ring(r + 1, s)))
    for s in range(segments):
        faces.append((north, ring(rings - 1, s), ring(rings - 1, s + 1)))
    return Template(verts, faces, [True] * len(faces))


def cylinder_template(segments=16):
    segments = max(3, int(segments))
    verts = []
    for x in (0.0, 1.0):
        for s in range(segments):
            th = 2 * math.pi * s / segments
            verts.append((x, 0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)))
    side = []
    for s in range(segments):
        a, b = s, (s + 1) % segments
        side.append((a, b, segments + b, segments + a))
    # caps have their own vertices so that flat caps and smooth sides do not
    # share normals
    base = len(verts)
    for x in (0.0, 1.0):
        for s in range(segments):
            th = 2 * math.pi * s / segments
            verts.append((x, 0.5 + 0.5 * math.cos(th), 0.5 + 0.5 * math.sin(th)))
    cap0 = tuple(base + s for s in reversed(range(segments)))
    cap1 = tuple(base + segments + s for s in range(segments))
    faces = side + [cap0, cap1]
    return Template(verts, faces, [True] * segments + [False, False])


def triangle_template():
    """Placeholder template: positions come from the script per instance."""
    return Template([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)], [False])


def _transform(matrix, local):
    """matrix (n,3,4), local (tv,3) -> (n*tv, 3) float32."""
    out = np.einsum("nij,vj->nvi", matrix[:, :, :3], local, optimize=True)
    out += matrix[:, None, :, 3]
    return out.reshape(-1, 3)


class MeshArrays:
    """Plain arrays ready for Mesh attributes (foreach_set)."""

    def __init__(self):
        self.positions = np.zeros((0, 3), np.float32)
        self.edges = np.zeros((0, 2), np.int32)
        self.loop_verts = np.zeros(0, np.int32)
        self.loop_edges = np.zeros(0, np.int32)
        self.loop_starts = np.zeros(0, np.int32)
        self.face_sizes = np.zeros(0, np.int32)
        self.face_smooth = np.zeros(0, bool)
        self.face_material = np.zeros(0, np.int32)
        self.point_color = np.zeros((0, 4), np.float32)   # sRGB + alpha

    @property
    def nv(self):
        return self.positions.shape[0]

    @property
    def nf(self):
        return self.face_sizes.shape[0]

    @property
    def ne(self):
        return self.edges.shape[0]


class SolidBuilder:
    """Builds one MeshArrays for the solid primitives, a chunk at a time.

        b = SolidBuilder(result)
        for fraction in b.steps():   # one numpy chunk per step
            ...                      # (stop here to cancel)
        arrays = b.arrays
    """

    def __init__(self, result, sphere_segments=16, sphere_rings=8,
                 cylinder_segments=16, exclude=(),
                 chunk_vertices=CHUNK_VERTICES):
        self.chunk_vertices = max(1, int(chunk_vertices))
        self.parts = []          # (kind, data, template, n, offsets)
        templates = {
            "box": box_template,
            "sphere": lambda: sphere_template(sphere_segments, sphere_rings),
            "cylinder": lambda: cylinder_template(cylinder_segments),
            "tube": lambda: cylinder_template(cylinder_segments),
            "triangle": triangle_template,
        }
        v = e = lo = f = 0
        for kind in SOLID_KINDS:
            if kind in exclude:
                continue
            data = result.prims.get(kind)
            if data is None or data["matrix"].shape[0] == 0:
                continue
            t = templates[kind]()
            n = data["matrix"].shape[0]
            self.parts.append((kind, data, t, n, (v, e, lo, f)))
            v += n * t.nv
            e += n * t.ne
            lo += n * t.nl
            f += n * t.nf
        a = MeshArrays()
        a.positions = np.empty((v, 3), np.float32)
        a.edges = np.empty((e, 2), np.int32)
        a.loop_verts = np.empty(lo, np.int32)
        a.loop_edges = np.empty(lo, np.int32)
        a.face_sizes = np.empty(f, np.int32)
        a.face_smooth = np.empty(f, bool)
        a.face_material = np.empty(f, np.int32)
        a.point_color = np.empty((v, 4), np.float32)
        self.arrays = a
        self.total = sum(p[3] for p in self.parts)
        self.done = 0

    def _fill(self, kind, data, t, i0, i1, offs):
        a = self.arrays
        v0, e0, l0, f0 = offs
        n = i1 - i0
        idx = np.arange(i0, i1, dtype=np.int64)
        m = data["matrix"][i0:i1]
        vs = slice(v0 + i0 * t.nv, v0 + i1 * t.nv)
        es = slice(e0 + i0 * t.ne, e0 + i1 * t.ne)
        ls = slice(l0 + i0 * t.nl, l0 + i1 * t.nl)
        fs = slice(f0 + i0 * t.nf, f0 + i1 * t.nf)
        if kind == "triangle":
            a.positions[vs] = data["points"][i0:i1].reshape(-1, 3)
        else:
            a.positions[vs] = _transform(m, t.verts)
        vbase = (v0 + idx * t.nv).astype(np.int32)
        ebase = (e0 + idx * t.ne).astype(np.int32)
        a.edges[es] = (t.edges[None, :, :] + vbase[:, None, None]).reshape(-1, 2)
        loops = np.tile(t.loops, (n, 1))
        cedges = np.tile(t.corner_edges, (n, 1))
        if kind != "triangle":
            det = np.linalg.det(m[:, :, :3].astype(np.float64))
            mirrored = det < 0
        else:
            mirrored = np.zeros(n, bool)
        if mirrored.any():
            loops[mirrored] = t.loops_rev
            cedges[mirrored] = t.corner_edges_rev
        a.loop_verts[ls] = (loops + vbase[:, None]).ravel()
        a.loop_edges[ls] = (cedges + ebase[:, None]).ravel()
        a.face_sizes[fs] = np.tile(t.sizes, n)
        a.face_smooth[fs] = np.tile(t.smooth, n)
        a.face_material[fs] = np.repeat(data["tag"][i0:i1].astype(np.int32),
                                        t.nf)
        a.point_color[vs] = np.repeat(data["color"][i0:i1], t.nv, axis=0)

    def steps(self):
        """Generator: fills one chunk per step, yields the fraction done."""
        for kind, data, t, n, offs in self.parts:
            chunk = max(1, self.chunk_vertices // t.nv)
            for i0 in range(0, n, chunk):
                i1 = min(n, i0 + chunk)
                self._fill(kind, data, t, i0, i1, offs)
                self.done += i1 - i0
                yield self.done / max(1, self.total)
        a = self.arrays
        starts = np.zeros(a.face_sizes.shape[0], np.int32)
        if starts.shape[0] > 1:
            np.cumsum(a.face_sizes[:-1], out=starts[1:])
        a.loop_starts = starts

    def build(self):
        for _ in self.steps():
            pass
        return self.arrays


# Memory budget of one result in Blender (estimate, see mesh_bytes): above
# it Blender may run out of memory and close, so the build is refused (or
# the spheres are made as instances, see blender_output.build_job).
MAX_MESH_BYTES = 8 * 1024 ** 3


def _template_sizes(sphere_segments, sphere_rings, cylinder_segments):
    """{kind: (vertices, edges, corners, faces)} of one primitive."""
    ts = {"box": box_template(),
          "sphere": sphere_template(sphere_segments, sphere_rings),
          "cylinder": cylinder_template(cylinder_segments),
          "triangle": triangle_template()}
    ts["tube"] = ts["cylinder"]
    out = {k: (t.nv, t.ne, t.nl, t.nf) for k, t in ts.items()}
    out["grid"] = (8, 12, 0, 0)
    out["line"] = (2, 1, 0, 0)
    out["point"] = (1, 0, 0, 0)
    return out


def mesh_bytes(result, sphere_segments=16, sphere_rings=8,
               cylinder_segments=16, exclude=()):
    """Estimated memory (bytes) needed to build the result as meshes: the
    numpy arrays and Blender's own copy. Per vertex about 44 bytes (position
    and colour twice), per edge and per face corner 24, per face 18.
    Measured in Blender 5.3: 100,000 spheres of 16x8 take about 1.7 GB; the
    estimate gives 2.3 GB (on the safe side)."""
    sizes = _template_sizes(sphere_segments, sphere_rings, cylinder_segments)
    total = 0
    for kind, data in result.prims.items():
        if kind in exclude or kind not in sizes:
            continue
        n = data["matrix"].shape[0]
        nv, ne, nl, nf = sizes[kind]
        total += n * (44 * nv + 24 * ne + 24 * nl + 18 * nf)
    return total


class MeshTooLarge(Exception):
    """The result would need more memory than MAX_MESH_BYTES."""

    def __init__(self, nbytes):
        super().__init__(nbytes)
        self.nbytes = nbytes


def build_solids(result, sphere_segments=16, sphere_rings=8,
                 cylinder_segments=16, exclude=()):
    """One MeshArrays with every face primitive of the result."""
    return SolidBuilder(result, sphere_segments, sphere_rings,
                        cylinder_segments, exclude).build()


_GRID_EDGES = np.array([(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6),
                        (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)],
                       dtype=np.int32)
_LINE_VERTS = np.array([(0, 0.5, 0.5), (1, 0.5, 0.5)], dtype=np.float32)


def build_edges(result):
    """MeshArrays with only vertices and edges: grid and line primitives."""
    parts = []
    g = result.prims.get("grid")
    if g is not None and g["matrix"].shape[0]:
        n = g["matrix"].shape[0]
        pos = _transform(g["matrix"], box_template().verts)
        e = np.tile(_GRID_EDGES, (n, 1)) + np.repeat(
            np.arange(n, dtype=np.int32) * 8, 12)[:, None]
        parts.append((pos, e, np.repeat(g["color"], 8, axis=0)))
    ln = result.prims.get("line")
    if ln is not None and ln["matrix"].shape[0]:
        n = ln["matrix"].shape[0]
        pos = _transform(ln["matrix"], _LINE_VERTS)
        e = np.arange(n * 2, dtype=np.int32).reshape(n, 2)
        parts.append((pos, e, np.repeat(ln["color"], 2, axis=0)))
    out = MeshArrays()
    if not parts:
        return out
    voff = 0
    edges = []
    for p in parts:
        edges.append(p[1] + voff)
        voff += p[0].shape[0]
    out.positions = np.concatenate([p[0] for p in parts]).astype(np.float32)
    out.edges = np.concatenate(edges).astype(np.int32)
    out.point_color = np.concatenate([p[2] for p in parts]).astype(np.float32)
    return out


def build_points(result):
    """MeshArrays with only vertices: point primitives."""
    out = MeshArrays()
    p = result.prims.get("point")
    if p is None or not p["matrix"].shape[0]:
        return out
    out.positions = np.ascontiguousarray(p["matrix"][:, :, 3], np.float32)
    out.point_color = p["color"].astype(np.float32)
    return out


def instance_matrices(data, tag=None):
    """4x4 matrices (n,4,4) float32 of a primitive kind, optionally only the
    instances with a given tag index (for instancing)."""
    m = data["matrix"]
    sel = slice(None) if tag is None else data["tag"] == tag
    m = m[sel]
    out = np.zeros((m.shape[0], 4, 4), np.float32)
    out[:, :3, :] = m
    out[:, 3, 3] = 1.0
    return out, data["color"][sel]


def bounds(result):
    """(min, max) corners of all primitive origins and unit-cube extents,
    in script coordinates; None if empty."""
    lo, hi = None, None
    for data in result.prims.values():
        m = data["matrix"]
        if m.shape[0] == 0:
            continue
        corners = np.array([(x, y, z) for x in (0, 1) for y in (0, 1)
                            for z in (0, 1)], np.float32)
        pts = np.einsum("nij,vj->nvi", m[:, :, :3], corners) \
            + m[:, None, :, 3]
        a = pts.reshape(-1, 3).min(axis=0)
        b = pts.reshape(-1, 3).max(axis=0)
        lo = a if lo is None else np.minimum(lo, a)
        hi = b if hi is None else np.maximum(hi, b)
    if lo is None:
        return None
    return lo, hi


def check_arrays(arr):
    """Basic sanity checks on MeshArrays (used by the quality control)."""
    problems = []
    if arr.nv and not np.isfinite(arr.positions).all():
        problems.append("non-finite vertex positions")
    if arr.loop_verts.size:
        if arr.loop_verts.min() < 0 or arr.loop_verts.max() >= arr.nv:
            problems.append("face corner index out of range")
        if int(arr.face_sizes.sum()) != arr.loop_verts.size:
            problems.append("face sizes do not match corners")
        if (arr.face_sizes < 3).any():
            problems.append("face with fewer than 3 corners")
        if arr.loop_edges.size != arr.loop_verts.size:
            problems.append("corner edges missing")
        elif arr.ne:
            # every corner edge must join this corner and the next one
            nxt = np.empty_like(arr.loop_verts)
            starts = arr.loop_starts
            ends = starts + arr.face_sizes
            nxt[:-1] = arr.loop_verts[1:]
            nxt[ends - 1] = arr.loop_verts[starts]
            e = arr.edges[arr.loop_edges]
            ok = ((e[:, 0] == arr.loop_verts) & (e[:, 1] == nxt)) | \
                ((e[:, 1] == arr.loop_verts) & (e[:, 0] == nxt))
            if not ok.all():
                problems.append("corner edge does not match its corners")
    if arr.edges.size:
        if arr.edges.min() < 0 or arr.edges.max() >= arr.nv:
            problems.append("edge index out of range")
    if arr.point_color.shape[0] != arr.nv:
        problems.append("colour count differs from vertex count")
    return problems
