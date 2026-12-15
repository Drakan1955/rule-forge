# SPDX-License-Identifier: GPL-3.0-or-later
"""Scene settings of the add-on (sidebar panel and operators).

Labels are short (at most 20 characters, also in Italian: the quality
control checks it); the details are in the tooltips."""
import os

import bpy
import bpy.utils.previews
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty,
                       FloatProperty, FloatVectorProperty, IntProperty,
                       PointerProperty, StringProperty)

from . import live
from .rf_i18n import CTX

EXAMPLES_DIR = os.path.join(os.path.dirname(__file__), "examples")
PREVIEWS_DIR = os.path.join(EXAMPLES_DIR, "previews")

# file -> (label, description); files not listed get a label from their name
EXAMPLE_INFO = {
    "tree.es": ("Tree", "Random tree: three weighted versions of one rule"),
    "pythagoras_tree.es": ("Pythagoras tree",
                           "3D Pythagoras tree: every box carries two "
                           "smaller ones"),
    "coral.es": ("Coral", "Branching coral of spheres"),
    "menger_sponge.es": ("Menger sponge",
                         "Fractal: every cube becomes 20 smaller cubes"),
    "sierpinski.es": ("Sierpinski", "Fractal pyramid of boxes"),
    "spiral.es": ("Spiral", "Spiral of boxes and spheres, with sliders"),
    "cathedral.es": ("Cathedral",
                     "Architecture: nave with columns, arches and vault"),
    "tower.es": ("Tower", "Architecture: twisting tower of floors"),
    "city.es": ("City", "Random city blocks from a colour list"),
    "colour_lattice.es": ("Colour lattice",
                          "Grids and spheres, one colour channel per axis"),
    "primitives.es": ("Primitives", "Every primitive, with material tags"),
    "nautilus.es": ("Nautilus (author)",
                    "Example by the author of the add-on, Drakan: six "
                    "spiral arms with blades and flowers"),
}
EXAMPLE_ORDER = tuple(EXAMPLE_INFO)

_previews = None
_EXAMPLE_ITEMS = []      # Blender keeps only references: keep them alive


def example_files():
    """[(file name, label, description)] of the built-in examples."""
    found = set()
    if os.path.isdir(EXAMPLES_DIR):
        found = {f for f in os.listdir(EXAMPLES_DIR)
                 if f.lower().endswith(".es")}
    out = []
    for f in EXAMPLE_ORDER:
        if f in found:
            out.append((f,) + EXAMPLE_INFO[f])
    for f in sorted(found - set(EXAMPLE_ORDER)):
        out.append((f, os.path.splitext(f)[0].replace("_", " ").capitalize(),
                    ""))
    return out


def _example_items(self, context):
    if not _EXAMPLE_ITEMS:
        for i, (f, label, desc) in enumerate(example_files()):
            icon = 0
            if _previews is not None:
                key = os.path.splitext(f)[0]
                if key in _previews:
                    icon = _previews[key].icon_id
            _EXAMPLE_ITEMS.append((f, label, desc, icon, i))
        if not _EXAMPLE_ITEMS:
            _EXAMPLE_ITEMS.append(("NONE", "(none)", "", 0, 0))
    return _EXAMPLE_ITEMS


def _load_previews():
    global _previews
    _previews = bpy.utils.previews.new()
    if os.path.isdir(PREVIEWS_DIR):
        for f in sorted(os.listdir(PREVIEWS_DIR)):
            if f.lower().endswith(".png"):
                _previews.load(os.path.splitext(f)[0],
                               os.path.join(PREVIEWS_DIR, f), "IMAGE")


def _clamp_slider(self, context):
    lo, hi = min(self.min, self.max), max(self.min, self.max)
    v = min(max(self.value, lo), hi)
    if self.is_int:
        v = float(round(v))
    if v != self.value:
        self.value = v             # calls this function again
        return
    live.request(self.id_data)


def _render_look_update(self, context):
    from . import blender_output
    scene = context.scene
    if self.render_look:
        bg = tuple(self.last_background) if self.has_background else None
        blender_output.apply_render_look(scene, bg)
    else:
        blender_output.remove_render_look(scene)


class RULEFORGE_PG_slider(bpy.types.PropertyGroup):
    """One '#define name value (float:min-max)' of the script."""
    # 'name' is inherited from PropertyGroup
    value: FloatProperty(name="Value", translation_context=CTX, update=_clamp_slider)
    min: FloatProperty(name="Minimum", translation_context=CTX)
    max: FloatProperty(name="Maximum", translation_context=CTX)
    is_int: BoolProperty(name="Whole number", translation_context=CTX)

    def as_text(self):
        if self.is_int:
            return str(int(round(self.value)))
        return ("%.6f" % self.value).rstrip("0").rstrip(".")


