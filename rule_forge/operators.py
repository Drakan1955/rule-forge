# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators: build (modal: Blender stays usable, Esc stops it in every
phase), examples, clipboard, sliders, Text Editor, frame, save, export."""
import math
import os
import random
import time

import bpy
from bpy.app.translations import pgettext_rpt as rpt_
from bpy.app.translations import pgettext_tip as tip_
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty

from . import blender_output, live
from .core.es_interpreter import STOP_TEXT, Interpreter
from .core import es_geometry, es_strict
from .core.es_parser import (EisenScriptError, fixed_seed, has_random_parts,
                             parse)
from .properties import EXAMPLES_DIR
from .rf_i18n import CTX, translate_message
from . import rf_links

MAX_FILE_BYTES = 5_000_000
STEP_SECONDS = 0.06        # work per timer tick (modal build)
MAX_WARNINGS_SHOWN = 6
MAX_SEED = 99999


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _settings(context):
    return getattr(context.scene, "rule_forge", None)


def _stem(name):
    base, ext = os.path.splitext(name)
    return base if ext.lower() == ".es" and base else name


def _text_editors(context):
    """Text Editor areas in every window."""
    out = []
    wm = context.window_manager
    for win in (wm.windows if wm else ()):
        for area in win.screen.areas:
            if area.type == "TEXT_EDITOR":
                out.append(area)
    return out


def _show_in_editor(context, text, line=0):
    """Show the text in the Text Editors that are already open."""
    areas = _text_editors(context)
    for area in areas:
        space = area.spaces.active
        space.text = text
        if line > 0:
            space.top = max(0, line - 6)
        area.tag_redraw()
    return bool(areas)


def open_text_editor(context, text, line=0):
    """Show the text in a Text Editor, opening a new window if none is open.

    Returns True if a Text Editor shows the text."""
    if _show_in_editor(context, text, line):
        return True
    wm = context.window_manager
    win = context.window
    if win is None or bpy.app.background:
        return False
    n = len(wm.windows)
    try:
        with context.temp_override(window=win):
            bpy.ops.wm.window_new()
    except RuntimeError:
        return False
    if len(wm.windows) <= n:
        return False
    new_win = wm.windows[-1]
    areas = list(new_win.screen.areas)
    if not areas:
        return False
    area = max(areas, key=lambda a: a.width * a.height)
    area.type = "TEXT_EDITOR"
    space = area.spaces.active
    space.text = text
    space.show_line_numbers = True
    space.show_syntax_highlight = True
    if line > 0:
        space.top = max(0, line - 6)
    return True


def _goto_line(context, text, line, open_editor=False):
    """Put the Text Editor cursor on the line of an error."""
    if text is None or line <= 0:
        return
    try:
        idx = min(line, len(text.lines)) - 1
        text.cursor_set(idx, character=0)
        if open_editor:
            open_text_editor(context, text, line)
        else:
            _show_in_editor(context, text, line)
    except Exception:
        pass


def _redraw(context):
    wm = context.window_manager
    for win in (wm.windows if wm else ()):
        for area in win.screen.areas:
            if area.type in ("VIEW_3D", "TEXT_EDITOR"):
                area.tag_redraw()


def _same_file(a, b):
    return os.path.normcase(os.path.abspath(a)) == \
        os.path.normcase(os.path.abspath(b))


def text_for_file(path):
    """The text in Blender that holds this file, if it is open."""
    if not path:
        return None
    for t in bpy.data.texts:
        if t.filepath and _same_file(bpy.path.abspath(t.filepath), path):
            return t
    return None


def file_path(st):
    return bpy.path.abspath(st.filepath) if st is not None and st.filepath \
        else ""


def _checked(content, text, label, folder):
    """The source as read, refused when it is too long for a script."""
    if len(content) > MAX_FILE_BYTES:
        raise EisenScriptError("The file is too large for a script")
    return content, text, label, folder


def read_source(context, source_name=""):
    """Return (text content, Text or None, label, folder of the .es file).

    With the source 'File', if the file is open as a text in Blender (Edit)
    that text is used, so that unsaved corrections count too."""
    st = _settings(context)
    if source_name:
        text = bpy.data.texts.get(source_name)
        if text is None:
            raise EisenScriptError("Text '%s' not found" % source_name)
        return _checked(text.as_string(), text, _stem(text.name),
                        _text_folder(text))
    if st is not None and st.source_type == "FILE":
        path = file_path(st)
        if not path:
            raise EisenScriptError("No script: choose a .es file")
        label = _stem(os.path.basename(path))
        folder = os.path.dirname(path)
        text = text_for_file(path)
        if text is not None:
            return _checked(text.as_string(), text, label, folder)
        if not os.path.isfile(path):
            raise EisenScriptError("File not found: %s" % path)
        if os.path.getsize(path) > MAX_FILE_BYTES:
            raise EisenScriptError("The file is too large for a script")
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(), None, label, folder
    text = st.text if st is not None else None
    if text is None:
        space = context.space_data
        if space is not None and space.type == "TEXT_EDITOR" and space.text:
            text = space.text
    if text is None:
        for area in _text_editors(context):
            if area.spaces.active.text:
                text = area.spaces.active.text
                break
    if text is None:
        raise EisenScriptError("No script: choose a text, paste one or load "
                               "an example")
    return _checked(text.as_string(), text, _stem(text.name),
                    _text_folder(text))


def _text_folder(text):
    if text is not None and text.filepath:
        return os.path.dirname(bpy.path.abspath(text.filepath))
    return ""


def same_sliders(st, script):
    """True if the panel has the sliders of the script (same names, kinds
    and ranges). The panel stores single precision, so the ranges are
    compared with a tolerance."""
    if len(st.sliders) != len(script.sliders):
        return False
    return all(s.name == name and s.is_int == (kind == "int")
               and math.isclose(s.min, lo, rel_tol=1e-6, abs_tol=1e-9)
               and math.isclose(s.max, hi, rel_tol=1e-6, abs_tol=1e-9)
               for s, (name, kind, lo, hi, _d, _l)
               in zip(st.sliders, script.sliders))


def sync_sliders(st, script):
    """Make the panel sliders match the '#define ... (float:a-b)' lines.

    Values already set by the user are kept for sliders of the same name."""
    if st is None or same_sliders(st, script):
        return False
    old = {s.name: (s.value, s.is_int) for s in st.sliders}
    wanted = [(name, kind, lo, hi, default)
              for name, kind, lo, hi, default, _line in script.sliders]
    with live.suspended():
        st.sliders.clear()
        for name, kind, lo, hi, default in wanted:
            s = st.sliders.add()
            s.name = name
            s.is_int = kind == "int"
            s.min, s.max = lo, hi
            if name in old:
                s.value = old[name][0]
            else:
                try:
                    s.value = float(default)
                except ValueError:
                    s.value = lo
    return True


def slider_overrides(st):
    if st is None:
        return {}
    return {s.name: s.as_text() for s in st.sliders}


def pool_images(script, folder):
    """Pixels for 'set colorpool image:NAME', or None (the interpreter then
    warns and uses randomhue). Relative names: the .es file's folder, then the
    .blend file's folder, then the examples folder."""
    pool = script.settings.get("colorpool")
    if not pool or pool[0] != "image":
        return None
    name = pool[1]
    blend_dir = os.path.dirname(bpy.data.filepath) if bpy.data.filepath \
        else ""
    path = blender_output.find_image(name, (folder, blend_dir, EXAMPLES_DIR))
    if path is None:
        return None
    try:
        pixels = blender_output.load_pool_pixels(path)
    except (RuntimeError, OSError):
        return None
    return {name: pixels} if pixels is not None else None


