# Rule Forge - development notes, 1.0.0

Rule Forge (until 0.2.1 the working name was "Structure Synth") is an
independent implementation of the EisenScript language, written from the
language description only. It contains no code of the Structure Synth program
and is not affiliated with Structure Synth or its authors. Licence: GPL-3.0-or-later. Author: Drakan.

## Choices where the language description is silent or ambiguous

- Transformation blocks: `{ t1 t2 }` gives M_child = M_parent * T1 * T2
  (frame moves in the written order; on points the order reads right to left).
- rx/ry/rz rotate about the axis through the cube centre (e.g. rx: the line
  (0,.5,.5)-(1,.5,.5)); s, m, fx/fy/fz act about (0.5, 0.5, 0.5).
- `N * { T }` makes N copies with T applied 1..N times; repetitions nest.
  A plain block counts as `1 * { }`; several blocks may precede a call.
- Generations: top-level calls are generation 1; `set maxdepth` (default 1000)
  lets generations 1..N run. Construction is breadth first.
- `md N` (or `maxdepth N`) on a rule: N runs per branch, then the rule retires;
  `> other` calls `other` in the same generation and restarts the counter.
  With several definitions, the definition is chosen first, then its md is checked.
- `minsize`/`maxsize` are checked on rule calls (they stop branches), not on
  primitives; size = length of the transformed (1,1,1) diagonal (1.73 at start).
- `maxobjects` is exact: the last generation is cut at the limit. The panel
  object limit (default 1,000,000) applies whatever the script says.
- Randomness: each branch has its own seed (splitmix64), so results do not
  depend on processing order. `set seed N` at top level replaces the panel seed;
  inside a rule it makes the following calls of that body random in the same
  way every time; `set seed initial` goes back to the panel seed.
- Colour: start red (hue 0, sat 1, brightness 1, alpha 1); hue adds and wraps;
  sat/b/a multiply and are clamped to 0..1; `color` sets RGB (alpha kept);
  `blend c t` moves towards c with weight t/(1+t) in HSV, hue along the
  shorter arc; `color random` uses `set colorpool` (randomhue, randomrgb,
  greyscale, list:..., image:FILE).
- Keywords, transformations and primitives are case-insensitive (`Box`, `SET`);
  rule names are case-sensitive; primitive names cannot be rule names.
- Primitives in the unit cube: box [0,1]^3; grid = its 12 edges; sphere centre
  (.5,.5,.5) radius .5 (non-uniform scale gives ellipsoids); cylinder along X,
  radius .5; tube drawn as cylinder; line (0,.5,.5)-(1,.5,.5); point at the
  frame origin (as the description says); dot = point; triangle[...] as written.
  `mesh`/`cylindermesh` are skipped with a warning.
- `::tag` on a primitive gives a material slot named "EisenScript <tag>".
- Camera (`set translation/rotation/pivot/scale`) and `set raytracer::...`
  are read and kept, not used yet. Unknown `set` commands give a warning.
- Branches whose coordinates exceed 1e12 (unbounded scaling) are dropped with
  a warning; more than 2,000,000 open branches in one generation stops the run.

## Output in Blender (measured, 0.1.0)

One mesh for the solid primitives (colour = point attribute "Col", sRGB bytes),
one edge mesh for grid/line, one vertex mesh for points. The objects are
rotated 90 degrees about X so that the script's Y axis points up.
Measured on an RTX 4070, Blender 5.3: 500,000 boxes draw in 0.55 ms per frame
as one mesh, 92.6 ms as Geometry Nodes instances; build time 1.1 s vs 0.2 s.

## Interface (0.2.0)

View3D > Sidebar > Rule Forge (0.2.x layout, see 0.3.0 below):
- Source: a Text in Blender (template, Paste from Clipboard) or a .es file
  (Edit as Text opens it in the Text Editor). Built-in examples: Load.
- Build runs as a modal operator: the interpreter works in short steps on a
  timer, so Blender stays usable; progress in the panel and status bar; Esc or
  Stop cancels. The mesh itself is built in one step at the end (about 1 s for
  500,000 boxes). From Python (bpy.ops) or the Redo panel it runs at once.
- Sliders: `#define name value (float:min-max)` / `(int:min-max)` lines become
  sliders; their values replace the written ones when building. Values set by
  the user are kept while the slider exists; Reset Sliders goes back.
- Settings: seed (with random), object limit, sphere segments, lines and points
  as solids (Geometry Nodes: tubes and ico spheres, radius adjustable),
  replace previous result (objects carry the custom property
  "eisenscript_source"), background to World, Solid view colours.
- Last result: info, warnings, errors with line; Go to Line moves the Text
  Editor cursor.
