# SPDX-License-Identifier: GPL-3.0-or-later
"""Interface: sidebar panel (View3D > Sidebar > Rule Forge) in the style of
the author's other add-ons (one panel, titled boxes, labels inside the
fields), and a menu entry in the Text Editor (Text menu)."""
import textwrap

import bpy
from bpy.app.translations import pgettext_iface as iface_

from .operators import RULEFORGE_OT_build, file_path, text_for_file
from .rf_i18n import CTX

CATEGORY = "Rule Forge"
# button and box texts written in this file (translated in CTX)
UI_LABELS = ("Script", "Build", "Appearance", "Result", "Examples", "Sliders",
             "Reset", "Variation", "Export")


def _wrapped(layout, context, text, icon="NONE", alert=False):
    """Labels that wrap to the width of the sidebar."""
    width = context.region.width if context.region else 300
    scale = context.preferences.system.ui_scale
    chars = max(20, int(width / (7.0 * scale)) - 6)
    col = layout.column(align=True)
    col.alert = alert
    first = True
    for para in text.split("\n"):
        for line in textwrap.wrap(para, chars) or [""]:
            col.label(text=line, icon=icon if first else "BLANK1",
                      translate=False)
            first = False
    return col


def _section(layout, st, prop, title, icon):
    """Box with a clickable title; returns the box if it is open."""
    box = layout.box()
    row = box.row(align=True)
    is_open = getattr(st, prop)
    row.prop(st, prop, text="", emboss=False,
             icon="TRIA_DOWN" if is_open else "TRIA_RIGHT")
    row.label(text=title, icon=icon, text_ctxt=CTX)
    return box if is_open else None


class RULEFORGE_PT_main(bpy.types.Panel):
    bl_label = "Rule Forge"
    bl_idname = "RULEFORGE_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY
    bl_translation_context = CTX

    @classmethod
    def poll(cls, context):
        return getattr(context.scene, "rule_forge", None) is not None

    def draw_header_preset(self, context):
        # right end of the panel title: help ("?")
        self.layout.operator("ruleforge.help", text="", icon="QUESTION",
                             emboss=False)

    def draw(self, context):
        st = context.scene.rule_forge
        layout = self.layout
        self.draw_script(context, st, layout)
        self.draw_build(context, st, layout)
        self.draw_look(context, st, layout)
        self.draw_result(context, st, layout)

    # -- Script -----------------------------------------------------------------
    def draw_script(self, context, st, layout):
        box = _section(layout, st, "show_script", "Script", "TEXT")
        if box is None:
            return
        box.row().prop(st, "source_type", expand=True)
        if st.source_type == "TEXT":
            row = box.row(align=True)
            row.template_ID(st, "text", new="text.new")
            row.operator("ruleforge.show_text", text="", icon="WINDOW")
            row = box.row(align=True)
            row.operator("ruleforge.paste", icon="PASTEDOWN")
            row.operator("ruleforge.save_script", icon="FILE_TICK")
        else:
            box.prop(st, "filepath", text="")
            row = box.row(align=True)
            row.operator("ruleforge.edit_file", icon="TEXT")
            row.operator("ruleforge.save_script", icon="FILE_TICK")
            text = text_for_file(file_path(st))
            if text is not None:
                note = iface_("Unsaved changes are used. Text > Save writes "
                              "them", CTX) if text.is_dirty else \
                    iface_("Open in Blender: its changes are used", CTX)
                _wrapped(box, context, note, icon="INFO")
        col = box.column(align=True)
        col.label(text="Examples", icon="PRESET", text_ctxt=CTX)
        col.template_icon_view(st, "example", show_labels=True, scale=5.0,
                               scale_popup=6.0)
        col.operator("ruleforge.load_example", icon="IMPORT")
        if len(st.sliders):
            sub = box.column(align=True)
            sub.label(text="Sliders", icon="OPTIONS", text_ctxt=CTX)
            for s in st.sliders:
                sub.prop(s, "value", text=s.name, translate=False)
            sub.prop(st, "live_update")
            row = sub.row(align=True)
            row.operator("ruleforge.read_sliders", icon="FILE_REFRESH")
            op = row.operator("ruleforge.read_sliders", text="Reset",
                              icon="LOOP_BACK", text_ctxt=CTX)
            op.reset = True

    # -- Build ------------------------------------------------------------------
    def draw_build(self, context, st, layout):
        box = _section(layout, st, "show_build", "Build", "PLAY")
        if box is None:
            return
        row = box.row(align=True)
        row.prop(st, "seed")
        row.operator("ruleforge.random_seed", text="", icon="FILE_REFRESH")
        box.prop(st, "object_limit")
        # the buttons never move or disappear (greyed while building), so the
        # one under the mouse can be pressed again at once
        row = box.row(align=True)
        row.scale_y = 1.6
        row.operator(RULEFORGE_OT_build.bl_idname, icon="PLAY")
        op = row.operator(RULEFORGE_OT_build.bl_idname, text="Variation",
                          icon="FILE_REFRESH", text_ctxt=CTX)
        op.variation = True
        if st.running:
            col = box.column()
            if hasattr(col, "progress"):
                col.progress(factor=st.progress, text=st.status)
            else:
                col.label(text=st.status)
            col.operator("ruleforge.cancel", icon="CANCEL")
        elif st.last_note:
            _wrapped(box, context, st.last_note, icon="INFO")

    # -- Appearance -------------------------------------------------------------
    def draw_look(self, context, st, layout):
        box = _section(layout, st, "show_look", "Appearance", "SHADING_RENDERED")
        if box is None:
            return
        box.prop(st, "sphere_segments")
        box.prop(st, "sphere_instances")
        sub = box.column()
        sub.active = st.sphere_instances
        sub.prop(st, "instance_threshold")
        box.prop(st, "render_lines")
        sub = box.column(align=True)
        sub.active = st.render_lines
        sub.prop(st, "line_radius")
        sub.prop(st, "point_radius")
        box.prop(st, "show_colors")
        box.prop(st, "render_look")

    # -- Result -----------------------------------------------------------------
    def draw_result(self, context, st, layout):
        box = _section(layout, st, "show_result", "Result", "OBJECT_DATA")
        if box is None:
            return
        if st.last_error:
            _wrapped(box, context, st.last_error, icon="ERROR", alert=True)
            if st.last_error_line > 0:
                box.operator("ruleforge.goto_error", icon="TEXT")
        if st.last_info:
            _wrapped(box, context, st.last_info, icon="CHECKMARK")
        if st.last_warnings:
            _wrapped(box, context, st.last_warnings, icon="INFO")
        row = box.row(align=True)
        row.operator("ruleforge.frame", icon="ZOOM_SELECTED")
        row.operator_menu_enum("ruleforge.export", "format", text="Export",
                               icon="EXPORT", text_ctxt=CTX)
        box.prop(st, "export_dir", text="")
        box.prop(st, "replace_previous")
        box.prop(st, "script_camera")


def text_menu(self, context):
    self.layout.separator()
    op = self.layout.operator(RULEFORGE_OT_build.bl_idname,
                              text=iface_("Build with Rule Forge", CTX),
                              icon="MESH_CUBE")
    text = getattr(context.space_data, "text", None)
    if text is not None:
        op.source = text.name


classes = (RULEFORGE_PT_main,)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.TEXT_MT_text.append(text_menu)


def unregister():
    bpy.types.TEXT_MT_text.remove(text_menu)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