def prepare(context, source_name="", seed=None, object_limit=None):
    """Parse the script; return (Interpreter, Text or None, label).

    Raises EisenScriptError (with .text set when the script is a Text)."""
    st = _settings(context)
    source, text, label, folder = read_source(context, source_name)
    try:
        script = parse(source)                 # first pass: read the sliders
        if script.sliders:
            sync_sliders(st, script)
            script = parse(source, slider_overrides(st))
        elif st is not None and len(st.sliders):
            st.sliders.clear()
    except EisenScriptError as err:
        err.text = text        # so that the cursor can go to the line
        raise
    if seed is None:
        seed = st.seed if st is not None else 0
    if object_limit is None:
        object_limit = st.object_limit if st is not None else 1_000_000
    interp = Interpreter(script, seed=seed, object_limit=object_limit,
                         images=pool_images(script, folder))
    return interp, text, label


def after_build(context, result, label, objects):
    """Background, render look, camera, viewport colours."""
    st = _settings(context)
    if st is None:
        return
    st.last_label = label
    st.has_background = result.background is not None
    if result.background is not None:
        st.last_background = result.background
    if st.render_look:
        blender_output.apply_render_look(
            context.scene, result.background)
    if st.script_camera:
        blender_output.apply_script_camera(context, result)
    if st.show_colors:
        blender_output.show_colors_in_viewports(context.screen)
    for ob in context.selected_objects:
        ob.select_set(False)
    for ob in objects:
        ob.select_set(True)
    if objects:
        context.view_layer.objects.active = objects[0]