- Messages of the pure modules stay English in the code; es_i18n translates
  them by template (the QA checks that every template has a translation).
- Blender 5.x sets Geometry Nodes modifier inputs through
  mod.properties.inputs.<id>.value; 4.2 uses mod[<id>]. Both are handled.

## 0.2.1

- Edit as Text opens the .es file in a Text Editor; if no Text Editor is open
  it opens a new window with one. The source stays 'File': when the file is
  open as a text in Blender, building uses that text (unsaved corrections
  included); Text > Save writes them to the file. The panel says so.
- Source 'Text': a button next to the text shows it in a Text Editor.
- Go to Line opens a Text Editor when none is open, also for the source 'File'.
- Multi-line operator descriptions are written as bl_description (Python 3.11
  in Blender 4.2 keeps the indentation of docstrings, which broke their
  translation).

## 0.3.0

Name: the add-on is now "Rule Forge" (package rule_forge, operators
ruleforge.*, scene settings scene.rule_forge, translation rf_i18n.py). It can be
installed next to the old structure_synth package; uninstall that one.

Panel (style of the author's other add-ons: one panel, titled boxes, labels
inside the fields): Script, Build, Appearance, Result. Every label is at most
20 characters in English and in Italian (checked by the QA); details are in
the tooltips. Examples are shown as a gallery of previews (Cycles renders,
examples/previews/*.png; the development script that renders them is not
part of the add-on).

Building never blocks for long:
- the geometry arrays are filled in chunks of about 300,000 vertices;
- the mesh is filled one attribute per step; edges and the edge of every face
  corner are computed in numpy, so Blender does not compute them
  (Mesh.update(calc_edges=True) was the slow part: 500,000 boxes 1.1 s -> 0.29 s
  for the whole Blender part, longest step 0.11 s);
- Esc / Stop work in every phase; a stopped build removes what it made and
  the previous result stays (it is replaced only at the end);
- integer arrays go to Blender as np.intc: on Windows numpy's int32 has the
  buffer format 'l' and Blender then copies value by value (measured in
  Blender 5.3 on Windows: 1.4 s instead of 0.01 s per array);
- generations with more than 65,536 states are interpreted in pieces. The
  structure is the same; when 'maxobjects' cuts such a generation, which
  objects are left out can differ from 0.2.x (still repeatable for a seed);
- the longest single step left is setting the face starts
  (polygons.foreach_set): about 0.2 s for 50,000 spheres, 0.45-0.55 s for
  100,000 spheres; it cannot be split.

Sphere instances (option, off by default; threshold 100,000 spheres):
measured in Blender 5.3 (RTX 4070), spheres of 16x8:
  spheres   mesh draw   instances draw   instances build
  10,000      2.2 ms        4.4 ms           0.00 s
  30,000      4.8 ms       16.7 ms           0.01 s
 100,000     14.2 ms       59.2 ms           0.11 s
The mesh draws faster; instances save memory (100,000 spheres as mesh are
11.4 million vertices, about 1.7 GB) and build time. With instances: one
object per tag, "<name> spheres"; colours are on the instances (material
"Rule Forge Instances" reads them with an Attribute node of type Instancer),
so they show in Material Preview and Rendered views but not in Solid view;
spheres are not editable as mesh (apply the modifier to make them mesh);
selection is per object, as with the mesh.

colorpool image:FILE - the rest of the line is the file name (spaces and
backslashes allowed). Relative names are searched in the folder of the .es
file (source File, or a text opened from a file), then the folder of the
.blend file, then the examples folder. Every pixel has the same chance; alpha
is ignored; float images are converted from linear to sRGB; at most 262,144
pixels (evenly subsampled). A missing or unreadable image gives a warning
and randomhue is used. The image datablock is not left in the file.

Camera: Frame (Result box) frames the result in the 3D Viewport. Script
camera (off by default): set translation / rotation / pivot / scale are not
documented; since 0.3.1 the model is measured in Structure Synth 1.5:
eye = translation + scale * R (p - pivot), R row by row, eye looking along -Z
with Y up, vertical field of view 22 degrees (0.3.0 used 30: the camera saw a
wider picture). See core/es_camera.py. The camera is "Rule Forge Camera"; it
becomes the scene camera only if the scene has none.

Render look (off by default): a World of its own ("Rule Forge World", with the
script's background colour) and a sun light in the collection "Rule Forge
Look". The scene's own World is not modified: the scene points to the new
World and the old one is remembered; turning the option off restores it and
removes the light and the World. (Since 0.3.0 'set background' is used only
here; 0.2.x wrote it into the scene's World.)

Export (Result box): Save .es writes the script; Export writes the last result
as OBJ (with vertex colours), glTF binary or .blend (objects, meshes,
materials and node groups, ready to Append). Modifiers are applied (tubes,
spheres, instances). The folder is remembered in the settings.

Not done (optional item): the 'mesh' primitive and raytracer material
settings - their meaning is not described in the language reference.

## 0.3.1 (corrections)

Compatibility with Structure Synth, checked on its 38 EisenScript example
files (Examples and Examples/Tutorials; the 39th, "JavaScript - Movie.es", is
a JavaScript file for the program's builder, not EisenScript: Rule Forge says
so clearly instead of a syntax error).

- Arithmetic where a number goes: + - * / and parentheses, written without
  spaces, also after #define substitution: s 1/3, rz 360/steps, -(1/4),
  (1+2)*0.5. Evaluated by an own small parser (no Python evaluation). '3*{'
  stays a repetition. Errors: unknown name ('360/steps' without #define),
  division by zero, malformed expression - with their line.
- template::... (commands for the export templates of Structure Synth) are
  accepted and ignored, with one warning.
- Strict Structure Synth check (core/es_strict.py). Structure Synth refuses a
  plain block { ... } in a call with other blocks ("Expected a rule name or a
  new loop after the transformation list"), and has no cylinder, tube or
  point (it calls it dot). Rule Forge still builds them, with a warning per
  line. None of the 38 original files uses them; the strict check gives no
  alarm on any of them.
- Save .es writes what Structure Synth reads: plain blocks become
  '1 * { ... }' (same meaning; comments and layout kept; the result is
  parsed again and must give the same structure), and primitives Structure
  Synth does not have are reported.

Examples: every built-in example passes the strict check and a numerical
geometry check (qa_rule_forge.py, section 5b): primitives are sampled on their
surface, two touch when a sample of one lies inside the other (2% tolerance);
no example may have loose pieces, and tagged parts must rest on each other.
- City: the roofs floated 0.65 above the houses (the roof frame was scaled
  about its centre and not moved back). Rewritten: a ground plate, every
  building from y 0 up, roofs on top (628 roofs, 1527 buildings, 73 parks
  and trees checked).
- Cathedral: cylinders and plain blocks after loops replaced; pillars are two
  boxes (an octagon), capitals on the pillars, arch and ribs turn about the
  top of the capitals.
- Tower: plain block after a loop replaced by a rule; pillars measured from
  the top of each slab to the bottom of the next; the dome stands on a last
  slab (it floated).
- Tree: each branch was 2.5% above its parent (scale applied after the last
  move): the scale now comes before the last 'y 0.5'; leaves moved down onto
  the branch end.
- Primitives: only Structure Synth primitives (box, sphere, grid, line, dot,
  triangle), all on a base plate.
- Nautilus (the author's example) is left as it is: about 30% of its spheres
  touch nothing (free flowers), reported by the check as information.

Measured in Structure Synth 1.5 (0.3.1, the program on the author's PC):
- Generations: Structure Synth counts the top-level calls as generation 1 and
  stops before generation 'maxdepth': maxdepth 2/3/10 give 0/1/8 boxes in a
  chain, default (1000) gives 998, Default.es 2382 objects. Rule Forge 0.3.0
  ran two generations more (Default.es 2394). Fixed; the rule-level 'maxdepth'
  / 'md' was already the same (md 3 -> 3, md 3 > r2 -> 4). Checked equal on
  Default.es 2382, Konstrukt.es 2382, Reflection.es 1592, Torus2.es 16848.
  Scripts that stop at maxdepth now have the two last generations less
  (built-in Spiral and Nautilus).
- Camera: see above (field of view 22 degrees, not 30).
- Orientation and colours of Default.es: same arrangement of the three arms
  seen along -Z with Y up, same hues (red arms, cream spirals); Rule Forge's
  render look is lighter (different lights).

## 0.3.2 (interface)

- "Load example" (was "Load"): the tooltip says that it makes a text with the
  example's script and puts it in the Text field (a text with the same name
  is overwritten, as before).
- "Variation" next to Build: a new random seed (shown in the panel) and an
  immediate build. It is the Build operator with variation=True, so it runs
  the same way (modal, Esc/Stop, Replace previous result, result replaced at
  the end). A Variation that ends without a result (Esc, Stop, error, no
  objects) gives the panel back the seed of the result on screen. If the
  script has 'set seed N' at top level, nothing is changed or built and the
  warning "The seed is fixed by the script (set seed N)" is shown
  ('set seed' inside a rule and 'set seed initial' do not fix it). Redo after
  a Variation repeats its seed. The dice button is unchanged (seed only).
- "?" at the right of the panel title opens rf_links.help_url(): DOCS_URL if
  set (one constant in rf_links.py, empty until the manual is online, e.g.
  https://github.com/Drakan1955/rule-forge), otherwise the EisenScript
  reference https://structuresynth.sourceforge.net/reference.php. The
  tooltip says which one. When the manual is online, also fill "doc_url" in
  bl_info (it must stay a literal there).

## 1.0.0 (audit and publication)

Audit of the interpreter and the parser before publication. Every script
that built in 0.3.2 gives the same result, checked bit for bit before/after
(interpreter arrays, mesh arrays, Blender meshes with attributes, materials,
modifiers, warnings) on 70 scripts (built-in examples, the 38 Structure
Synth example files, the author's scripts, 18 scripts for the corner cases
of the language), seeds 0, 1, 777, panel object limit 500, sliders; numpy
1.24.3 / 2.3.4, Blender 4.2.0 and 5.3.1 (bpy module).

Interpreter
- run_iter() yields None every YIELD_SECONDS (0.03 s) inside long work:
  _expand, _run_body and _call are generators. Before, 1,000,000
  repetitions or a script of 50,000 top-level calls ran as one step of 8 s /
  2.4 s (Esc could not stop them); now the longest step is 0.27 s / 0.07 s.
  Repetitions fill preallocated arrays and derive all seeds at once
  (mix_many, equal bit for bit to mix): 1,000,000 repetitions 8.0 s -> 1.7 s.
- Open branches are counted during a generation (_pending_count). When they
  exceed max_pending, the rule calls of the rest of that generation are not
  expanded (only checked with _check_pending, which stops where _expand
  would): the next generation would stop with "pending" anyway, so the
  result is the same, but memory no longer grows with the number of calls in
  a body (8 x 1.5 million branches: 2.4 GB -> 0.9 GB).
- Endless 'md ... >' chains: a chain of substitutions inside one generation
  is finite only if it is shorter than (K+1)^2 calls (K = rules with md; a
  rule with md >= 1 retires at most once in a chain, since its counter is
  reset; an md 0 rule met twice without another retirement in between loops
  for ever, because the seed and the counters are the same). Longer chains
  are dropped with "Endless chain ...: N branches stopped". Before: a limit
  of 10,000 substitutions, not counted for batches > STEP_STATES: 90,000
  branches took 72 s in one step; now 0.16 s.
- Rule weights whose sum overflows are scaled (same ratios).

Parser
- clean_text(): byte order mark and zero-width characters removed,
  no-break and other special spaces read as spaces (also in Save .es).
- Numbers must be finite ("Number out of range: '1e400'"; before an
  "internal parser error").
- Text after #define substitution limited to MAX_TEXT (20 million
  characters): a define used twice in each next define grew exponentially.
- Clearer messages: transformation outside its block ('x 1 box'), primitive
  inside an unclosed block, decimal comma, letters outside a-z, U+FFFD (file
  not UTF-8), invisible characters (U+XXXX).

Blender side
- Memory guard (es_geometry.mesh_bytes, MAX_MESH_BYTES = 8 GB): estimate of
  the numpy arrays plus Blender's copy (100,000 spheres of 16x8: estimate 2.3
  GB, measured 1.7 GB). Above the limit the spheres become instances (with a
  warning); if it still does not fit, the build is refused with a message.
  Before, 1,000,000 spheres (the default object limit) were built as a mesh
  of about 20 GB (estimate 23 GB).
- A Text longer than MAX_FILE_BYTES is refused like a file.
- Translation context of its own, rf_i18n.CTX = "RuleForge": properties
  (translation_context), operators (bl_translation_context), panel, labels
  and buttons (text_ctxt). Labels are registered only in CTX; tooltips and
  messages also in the default context "*". Before, labels were registered
  in "*" and "Operator", so words such as "Text", "Edit", "Paste", "Export"
  also changed in Blender's own menus. rf_i18n registers last (it reads the
  registered classes).
- unregister() during a modal build cleans the build up (timer, objects).
- cancel(): Blender calls it when it ends the modal build itself (the
  window of the build is closed, another file is opened). Before, the add-on
  stayed 'running' (Build greyed out, Stop without effect) until Blender was
  restarted. The timer is removed only while its window exists (a closed
  window takes its timers with it). Checked in Blender 5.3.0 by closing the
  window of a running build.

Package: blender_manifest.toml (tags "Add Mesh"; permissions files and
clipboard; no network), the extension ZIP is built without bl_info and
without NOTES.md; LICENSE (GPL-3.0 text). DOCS_URL and doc_url point to the
GitHub repository.