class RULEFORGE_PG_settings(bpy.types.PropertyGroup):
    # -- script -------------------------------------------------------------
    source_type: EnumProperty(
        name="Source", translation_context=CTX,
        description="Where the script comes from",
        items=(("TEXT", "Text", "A text in Blender (Text Editor)"),
               ("FILE", "File", "An EisenScript file (.es) on disk")),
        default="TEXT",
    )
    filepath: StringProperty(
        name="Script file", translation_context=CTX,
        description="EisenScript file (.es) to build",
        subtype="FILE_PATH",
    )
    text: PointerProperty(
        name="Text", translation_context=CTX,
        description="Text in Blender holding the script",
        type=bpy.types.Text,
    )
    example: EnumProperty(
        name="Example", translation_context=CTX,
        description="Built-in example scripts",
        items=_example_items,
    )
    sliders: CollectionProperty(name="Sliders", translation_context=CTX, type=RULEFORGE_PG_slider)
    live_update: BoolProperty(
        name="Live update", translation_context=CTX,
        description="Build again a moment after a slider is moved. For quick "
                    "scripts: when the last build took more than 1 s, press "
                    "Build",
        default=False,
    )
    # -- build ----------------------------------------------------------------
    seed: IntProperty(
        name="Seed", translation_context=CTX,
        description="Random seed ('set seed' in the script takes precedence)",
        default=0, min=0,
    )
    object_limit: IntProperty(
        name="Object limit", translation_context=CTX,
        description="Stop when this many objects have been made, whatever "
                    "the script says",
        default=1_000_000, min=1, max=20_000_000,
    )
    # -- appearance -------------------------------------------------------------
    sphere_segments: IntProperty(
        name="Sphere detail", translation_context=CTX,
        description="Segments around each sphere (rings are half of them). "
                    "Fewer segments: lighter meshes",
        default=16, min=4, max=64,
    )
    render_lines: BoolProperty(
        name="Solid lines", translation_context=CTX,
        description="Turn lines, grids and points into thin tubes and small "
                    "spheres (Geometry Nodes), so that they show in renders",
        default=True,
    )
    line_radius: FloatProperty(
        name="Line radius", translation_context=CTX,
        description="Radius of the tubes made from lines and grids",
        default=0.02, min=0.0001, soft_max=0.5, precision=3,
    )
    point_radius: FloatProperty(
        name="Point radius", translation_context=CTX,
        description="Radius of the small spheres made from points",
        default=0.05, min=0.0001, soft_max=1.0, precision=3,
    )
    sphere_instances: BoolProperty(
        name="Sphere instances", translation_context=CTX,
        description="When a result has more spheres than the threshold, make "
                    "them instances instead of mesh: much less memory and a "
                    "faster build, but a slower viewport, colours only in "
                    "Material Preview and Rendered views, and not editable "
                    "as mesh",
        default=False,
    )
    instance_threshold: IntProperty(
        name="Above", translation_context=CTX,
        description="Number of spheres above which they become instances "
                    "(100,000 spheres as mesh are about 11 million vertices)",
        default=100_000, min=1,
    )
    show_colors: BoolProperty(
        name="Solid colours", translation_context=CTX,
        description="Switch the Solid view of the 3D Viewport to the colour "
                    "attribute after building",
        default=True,
    )
    render_look: BoolProperty(
        name="Render look", translation_context=CTX,
        description="Use a World of its own (with the script's background "
                    "colour) and a sun light, ready for rendering. Turning it "
                    "off gives the previous World back and removes the light",
        default=False,
        update=_render_look_update,
    )
    # -- result -------------------------------------------------------------------
    replace_previous: BoolProperty(
        name="Replace old", translation_context=CTX,
        description="Delete the objects made earlier from the same script "
                    "when the new ones are ready",
        default=True,
    )
    script_camera: BoolProperty(
        name="Script camera", translation_context=CTX,
        description="Place 'Rule Forge Camera' using the view settings saved "
                    "in the script (set translation, rotation, pivot, "
                    "scale), as Structure Synth shows them (checked by "
                    "measuring its viewer)",
        default=False,
    )
    export_dir: StringProperty(
        name="Export folder", translation_context=CTX,
        description="Folder proposed when saving scripts and exporting "
                    "results (remembered)",
        subtype="DIR_PATH",
    )
    # -- panel sections ---------------------------------------------------------
    show_script: BoolProperty(name="Script", translation_context=CTX, default=True)
    show_build: BoolProperty(name="Build", translation_context=CTX, default=True)
    show_look: BoolProperty(name="Appearance", translation_context=CTX, default=False)
    show_result: BoolProperty(name="Result", translation_context=CTX, default=True)
    # -- run state -------------------------------------------------------------
    running: BoolProperty(default=False, options={"SKIP_SAVE"})
    progress: FloatProperty(default=0.0, min=0.0, max=1.0, subtype="FACTOR",
                            options={"SKIP_SAVE"})
    status: StringProperty(default="", options={"SKIP_SAVE"})
    last_note: StringProperty(default="", options={"SKIP_SAVE"})
    last_seconds: FloatProperty(default=0.0, options={"SKIP_SAVE"})
    last_info: StringProperty(default="")
    last_error: StringProperty(default="")
    last_error_line: IntProperty(default=0)
    last_warnings: StringProperty(default="")
    last_label: StringProperty(default="")
    has_background: BoolProperty(default=False)
    last_background: FloatVectorProperty(size=3, default=(0.0, 0.0, 0.0),
                                         subtype="COLOR_GAMMA")


classes = (RULEFORGE_PG_slider, RULEFORGE_PG_settings)


def register():
    _load_previews()
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.rule_forge = PointerProperty(type=RULEFORGE_PG_settings)


def unregister():
    global _previews
    del bpy.types.Scene.rule_forge
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews = None
    _EXAMPLE_ITEMS.clear()