def result_text(result, seconds):
    return rpt_("%d objects in %.2f s (%s)") % (
        result.objects, seconds,
        rpt_(STOP_TEXT.get(result.stop_reason, result.stop_reason)))


def warning_lines(result):
    out = []
    for line, msg in result.warnings:
        msg = translate_message(msg)
        out.append((rpt_("Line %d: %s") % (line, msg)) if line else msg)
    return out


def _store_result(st, info="", warnings=(), error="", error_line=0):
    if st is None:
        return
    st.last_info = info
    st.last_error = error
    st.last_error_line = error_line
    shown = list(warnings[:MAX_WARNINGS_SHOWN])
    if len(warnings) > MAX_WARNINGS_SHOWN:
        shown.append(rpt_("... and %d more warnings")
                     % (len(warnings) - MAX_WARNINGS_SHOWN))
    st.last_warnings = "\n".join(shown)


def error_text(err):
    msg = translate_message(err.message)
    if err.line:
        return rpt_("Line %d: %s") % (err.line, msg)
    return msg


def new_seed(old, rng=random):
    """A random seed different from the current one."""
    while True:
        seed = rng.randint(0, MAX_SEED)
        if seed != old:
            return seed


def variation_seed(script, old, rng=random):
    """(new seed, None) for Variation, or (None, message) when a new seed
    would have no effect."""
    fixed = fixed_seed(script)
    if fixed is not None:
        return None, rpt_("The seed is fixed by the script (set seed %d)") \
            % fixed
    if not has_random_parts(script):
        return None, rpt_("This script has no random parts: a new seed would "
                          "change nothing")
    return new_seed(old, rng), None


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
VARIATION_DESCRIPTION = ("Choose a new random seed and build at once, to "
                         "explore scripts with random parts.\nNo effect when "
                         "the script fixes the seed with 'set seed' or has no "
                         "random parts")


