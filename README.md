# Rule Forge

![Rule Forge](logo.png)

Blender add-on that reads **EisenScript** (`.es`) scripts and builds their structures in 3D: trees, spirals, Menger sponges, cities and other rule-based forms.

## Not affiliated with Structure Synth

Structure Synth and its EisenScript language were created by Mikael Hvidtfeldt Christensen. **Rule Forge is an independent implementation of the EisenScript language**, written from the published description of the language. It contains no code of Structure Synth and is not affiliated with, nor endorsed by, Structure Synth or its authors. The names are used only to say which language Rule Forge reads.

For a node-based alternative inside Blender, see also the EisenScript node of Sverchok.

## Features

- Builds in the background with a progress bar: Blender stays usable, *Esc* or *Stop* cancels at any moment
- The whole result as one mesh with a colour attribute (fast viewport); optional sphere instances for very large results
- Sliders from `#define name value (float:min-max)` lines
- Built-in examples with previews (Spiral, Tree, Menger sponge, Cathedral, City, Nautilus and more)
- *Variation*: a new random seed and a new build with one click (for scripts with random parts)
- *Live update*: optional rebuild while you move the sliders, for quick scripts
- Script camera, render look, export to OBJ / glTF / .blend
- Reads the example scripts of Structure Synth; *Save .es* writes the form Structure Synth reads
- Clear error messages with the line of the script; limits on objects, open branches and memory keep runaway scripts from exhausting the computer
- English interface with Italian translation

## Install

Blender 4.2 LTS or later (tested on 4.2 and 5.3).

- **From Blender Extensions**: *Edit > Preferences > Get Extensions*, search for *Rule Forge*.
- **From a ZIP of a release**: *Edit > Preferences > Add-ons*, menu at the top right, *Install from Disk...*, then choose the ZIP.

The panel is in *View3D > Sidebar > Rule Forge*.

### Permissions (Blender Extensions)

- **Files**: to read `.es` scripts and the images of `set colorpool image:...`, and to save scripts and exported results where you choose.
- **Clipboard**: for *Paste*, which makes a script from the clipboard.

The add-on does not use the network. The *?* button opens this page in the web browser.

## Documentation

User manuals (PDF, Italian and English) are attached to each release. Development notes: `rule_forge/NOTES.md`. `tools/qa_rule_forge.py` is the test script (it runs with the `bpy` module from PyPI or inside Blender).

## Licence

GPL-3.0-or-later (see `LICENSE`). Author: Drakan.
