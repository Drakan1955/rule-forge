# SPDX-License-Identifier: GPL-3.0-or-later
"""Live update: build again a moment after a slider of the script is moved.

A one-shot timer of bpy.app.timers, registered only when a slider changes
and gone after the build (no handlers)."""
import contextlib
import time

import bpy
from bpy.app.translations import pgettext_rpt as rpt_

from .core.es_parser import EisenScriptError, parse

DELAY = 0.35          # seconds without slider changes before building
MAX_SECONDS = 1.0     # a slower build is left to the Build button

_deadline = 0.0
_scene = ""
_suspended = 0


@contextlib.contextmanager
def suspended():
    """While the sliders are (re)made by the add-on itself."""
    global _suspended
    _suspended += 1
    try:
        yield
    finally:
        _suspended -= 1


def request(scene):
    """A slider of 'scene' changed."""
    global _deadline, _scene
    st = getattr(scene, "rule_forge", None)
    if _suspended or st is None or not st.live_update:
        return
    _deadline = time.monotonic() + DELAY
    _scene = scene.name
    if not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=DELAY)


def _build(context):
    from .operators import read_source, same_sliders
    st = context.scene.rule_forge
    if not st.live_update or not len(st.sliders):
        return
    if not st.replace_previous:
        st.last_note = rpt_("Live update needs 'Replace old'")
    elif st.last_seconds > MAX_SECONDS:
        st.last_note = rpt_("Slow script: press Build to update")
    else:
        try:
            if not same_sliders(st, parse(read_source(context)[0])):
                st.last_note = rpt_("The sliders of the script changed: press "
                                   "Build")
                return
            bpy.ops.ruleforge.build("EXEC_DEFAULT", True, seed=st.seed,
                                    object_limit=st.object_limit)
        except (EisenScriptError, RuntimeError):
            pass          # the error is shown by Build (Result box)


def _tick():
    from .operators import RULEFORGE_OT_build
    left = _deadline - time.monotonic()
    if left > 0.01:
        return left
    if RULEFORGE_OT_build._running:
        return DELAY
    wm = bpy.context.window_manager
    for window in (wm.windows if wm is not None else ()):
        if window.scene.name == _scene:
            with bpy.context.temp_override(window=window):
                _build(bpy.context)
            for area in window.screen.areas:
                area.tag_redraw()
            break
    return None


def unregister():
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)