class RULEFORGE_OT_build(bpy.types.Operator):
    bl_idname = "ruleforge.build"
    bl_translation_context = CTX
    bl_label = "Build"
    bl_description = ("Build the structure described by the script.\n"
                      "Blender stays usable while it works; Esc stops it")
    bl_options = {"REGISTER", "UNDO"}

    source: StringProperty(
        name="Source", translation_context=CTX,
        description="Name of a Text datablock, or empty to use the source "
                    "chosen in the panel",
        default="",
        options={"SKIP_SAVE"},
    )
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
    variation: BoolProperty(
        name="Variation", translation_context=CTX,
        description="Choose a new random seed first",
        default=False,
        options={"SKIP_SAVE", "HIDDEN"},
    )
    seed_to_panel: BoolProperty(
        default=False,
        options={"SKIP_SAVE", "HIDDEN"},
    )

    _running = False          # one build at a time (class level)
    _cancel = False
    _active = None            # the running (modal) build, if any

    @classmethod
    def poll(cls, context):
        return not cls._running

    @classmethod
    def description(cls, context, properties):
        if properties.variation:
            return tip_(VARIATION_DESCRIPTION)
        return tip_(cls.bl_description)

    def _apply_variation(self, context):
        """Variation: new seed in the panel and for this build. Returns
        None, or the warning when a new seed has no effect (then nothing
        changes and nothing is built)."""
        st = _settings(context)
        source, text = read_source(context, self.source)[:2]
        try:
            script = parse(source)
        except EisenScriptError as err:
            err.text = text        # so that the cursor can go to the line
            raise
        old = st.seed if st is not None else self.seed
        seed, message = variation_seed(script, old)
        if message:
            return message
        self._seed_before = old
        self.seed = seed
        self.variation = False         # Redo repeats this seed
        self.seed_to_panel = True
        if st is not None:
            st.seed = seed
        return None

    def _restore_seed(self, context):
        """A Variation that ends without a result (Esc, Stop, error) gives
        the panel back the seed of the result on screen."""
        old = getattr(self, "_seed_before", None)
        st = _settings(context)
        if old is not None and st is not None:
            st.seed = old
        self._seed_before = None

    def _fixed_seed(self, context, message):
        self.report({"WARNING"}, message)
        st = _settings(context)
        if st is not None:
            st.status = ""
            st.last_note = message
        _redraw(context)
        return {"CANCELLED"}

    # -- synchronous (scripts, Redo panel) ------------------------------------
    def execute(self, context):
        st = _settings(context)
        t0 = time.perf_counter()
        if st is not None:
            st.last_note = ""
        try:
            if self.variation:
                message = self._apply_variation(context)
                if message:
                    return self._fixed_seed(context, message)
            elif self.seed_to_panel and st is not None:
                st.seed = self.seed            # Redo after a Variation
            interp, _text, label = prepare(context, self.source, self.seed,
                                           self.object_limit)
            result = interp.run()
            if result.objects == 0:
                return self._empty(context)
            objects = []
            opts = blender_output.BuildOptions(st)
            for phase, value in blender_output.build_job(result, context,
                                                         label, opts):
                if phase == "done":
                    objects = value
            return self._done(context, result, label, objects,
                              time.perf_counter() - t0)
        except EisenScriptError as err:
            return self._fail(context, err, getattr(err, "text", None))
        except es_geometry.MeshTooLarge as exc:
            return self._too_large(context, exc)
        except MemoryError:
            return self._memory(context)
        finally:
            if st is not None:
                st.running = False

    # -- modal ----------------------------------------------------------------
    def invoke(self, context, event):
        st = _settings(context)
        if st is not None:
            self.seed = st.seed
            self.object_limit = st.object_limit
            st.last_note = ""
        self._t0 = time.perf_counter()
        try:
            if self.variation:
                message = self._apply_variation(context)
                if message:
                    return self._fixed_seed(context, message)
            self._interp, self._text, self._label = prepare(
                context, self.source, self.seed, self.object_limit)
        except EisenScriptError as err:
            return self._fail(context, err, getattr(err, "text", None))
        self._gen = self._interp.run_iter()
        self._job = None
        self._phase = "interp"
        cls = type(self)
        cls._running = True
        cls._cancel = False
        cls._active = self
        if st is not None:
            st.running = True
            st.progress = 0.0
            st.status = rpt_("Starting...")
            st.last_error = ""
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.02, window=context.window)
        self._timer_window = context.window.as_pointer()
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _status(self, context, text, progress):
        st = _settings(context)
        if st is not None:
            st.status = text
            st.progress = progress
        try:
            context.workspace.status_text_set(text)
        except Exception:
            pass

    def modal(self, context, event):
        cls = type(self)
        if (event.type == "ESC" and event.value == "PRESS") or cls._cancel:
            return self._cancelled(context)
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        t_end = time.perf_counter() + STEP_SECONDS
        try:
            if self._phase == "interp":
                info = None
                try:
                    while time.perf_counter() < t_end:
                        info = next(self._gen)
                except StopIteration:
                    result = self._interp.result
                    if result.objects == 0:
                        self._cleanup(context)
                        return self._empty(context)
                    self._phase = "build"
                    self._job = blender_output.build_job(
                        result, context, self._label,
                        blender_output.BuildOptions(_settings(context)))
                    self._status(context, rpt_("Building the mesh (%d "
                                               "objects)... (Esc to stop)")
                                 % result.objects, 0.5)
                if info is not None:
                    frac = max(info["generation"]
                               / max(1, self._interp.maxdepth),
                               info["objects"]
                               / max(1, self._interp.maxobjects))
                    self._status(context, rpt_(
                        "Generation %d, %d objects (Esc to stop)")
                        % (info["generation"], info["objects"]),
                        min(0.5, 0.5 * frac))
            else:
                done = None
                while time.perf_counter() < t_end:
                    phase, value = next(self._job)
                    if phase == "done":
                        done = value
                        break
                    if phase in ("arrays", "mesh"):
                        frac = 0.5 + (0.3 if phase == "arrays" else 0.15) \
                            * value + (0.3 if phase == "mesh" else 0.0)
                        self._status(context, rpt_(
                            "Building the mesh (%d objects)... (Esc to stop)")
                            % self._interp.result.objects, min(0.99, frac))
                if done is not None:
                    result = self._interp.result
                    self._job = None          # finished: keep the objects
                    self._cleanup(context)
                    # a mouse move, so that the button under the pointer is
                    # active again without moving the mouse
                    context.window.cursor_warp(event.mouse_x, event.mouse_y)
                    return self._done(context, result, self._label, done,
                                      time.perf_counter() - self._t0)
            _redraw(context)
            return {"RUNNING_MODAL"}
        except EisenScriptError as err:
            self._cleanup(context)
            return self._fail(context, err, self._text)
        except es_geometry.MeshTooLarge as exc:
            self._cleanup(context)
            return self._too_large(context, exc)
        except MemoryError:
            self._cleanup(context)
            return self._memory(context)
        except Exception:
            self._cleanup(context)
            raise

    def _cleanup(self, context):
        cls = type(self)
        cls._running = False
        cls._cancel = False
        cls._active = None
        wm = context.window_manager
        if getattr(self, "_timer", None) is not None:
            # a closed window takes its timers with it: remove the timer
            # only while its window exists
            ptr = getattr(self, "_timer_window", 0)
            if wm is not None and any(w.as_pointer() == ptr
                                      for w in wm.windows):
                wm.event_timer_remove(self._timer)
            self._timer = None
        for name in ("_gen", "_job"):
            gen = getattr(self, name, None)
            if gen is not None:
                gen.close()           # a closed build job removes its objects
                setattr(self, name, None)
        st = _settings(context)
        if st is not None:
            st.running = False
            st.status = ""
            st.progress = 0.0
        try:
            context.workspace.status_text_set(None)
        except Exception:
            pass
        _redraw(context)

    def cancel(self, context):
        """Called by Blender when it ends the build itself: the window of
        the build was closed or another file was opened. Without this the
        add-on stayed 'running' (Build greyed out) until Blender was
        restarted."""
        self._cleanup(context)
        self._restore_seed(context)

    # -- endings ----------------------------------------------------------------
    def _done(self, context, result, label, objects, seconds):
        after_build(context, result, label, objects)
        st = _settings(context)
        if st is not None:
            st.last_seconds = seconds
        info = result_text(result, seconds)
        warnings = warning_lines(result)
        _store_result(_settings(context), info=info, warnings=warnings)
        for w in warnings:
            self.report({"WARNING"}, w)
        self.report({"INFO"}, info)
        _redraw(context)
        return {"FINISHED"}

    def _empty(self, context):
        self._restore_seed(context)
        msg = rpt_("The script made no objects")
        _store_result(_settings(context), error=msg)
        self.report({"WARNING"}, msg)
        return {"CANCELLED"}

    def _fail(self, context, err, text):
        self._restore_seed(context)
        st = _settings(context)
        msg = error_text(err)
        _store_result(st, error=msg, error_line=err.line)
        _goto_line(context, text, err.line)
        self.report({"ERROR"}, msg)
        _redraw(context)
        return {"CANCELLED"}

    def _memory(self, context):
        self._restore_seed(context)
        msg = rpt_("Not enough memory: lower the object limit or add limits "
                   "to the script")
        _store_result(_settings(context), error=msg)
        self.report({"ERROR"}, msg)
        return {"CANCELLED"}

    def _too_large(self, context, exc):
        self._restore_seed(context)
        msg = translate_message(blender_output.too_large_text(exc.nbytes))
        _store_result(_settings(context), error=msg)
        self.report({"ERROR"}, msg)
        return {"CANCELLED"}

    def _cancelled(self, context):
        n = self._interp.result.objects if getattr(self, "_interp", None) \
            else 0
        self._cleanup(context)
        self._restore_seed(context)
        msg = rpt_("Stopped by the user (%d objects not built)") % n
        _store_result(_settings(context), error=msg)
        self.report({"WARNING"}, msg)
        return {"CANCELLED"}


