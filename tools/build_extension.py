# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the Blender Extensions ZIP of Rule Forge from the classic add-on
folder (development tool, not part of the add-on).

    python build_extension.py ADDON_DIR MANIFEST OUT_DIR [BLENDER]

(in this repository: python tools/build_extension.py rule_forge
 tools/blender_manifest.toml build)

Copies ADDON_DIR (the folder 'rule_forge' of the classic ZIP) to
OUT_DIR/extension_source, removes the 'bl_info' dictionary from __init__.py
(extensions take their data from the manifest), adds blender_manifest.toml
and, if the path of a Blender executable is given, runs
    BLENDER --command extension build / validate
which writes OUT_DIR/rule_forge-<version>.zip (NOTES.md and caches are left
out by the manifest). Rename it to rule_forge_vX_Y_Z-extension.zip.
"""
import os
import shutil
import subprocess
import sys


def strip_bl_info(text):
    start = text.index("bl_info = {")
    end = text.index("\n}\n", start) + 3
    return text[:start] + text[end:].lstrip("\n")


def main():
    addon, manifest, out = sys.argv[1:4]
    blender = sys.argv[4] if len(sys.argv) > 4 else None
    src = os.path.join(out, "extension_source")
    if os.path.isdir(src):
        shutil.rmtree(src)
    shutil.copytree(addon, src,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    init = os.path.join(src, "__init__.py")
    with open(init, encoding="utf-8") as f:
        text = strip_bl_info(f.read())
    with open(init, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    shutil.copy(manifest, os.path.join(src, "blender_manifest.toml"))
    print("source ready:", src)
    if blender:
        subprocess.check_call([blender, "--factory-startup", "--command",
                               "extension", "build", "--source-dir", src,
                               "--output-dir", out])
        for name in os.listdir(out):
            if name.endswith(".zip"):
                subprocess.check_call([blender, "--factory-startup",
                                       "--command", "extension", "validate",
                                       os.path.join(out, name)])


if __name__ == "__main__":
    main()
