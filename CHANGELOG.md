# Changelog

All versions are by Drakan. Rule Forge is an independent implementation of the EisenScript language, not affiliated with Structure Synth or its authors.

## 1.0.0 - 2026-12-10

First public release (Blender Extensions). Every script that built in 0.3.2 gives the same result, checked bit for bit (objects, mesh data, colours, warnings) on 70 scripts in Blender 4.2.0 and 5.3.1.

Robustness
- Long pieces of work (repetitions such as `1000000 * { ... }`, scripts with tens of thousands of lines) give control back to Blender about every 0.03 s, so *Esc* and *Stop* work during them too; large repetitions are also about four times faster.
- Open branches of one generation are counted while it is built: a script asking for many millions of branches stops with the usual message without first using gigabytes of memory.
- Endless chains of `md ... >` substitutions are recognised at once (before: up to a minute without answer for large scripts) and reported with the number of branches stopped.
- Memory guard: when a result would need more than about 8 GB as a mesh, the spheres are made as instances (with a warning); if it still does not fit, the build is refused with a clear message instead of risking a crash.
- A `#define` that grows without limit, numbers out of range (`1e400`) and huge rule weights give clear errors or work as expected (before: "internal parser error" or wrong choices).
- Texts longer than 5 MB are refused like files.
- Turning the add-on off during a build stops the build cleanly.
- Opening another file or closing the window during a build stops it cleanly (before, *Build* stayed greyed out until Blender was restarted).

Messages
- Byte order mark, no-break spaces and other invisible characters copied from web pages are read as spaces.
- New, clearer errors: a transformation written outside its block (`x 1 box`), a block not closed before a primitive, a decimal comma (`1,5`), letters outside a-z in names, files not saved as UTF-8, invisible characters.

Live update and Variation
- New *Live update* option (off by default): the structure is built again a moment after a slider is moved; scripts that take more than 1 s are left to *Build*.
- *Build* and *Variation* stay in place while building, so they can be pressed again without moving the mouse.
- *Variation* on a script without random parts says so and leaves the seed alone.
- Slider ranges with decimals (such as 0.98) no longer make the sliders be recreated at every build.

Interface and package
- The interface has its own translation context: Italian words of Rule Forge no longer replace Blender's own (and the other way round).
- Manifest for Blender Extensions (permissions: files, clipboard), README, changelog, licence text.
- The *?* button opens the project page.

## 0.3.2
- *Load example* explained in its tooltip; *Variation* (new random seed and build); *?* button.

## 0.3.1
- Compatibility with the 38 example files of Structure Synth: arithmetic in numbers (`360/steps`), `template::` commands ignored, strict Structure Synth check, *Save .es* writes the form Structure Synth reads.
- Generations counted as Structure Synth does (measured: Default.es 2382 objects); script camera with the measured 22 degree field of view.
- Built-in examples corrected so that no piece floats (City, Cathedral, Tower, Tree, Primitives).

## 0.3.0
- New name, Rule Forge (working name until 0.2.1: Structure Synth).
- Panel in the style of the author's other add-ons; example gallery with previews.
- Building never blocks for long; sphere instances; colour pool from an image; script camera; render look; export to OBJ, glTF and .blend.

## 0.2.0 - 0.2.1
- Sidebar panel, modal build with progress and Esc, sliders from `#define`, Italian translation, editing of `.es` files in the Text Editor.

## 0.1.0
- EisenScript parser and vectorised interpreter; the result as one mesh with a colour attribute.