class RULEFORGE_OT_cancel(bpy.types.Operator):
    """Stop the build in progress"""
    bl_idname = "ruleforge.cancel"
    bl_translation_context = CTX
    bl_label = "Stop"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        RULEFORGE_OT_build._cancel = True
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# source helpers
# ---------------------------------------------------------------------------
def _text_with_content(name, content):
    text = bpy.data.texts.get(name)
    if text is None:
        text = bpy.data.texts.new(name)
    text.from_string(content)
    text.cursor_set(0)
    return text


def _refresh_sliders_from(st, content):
    try:
        sync_sliders(st, parse(content))
    except EisenScriptError:
        pass


class RULEFORGE_OT_load_example(bpy.types.Operator):
    bl_idname = "ruleforge.load_example"
    bl_translation_context = CTX
    bl_label = "Load example"
    bl_description = ("Create a text in Blender with the script of the chosen "
                      "example and put it in the Text field (the source "
                      "becomes Text).\nA text with the same name is "
                      "overwritten")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        st = _settings(context)
        path = os.path.join(EXAMPLES_DIR, st.example)
        if not os.path.isfile(path):
            self.report({"ERROR"}, rpt_("Example not found"))
            return {"CANCELLED"}
        with open(path, encoding="utf-8") as f:
            content = f.read()
        text = _text_with_content(st.example, content)
        st.source_type = "TEXT"
        st.text = text
        st.sliders.clear()
        st.last_note = ""
        st.last_seconds = 0.0
        _refresh_sliders_from(st, content)
        _show_in_editor(context, text)
        return {"FINISHED"}


