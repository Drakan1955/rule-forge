# SPDX-License-Identifier: GPL-3.0-or-later
"""Blender side of the output: meshes, instances, materials, look, camera,
export. All mesh data goes in through foreach_set (no per-vertex loops).

Output (measured, see NOTES.md): one mesh for the solid primitives, colour
as the point attribute 'Col' (sRGB bytes), material slots for '::tag' labels;
grid/line primitives go into a mesh of edges, points into a mesh of vertices
(both turned into solids by Geometry Nodes if asked). Optionally, when there
are very many spheres, they become instances (points + Geometry Nodes).

The script is Y-up: the objects are rotated 90 degrees about X so that the
script's Y axis points up in Blender (object rotation only).

build_job() is a generator: one short step per 'next()', so the operator can
run it on a timer and stop it between steps. Objects of the previous result
are replaced only at the very end, and anything created by a job that is
stopped is removed again.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Matrix

from .core import es_camera, es_geometry
from .core.es_colors import srgb_to_linear

COLOR_ATTR = "Col"
MATRIX_ATTR = "rf_matrix"
BASE_MATERIAL = "Rule Forge"
INSTANCE_MATERIAL = "Rule Forge Instances"
SOURCE_KEY = "rule_forge_source"
LINES_GROUP = "Rule Forge Lines"
POINTS_GROUP = "Rule Forge Points"
SPHERES_GROUP = "Rule Forge Spheres"
LOOK_WORLD = "Rule Forge World"
LOOK_COLLECTION = "Rule Forge Look"
LOOK_PREV_KEY = "rule_forge_prev_world"
CAMERA_NAME = "Rule Forge Camera"
DEFAULT_FOV = 22.0       # degrees, vertical: measured in Structure Synth (1.5)


# ---------------------------------------------------------------------------
# meshes
# ---------------------------------------------------------------------------
def _attr(me, name, kind, domain):
    a = me.attributes.get(name)
    if a is None:
        a = me.attributes.new(name, kind, domain)
    return a


def _ints(a):
    """Integer array in the C 'int' type. On Windows numpy's int32 has the
    buffer format 'l', which Blender does not take on its fast path: every
    value is then copied one by one (measured: 1.4 s instead of 0.01 s for
    12 million values). np.intc has the format 'i' everywhere."""
    return np.ascontiguousarray(a, dtype=np.intc)


def mesh_steps(me, arr):
    """Fill an empty Mesh from MeshArrays, one attribute per step.

    Edges and the edge of each face corner come from the arrays, so Blender
    does not have to compute them (Mesh.update(calc_edges=True) was the slow
    part). Yields the fraction done."""
    n_steps = 9.0
    me.vertices.add(arr.nv)
    if arr.ne:
        me.edges.add(arr.ne)
    if arr.nf:
        me.loops.add(arr.loop_verts.size)
        me.polygons.add(arr.nf)
    yield 1 / n_steps
    me.attributes["position"].data.foreach_set(
        "vector", np.ascontiguousarray(arr.positions, np.float32).ravel())
    yield 2 / n_steps
    if arr.ne:
        me.attributes[".edge_verts"].data.foreach_set(
            "value", _ints(arr.edges).ravel())
    yield 3 / n_steps
    if arr.nf:
        me.attributes[".corner_vert"].data.foreach_set(
            "value", _ints(arr.loop_verts))
        yield 4 / n_steps
        me.attributes[".corner_edge"].data.foreach_set(
            "value", _ints(arr.loop_edges))
        yield 5 / n_steps
        me.polygons.foreach_set("loop_start", _ints(arr.loop_starts))
        yield 6 / n_steps
        _attr(me, "sharp_face", "BOOLEAN", "FACE").data.foreach_set(
            "value", ~arr.face_smooth)
        if arr.face_material.size and arr.face_material.max() > 0:
            _attr(me, "material_index", "INT", "FACE").data.foreach_set(
                "value", _ints(arr.face_material))
        yield 7 / n_steps
    col = me.color_attributes.new(COLOR_ATTR, "BYTE_COLOR", "POINT")
    col.data.foreach_set("color_srgb", np.ascontiguousarray(
        arr.point_color, np.float32).ravel())
    me.color_attributes.active_color = col
    me.color_attributes.render_color_index = \
        me.color_attributes.active_color_index
    yield 8 / n_steps
    me.update()
    yield 1.0


def mesh_from_arrays(name, arr):
    """New Mesh from MeshArrays in one go (small meshes, tests)."""
    me = bpy.data.meshes.new(name)
    if arr.nv:
        for _ in mesh_steps(me, arr):
            pass
    return me


# ---------------------------------------------------------------------------
# materials and node groups
# ---------------------------------------------------------------------------
def base_material(name=BASE_MATERIAL):
    """Material that shows the 'Col' attribute (colour and alpha)."""
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return mat
    node = nt.nodes.new("ShaderNodeVertexColor")
    node.layer_name = COLOR_ATTR
    node.location = (bsdf.location.x - 300, bsdf.location.y)
    nt.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])
    return mat


def instance_material(name=INSTANCE_MATERIAL):
    """Material for instances: the colour is stored on each instance, so it
    is read with an Attribute node of type Instancer."""
    mat = bpy.data.materials.get(name)
    if mat is not None:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return mat
    node = nt.nodes.new("ShaderNodeAttribute")
    node.attribute_type = "INSTANCER"
    node.attribute_name = COLOR_ATTR
    node.location = (bsdf.location.x - 300, bsdf.location.y)
    nt.links.new(node.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(node.outputs["Alpha"], bsdf.inputs["Alpha"])
    return mat


def tag_material(tag, instances=False):
    """One material per '::tag' (a copy of the base one, free to edit)."""
    base_name = INSTANCE_MATERIAL if instances else BASE_MATERIAL
    name = "%s %s" % (base_name, tag)
    mat = bpy.data.materials.get(name)
    if mat is None:
        src = instance_material() if instances else base_material()
        mat = src.copy()
        mat.name = name
    return mat


def _new_group(name):
    ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT",
                            socket_type="NodeSocketGeometry")
    ng.interface.new_socket("Geometry", in_out="OUTPUT",
                            socket_type="NodeSocketGeometry")
    return ng


def _socket_identifier(ng, name):
    for item in ng.interface.items_tree:
        if getattr(item, "in_out", None) == "INPUT" and item.name == name:
            return item.identifier
    return None


def set_modifier_input(mod, name, value):
    """Set a Geometry Nodes modifier input by its name.

    Blender 5.x: mod.properties.inputs.<identifier>.value
    Blender 4.2-4.x: mod[<identifier>] (ID property)."""
    ident = _socket_identifier(mod.node_group, name)
    if ident is None:
        return False
    props = getattr(mod, "properties", None)
    inputs = getattr(props, "inputs", None) if props is not None else None
    sock = getattr(inputs, ident, None) if inputs is not None else None
    if sock is not None and hasattr(sock, "value"):
        sock.value = value
    else:
        mod[ident] = value
    return True


def _float_input(ng, name, default):
    s = ng.interface.new_socket(name, in_out="INPUT",
                                socket_type="NodeSocketFloat")
    s.default_value = default
    s.min_value = 0.0
    return s


def lines_group():
    """Edges -> tubes (Mesh to Curve, Curve to Mesh with a circle)."""
    ng = bpy.data.node_groups.get(LINES_GROUP)
    if ng is not None:
        return ng
    ng = _new_group(LINES_GROUP)
    _float_input(ng, "Radius", 0.02)
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    m2c = N.new("GeometryNodeMeshToCurve")
    circ = N.new("GeometryNodeCurvePrimitiveCircle")
    circ.inputs["Resolution"].default_value = 8
    c2m = N.new("GeometryNodeCurveToMesh")
    c2m.inputs["Fill Caps"].default_value = True
    smat = N.new("GeometryNodeSetMaterial")
    smat.inputs["Material"].default_value = base_material()
    L.new(gi.outputs["Geometry"], m2c.inputs["Mesh"])
    L.new(gi.outputs["Radius"], circ.inputs["Radius"])
    L.new(m2c.outputs["Curve"], c2m.inputs["Curve"])
    L.new(circ.outputs["Curve"], c2m.inputs["Profile Curve"])
    L.new(c2m.outputs["Mesh"], smat.inputs["Geometry"])
    L.new(smat.outputs["Geometry"], go.inputs["Geometry"])
    for i, node in enumerate((gi, m2c, circ, c2m, smat, go)):
        node.location = (i * 200, 0)
    return ng


def points_group():
    """Vertices -> small spheres (instanced, then realised for colours)."""
    ng = bpy.data.node_groups.get(POINTS_GROUP)
    if ng is not None:
        return ng
    ng = _new_group(POINTS_GROUP)
    _float_input(ng, "Radius", 0.05)
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    ico = N.new("GeometryNodeMeshIcoSphere")
    ico.inputs["Subdivisions"].default_value = 2
    iop = N.new("GeometryNodeInstanceOnPoints")
    real = N.new("GeometryNodeRealizeInstances")
    smat = N.new("GeometryNodeSetMaterial")
    smat.inputs["Material"].default_value = base_material()
    L.new(gi.outputs["Radius"], ico.inputs["Radius"])
    L.new(gi.outputs["Geometry"], iop.inputs["Points"])
    L.new(ico.outputs["Mesh"], iop.inputs["Instance"])
    L.new(iop.outputs["Instances"], real.inputs["Geometry"])
    L.new(real.outputs["Geometry"], smat.inputs["Geometry"])
    L.new(smat.outputs["Geometry"], go.inputs["Geometry"])
    for i, node in enumerate((gi, ico, iop, real, smat, go)):
        node.location = (i * 200, 0)
    return ng


def spheres_group():
    """Points with a 4x4 matrix attribute -> sphere instances."""
    ng = bpy.data.node_groups.get(SPHERES_GROUP)
    if ng is not None:
        return ng
    ng = _new_group(SPHERES_GROUP)
    seg = ng.interface.new_socket("Segments", in_out="INPUT",
                                  socket_type="NodeSocketInt")
    seg.default_value = 16
    seg.min_value = 3
    ng.interface.new_socket("Material", in_out="INPUT",
                            socket_type="NodeSocketMaterial")
    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput")
    go = N.new("NodeGroupOutput")
    sph = N.new("GeometryNodeMeshUVSphere")
    sph.inputs["Radius"].default_value = 0.5
    rings = N.new("ShaderNodeMath")
    rings.operation = "DIVIDE"
    rings.inputs[1].default_value = 2.0
    move = N.new("GeometryNodeTransform")
    move.inputs["Translation"].default_value = (0.5, 0.5, 0.5)
    shade = N.new("GeometryNodeSetShadeSmooth")
    smat = N.new("GeometryNodeSetMaterial")
    iop = N.new("GeometryNodeInstanceOnPoints")
    named = N.new("GeometryNodeInputNamedAttribute")
    named.data_type = "FLOAT4X4"
    named.inputs["Name"].default_value = MATRIX_ATTR
    sit = N.new("GeometryNodeSetInstanceTransform")
    L.new(gi.outputs["Segments"], sph.inputs["Segments"])
    L.new(gi.outputs["Segments"], rings.inputs[0])
    L.new(rings.outputs[0], sph.inputs["Rings"])
    L.new(sph.outputs["Mesh"], move.inputs["Geometry"])
    L.new(move.outputs["Geometry"], shade.inputs["Geometry"])
    L.new(shade.outputs["Geometry"], smat.inputs["Geometry"])
    L.new(gi.outputs["Material"], smat.inputs["Material"])
    L.new(gi.outputs["Geometry"], iop.inputs["Points"])
    L.new(smat.outputs["Geometry"], iop.inputs["Instance"])
    L.new(iop.outputs["Instances"], sit.inputs["Instances"])
    L.new(named.outputs[0], sit.inputs["Transform"])
    L.new(sit.outputs["Instances"], go.inputs["Geometry"])
    for i, node in enumerate((gi, sph, move, shade, smat, iop, sit, go)):
        node.location = (i * 200, 0)
    rings.location = (200, -200)
    named.location = (1000, -200)
    return ng


def _add_modifier(ob, ng, **inputs):
    mod = ob.modifiers.new(ng.name, "NODES")
    mod.node_group = ng
    for name, value in inputs.items():
        set_modifier_input(mod, name, value)
    return mod


def instances_mesh(name, data, tag=None):
    """Point mesh carrying one 4x4 matrix and one colour per sphere."""
    m4, col = es_geometry.instance_matrices(data, tag)
    n = m4.shape[0]
    me = bpy.data.meshes.new(name)
    me.vertices.add(n)
    me.attributes["position"].data.foreach_set(
        "vector", np.ascontiguousarray(m4[:, :3, 3]).ravel())
    # Blender stores 4x4 matrix attributes column by column
    me.attributes.new(MATRIX_ATTR, "FLOAT4X4", "POINT").data.foreach_set(
        "value", np.ascontiguousarray(m4.transpose(0, 2, 1)).ravel())
    me.color_attributes.new(COLOR_ATTR, "BYTE_COLOR", "POINT").data \
        .foreach_set("color_srgb", np.ascontiguousarray(col).ravel())
    return me


# ---------------------------------------------------------------------------
# objects
# ---------------------------------------------------------------------------
def result_matrix(context, y_up=True):
    """World matrix given to every object of a result."""
    m = Matrix.Translation(context.scene.cursor.location)
    if y_up:
        m = m @ Matrix.Rotation(math.pi / 2, 4, "X")
    return m


def result_objects(scene, label):
    return [ob for ob in scene.objects if ob.get(SOURCE_KEY) == label]


def remove_previous(scene, label, keep=()):
    """Delete the objects of this scene made earlier from the same script."""
    n = 0
    keep = set(keep)
    for ob in list(scene.objects):
        if ob.get(SOURCE_KEY) == label and ob not in keep:
            data = ob.data
            bpy.data.objects.remove(ob)
            n += 1
            if data is not None and data.users == 0 \
                    and isinstance(data, bpy.types.Mesh):
                bpy.data.meshes.remove(data)
    return n


class BuildOptions:
    """Plain copy of the panel settings used by a build."""

    def __init__(self, st=None):
        self.sphere_segments = getattr(st, "sphere_segments", 16)
        self.render_lines = getattr(st, "render_lines", True)
        self.line_radius = getattr(st, "line_radius", 0.02)
        self.point_radius = getattr(st, "point_radius", 0.05)
        self.sphere_instances = getattr(st, "sphere_instances", False)
        self.instance_threshold = getattr(st, "instance_threshold", 100_000)
        self.replace_previous = getattr(st, "replace_previous", True)
        self.show_colors = getattr(st, "show_colors", True)
        self.render_look = getattr(st, "render_look", False)
        self.script_camera = getattr(st, "script_camera", False)
        self.y_up = True


def use_instances(result, opts):
    return bool(opts.sphere_instances
                and result.count("sphere") > opts.instance_threshold)


def _gb(nbytes):
    return "%.1f" % (nbytes / 1024 ** 3)


def too_large_text(nbytes):
    """English message for MeshTooLarge (translated by the caller)."""
    return ("The result is too large: about %s GB of memory would be needed "
            "(limit %s GB). Lower the object limit or Sphere detail, or "
            "add limits to the script" % (_gb(nbytes),
                                          _gb(es_geometry.MAX_MESH_BYTES)))


def build_job(result, context, label, opts):
    """Generator that builds the objects of a result in short steps.

    Yields (phase, fraction); the last item is ("done", [new objects]).
    Closing the generator early removes what it made."""
    made_meshes = []
    made_objects = []
    finished = False
    try:
        seg = max(4, int(opts.sphere_segments))
        instanced = use_instances(result, opts)
        rings = max(2, seg // 2)
        need = es_geometry.mesh_bytes(
            result, seg, rings, seg, ("sphere",) if instanced else ())
        if need > es_geometry.MAX_MESH_BYTES and not instanced and \
                result.count("sphere"):
            # as mesh the spheres would not fit: make them instances
            alone = es_geometry.mesh_bytes(result, seg, rings, seg,
                                           ("sphere",))
            if alone <= es_geometry.MAX_MESH_BYTES:
                instanced = True
                result.warnings.append(
                    (0, "The spheres were made as instances: as a mesh they "
                     "would need about %s GB of memory"
                     % _gb(need)))
                need = alone
        if need > es_geometry.MAX_MESH_BYTES:
            raise es_geometry.MeshTooLarge(need)
        builder = es_geometry.SolidBuilder(
            result, sphere_segments=seg, sphere_rings=rings,
            cylinder_segments=seg,
            exclude=("sphere",) if instanced else ())
        for frac in builder.steps():
            yield "arrays", frac
        solids = builder.arrays
        pieces = []          # (name, mesh, kind)
        if solids.nv:
            me = bpy.data.meshes.new(label)
            made_meshes.append(me)
            for frac in mesh_steps(me, solids):
                yield "mesh", frac
            me.materials.append(base_material())
            for tag in result.tags[1:]:
                me.materials.append(tag_material(tag))
            pieces.append((label, me, "solids"))
        edges = es_geometry.build_edges(result)
        if edges.nv:
            me = mesh_from_arrays(label + " lines", edges)
            made_meshes.append(me)
            me.materials.append(base_material())
            pieces.append((label + " lines", me, "edges"))
        yield "mesh", 1.0
        points = es_geometry.build_points(result)
        if points.nv:
            me = mesh_from_arrays(label + " points", points)
            made_meshes.append(me)
            me.materials.append(base_material())
            pieces.append((label + " points", me, "points"))
        if instanced:
            data = result.prims["sphere"]
            for t_idx, tag in enumerate(result.tags):
                if not (data["tag"] == t_idx).any():
                    continue
                name = label + " spheres" + (" " + tag if tag else "")
                me = instances_mesh(name, data, t_idx)
                made_meshes.append(me)
                mat = tag_material(tag, True) if tag else instance_material()
                pieces.append((name, me, ("spheres", mat)))
                yield "instances", 1.0
        # -- finish: replace the old result, link the new objects ------------
        world = result_matrix(context, opts.y_up)
        if opts.replace_previous:
            remove_previous(context.scene, label)
        collection = context.collection or context.scene.collection
        for name, me, kind in pieces:
            ob = bpy.data.objects.new(name, me)
            made_objects.append(ob)
            ob.matrix_world = world
            ob[SOURCE_KEY] = label
            if kind == "edges" and opts.render_lines:
                _add_modifier(ob, lines_group(), Radius=float(opts.line_radius))
            elif kind == "points" and opts.render_lines:
                _add_modifier(ob, points_group(),
                              Radius=float(opts.point_radius))
            elif isinstance(kind, tuple):
                me.materials.append(kind[1])
                _add_modifier(ob, spheres_group(), Segments=seg,
                              Material=kind[1])
            collection.objects.link(ob)
        finished = True
        yield "done", list(made_objects)
    finally:
        if not finished:
            for ob in made_objects:
                try:
                    bpy.data.objects.remove(ob)
                except ReferenceError:
                    pass
            for me in made_meshes:
                try:
                    if me.users == 0:
                        bpy.data.meshes.remove(me)
                except ReferenceError:
                    pass


def build_objects(result, context, label="Rule Forge", opts=None):
    """Synchronous build (scripts, tests). Returns the new objects."""
    opts = opts or BuildOptions()
    objects = []
    for phase, value in build_job(result, context, label, opts):
        if phase == "done":
            objects = value
    return objects


# ---------------------------------------------------------------------------
# viewport and look
# ---------------------------------------------------------------------------
def show_colors_in_viewports(screen):
    """Solid view: colour from the attribute (only in Solid shading)."""
    if screen is None:
        return
    for area in screen.areas:
        if area.type == "VIEW_3D":
            try:
                area.spaces.active.shading.color_type = "VERTEX"
            except TypeError:
                pass


def look_active(scene):
    return scene.world is not None and scene.world.name == LOOK_WORLD \
        and LOOK_PREV_KEY in scene


def apply_render_look(scene, background=None):
    """Own World and a sun light, in a collection of their own.

    The scene's World is not changed: the scene is pointed to another World,
    and the previous one is remembered so that remove_render_look() can
    restore it."""
    world = bpy.data.worlds.get(LOOK_WORLD)
    if world is None:
        world = bpy.data.worlds.new(LOOK_WORLD)
    if not look_active(scene):
        scene[LOOK_PREV_KEY] = scene.world.name if scene.world else ""
    rgb = list(background) if background is not None else [0.18, 0.18, 0.2]
    lin = [float(v) for v in srgb_to_linear(rgb)]
    world.color = lin
    world.use_nodes = True
    bg = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"),
              None)
    if bg is not None:
        bg.inputs["Color"].default_value = lin + [1.0]
        bg.inputs["Strength"].default_value = 1.0
    scene.world = world
    coll = bpy.data.collections.get(LOOK_COLLECTION)
    if coll is None:
        coll = bpy.data.collections.new(LOOK_COLLECTION)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    if not any(o.type == "LIGHT" for o in coll.objects):
        light = bpy.data.lights.new(LOOK_COLLECTION + " Sun", "SUN")
        light.energy = 3.0
        light.angle = math.radians(8.0)
        sun = bpy.data.objects.new(LOOK_COLLECTION + " Sun", light)
        sun.rotation_euler = (math.radians(50), 0.0, math.radians(35))
        coll.objects.link(sun)
    return world


def remove_render_look(scene):
    """Undo apply_render_look(): previous World back, light removed."""
    prev = scene.get(LOOK_PREV_KEY)
    if prev is not None:
        scene.world = bpy.data.worlds.get(prev) if prev else None
        del scene[LOOK_PREV_KEY]
    coll = bpy.data.collections.get(LOOK_COLLECTION)
    if coll is not None:
        for ob in list(coll.objects):
            data = ob.data
            bpy.data.objects.remove(ob)
            if data is not None and data.users == 0:
                bpy.data.lights.remove(data)
        bpy.data.collections.remove(coll)
    world = bpy.data.worlds.get(LOOK_WORLD)
    if world is not None and world.users == 0:
        bpy.data.worlds.remove(world)


def apply_script_camera(context, result, y_up=True):
    """Camera 'Rule Forge Camera' from the script's view settings.

    See core/es_camera.py (model measured in Structure Synth 1.5). Returns the camera object
    or None if the script has no view settings."""
    cam = es_camera.script_camera(result.settings)
    if cam is None:
        return None
    ob = bpy.data.objects.get(CAMERA_NAME)
    if ob is None or ob.type != "CAMERA":
        data = bpy.data.cameras.new(CAMERA_NAME)
        ob = bpy.data.objects.new(CAMERA_NAME, data)
    if ob.name not in context.scene.objects:
        (context.collection or context.scene.collection).objects.link(ob)
    m = Matrix([list(row) for row in cam["matrix"]])
    ob.matrix_world = result_matrix(context, y_up) @ m
    data = ob.data
    data.sensor_fit = "VERTICAL"
    data.angle_y = math.radians(cam["fov"] or DEFAULT_FOV)
    data.clip_end = max(data.clip_end, cam["distance"] * 4.0)
    if context.scene.camera is None:
        context.scene.camera = ob
    return ob


def frame_objects(context, objects):
    """Frame the objects in every 3D Viewport (of every window)."""
    if not objects:
        return False
    targets = []
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                region = next((r for r in area.regions
                               if r.type == "WINDOW"), None)
                if region is not None:
                    targets.append((window, area, region))
    if not targets:
        return False
    selected = [o for o in context.view_layer.objects if o.select_get()]
    active = context.view_layer.objects.active
    try:
        for o in selected:
            o.select_set(False)
        for o in objects:
            o.select_set(True)
        for window, area, region in targets:
            with context.temp_override(window=window, area=area,
                                       region=region):
                bpy.ops.view3d.view_selected(use_all_regions=False)
        return True
    finally:
        for o in objects:
            o.select_set(False)
        for o in selected:
            o.select_set(True)
        context.view_layer.objects.active = active


# ---------------------------------------------------------------------------
# images for 'colorpool image:'
# ---------------------------------------------------------------------------
MAX_POOL_PIXELS = 262_144


def find_image(name, folders):
    """Absolute path of an image named in a script, or None.

    Absolute names are used as they are; relative names are looked for in
    the given folders (the .es file's folder first)."""
    name = os.path.expanduser(name)
    if os.path.isabs(name) or name.startswith("//"):
        path = bpy.path.abspath(name)
        return path if os.path.isfile(path) else None
    for folder in folders:
        if folder:
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                return os.path.abspath(path)
    return None


def load_pool_pixels(path):
    """RGB pixels (n, 3), display (sRGB) values 0..1, at most
    MAX_POOL_PIXELS (evenly subsampled). The image datablock is removed
    again if it was not in the file before."""
    existing = {im.name for im in bpy.data.images}
    img = bpy.data.images.load(path, check_existing=True)
    try:
        n = img.size[0] * img.size[1]
        if n == 0:
            return None
        px = np.empty(n * img.channels, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(n, img.channels)
        rgb = px[:, :3] if img.channels >= 3 else np.repeat(px[:, :1], 3, 1)
        if img.is_float:                 # float images hold linear values
            rgb = np.where(rgb <= 0.0031308, rgb * 12.92,
                           1.055 * np.power(np.clip(rgb, 0, None), 1 / 2.4)
                           - 0.055)
        if n > MAX_POOL_PIXELS:
            rgb = rgb[np.linspace(0, n - 1, MAX_POOL_PIXELS).astype(np.int64)]
        return np.clip(rgb, 0.0, 1.0)
    finally:
        if img.name not in existing:
            bpy.data.images.remove(img)


# ---------------------------------------------------------------------------
# export
# ---------------------------------------------------------------------------
EXPORT_FORMATS = (("OBJ", ".obj"), ("GLB", ".glb"), ("BLEND", ".blend"))


def _op_kwargs(op, wanted):
    """Keep only the keyword arguments the operator has (they differ
    between Blender versions)."""
    try:
        names = set(op.get_rna_type().properties.keys())
    except Exception:
        return wanted
    return {k: v for k, v in wanted.items() if k in names}


def export_objects(context, objects, path, fmt):
    """Write the objects to OBJ, glTF binary or .blend. Returns path."""
    if fmt == "BLEND":
        data = set(objects)
        for ob in objects:
            if ob.data is not None:
                data.add(ob.data)
            for slot in ob.material_slots:
                if slot.material is not None:
                    data.add(slot.material)
            for mod in ob.modifiers:
                if getattr(mod, "node_group", None) is not None:
                    data.add(mod.node_group)
        bpy.data.libraries.write(path, data, fake_user=True)
        return path
    selected = [o for o in context.view_layer.objects if o.select_get()]
    active = context.view_layer.objects.active
    try:
        for o in selected:
            o.select_set(False)
        for o in objects:
            o.select_set(True)
        if objects:
            context.view_layer.objects.active = objects[0]
        if fmt == "OBJ":
            op = bpy.ops.wm.obj_export
            op(**_op_kwargs(op, dict(
                filepath=path, export_selected_objects=True,
                apply_modifiers=True, export_colors=True,
                export_materials=True, forward_axis="NEGATIVE_Z",
                up_axis="Y")))
        else:
            op = bpy.ops.export_scene.gltf
            op(**_op_kwargs(op, dict(
                filepath=path, export_format="GLB", use_selection=True,
                export_apply=True)))
    finally:
        for o in objects:
            o.select_set(False)
        for o in selected:
            o.select_set(True)
        context.view_layer.objects.active = active
    return path
