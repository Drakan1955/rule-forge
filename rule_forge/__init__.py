# SPDX-License-Identifier: GPL-3.0-or-later
#
# Rule Forge - builds structures in Blender from EisenScript (.es) scripts.
# Copyright (C) 2026 Drakan
#
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version. See <https://www.gnu.org/licenses/>.
#
# Independent implementation of the EisenScript language: it contains no code
# of the Structure Synth program and is not affiliated with its authors.
#
# Layout:
#   core/              pure Python + numpy, importable without Blender
#     es_parser.py       preprocessor, tokenizer, parser, errors with lines
#     es_interpreter.py  vectorised breadth-first interpreter
#     es_geometry.py     mesh arrays (in chunks) from the interpreter result
#     es_camera.py       camera from the view settings of a script
#     es_math.py         4x4 transformation matrices
#     es_colors.py       colour names and HSV helpers
#   blender_output.py  meshes, instances, materials, look, camera, export
#   properties.py      scene settings, example previews
#   live.py            build again when a slider moves (Live update)
#   operators.py       build (modal), examples, clipboard, sliders, export
#   ui.py              sidebar panel, Text Editor menu entry
#   rf_i18n.py         Italian translation
#   rf_links.py        addresses of the help button (DOCS_URL)
bl_info = {
    "name": "Rule Forge",
    "author": "Drakan",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > Rule Forge",
    "description": "Builds structures from EisenScript (.es) scripts "
                   "(independent implementation, not affiliated with "
                   "Structure Synth)",
    "doc_url": "https://github.com/Drakan1955/rule-forge",
    "category": "Add Mesh",
}

from . import live, operators, properties, rf_i18n, ui  # noqa: E402

# translations last: they are built from the registered classes
_modules = (properties, operators, ui, rf_i18n)


def register():
    for m in _modules:
        m.register()


def unregister():
    live.unregister()
    for m in reversed(_modules):
        m.unregister()