class RULEFORGE_OT_paste(bpy.types.Operator):
    """Make a text from the clipboard and use it as source"""
    bl_idname = "ruleforge.paste"
    bl_translation_context = CTX
    bl_label = "Paste"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        st = _settings(context)
        content = context.window_manager.clipboard
        if not content.strip():
            self.report({"WARNING"}, rpt_("The clipboard is empty"))
            return {"CANCELLED"}
        text = _text_with_content("Pasted.es", content)
        st.source_type = "TEXT"
        st.text = text
        st.last_note = ""
        st.last_seconds = 0.0
        _refresh_sliders_from(st, content)
        _show_in_editor(context, text)
        return {"FINISHED"}


class RULEFORGE_OT_edit_file(bpy.types.Operator):
    bl_idname = "ruleforge.edit_file"
    bl_translation_context = CTX
    bl_label = "Edit"
    bl_description = ("Open the .es file in a Text Editor (a new window if "
                      "none is open).\nThe source stays 'File': corrections "
                      "are used at once when building;\nText > Save writes "
                      "them to the file")
    bl_options = {"REGISTER"}

    def execute(self, context):
        st = _settings(context)
        path = file_path(st)
        if not os.path.isfile(path):
            self.report({"ERROR"}, rpt_("File not found: %s") % path)
            return {"CANCELLED"}
        text = text_for_file(path)
        if text is None:
            text = bpy.data.texts.load(path)
        _refresh_sliders_from(st, text.as_string())
        if not open_text_editor(context, text):
            self.report({"WARNING"}, rpt_("Open a Text Editor to see the "
                                          "text"))
        return {"FINISHED"}


class RULEFORGE_OT_show_text(bpy.types.Operator):
    bl_idname = "ruleforge.show_text"
    bl_translation_context = CTX
    bl_label = "Show Text"
    bl_description = ("Show the script text in a Text Editor (a new window "
                      "if none is open)")
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        st = _settings(context)
        return st is not None and st.text is not None

    def execute(self, context):
        if not open_text_editor(context, _settings(context).text):
            self.report({"WARNING"}, rpt_("Open a Text Editor to see the "
                                          "text"))
        return {"FINISHED"}


class RULEFORGE_OT_random_seed(bpy.types.Operator):
    """Choose a random seed"""
    bl_idname = "ruleforge.random_seed"
    bl_translation_context = CTX
    bl_label = "Random Seed"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        _settings(context).seed = random.randint(0, 99999)
        return {"FINISHED"}


class RULEFORGE_OT_read_sliders(bpy.types.Operator):
    """Read the sliders from the '#define' lines of the script"""
    bl_idname = "ruleforge.read_sliders"
    bl_translation_context = CTX
    bl_label = "Read"
    bl_options = {"REGISTER", "UNDO"}

    reset: BoolProperty(
        name="Reset", translation_context=CTX,
        description="Go back to the values written in the script",
        default=False, options={"SKIP_SAVE"})

    def execute(self, context):
        st = _settings(context)
        try:
            content = read_source(context)[0]
            if self.reset:
                st.sliders.clear()
            sync_sliders(st, parse(content))
            if self.reset:
                live.request(context.scene)
        except EisenScriptError as err:
            self.report({"ERROR"}, error_text(err))
            return {"CANCELLED"}
        return {"FINISHED"}


class RULEFORGE_OT_goto_error(bpy.types.Operator):
    """Show the line of the error in a Text Editor"""
    bl_idname = "ruleforge.goto_error"
    bl_translation_context = CTX
    bl_label = "Go to Line"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        st = _settings(context)
        if st.source_type == "FILE":
            path = file_path(st)
            text = text_for_file(path)
            if text is None and os.path.isfile(path):
                text = bpy.data.texts.load(path)
        else:
            text = st.text
        if text is None:
            return {"CANCELLED"}
        _goto_line(context, text, st.last_error_line, open_editor=True)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# result: frame, save, export
# ---------------------------------------------------------------------------
def _result_objects(context):
    st = _settings(context)
    if st is None or not st.last_label:
        return []
    return blender_output.result_objects(context.scene, st.last_label)


class RULEFORGE_OT_frame(bpy.types.Operator):
    """Frame the last result in the 3D Viewport"""
    bl_idname = "ruleforge.frame"
    bl_translation_context = CTX
    bl_label = "Frame"
    bl_options = {"REGISTER"}

    @classmethod
    def poll(cls, context):
        return bool(_result_objects(context))

    def execute(self, context):
        if not blender_output.frame_objects(context,
                                            _result_objects(context)):
            return {"CANCELLED"}
        return {"FINISHED"}


def _remember_folder(st, path):
    folder = os.path.dirname(path)
    if folder:
        st.export_dir = folder + os.sep


def _default_path(st, label, ext):
    folder = bpy.path.abspath(st.export_dir) if st.export_dir else ""
    if not folder or not os.path.isdir(folder):
        folder = os.path.dirname(bpy.data.filepath) if bpy.data.filepath \
            else os.path.expanduser("~")
    name = bpy.path.clean_name(label or "rule_forge") + ext
    return os.path.join(folder, name)


class RULEFORGE_OT_save_script(bpy.types.Operator):
    bl_description = ("Save the script to a .es file that Structure Synth "
                      "can read: plain blocks it would refuse are written "
                      "as '1 * { ... }'; primitives it does not have are "
                      "reported")
    bl_idname = "ruleforge.save_script"
    bl_translation_context = CTX
    bl_label = "Save .es"
    bl_options = {"REGISTER"}

    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: StringProperty(default="*.es", options={"HIDDEN"})
    check_existing: BoolProperty(default=True, options={"HIDDEN"})

    def invoke(self, context, event):
        st = _settings(context)
        try:
            label = read_source(context)[2]
        except EisenScriptError as err:
            self.report({"ERROR"}, error_text(err))
            return {"CANCELLED"}
        if not self.filepath:
            self.filepath = _default_path(st, label, ".es")
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        st = _settings(context)
        try:
            content = read_source(context)[0]
        except EisenScriptError as err:
            self.report({"ERROR"}, error_text(err))
            return {"CANCELLED"}
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".es")
        fixed, remaining = 0, []
        try:
            content, fixed, remaining = es_strict.normalize(content)
        except EisenScriptError as err:
            # a script with errors is saved as it is
            self.report({"WARNING"}, rpt_("The script has errors (%s): "
                                          "saved as it is") % error_text(err))
        try:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(content)
        except OSError as exc:
            self.report({"ERROR"}, rpt_("Cannot write %s: %s") % (path, exc))
            return {"CANCELLED"}
        _remember_folder(st, path)
        if fixed:
            self.report({"INFO"}, rpt_("%d blocks written as '1 * { ... }' "
                                       "for Structure Synth") % fixed)
        for issue in remaining:
            line, msg = es_strict.describe(issue)
            self.report({"WARNING"}, rpt_("Line %d: %s") % (
                line, translate_message(msg)) + " - " +
                rpt_("Structure Synth will not read this file"))
        self.report({"INFO"}, rpt_("Saved %s") % path)
        return {"FINISHED"}


class RULEFORGE_OT_export(bpy.types.Operator):
    """Export the last result (objects as they appear, with modifiers)"""
    bl_idname = "ruleforge.export"
    bl_translation_context = CTX
    bl_label = "Export"
    bl_options = {"REGISTER"}

    format: EnumProperty(
        name="Format", translation_context=CTX,
        items=(("OBJ", "OBJ", "Wavefront OBJ with vertex colours"),
               ("GLB", "glTF (.glb)", "glTF binary, with vertex colours"),
               ("BLEND", ".blend", "Blender file with the objects, ready "
                "to Append")),
        default="OBJ",
    )
    filepath: StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    check_existing: BoolProperty(default=True, options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return bool(_result_objects(context))

    def _ext(self):
        return dict(blender_output.EXPORT_FORMATS)[self.format]

    def invoke(self, context, event):
        st = _settings(context)
        if not self.filepath:
            self.filepath = _default_path(st, st.last_label, self._ext())
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        st = _settings(context)
        objects = _result_objects(context)
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath),
                                   self._ext())
        try:
            blender_output.export_objects(context, objects, path,
                                          self.format)
        except (RuntimeError, AttributeError, OSError) as exc:
            self.report({"ERROR"}, rpt_("Export failed: %s") % exc)
            return {"CANCELLED"}
        _remember_folder(st, path)
        self.report({"INFO"}, rpt_("Exported %s") % path)
        return {"FINISHED"}


def _open_url(url):
    """Open an address in the web browser (replaced by the QA script)."""
    bpy.ops.wm.url_open(url=url)


class RULEFORGE_OT_help(bpy.types.Operator):
    bl_idname = "ruleforge.help"
    bl_translation_context = CTX
    bl_label = "Help"
    bl_options = {"REGISTER"}

    @classmethod
    def description(cls, context, properties):
        if rf_links.help_is_manual():
            return tip_("Open the Rule Forge page (manuals, source code) in "
                        "the web browser")
        return tip_("Open the EisenScript language reference (Structure "
                    "Synth web site) in the web browser.\nThe Rule Forge "
                    "manual is not online yet")

    def execute(self, context):
        url = rf_links.help_url()
        try:
            _open_url(url)
        except RuntimeError as err:
            self.report({"ERROR"}, rpt_("Cannot open %s: %s") % (url, err))
            return {"CANCELLED"}
        self.report({"INFO"}, url)
        return {"FINISHED"}


classes = (
    RULEFORGE_OT_build,
    RULEFORGE_OT_cancel,
    RULEFORGE_OT_load_example,
    RULEFORGE_OT_paste,
    RULEFORGE_OT_edit_file,
    RULEFORGE_OT_show_text,
    RULEFORGE_OT_random_seed,
    RULEFORGE_OT_read_sliders,
    RULEFORGE_OT_goto_error,
    RULEFORGE_OT_frame,
    RULEFORGE_OT_save_script,
    RULEFORGE_OT_export,
    RULEFORGE_OT_help,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    if RULEFORGE_OT_build._running:
        RULEFORGE_OT_build._cancel = True
        active = RULEFORGE_OT_build._active
        if active is not None:
            # the add-on is turned off during a build: stop the timer and
            # remove what the build made so far
            try:
                active._cleanup(bpy.context)
            except Exception:
                pass
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
