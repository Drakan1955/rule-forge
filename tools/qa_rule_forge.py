#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Quality control for the Rule Forge add-on (EisenScript in Blender).

Usage
  Outside Blender (pure part; the Blender part runs too if the 'bpy' module
  from pip is installed):
      python qa_rule_forge.py  path/to/rule_forge[_v0_3_2.zip]
  Inside Blender (background):
      blender --background --factory-startup --python qa_rule_forge.py -- path/to/addon
  Options (after the path):  --quick  (smaller fuzz, no 500k case)
                             --json out.json
                             --es FOLDER  (the .es files of FOLDER and its
                                           subfolders, e.g. the Structure Synth
                                           examples: all must build and pass
                                           the strict check; may be repeated)

Checks
  1. the core modules import without bpy (separate process, bpy blocked)
  2. syntax errors are reported as EisenScriptError with the right line
  3. fuzz: thousands of randomly damaged scripts never raise anything else
  4. semantics checked against the language description
  5. known scripts: objects, times; with bpy: mesh built and validated
  6. with bpy: the add-on registers, builds from a Text, unregisters
  7. 1.0.0: robustness (special characters, huge numbers, #define growth,
     endless 'md >' chains, long steps, open branches, memory guard),
     translation context of the add-on
"""
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import zipfile

import numpy as np

# ---------------------------------------------------------------------------
# arguments
# ---------------------------------------------------------------------------
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
QUICK = "--quick" in argv
JSON_OUT = None
if "--json" in argv:
    JSON_OUT = argv[argv.index("--json") + 1]
ES_DIRS = [argv[i + 1] for i, a in enumerate(argv) if a == "--es"
           and i + 1 < len(argv)]
paths = [a for a in argv if not a.startswith("--") and a != JSON_OUT
         and a not in ES_DIRS]
if not paths:
    print(__doc__)
    sys.exit(2)
SRC = os.path.abspath(paths[0])
if SRC.endswith(".zip"):
    tmp = tempfile.mkdtemp(prefix="ssqa_")
    with zipfile.ZipFile(SRC) as z:
        z.extractall(tmp)
    names = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
    ADDON_DIR = os.path.join(tmp, names[0])
else:
    ADDON_DIR = SRC
PKG = os.path.basename(ADDON_DIR.rstrip("/\\"))
sys.path.insert(0, ADDON_DIR)                       # pure: import core.*
sys.path.insert(1, os.path.dirname(ADDON_DIR))      # package (bpy part)
from core.es_parser import EisenScriptError, parse   # noqa: E402
from core.es_interpreter import Interpreter, run_script  # noqa: E402
from core import es_geometry                         # noqa: E402

try:
    import bpy  # noqa: F401
    HAS_BPY = True
except Exception:
    HAS_BPY = False

REPORT = {"checks": [], "cases": [], "env": {}}
FAILS = []


def skip(name, why):
    REPORT["checks"].append({"name": name, "ok": None, "detail": why})
    print("  [skip] %s - %s" % (name, why))


def check(name, ok, detail=""):
    REPORT["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
    print("  [%s] %s%s" % ("ok" if ok else "FAIL", name,
                           (" - " + detail) if detail else ""))
    if not ok:
        FAILS.append(name)


def section(title):
    print("\n== %s ==" % title)


# ---------------------------------------------------------------------------
# 1. pure import
# ---------------------------------------------------------------------------
def test_pure_import():
    section("1. core modules without bpy")
    code = (
        "import sys, importlib.abc\n"
        "class Block(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, name, path, target=None):\n"
        "        if name == 'bpy' or name.startswith('bpy.') or name == 'mathutils':\n"
        "            raise ImportError('blocked: ' + name)\n"
        "sys.meta_path.insert(0, Block())\n"
        "sys.path.insert(0, %r)\n"
        "import core.es_parser, core.es_interpreter, core.es_geometry, "
        "core.es_math, core.es_colors, core.es_camera, rf_links\n"
        "print('ok')\n" % ADDON_DIR)
    exe = sys.executable
    if HAS_BPY and "blender" in os.path.basename(exe).lower():
        import bpy as _b
        exe = _b.app.binary_path_python if hasattr(_b.app, "binary_path_python") \
            else sys.executable
    try:
        out = subprocess.run([exe, "-I", "-c", code], capture_output=True,
                             text=True, timeout=120)
        ok = out.returncode == 0 and out.stdout.strip().endswith("ok")
        check("core imports with bpy blocked", ok, out.stderr.strip()[-200:])
    except Exception as exc:
        check("core imports with bpy blocked (subprocess)", False, str(exc))
    # no exec/eval anywhere in the add-on
    bad = []
    for root, _d, files in os.walk(ADDON_DIR):
        for f in files:
            if f.endswith(".py"):
                src = open(os.path.join(root, f), encoding="utf-8").read()
                for word in ("exec(", "eval(", "_HAS_BPY"):
                    if word in src:
                        bad.append("%s: %s" % (f, word))
    check("no exec/eval/_HAS_BPY in the add-on", not bad, ", ".join(bad))


# ---------------------------------------------------------------------------
# 2. errors with line numbers
# ---------------------------------------------------------------------------
ERROR_CASES = [
    ("unknown transformation", "box\n{ q 1 } box", 2),
    ("letters instead of number", "box\n\n{ x abc } box", 3),
    ("missing '*'", "3 { x 1 } box", 1),
    ("unclosed comment", "box\n/* never closed\nbox", 2),
    ("primitive as rule name", "a\nrule box { }", 2),
    ("negative maxdepth", "box\nset maxdepth -3", 2),
    ("s with two numbers", "{ s 1 2 } box", 1),
    ("undefined rule", "box\n\nfoo", 3),
    ("undefined retire rule", "a\nrule a md 2 > zz { box }", 2),
    ("unknown preprocessor", "box\n#foo bar", 2),
    ("unknown colour", "box\n{ color nocolour } box", 2),
    ("short triangle", "triangle[0,0,0;1,0]", 1),
    ("strange character", "box\n{ x 1 } @box", 2),
    ("missing } before next rule", "a\nrule a {\n box\nrule b { box }", 4),
    ("bad seed", "box\nset seed foo", 2),
    ("stray }", "box\n{ x 1 } }", 2),
    ("block never closed", "box\n{ x 1\n", 3),
    ("rule never closed", "a\nrule a {\n box\n", 4),
    ("weight without number", "a\nrule a w { box }", 2),
    ("error after comment", "/* one\ntwo\nthree */\nbox\n{ zz } box", 5),
    ("error after define", "#define k 3\nk * { x 1 } box\n{ y k } boox", 3),
    ("unknown name in expression", "box\n{ rz 360/steps } box", 2),
    ("division by zero", "box\n\n{ x 1/0 } box", 3),
    ("dangling slash", "{ x 1/ } box", 1),
    ("unclosed parenthesis", "box\n{ x (1+2 } box", 2),
    ("JavaScript file", "#javascript\nBuilder.build();", 1),
    ("no start call", "rule a { box }", 0),
]


def test_errors():
    section("2. syntax errors (line numbers)")
    for name, src, line in ERROR_CASES:
        try:
            parse(src)
            check(name, False, "no error raised")
        except EisenScriptError as err:
            check(name, err.line == line, "line %d (expected %d): %s"
                  % (err.line, line, err.message))
        except Exception as exc:
            check(name, False, "wrong exception %s: %s"
                  % (type(exc).__name__, exc))


# ---------------------------------------------------------------------------
# 3. fuzz
# ---------------------------------------------------------------------------
ALPHABET = "{}[]*>;:,#-.0123456789 abcxyzrsmdhw\n/"


def mutate(rng, s):
    s = list(s)
    for _ in range(rng.randint(1, 4)):
        op = rng.random()
        if not s:
            s = list("box")
        i = rng.randrange(len(s))
        if op < 0.35:
            del s[i:i + rng.randint(1, 6)]
        elif op < 0.7:
            s.insert(i, rng.choice(ALPHABET))
        elif op < 0.85:
            j = rng.randrange(len(s))
            s[i], s[j] = s[j], s[i]
        else:
            k = rng.randint(1, 12)
            s[i:i] = s[i:i + k]
    return "".join(s)


def test_fuzz(sources):
    section("3. fuzz (damaged scripts)")
    rng = random.Random(1234)
    n = 1500 if QUICK else 5000
    parsed = errors = 0
    crashes = []
    t0 = time.perf_counter()
    slowest = 0.0
    for k in range(n):
        src = mutate(rng, rng.choice(sources))
        t = time.perf_counter()
        try:
            sc = parse(src)
            parsed += 1
            Interpreter(sc, seed=k, object_limit=20_000,
                        max_pending=100_000).run()
        except EisenScriptError:
            errors += 1
        except Exception as exc:
            crashes.append((type(exc).__name__, str(exc)[:80], src[:200]))
        slowest = max(slowest, time.perf_counter() - t)
    dt = time.perf_counter() - t0
    detail = "%d scripts: %d parsed and run, %d clear errors, %.1f s, " \
             "slowest %.2f s" % (n, parsed, errors, dt, slowest)
    check("no crash on damaged scripts", not crashes, detail if not crashes
          else "%d crashes, first: %r" % (len(crashes), crashes[0]))


# ---------------------------------------------------------------------------
# 4. semantics
# ---------------------------------------------------------------------------
def T(res, kind="box"):
    return res.prims[kind]["matrix"][:, :, 3]


def test_semantics():
    section("4. semantics")
    r = run_script("box\n{ x 2 } box\n{ x 4 } box\n{ x 6 } box")
    check("learn: four boxes", np.allclose(T(r)[:, 0], [0, 2, 4, 6]))
    r = run_script("3 * { x 2 } box")
    check("learn: 3 * { x 2 } = x 2, 4, 6",
          np.allclose(sorted(T(r)[:, 0]), [2, 4, 6]))
    r = run_script("2 * { y -1 } 3 * { rz 15 x 1 } box")
    check("nested repetitions: 2 x 3 = 6", r.objects == 6)
    a = run_script("{ x 1 rz 90 } box")
    b = run_script("{ rz 90 x 1 } box")
    check("order matters: {x 1 rz 90} vs {rz 90 x 1}",
          np.allclose(T(a)[0], [2, 0, 0]) and np.allclose(T(b)[0], [1, 1, 0]),
          "%s / %s" % (T(a)[0], T(b)[0]))
    r = run_script("{ s 2 } box")
    check("scale about the cube centre", np.allclose(T(r)[0], [-0.5] * 3))
    r = run_script("{ rx 90 } box")
    m = r.prims["box"]["matrix"][0]
    check("rx about the line (0,.5,.5)", np.allclose(m[:, :3] @ [0, 0.5, 0.5]
                                                     + m[:, 3], [0, 0.5, 0.5]))
    r = run_script("10 * { x 1 hue 36 } 10 * { y 1 sat 0.9 } "
                   "10 * { z 1 b 0.9 } box")
    cols = {tuple(np.round(c, 4)) for c in r.prims["box"]["color"]}
    check("learn: colour cube 1000 boxes, 1000 colours",
          r.objects == 1000 and len(cols) == 1000)
    r = run_script("{ hue 400 } box")
    c = r.prims["box"]["color"][0]
    check("hue wraps (400 = 40)", np.allclose(c[:3], [1, 40 / 60, 0], atol=1e-3),
          str(c))
    r = run_script("{ sat 0.5 b 0.5 a 0.25 } box\n{ a 5 } box")
    c = r.prims["box"]["color"]
    check("sat/b/alpha multiply and clamp",
          np.allclose(c[0], [0.5, 0.25, 0.25, 0.25], atol=1e-3)
          and np.isclose(c[1, 3], 1.0))
    r = run_script("{ color blue blend red 1 } box")
    c = r.prims["box"]["color"][0]
    check("blend blue/red 1:1 = magenta (shorter hue arc)",
          np.allclose(c[:3], [1, 0, 1], atol=1e-3), str(c))
    r = run_script("{ color #0f0 } box\n{ color lightgoldenrodyellow } box")
    c = r.prims["box"]["color"]
    check("hex and SVG colour names", np.allclose(c[0, :3], [0, 1, 0]) and
          np.allclose(c[1, :3], [250 / 255, 250 / 255, 210 / 255], atol=2e-3))
    r = run_script("r\nrule r md 3 { { x 1 } r box }")
    check("md 3: rule runs 3 times", r.objects == 3)
    r = run_script("r\nrule r md 3 > q { { x 1 } r box }\nrule q { sphere }")
    check("md 3 > q: then q runs once",
          r.count("box") == 3 and r.count("sphere") == 1)
    r = run_script("set maxdepth 14\na\nrule a md 2 > b { { x 1 } a box }\n"
                   "rule b { { y 1 } a }")
    check("md counter restarts after '>'", r.count("box") == 8,
          "%d boxes" % r.count("box"))
    r = run_script("10000 * { x 1 } r\nrule r w 3 { box }\nrule r w 1 "
                   "{ sphere }")
    frac = r.count("box") / 10000
    check("weights 3:1 (about 75% boxes)", 0.73 < frac < 0.77,
          "%.3f" % frac)
    src = "500 * { x 1 } r\nrule r { box }\nrule r { sphere }"
    a = run_script(src, seed=5)
    b = run_script(src, seed=5)
    c = run_script(src, seed=6)
    check("same seed, same result; other seed, other result",
          np.array_equal(T(a), T(b)) and not np.array_equal(T(a), T(c)))
    a = run_script("set seed 5\n" + src, seed=1)
    b = run_script("set seed 5\n" + src, seed=2)
    check("'set seed' in the script beats the panel seed",
          np.array_equal(T(a), T(b)))
    r = run_script("2 * { y 3 } t\nrule t { set seed 9 40 * { x 1 } c }\n"
                   "rule c { box }\nrule c { sphere }", seed=3)
    bx = r.prims["box"]["matrix"][:, :, 3]
    rows = [set(np.round(bx[bx[:, 1] == y, 0], 3)) for y in (3, 6)]
    check("'set seed' inside a rule repeats the same choices",
          rows[0] == rows[1] and 0 < len(rows[0]) < 40)
    r = run_script("set maxobjects 777\nr\nrule r { { x 1 } r { y 1 } r box }")
    check("maxobjects is exact", r.objects == 777 and
          r.stop_reason == "maxobjects")
    r = run_script("r\nrule r { { x 1 } r { y 1 } r box }", object_limit=500)
    check("panel object limit", r.objects == 500 and r.stop_reason == "limit")
    r = run_script("set minsize 0.1\nr\nrule r { box { s 0.5 } r }")
    check("minsize stops branches (5 boxes)", r.objects == 5,
          "%d" % r.objects)
    r = run_script("set maxsize 10\nr\nrule r { box { s 2 } r }")
    check("maxsize stops branches (3 boxes)", r.objects == 3,
          "%d" % r.objects)
    # generation count as measured in Structure Synth 1.5: the top level is
    # generation 1 and it stops before 'maxdepth' (10 -> 8 boxes in a chain)
    r = run_script("r\nrule r { { x 1 } r box }")
    check("default maxdepth 1000 (998 boxes, as Structure Synth)",
          r.objects == 998 and r.stop_reason == "maxdepth",
          "%d" % r.objects)
    got = [run_script("set maxdepth %d\nR1\nrule R1 { { x 1 } R1 box }"
                      % n).objects for n in (2, 3, 10)]
    check("set maxdepth 2/3/10 -> 0/1/8 boxes (as Structure Synth)",
          got == [0, 1, 8], str(got))
    r = run_script("set maxdepth 3\nbox\nR1\nrule R1 { { x 1 } R1 box }")
    check("maxdepth 3 with a top-level box -> 2 boxes", r.objects == 2,
          "%d" % r.objects)
    r = run_script("R1\nrule R1 maxdepth 3 { { x 1 } R1 box }")
    check("rule maxdepth 3 -> 3 boxes (as Structure Synth)", r.objects == 3)
    r = run_script("set maxdepth 400\nr0\nrule r0 { 3 * { rz 120 } R1 "
                   "3 * { rz 120 } R2 }\nrule R1 { { x 1.3 rx 1.57 rz 6 ry 3 "
                   "s 0.99 } R1 { s 4 } sphere }\nrule R2 { { x -1.3 rz 6 "
                   "ry 3 s 0.99 } R2 { s 4 } sphere }")
    check("Default.es structure: 2382 objects (as Structure Synth)",
          r.objects == 2382, "%d" % r.objects)
    t = time.perf_counter()
    r = run_script("r\nrule r { r r }")
    check("exponential branching stops cleanly",
          r.stop_reason == "pending" and time.perf_counter() - t < 20,
          "%.1f s" % (time.perf_counter() - t))
    r = run_script("1000000 * { x 1 } 1000000 * { y 1 } box")
    check("huge repetition refused without allocating",
          r.stop_reason == "pending" and r.objects == 0)
    r = run_script("r\nrule r { { x 1 s 1000 } r box }")
    m = r.prims["box"]["matrix"]
    check("unbounded scaling: overflowing branches dropped",
          np.isfinite(m).all() and any("dropped" in w[1] for w in r.warnings),
          "%d boxes kept" % r.objects)
    r = run_script("{ fx } box")
    arr = es_geometry.build_solids(r)
    ok = True
    for f in range(arr.nf):
        idx = arr.loop_verts[arr.loop_starts[f]:arr.loop_starts[f] + 4]
        p = arr.positions[idx].astype(float)
        nrm = np.cross(p[1] - p[0], p[2] - p[1])
        ok &= np.dot(nrm, p.mean(0) - arr.positions.mean(0)) > 0
    check("mirrored box keeps outward normals", ok)
    r = run_script("{ x 1 } triangle[0,0,0;1,0,0;0.5,1,0]")
    check("triangle points", np.allclose(r.prims["triangle"]["points"][0],
                                         [[1, 0, 0], [2, 0, 0], [1.5, 1, 0]]))
    sc = parse("#define n 4 (int:1-10)\n#define ang 30 (float:0-90)\n"
               "n * { rz ang } box")
    r = run_script("#define n 4 (int:1-10)\n#define ang 30 (float:0-90)\n"
                   "n * { rz ang } box", overrides={"n": 6})
    check("#define, sliders and overrides",
          len(sc.sliders) == 2 and sc.sliders[1][2:4] == (0.0, 90.0)
          and r.objects == 6)
    r = run_script("Box\nSET MAXDEPTH 3\n{ X 1 } Sphere")
    check("keywords and primitives are case-insensitive", r.objects == 2)
    sc = parse("box\nset raytracer::light [0.2,0.4,0.5]\n"
               "set translation [0 -0.36 -20]\nset raytracer::size [800x600]\n"
               "set pivot [0 0 0]\nset scale 0.4\nset whatever 3")
    check("camera/raytracer settings kept, unknown ones warned",
          len(sc.extra_settings) == 6 and len(sc.warnings) == 1)
    r = run_script("set colorpool list:red,red,red,blue\n4000 * { x 1 "
                   "color random } box")
    blue = (r.prims["box"]["color"][:, 2] > 0.5).mean()
    check("colorpool list with repeated colours (25% blue)",
          0.22 < blue < 0.28, "%.3f" % blue)
    img = np.array([[1, 0, 0], [0, 0, 1]], float)
    r = run_script("set colorpool image:pal.png\n500 * { x 1 color random } "
                   "box", images={"pal.png": img})
    c = np.round(r.prims["box"]["color"][:, :3], 3)
    kinds = {tuple(x) for x in c}
    check("colorpool image: colours come from the pixels",
          kinds == {(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)}, str(kinds))
    r = run_script("set colorpool image:C:\\my pics\\missing one.png\n"
                   "3 * { x 1 color random } box")
    check("colorpool image: missing image is a warning, not an error",
          r.objects == 3 and any("not found" in w[1] for w in r.warnings),
          str(r.warnings))
    from core import es_camera
    sc = parse("box\nset translation [0 0 -20]\nset rotation "
               "[1 0 0 0 1 0 0 0 1]\nset pivot [1 2 3]\nset scale 0.5")
    cam = es_camera.script_camera(sc.settings)
    check("script camera: centre = pivot - R^T t / scale",
          cam is not None and np.allclose(cam["matrix"][:3, 3], [1, 2, 43])
          and np.allclose(cam["matrix"][:3, :3], np.eye(3)),
          str(None if cam is None else cam["matrix"][:3, 3]))
    check("no view settings, no camera",
          es_camera.script_camera(parse("box").settings) is None)
    from core.es_parser import fixed_seed
    check("fixed seed: 'set seed 7' at top level, not inside a rule, not "
          "'initial'", fixed_seed(parse("set seed 7\nbox")) == 7 and
          fixed_seed(parse("r\nrule r { set seed 7 box }")) is None and
          fixed_seed(parse("set seed initial\nbox")) is None and
          fixed_seed(parse("box")) is None)
    import rf_links
    check("help address: reference while DOCS_URL is empty, else DOCS_URL",
          rf_links.help_url("") == rf_links.REFERENCE_URL and
          rf_links.help_url("https://example.org/m") == "https://example.org/m"
          and rf_links.help_url("not a url") == rf_links.REFERENCE_URL and
          rf_links.REFERENCE_URL.startswith("https://"))
    # pixel positions measured in Structure Synth 1.5 (view 1109 x 576,
    # centre 834,372): box centres projected with a 22-degree vertical view
    def project(cam, p, h=576.0, fov=22.0):
        m = np.linalg.inv(cam["matrix"])
        q = m[:3, :3] @ np.array(p, float) + m[:3, 3]
        f = (h / 2) / np.tan(np.radians(fov / 2))
        return (834 + f * q[0] / -q[2], 372 - f * q[1] / -q[2])
    probes = [
        ("[0 0 -20]", "[1 0 0 0 1 0 0 0 1]", "[0 0 0]", 1.0,
         [((0, 2, 0.5), (834, 220.5)), ((5, 2, 0.5), (1213, 220.5)),
          ((-4, 2, 5.5), (427, 167))]),
        ("[0 0 -20]", "[0 0 1 0 1 0 -1 0 0]", "[0 2 0]", 0.5,
         [((0, 2, 0), (834, 371)), ((5, 5, 0), (834, 272)),
          ((-4, 2, 5), (1040, 371))]),
    ]
    worst = 0.0
    for t, rot, piv, sc_, pts in probes:
        cam = es_camera.script_camera(parse(
            "box\nset translation %s\nset rotation %s\nset pivot %s\n"
            "set scale %g" % (t, rot, piv, sc_)).settings)
        for p, px in pts:
            worst = max(worst, float(np.hypot(*np.subtract(project(cam, p),
                                                           px))))
    check("script camera = Structure Synth view (measured, 22 deg)",
          worst < 4.0, "worst %.1f px" % worst)
    r = run_script("{ s 1/3 x -1 y -1 z +1 } box")
    m = r.prims["box"]["matrix"][0]
    lo = m[:, 3] + np.minimum(m[:, :3], 0).sum(1)
    check("expressions: { s 1/3 x -1 } is the first sub-cube (Menger.es)",
          np.allclose(np.diag(m[:, :3]), 1 / 3) and
          np.allclose(m[:, 3], [0, 0, 2 / 3]), str(m[:, 3]))
    r = run_script("#define steps 30\nsteps * { rz 360/steps } box\n"
                   "{ x (1+2)*0.5 y -(1/4) z 2*3 } sphere")
    check("expressions with #define, parentheses and signs",
          r.count("box") == 30 and np.allclose(
              r.prims["sphere"]["matrix"][0][:, 3], [1.5, -0.25, 6]))
    sc = parse("template::union-begin\nbox\ntemplate::union-end")
    r = run_script("template::union-begin\nbox\ntemplate::union-end")
    check("template:: commands ignored with a warning",
          r.objects == 1 and any("template" in w[1] for w in sc.warnings))
    sc = parse("3 * { x 1 } { y 1 } box\n{ s 2 } cylinder\ndot")
    kinds = sorted(k for _l, k, _d in
                   __import__("core.es_parser", fromlist=["x"])
                   .compatibility_issues(sc))
    check("forms Structure Synth refuses are warned (blocks, cylinder; "
          "not dot)", kinds == ["blocks", "primitive"] and
          len(sc.warnings) == 2, str(kinds))
    r = run_script("set colorpool greyscale\n100 * { x 1 color random } box")
    c = r.prims["box"]["color"]
    check("colorpool greyscale", np.allclose(c[:, 0], c[:, 1]) and
          np.allclose(c[:, 1], c[:, 2]))


# ---------------------------------------------------------------------------
# 5. known scripts
# ---------------------------------------------------------------------------
REFERENCE = """set maxdepth 100
r1
36 * { x -2 ry 10 } r1
rule r1 maxdepth 10 {
2 * { y -1 } 3 * { rz 15 x 1 b 0.9 h -20 } r2
{ y 1 h 12 a 0.9 rx 36 } r1
}
rule r2 { { s 0.9 0.1 1.1 hue 10 } box }
rule r2 w 2 { { hue 113 sat 19 a 23 s 0.1 0.9 1.1 } box }
"""
LEARN_SPIRAL = """R1
rule R1 { { x 0.9 rz 6 ry 6 s 0.99 sat 0.99 } R1
{ s 2 } sphere }
rule R1 { { x 0.9 rz -6 ry 6 s 0.99 sat 0.99 } R1
{ s 2 } sphere }
"""
SIERPINSKI = """// Sierpinski pyramid of boxes (4 copies at half size)
set maxdepth 20
{ s 8 } p
rule p md 7 > b {
  { x -0.25 z -0.25 s 0.5 } p
  { x 0.25 z -0.25 s 0.5 } p
  { z 0.25 s 0.5 } p
  { y 0.4 s 0.5 hue 40 } p
}
rule b { box }
"""
STRESS = """set maxobjects 500000
80 * { x 1.3 hue 4 } 80 * { y 1.3 sat 0.99 } 80 * { z 1.3 b 0.995 } c
rule c { { rx 15 ry 25 s 0.9 0.7 0.8 } box }
"""
SPHERES = """set maxobjects 50000
50 * { x 1.2 hue 7 } 40 * { y 1.2 } 25 * { z 1.2 b 0.98 } { s 0.9 } sphere
"""


def cases():
    ex_dir = os.path.join(ADDON_DIR, "examples")
    out = [("reference example (prontuario)", REFERENCE),
           ("learn: random spiral", LEARN_SPIRAL),
           ("fractal: Sierpinski", SIERPINSKI)]
    for f in sorted(os.listdir(ex_dir)) if os.path.isdir(ex_dir) else []:
        if f.endswith(".es"):
            out.append(("example " + f, open(os.path.join(ex_dir, f),
                                             encoding="utf-8").read()))
    out.append(("stress: 50,000 spheres", SPHERES))
    if not QUICK:
        out.append(("stress: 500,000 boxes", STRESS))
        out.append(("stress: 100,000 spheres", SPHERES.replace(
            "50000", "100000").replace("25 * { z", "50 * { z")))
    return out


def expected_faces(res, seg=16):
    rings = seg // 2
    per = {"box": 6, "sphere": seg * rings, "cylinder": seg + 2,
           "tube": seg + 2, "triangle": 1}
    return sum(res.count(k) * v for k, v in per.items())


def test_cases():
    section("5. known scripts" + (" (with Blender meshes)" if HAS_BPY else ""))
    if HAS_BPY:
        import bpy
        pkg = __import__(PKG + ".blender_output", fromlist=["x"])
    for name, src in cases():
        row = {"case": name}
        try:
            t = time.perf_counter()
            interp = Interpreter(parse(src), seed=1)
            interp_step = 0.0
            ts = time.perf_counter()
            for _ in interp.run_iter():
                now = time.perf_counter()
                interp_step = max(interp_step, now - ts)
                ts = now
            interp_step = max(interp_step, time.perf_counter() - ts)
            res = interp.result
            row["interp_s"] = time.perf_counter() - t
            row["objects"] = res.objects
            row["generations"] = res.generations
            row["stop"] = res.stop_reason
            t = time.perf_counter()
            builder = es_geometry.SolidBuilder(res)
            max_step = 0.0
            ts = time.perf_counter()
            for _ in builder.steps():
                now = time.perf_counter()
                max_step = max(max_step, now - ts)
                ts = now
            solids = builder.arrays
            edges = es_geometry.build_edges(res)
            points = es_geometry.build_points(res)
            row["arrays_s"] = time.perf_counter() - t
            row["max_step_s"] = max(max_step, interp_step)
            probs = (es_geometry.check_arrays(solids)
                     + es_geometry.check_arrays(edges)
                     + es_geometry.check_arrays(points))
            row["faces"] = solids.nf
            ok = not probs and solids.nf == expected_faces(res)
            if HAS_BPY:
                t = time.perf_counter()
                meshes = []
                for a in (solids, edges, points):
                    if not a.nv:
                        continue
                    me = bpy.data.meshes.new("qa")
                    meshes.append(me)
                    ts = time.perf_counter()
                    for _ in pkg.mesh_steps(me, a):
                        now = time.perf_counter()
                        row["max_step_s"] = max(row["max_step_s"], now - ts)
                        ts = now
                row["blender_s"] = time.perf_counter() - t
                t = time.perf_counter()
                changed = [m.validate(verbose=False) for m in meshes]
                row["validate_s"] = time.perf_counter() - t
                vcount = sum(len(m.vertices) for m in meshes)
                ok &= not any(changed) and vcount == (solids.nv + edges.nv
                                                      + points.nv)
                for m in meshes:
                    bpy.data.meshes.remove(m)
            row["ok"] = bool(ok)
            row["problems"] = probs
        except EisenScriptError as err:
            row["ok"] = name.startswith("user ")
            row["problems"] = ["script error: %s" % err]
            row["objects"] = 0
        except Exception as exc:
            row["ok"] = False
            row["problems"] = ["%s: %s" % (type(exc).__name__, exc)]
            traceback.print_exc()
        REPORT["cases"].append(row)
        total = row.get("interp_s", 0) + row.get("arrays_s", 0) + \
            row.get("blender_s", 0)
        print("  %-36s %8s obj  gen %4s  %-10s  interp %6.3fs  arrays "
              "%6.3fs%s  total %6.2fs  %s" % (
                  name, row.get("objects", "-"), row.get("generations", "-"),
                  row.get("stop", "-"), row.get("interp_s", 0),
                  row.get("arrays_s", 0),
                  ("  blender %6.3fs  longest step %5.3fs  validate %6.3fs" % (
                      row["blender_s"], row["max_step_s"],
                      row["validate_s"]))
                  if "blender_s" in row else "",
                  total, ("ok" + ((" (%s)" % row["problems"][0])
                                  if row.get("problems") else ""))
                  if row["ok"] else "FAIL %s" % row["problems"]))
        if not row["ok"]:
            FAILS.append(name)
    if HAS_BPY:
        # The cases quoted in the requirements: up to 500,000 boxes and
        # 50,000 spheres. 100,000 spheres is reported, not judged: its
        # longest step is one Blender call (face starts) that cannot be split.
        steps = [(r.get("max_step_s", 0), r["case"]) for r in REPORT["cases"]
                 if "100,000 spheres" not in r["case"]]
        worst = max(steps) if steps else (0, "")
        check("no single build step longer than 0.5 s up to 500,000 boxes "
              "and 50,000 spheres", worst[0] < 0.5,
              "longest %.3f s (%s)" % worst)
        for r in REPORT["cases"]:
            if "100,000 spheres" in r["case"]:
                print("  [info] %s: longest single step %.3f s"
                      % (r["case"], r.get("max_step_s", 0)))



# ---------------------------------------------------------------------------
# 5b. compatibility with Structure Synth, geometry of the examples
# ---------------------------------------------------------------------------
# Numerical geometry checks: primitives are sampled on their surface; two
# touch when a sample of one lies inside the other (2% tolerance).
EPS = 0.02


def _grid_samples():
    pts = []
    for x in (0, 0.5, 1):
        for y in (0, 0.5, 1):
            for z in (0, 0.5, 1):
                if (x, y, z) != (0.5, 0.5, 0.5):
                    pts.append((x, y, z))
    for axis in range(3):
        for side in (0.0, 1.0):
            for u in (0.2, 0.8):
                for v in (0.2, 0.8):
                    p = [u, v]
                    p.insert(axis, side)
                    pts.append(tuple(p))
    return np.array(pts, float)


def _sphere_samples(n=64):
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** 0.5) * i
    d = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi),
                  np.cos(phi)], 1)
    poles = np.array([(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0),
                      (0, 0, 1), (0, 0, -1)], float)
    return 0.5 + 0.5 * np.concatenate([d, poles])


SAMPLES = {
    "box": _grid_samples(), "grid": _grid_samples(),
    "cylinder": _grid_samples(), "tube": _grid_samples(),
    "sphere": _sphere_samples(),
    "line": np.array([(0, .5, .5), (.5, .5, .5), (1, .5, .5)], float),
    "point": np.zeros((1, 3)),
}


def flatten(result):
    """(kinds list, tags array, matrices (n,3,4), world samples list)."""
    kinds, tags, mats = [], [], []
    for kind, d in result.prims.items():
        if kind not in SAMPLES:
            continue
        n = d["matrix"].shape[0]
        kinds += [kind] * n
        tags.append(d["tag"])
        mats.append(d["matrix"].astype(np.float64))
    if not mats:
        return [], np.zeros(0, int), np.zeros((0, 3, 4))
    return kinds, np.concatenate(tags), np.concatenate(mats)


def _world(kind, m):
    s = SAMPLES[kind]
    return s @ m[:, :3].T + m[:, 3]


def _inside(kind, m, pts):
    """Which world points are inside primitive (kind, m), with tolerance."""
    lin = m[:, :3]
    try:
        inv = np.linalg.inv(lin)
    except np.linalg.LinAlgError:
        return np.zeros(len(pts), bool)
    q = (pts - m[:, 3]) @ inv.T
    if kind == "sphere":
        return np.linalg.norm(q - 0.5, axis=1) <= 0.5 + EPS
    if kind == "point":
        return np.linalg.norm(q, axis=1) <= EPS
    if kind == "line":
        return (np.abs(q[:, 1] - .5) <= EPS) & (np.abs(q[:, 2] - .5) <= EPS) \
            & (q[:, 0] >= -EPS) & (q[:, 0] <= 1 + EPS)
    return np.all((q >= -EPS) & (q <= 1 + EPS), axis=1)


def _aabbs(kinds, mats):
    corners = np.array([(x, y, z) for x in (0, 1) for y in (0, 1)
                        for z in (0, 1)], float)
    pts = np.einsum("nij,vj->nvi", mats[:, :, :3], corners) \
        + mats[:, None, :, 3]
    return pts.min(1), pts.max(1)


def touches(ka, ma, kb, mb):
    return bool(_inside(kb, mb, _world(ka, ma)).any()
                or _inside(ka, ma, _world(kb, mb)).any())


def isolated(result, sample=3000, seed=0):
    """Indices (into the flattened list) of primitives touching nothing.
    For big results a random sample of 'sample' primitives is checked.
    Returns (isolated indices, number checked, total)."""
    kinds, _tags, mats = flatten(result)
    n = len(kinds)
    if n <= 1:
        return [], n, n
    lo, hi = _aabbs(kinds, mats)
    size = (hi - lo).max(1)
    rng = np.random.default_rng(seed)
    idx = np.arange(n) if n <= sample else rng.choice(n, sample, False)
    out = []
    for i in idx:
        pad = EPS * size[i] + 1e-9
        cand = np.nonzero(np.all(lo <= hi[i] + pad, 1)
                          & np.all(hi >= lo[i] - pad, 1))[0]
        hit = False
        for j in cand:
            if j != i and touches(kinds[i], mats[i], kinds[j], mats[j]):
                hit = True
                break
        if not hit:
            out.append(int(i))
    return out, len(idx), n


def tag_index(result, tag):
    try:
        return result.tags.index(tag)
    except ValueError:
        return None


def rests_on(result, upper_tag, lower_tag, tol=0.02):
    """Every primitive tagged upper_tag has its lowest point on the top of
    some primitive tagged lower_tag (their footprints overlap).
    Returns (number of upper pieces, number not resting)."""
    kinds, tags, mats = flatten(result)
    if not kinds:
        return 0, 0
    lo, hi = _aabbs(kinds, mats)
    tu, tl = tag_index(result, upper_tag), tag_index(result, lower_tag)
    if tu is None or tl is None:
        return 0, 0
    up = np.nonzero(tags == tu)[0]
    low = np.nonzero(tags == tl)[0]
    bad = 0
    for i in up:
        h = max(hi[i][1] - lo[i][1], 1e-9)
        ok = (np.abs(hi[low, 1] - lo[i][1]) <= tol * max(1.0, h)) \
            & (lo[low, 0] < hi[i][0]) & (hi[low, 0] > lo[i][0]) \
            & (lo[low, 2] < hi[i][2]) & (hi[low, 2] > lo[i][2])
        if not ok.any():
            bad += 1
    return len(up), bad


import types  # noqa: E402
GEOM = types.SimpleNamespace(isolated=isolated, rests_on=rests_on)

# Expected resting relations of the built-in examples (parts are tagged)
RESTS = {
    "city.es": [("roof", "house"), ("house", "ground"), ("park", "ground"),
                ("tree", "park")],
    "cathedral.es": [("column", "floor"), ("capital", "column")],
    "tower.es": [("pillar", "slab"), ("dome", "slab")],
}
# Examples whose loose pieces are part of the design
LOOSE_OK = {"nautilus.es": "example by the author: flowers are free"}


def es_files(folder):
    out = []
    for root, _dirs, files in os.walk(folder):
        for f in sorted(files):
            if f.lower().endswith(".es"):
                out.append(os.path.join(root, f))
    return sorted(out)


def test_compat():
    section("5b. Structure Synth compatibility and example geometry")
    from core import es_strict
    # (a) original Structure Synth files: all must build in Rule Forge;
    #     the strict check must find nothing (no false alarms)
    for d in ES_DIRS:
        files = es_files(d)
        failed, strict_hits, built, js = [], [], 0, 0
        for path in files:
            src = open(path, encoding="utf-8", errors="replace").read()
            name = os.path.relpath(path, d)
            if src.lstrip().lower().startswith("#javascript"):
                try:
                    parse(src)
                    failed.append(name + ": JavaScript not recognised")
                except EisenScriptError as err:
                    if "JavaScript" not in err.message:
                        failed.append(name + ": " + str(err))
                    js += 1
                continue
            try:
                sc = parse(src)
                Interpreter(sc, seed=0, object_limit=200_000).run()
                built += 1
                issues = es_strict.check(src)
                if issues:
                    strict_hits.append("%s: %s" % (name, issues[:2]))
            except EisenScriptError as err:
                failed.append("%s: %s" % (name, err))
            except Exception as exc:
                failed.append("%s: %s: %s" % (name, type(exc).__name__, exc))
        check("Structure Synth files in %s: all build" % d, not failed,
              "%d built, %d JavaScript (not EisenScript, clear message)%s"
              % (built, js, ("; " + "; ".join(failed[:4])) if failed
                 else ""))
        check("strict check: no false alarm on the original files",
              not strict_hits, "; ".join(strict_hits[:3]))
    # (b) built-in examples: strict syntax, no loose pieces, resting parts
    ex_dir = os.path.join(ADDON_DIR, "examples")
    for f in sorted(os.listdir(ex_dir)):
        if not f.endswith(".es"):
            continue
        src = open(os.path.join(ex_dir, f), encoding="utf-8").read()
        issues = es_strict.check(src)
        check("example %s: valid for Structure Synth" % f, not issues,
              str(issues[:3]))
        res = run_script(src, seed=0)
        iso, checked, n = GEOM.isolated(res)
        if f in LOOSE_OK:
            print("  [info] example %s: %d of %d checked pieces touch "
                  "nothing (%s)" % (f, len(iso), checked, LOOSE_OK[f]))
        else:
            check("example %s: no loose pieces" % f, not iso,
                  "%d of %d checked (of %d) touch nothing"
                  % (len(iso), checked, n))
        for up, low in RESTS.get(f, ()):
            cnt, bad = GEOM.rests_on(res, up, low)
            check("example %s: every %s rests on a %s" % (f, up, low),
                  cnt > 0 and bad == 0, "%d pieces, %d not resting"
                  % (cnt, bad))
    # (c) the check itself: a floating roof must be caught
    r = run_script("{ x -5 s 20 0.2 20 } box::ground\n10 * { x 1.1 } b\n"
                   "rule b { { y 0.5 s 0.8 2 0.8 } box::house  "
                   "{ y 2.2 s 0.5 } roof }\nrule roof { { s 1 0.2 1 } "
                   "box::roof }")
    check("geometry check catches a floating roof (0.3.0 City)",
          GEOM.rests_on(r, "roof", "house") == (10, 10)
          and len(GEOM.isolated(r)[0]) > 0)
    # (d) normalisation: plain blocks rewritten, the structure unchanged
    src = ("// test { not a block }\n#define r 4\nrule arch {\n"
           "  19 * { rz 10 } { x r s 0.5 } box\n  { x 1 } { y 2 } "
           "3 * { z 1 } box\n}\narch\n")
    new, fixed, remaining = es_strict.normalize(src)
    same = False
    try:
        a, b = run_script(src), run_script(new)
        same = all(np.array_equal(a.prims[k]["matrix"],
                                  b.prims[k]["matrix"]) for k in a.prims)
    except EisenScriptError:
        pass
    check("normalisation: '1 * { }' written, same structure, comments kept",
          fixed == 3 and not remaining and same and
          "// test { not a block }" in new, "%d rewritten" % fixed)


# ---------------------------------------------------------------------------
# 6. add-on in Blender
# ---------------------------------------------------------------------------
def _templates(path):
    """English message templates passed to error()/warn()/... in a file."""
    import ast
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        f = node.func
        name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        if name not in ("error", "EisenScriptError", "warn", "append"):
            continue
        a = node.args[1] if name == "warn" and len(node.args) > 1 \
            else node.args[0]
        if name == "append":
            if not (isinstance(a, ast.Tuple) and len(a.elts) == 2):
                continue
            a = a.elts[1]
        while isinstance(a, ast.BinOp):
            a = a.left
        if isinstance(a, ast.Constant) and isinstance(a.value, str):
            out.append(a.value)
    return out


def _ui_strings(path):
    """Texts passed to rpt_/tip_/iface_ (also through a module constant),
    operator descriptions and operator docstrings of a file."""
    import ast
    tree = ast.parse(open(path, encoding="utf-8").read())
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value,
                                                       ast.Constant):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    consts[t.id] = node.value.value
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args and \
                getattr(node.func, "id", "") in ("rpt_", "tip_", "iface_"):
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                out.append(a.value)
            elif isinstance(a, ast.Name) and isinstance(consts.get(a.id),
                                                        str):
                out.append(consts[a.id])
        elif isinstance(node, ast.Assign) and isinstance(node.value,
                                                         ast.Constant) and \
                any(getattr(t, "id", "") == "bl_description"
                    for t in node.targets):
            out.append(node.value.value)
        elif isinstance(node, ast.ClassDef) and \
                node.name.startswith("RULEFORGE_OT"):
            doc = ast.get_docstring(node, clean=False)
            if doc:
                out.append(doc)
    return out


MAX_LABEL = 20


def _label_strings(bpy, i18n):
    """Every short text the panel shows: property names, operator labels,
    box titles and button texts (English and Italian)."""
    out = set()
    props = __import__(PKG + ".properties", fromlist=["x"])
    ops = __import__(PKG + ".operators", fromlist=["x"])
    for p in props.RULEFORGE_PG_settings.bl_rna.properties:
        if p.identifier in ("rna_type", "name") or not p.name:
            continue
        if p.identifier.startswith(("last_", "running", "progress",
                                    "status", "has_")):
            continue
        out.add(p.name)
        for item in getattr(p, "enum_items", ()):
            if p.identifier != "example":
                out.add(item.name)
    for cls in ops.classes:
        out.add(cls.bl_label)
    import ast
    tree = ast.parse(open(os.path.join(ADDON_DIR, "ui.py"),
                          encoding="utf-8").read())
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "text" and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, str) and kw.value.value:
                    out.add(kw.value.value)
            if getattr(node.func, "id", "") == "_section" and \
                    len(node.args) >= 4 and isinstance(node.args[3],
                                                       ast.Constant):
                out.add(node.args[3].value)
    for _f, label, _d in props.example_files():
        out.add(label)
    rows = []
    for en in sorted(out):
        it = i18n._IT.get(en, en)
        rows.append((en, it))
    return rows


def test_addon():
    section("6. add-on in Blender (panel, operators, output)")
    import bpy
    kinds = ("objects", "meshes", "materials", "texts", "node_groups",
             "worlds", "scenes", "collections", "lights", "cameras",
             "images")
    before = {c: set(getattr(bpy.data, c).keys()) for c in kinds}
    wm = bpy.context.window_manager
    win = wm.windows[0] if len(wm.windows) else None
    old_scene = win.scene if win else None
    prefs = bpy.context.preferences.view
    old_lang = prefs.language
    old_reports = prefs.use_translate_reports
    qa_scene = bpy.data.scenes.new("QA_RuleForge")
    mod = None
    tmp = tempfile.mkdtemp(prefix="ssqa_rf_")
    windows_before = [w.as_pointer() for w in wm.windows]
    shadings = []
    for w in wm.windows:
        for area in w.screen.areas:
            if area.type == "VIEW_3D":
                sh = area.spaces.active.shading
                shadings.append((sh, sh.color_type))
    try:
        if win:
            win.scene = qa_scene
            override = bpy.context.temp_override(window=win)
        else:
            override = bpy.context.temp_override(
                scene=qa_scene, view_layer=qa_scene.view_layers[0])
        with override:
            mod = __import__(PKG)
            mod.register()
            check("register()", True)
            bo = __import__(PKG + ".blender_output", fromlist=["x"])
            i18n = __import__(PKG + ".rf_i18n", fromlist=["x"])
            # -- translations and labels ------------------------------------
            missing, bad_fields = [], []
            for f in ("core/es_parser.py", "core/es_interpreter.py",
                      "operators.py", "blender_output.py"):
                for t in _templates(os.path.join(ADDON_DIR, f)):
                    it = i18n.MESSAGES_IT.get(t)
                    if it is None:
                        missing.append(t)
                    elif len(i18n._FIELD_RE.findall(t)) != \
                            len(i18n._FIELD_RE.findall(it)):
                        bad_fields.append(t)
            check("every message has an Italian template", not missing,
                  "; ".join(missing[:5]))
            check("Italian templates keep their variable parts",
                  not bad_fields, "; ".join(bad_fields[:5]))
            untranslated = []
            for _n, src, _l in ERROR_CASES:
                try:
                    parse(src)
                except EisenScriptError as err:
                    if i18n.translate_message_it(err.message) == err.message:
                        untranslated.append(err.message)
            check("all error-case messages translate", not untranslated,
                  "; ".join(untranslated[:3]))
            no_it = []
            for f in ("operators.py", "ui.py"):
                for t in _ui_strings(os.path.join(ADDON_DIR, f)):
                    if t not in i18n._IT:
                        no_it.append(t)
            check("every report and tooltip has an Italian translation",
                  not no_it, "; ".join(no_it[:4]))
            rows = _label_strings(bpy, i18n)
            no_it = [en for en, it in rows if en not in i18n._IT]
            long_ = ["%s / %s" % (en, it) for en, it in rows
                     if len(en) > MAX_LABEL or len(it) > MAX_LABEL]
            check("every panel label has an Italian translation", not no_it,
                  "; ".join(no_it[:6]))
            longest = max(rows, key=lambda r: max(len(r[0]), len(r[1])))
            check("panel labels at most %d characters (English and Italian)"
                  % MAX_LABEL, not long_,
                  "; ".join(long_[:6]) if long_ else "%d labels, longest "
                  "%r / %r" % (len(rows), longest[0], longest[1]))
            check("sidebar panel registered",
                  hasattr(bpy.types, "RULEFORGE_PT_main"))
            st = qa_scene.rule_forge
            check("examples have previews",
                  all(i.icon != "NONE" or True for i in
                      st.bl_rna.properties["example"].enum_items)
                  and all(os.path.isfile(os.path.join(
                      ADDON_DIR, "examples", "previews",
                      os.path.splitext(f)[0] + ".png"))
                      for f, _l, _d in __import__(
                          PKG + ".properties", fromlist=["x"])
                      .example_files()))
            # -- example with sliders, replace ------------------------------
            st.example = "spiral.es"
            bpy.ops.ruleforge.load_example()
            check("load example: text made, 3 sliders read",
                  st.text is not None and st.text.name == "spiral.es"
                  and len(st.sliders) == 3, "%d sliders" % len(st.sliders))
            res = bpy.ops.ruleforge.build(seed=1)
            spiral = bo.result_objects(qa_scene, "spiral")
            pos1 = None
            if spiral:
                pos1 = np.zeros(len(spiral[0].data.vertices) * 3)
                spiral[0].data.vertices.foreach_get("co", pos1)
            check("build from the panel source", res == {"FINISHED"}
                  and len(spiral) == 1, "%s, %d objects" % (res, len(spiral)))
            st.sliders["turn"].value = 20.0
            bpy.ops.ruleforge.build(seed=1)
            spiral2 = bo.result_objects(qa_scene, "spiral")
            changed = False
            if spiral2 and pos1 is not None:
                pos2 = np.zeros(len(spiral2[0].data.vertices) * 3)
                spiral2[0].data.vertices.foreach_get("co", pos2)
                changed = pos2.shape == pos1.shape and \
                    not np.allclose(pos1, pos2)
            check("slider changes the result; previous result replaced",
                  len(spiral2) == 1 and changed,
                  "%d objects, changed=%s" % (len(spiral2), changed))
            st.sliders["turn"].value = 99.0
            check("slider value clamped to its range",
                  abs(st.sliders["turn"].value - 30.0) < 1e-6)
            # -- stopping a build in the mesh phase --------------------------
            big = run_script(STRESS.replace("500000", "200000"), seed=1)
            n_before = len(bpy.data.meshes)
            job = bo.build_job(big, bpy.context, "spiral",
                               bo.BuildOptions(st))
            phases = []
            for phase, _v in job:
                phases.append(phase)
                if phases.count("mesh") >= 3:
                    break
            job.close()
            spiral3 = bo.result_objects(qa_scene, "spiral")
            check("stop during the mesh phase: nothing left behind, "
                  "previous result kept",
                  len(bpy.data.meshes) == n_before and len(spiral3) == 1
                  and spiral3[0] == spiral2[0] and "mesh" in phases,
                  "stopped after %d steps, in phase %r" % (len(phases),
                                                           phases[-1]))
            # -- Variation (0.3.2) ------------------------------------------
            ops = __import__(PKG + ".operators", fromlist=["x"])

            def vhash(label):
                obs = bo.result_objects(qa_scene, label)
                if not obs:
                    return None, 0
                me = obs[0].data
                co = np.zeros(len(me.vertices) * 3)
                me.vertices.foreach_get("co", co)
                return (len(me.vertices), round(float(co.sum()), 4)), len(obs)

            st.example = "tree.es"
            bpy.ops.ruleforge.load_example()
            st.seed = 11
            bpy.ops.ruleforge.build(seed=11)
            h0, _n = vhash("tree")
            seeds, hashes, counts = [11], [h0], []
            for _i in range(2):
                r = bpy.ops.ruleforge.build(variation=True)
                h, n = vhash("tree")
                seeds.append(st.seed)
                hashes.append(h)
                counts.append(n)
            check("Variation: new seed each time, shown in the panel",
                  len(set(seeds)) == 3 and r == {"FINISHED"}, str(seeds))
            check("Variation: the result changes and replaces the previous "
                  "one", len(set(hashes)) == 3 and counts == [1, 1],
                  "%d different results, objects %s" % (len(set(hashes)),
                                                        counts))
            bpy.ops.ruleforge.build(seed=seeds[-1])
            check("Variation: Build with the shown seed gives the same "
                  "result", vhash("tree")[0] == hashes[-1])
            r = bpy.ops.ruleforge.random_seed()
            check("dice still only change the seed (no build)",
                  r == {"FINISHED"} and vhash("tree")[0] == hashes[-1])
            fixed = bpy.data.texts.new("qa_fixed.es")
            fixed.from_string("set seed 5\n60 * { x 1 } r\nrule r { box }\n"
                              "rule r { sphere }\n")
            st.text = fixed
            bpy.ops.ruleforge.build(seed=st.seed)
            v_before = vhash("qa_fixed")[0]
            seed_before = st.seed
            obs_before = [o.as_pointer() for o in
                          bo.result_objects(qa_scene, "qa_fixed")]
            r = bpy.ops.ruleforge.build(variation=True)
            check("Variation with 'set seed' in the script: warning, nothing "
                  "changed", r == {"CANCELLED"} and st.seed == seed_before
                  and vhash("qa_fixed")[0] == v_before and obs_before ==
                  [o.as_pointer() for o in
                   bo.result_objects(qa_scene, "qa_fixed")], str(r))
            _s, msg = ops.variation_seed(parse("set seed 5\nbox"), 1)
            check("Variation message names the seed of the script",
                  _s is None and "set seed 5" in msg, msg)
            it_msg = i18n._IT.get("The seed is fixed by the script "
                                  "(set seed %d)", "")
            check("Variation message in Italian", it_msg.startswith(
                "Il seme è fissato dallo script"), it_msg)
            s2, msg2 = ops.variation_seed(
                parse("set seed initial\n{ color random } box"), 1)
            check("'set seed initial' does not fix the seed",
                  s2 is not None and s2 != 1 and msg2 is None)
            s3, msg3 = ops.variation_seed(parse("box"), 1)
            check("Variation on a script without random parts: warning",
                  s3 is None and "random" in msg3, str(msg3))
            empty = bpy.data.texts.new("qa_empty.es")
            empty.from_string("r\nrule r { }\n")
            st.text = empty
            seed_before = st.seed
            r = bpy.ops.ruleforge.build(variation=True)
            check("Variation without a result gives the seed back",
                  r == {"CANCELLED"} and st.seed == seed_before,
                  "%s -> %s" % (seed_before, st.seed))
            from types import SimpleNamespace as _NS
            d_var = ops.RULEFORGE_OT_build.description(bpy.context,
                                                       _NS(variation=True))
            d_bld = ops.RULEFORGE_OT_build.description(bpy.context,
                                                       _NS(variation=False))
            d_hlp = ops.RULEFORGE_OT_help.description(bpy.context, _NS())
            check("tooltips of Build, Variation and '?' are different",
                  len({d_var, d_bld, d_hlp}) == 3 and "seed" in d_var and
                  ("reference" in d_hlp or "Rule Forge page" in d_hlp),
                  d_hlp[:50])
            st.text = None
            st.source_type = "FILE"
            st.filepath = os.path.join(tmp, "missing_one.es")
            try:
                r = bpy.ops.ruleforge.build(variation=True)
            except RuntimeError:          # error reports raise in bpy.ops
                r = {"CANCELLED"}
            err_l = st.last_error.lower()
            check("Variation with a broken source: error as Build",
                  r == {"CANCELLED"} and ("not found" in err_l or
                                          "non trovato" in err_l),
                  st.last_error)
            st.source_type = "TEXT"
            # -- help "?" ------------------------------------------------------
            links = __import__(PKG + ".rf_links", fromlist=["x"])
            opened = []
            real_open = ops._open_url
            ops._open_url = opened.append
            old_docs = links.DOCS_URL
            try:
                links.DOCS_URL = ""
                r1 = bpy.ops.ruleforge.help()
                links.DOCS_URL = "https://github.com/Drakan1955/rule-forge"
                r2 = bpy.ops.ruleforge.help()
            finally:
                links.DOCS_URL = old_docs
                ops._open_url = real_open
            check("help '?': EisenScript reference while DOCS_URL is empty, "
                  "the project page once it is set (1.0.0: set, %s)"
                  % old_docs,
                  r1 == r2 == {"FINISHED"} and opened == [
                      links.REFERENCE_URL,
                      "https://github.com/Drakan1955/rule-forge"],
                  str(opened))
            check("help '?' is in the panel title",
                  "ruleforge.help" in open(os.path.join(ADDON_DIR, "ui.py"),
                                           encoding="utf-8").read())
            # -- source File, Edit with unsaved corrections ------------------
            es_path = os.path.join(tmp, "qa_file.es")
            with open(es_path, "w", encoding="utf-8") as f:
                f.write("5 * { x 1.5 } box\n")
            st.source_type = "FILE"
            st.filepath = es_path
            bpy.ops.ruleforge.build(seed=1)
            n_file = sum(len(o.data.polygons) for o in
                         bo.result_objects(qa_scene, "qa_file")) // 6
            try:
                bpy.ops.ruleforge.edit_file()
            except RuntimeError:
                pass                      # no window here: warning only
            ftext = next((t for t in bpy.data.texts if t.filepath and
                          os.path.samefile(bpy.path.abspath(t.filepath),
                                           es_path)), None)
            if ftext is not None:
                ftext.from_string("8 * { x 1.5 } box\n")   # not saved
            bpy.ops.ruleforge.build(seed=1)
            n_edit = sum(len(o.data.polygons) for o in
                         bo.result_objects(qa_scene, "qa_file")) // 6
            check("source File: built from the file", n_file == 5,
                  "%d boxes" % n_file)
            check("Edit: source stays File, unsaved corrections are used",
                  ftext is not None and st.source_type == "FILE"
                  and n_edit == 8, "%d boxes" % n_edit)
            if win and not bpy.app.background:
                shown = [a for w in wm.windows for a in w.screen.areas
                         if a.type == "TEXT_EDITOR"
                         and a.spaces.active.text == ftext]
                check("Edit: the text is shown in a Text Editor",
                      bool(shown), "%d editors" % len(shown))
            else:
                skip("Edit: the text is shown in a Text Editor",
                     "no windows in background mode")
            # -- save .es --------------------------------------------------
            out_es = os.path.join(tmp, "saved.es")
            bpy.ops.ruleforge.save_script(filepath=out_es)
            check("Save .es writes the script and remembers the folder",
                  os.path.isfile(out_es) and open(out_es).read().startswith(
                      "8 * { x 1.5 }") and os.path.samefile(
                      bpy.path.abspath(st.export_dir), tmp))
            # -- Save .es writes what Structure Synth accepts ---------------
            mixed = bpy.data.texts.new("qa_mixed.es")
            mixed.from_string("3 * { x 1 } { y 1 } box\n{ s 2 } cylinder\n")
            st.source_type = "TEXT"
            st.text = mixed
            bpy.ops.ruleforge.build(seed=1)
            warned = "Structure Synth" in st.last_warnings
            out_mixed = os.path.join(tmp, "mixed.es")
            bpy.ops.ruleforge.save_script(filepath=out_mixed)
            from core import es_strict
            saved = open(out_mixed).read() if os.path.isfile(out_mixed) \
                else ""
            issue_kinds = [k for _l, k, _d in es_strict.check(saved)] \
                if saved else ["?"]
            check("non-Structure-Synth forms are warned when building",
                  warned, st.last_warnings[:80])
            check("Save .es: blocks rewritten as '1 * { }', cylinder left "
                  "and reported", "1 * { y 1 }" in saved and
                  issue_kinds == ["primitive"], repr(saved[:40]))
            st.source_type = "FILE"
            # -- colour pool image (relative to the .es file) -----------------
            img = bpy.data.images.new("qa_pool", 2, 1)
            img.pixels = [1, 0, 0, 1, 0, 0, 1, 1]
            img.filepath_raw = os.path.join(tmp, "pool.png")
            img.file_format = "PNG"
            img.save()
            bpy.data.images.remove(img)
            with open(es_path, "w", encoding="utf-8") as f:
                f.write("set colorpool image:pool.png\n"
                        "200 * { x 1.5 color random } box\n")
            if ftext is not None:
                bpy.data.texts.remove(ftext)
            bpy.ops.ruleforge.build(seed=1)
            ob = bo.result_objects(qa_scene, "qa_file")
            cols = set()
            if ob:
                c = np.zeros(len(ob[0].data.vertices) * 4)
                ob[0].data.color_attributes["Col"].data.foreach_get(
                    "color_srgb", c)
                cols = {tuple(np.round(x[:3], 2)) for x in c.reshape(-1, 4)}
            check("colorpool image: file next to the .es is used",
                  cols == {(1.0, 0.0, 0.0), (0.0, 0.0, 1.0)}, str(cols))
            check("colorpool image: the image is not left in the file",
                  "pool.png" not in bpy.data.images)
            # -- primitives: tags, lines and points, background ----------------
            st.source_type = "TEXT"
            txt = bpy.data.texts.new("qa_script.es")
            txt.from_string(open(os.path.join(ADDON_DIR, "examples",
                                              "primitives.es")).read())
            st.text = txt
            res = bpy.ops.ruleforge.build(seed=1)
            made = {o.name: o for o in bo.result_objects(qa_scene,
                                                         "qa_script")}
            check("primitives: 3 objects (solids, lines, points)",
                  res == {"FINISHED"} and len(made) == 3, str(sorted(made)))
            solid = made.get("qa_script")
            if solid is not None:
                check("material slots for tags (Rule Forge + base, red, "
                      "glass)", len(solid.data.materials) == 4,
                      str([m.name for m in solid.data.materials]))
                check("object rotated Y-up", abs(solid.rotation_euler[0]
                                                - 1.5707963) < 1e-5)
            dg = bpy.context.evaluated_depsgraph_get()
            for name, what in (("qa_script lines", "lines -> tubes"),
                               ("qa_script points", "points -> spheres")):
                ob = made.get(name)
                ok, detail = False, "missing"
                if ob is not None:
                    ev = ob.evaluated_get(dg)
                    me = ev.to_mesh()
                    nf = len(me.polygons)
                    has_col = "Col" in me.attributes
                    mats = [m.name for m in me.materials if m]
                    span = 0.0
                    if what.startswith("points") and len(me.vertices):
                        co = np.zeros(len(me.vertices) * 3)
                        me.vertices.foreach_get("co", co)
                        span = float(np.ptp(co.reshape(-1, 3)[:, 0]))
                    ev.to_mesh_clear()
                    ok = nf > 0 and has_col and "Rule Forge" in mats
                    if what.startswith("points"):
                        ok &= abs(span - 2 * st.point_radius) < 0.01
                    detail = "%d faces, colour=%s, materials=%s" % (
                        nf, has_col, mats)
                check("solid lines: " + what, ok, detail)
            check("script background remembered for Render look",
                  st.has_background and np.allclose(
                      list(st.last_background), [0x30 / 255.0] * 3,
                      atol=1e-3))
            # -- render look on/off ------------------------------------------------
            w0 = bpy.data.worlds.new("QA user world")
            qa_scene.world = w0
            st.render_look = True
            on_ok = (qa_scene.world is not None
                     and qa_scene.world.name == "Rule Forge World"
                     and "Rule Forge Look" in bpy.data.collections
                     and any(o.type == "LIGHT" for o in
                             bpy.data.collections["Rule Forge Look"].objects))
            from core.es_colors import srgb_to_linear
            bg_ok = np.allclose(list(qa_scene.world.color),
                                srgb_to_linear([0x30 / 255.0] * 3), atol=1e-4)
            st.render_look = False
            off_ok = (qa_scene.world == w0
                      and "Rule Forge Look" not in bpy.data.collections
                      and "Rule Forge World" not in bpy.data.worlds)
            check("Render look on: own World with the script background "
                  "and a sun", on_ok and bg_ok)
            check("Render look off: user's World back, nothing left", off_ok)
            # -- sphere instances ---------------------------------------------------
            st.sphere_instances = True
            st.instance_threshold = 1000
            sph = bpy.data.texts.new("qa_spheres.es")
            sph.from_string("40 * { x 1.2 } 40 * { y 1.2 hue 5 } { s 0.9 } "
                            "sphere\n{ y -3 } box")
            st.text = sph
            bpy.ops.ruleforge.build(seed=1)
            objs = {o.name: o for o in bo.result_objects(qa_scene,
                                                         "qa_spheres")}
            inst = objs.get("qa_spheres spheres")
            n_inst = 0
            if inst is not None:
                dg = bpy.context.evaluated_depsgraph_get()
                n_inst = sum(1 for d in dg.object_instances
                             if d.is_instance and d.parent
                             and d.parent.original == inst)
            check("sphere instances above the threshold (1,600 spheres)",
                  inst is not None and n_inst == 1600
                  and inst.data.materials[0].name == "Rule Forge Instances"
                  and len(objs.get("qa_spheres").data.polygons) == 6,
                  "%d instances, objects %s" % (n_inst, sorted(objs)))
            st.instance_threshold = 5000
            bpy.ops.ruleforge.build(seed=1)
            objs = bo.result_objects(qa_scene, "qa_spheres")
            check("below the threshold the spheres stay mesh",
                  len(objs) == 1 and len(objs[0].data.polygons) ==
                  6 + 1600 * 128)
            st.sphere_instances = False
            # -- script camera --------------------------------------------------
            nau = bpy.data.texts.new("qa_nautilus.es")
            nau.from_string(open(os.path.join(ADDON_DIR, "examples",
                                              "nautilus.es"),
                                 encoding="utf-8").read())
            st.text = nau
            st.script_camera = True
            bpy.context.scene.cursor.location = (0, 0, 0)
            bpy.ops.ruleforge.build(seed=1)
            cam = bpy.data.objects.get("Rule Forge Camera")
            want = (0.0, -20.0 / 0.3, 0.0)      # script (0,0,66.7), Y-up
            check("script camera: vertical view 22 degrees",
                  cam is not None and cam.data.sensor_fit == "VERTICAL" and
                  abs(math.degrees(cam.data.angle_y) - 22.0) < 1e-3)
            check("script camera placed",
                  cam is not None and np.allclose(
                      tuple(cam.matrix_world.translation), want, atol=1e-3),
                  str(None if cam is None else
                      tuple(round(v, 2) for v in cam.matrix_world.translation)))
            st.script_camera = False
            # -- export -------------------------------------------------------------
            for fmt, ext, magic in (("OBJ", ".obj", b"#"),
                                    ("GLB", ".glb", b"glTF"),
                                    ("BLEND", ".blend", None)):
                path = os.path.join(tmp, "qa_export" + ext)
                ok, detail = False, ""
                try:
                    r = bpy.ops.ruleforge.export(format=fmt, filepath=path)
                    ok = r == {"FINISHED"} and os.path.getsize(path) > 1000
                    if ok and magic:
                        with open(path, "rb") as fh:
                            ok = fh.read(len(magic)) == magic
                    if ok and fmt == "BLEND":
                        with bpy.data.libraries.load(path) as (src, _dst):
                            ok = "qa_nautilus" in src.objects
                    detail = "%d bytes" % os.path.getsize(path)
                except Exception as exc:
                    detail = "%s: %s" % (type(exc).__name__, exc)
                check("export %s" % fmt, ok, detail)
            # -- frame -------------------------------------------------------------
            if win and not bpy.app.background:
                check("Frame: the result is framed",
                      bpy.ops.ruleforge.frame() == {"FINISHED"})
            else:
                skip("Frame: the result is framed",
                     "no 3D Viewport in background mode")
            # -- error, in Italian -----------------------------------------------
            bad = bpy.data.texts.new("qa_bad.es")
            bad.from_string("box\n\n{ x 1 } zz\n")
            langs = [e.identifier for e in type(prefs).bl_rna.properties[
                "language"].enum_items]
            italian = "it_IT" in langs
            if italian:
                prefs.language = "it_IT"
                prefs.use_translate_reports = True
            msg = ""
            try:
                res = bpy.ops.ruleforge.build(source=bad.name)
            except RuntimeError as err:   # ERROR reports raise from Python
                res, msg = {"CANCELLED"}, str(err)
            check("error reported with its line, cursor moved",
                  res == {"CANCELLED"} and bad.current_line_index == 2
                  and st.last_error_line == 3
                  and ("Riga 3" in msg if italian else "Line 3" in msg),
                  "%r" % msg.strip())
            if italian:
                check("error message in Italian",
                      "non è definita" in msg and "Riga 3" in msg)
            else:
                skip("error message in Italian",
                     "this Blender build has no translations")
            prefs.language = old_lang
            prefs.use_translate_reports = old_reports
            mod.unregister()
            mod = None
            check("unregister()", True)
    except Exception as exc:
        traceback.print_exc()
        check("add-on in Blender", False, "%s: %s" % (type(exc).__name__, exc))
    finally:
        prefs.language = old_lang
        prefs.use_translate_reports = old_reports
        if mod is not None:
            try:
                mod.unregister()
            except Exception:
                pass
        for w in list(wm.windows):
            if w.as_pointer() not in windows_before:
                try:
                    with bpy.context.temp_override(window=w):
                        bpy.ops.wm.window_close()
                except Exception:
                    pass
        if win and old_scene is not None:
            win.scene = old_scene
        for sh, ctype in shadings:
            try:
                sh.color_type = ctype
            except Exception:
                pass
        shutil.rmtree(tmp, ignore_errors=True)
        # leave the open file as it was: remove what the test created
        for c in kinds:
            coll = getattr(bpy.data, c)
            for key in set(coll.keys()) - before[c]:
                try:
                    coll.remove(coll[key])
                except Exception:
                    pass


# ---------------------------------------------------------------------------
# 7. 1.0.0 checks
# ---------------------------------------------------------------------------
def _longest_step(src, **kw):
    it = Interpreter(parse(src), **kw)
    t = time.perf_counter()
    last = t
    longest = 0.0
    for _ in it.run_iter():
        now = time.perf_counter()
        longest = max(longest, now - last)
        last = now
    longest = max(longest, time.perf_counter() - last)
    return it, longest, time.perf_counter() - t


def test_v100():
    section("7. 1.0.0: robustness")
    import warnings as _w
    ref = Interpreter(parse("3 * { x 1 } box\n")).run()
    for name, src in (("byte order mark", "﻿3 * { x 1 } box\n"),
                      ("no-break space", "3 * { x 1 } box\n"),
                      ("thin space, zero-width space",
                       "3 * { x 1​ } box\n")):
        try:
            r = Interpreter(parse(src)).run()
            ok = np.array_equal(r.prims["box"]["matrix"],
                                ref.prims["box"]["matrix"])
            check("special characters read as spaces: " + name, ok)
        except EisenScriptError as err:
            check("special characters read as spaces: " + name, False,
                  str(err))
    cases = [
        ("transformation outside a block", "box\nrule r { x 1 box r }\nr",
         2, "is a transformation"),
        ("primitive inside a block", "box\n{ x 1 box\n", 2,
         "is not closed before it"),
        ("decimal comma", "{ x 1,5 } box", 1, "1.5"),
        ("number out of range (count)", "\n1e400 * { x 1 } box", 2,
         "out of range"),
        ("number out of range (set)", "set maxdepth 1e999\nbox", 1,
         "out of range"),
        ("number out of range (expression)", "{ x 1e300*1e300 } box", 1,
         "out of range"),
        ("accented letter in a name", "box\n{ x 1 } cittá", 2,
         "letters a-z"),
        ("file not in UTF-8", "{ x 1 } b�x", 1, "UTF-8"),
        ("invisible control character", "box\n\x07box", 2, "U+0007"),
    ]
    for name, src, line, part in cases:
        try:
            parse(src)
            check("message: " + name, False, "no error")
        except EisenScriptError as err:
            check("message: " + name, err.line == line and part in str(err),
                  str(err))
    # #define that grows without limit
    bomb = ["#define a0 x"] + ["#define a%d a%d a%d" % (i, i - 1, i - 1)
                               for i in range(1, 40)] + ["{ s a39 } box"]
    t = time.perf_counter()
    try:
        parse("\n".join(bomb))
        check("#define growth stopped", False, "no error")
    except EisenScriptError as err:
        check("#define growth stopped with a clear error",
              "too long" in str(err) and time.perf_counter() - t < 5,
              "%s (%.2f s)" % (err, time.perf_counter() - t))
    # huge weights
    with _w.catch_warnings():
        _w.simplefilter("error")
        try:
            r = run_script("rule r w 1e308 { box } rule r w 1e308 { sphere }"
                           "\n200 * { x 1 } r", seed=3)
            n = r.count("box")
            check("huge weights (sum overflows): same chances", 60 < n < 140,
                  "%d boxes of 200" % n)
        except Exception as exc:
            check("huge weights (sum overflows): same chances", False,
                  repr(exc))
    # endless chain of substitutions, also with batches > STEP_STATES
    src = ("300 * { x 1 } 300 * { y 1 } a\nrule a md 0 > b { box }\n"
           "rule b md 0 > a { sphere }\n")
    it, longest, total = _longest_step(src)
    r = it.result
    check("endless 'md >' chain (90,000 branches) stopped quickly",
          total < 5 and r.objects == 0 and any(
              "90000 branches" in w[1] for w in r.warnings),
          "%.2f s, %s" % (total, [w[1] for w in r.warnings]))
    # a long finite chain is not cut: a md 0 > b, b md 2 > a
    r = run_script("rule a md 0 > b { box }\nrule b md 2 > a { { x 1 } b "
                   "sphere }\nset maxdepth 12\na\n")
    check("finite 'md >' chain through an 'md 0' rule kept",
          r.count("sphere") > 0 and not any("Endless" in w[1]
                                            for w in r.warnings),
          "%d objects" % r.objects)
    # long single pieces of work give control back (modal build, Esc)
    for name, src, limit in (
            ("1,000,000 repetitions", "1000000 * { x 1 } box\n", 0.6),
            ("50,000 top-level calls",
             "\n".join("{ x %d y %d } box" % (i % 100, i // 100)
                       for i in range(50000)), 0.3)):
        if QUICK and name.startswith("1,000,000"):
            continue
        it, longest, total = _longest_step(src)
        check("longest step between two yields: " + name,
              longest < limit, "%.3f s of %.2f s" % (longest, total))
    # open branches of one generation are bounded
    src = ("set maxdepth 6\nr\nrule r { 1500 * { x 1 } q }\nrule q { " +
           " ".join("1000 * { y %d } p" % i for i in range(8)) +
           " box }\nrule p { box }\n")
    it, longest, total = _longest_step(src)
    r = it.result
    check("open branches bounded (8 x 1.5 million asked)",
          r.stop_reason == "pending" and r.objects == 1500 and
          it._pending_count <= it.max_pending + 1_500_000 and total < 5,
          "%s, %d objects, %d branches kept, %.2f s" % (
              r.stop_reason, r.objects, it._pending_count, total))
    # memory estimate
    r = run_script("100 * { x 1 } 100 * { y 1 } 10 * { z 1 } sphere")
    est = es_geometry.mesh_bytes(r, 16, 8, 16)
    check("memory estimate: 100,000 spheres about 2.3 GB (1.7 measured)",
          1.8 < est / 1024 ** 3 < 2.6, "%.2f GB" % (est / 1024 ** 3))


def test_v100_bpy():
    section("7b. 1.0.0 in Blender: translation context, memory guard")
    import bpy
    qa_scene = bpy.data.scenes.new("QA_RuleForge_100")
    mod = __import__(PKG)
    try:
        with bpy.context.temp_override(scene=qa_scene,
                                       view_layer=qa_scene.view_layers[0]):
            mod.register()
            i18n = __import__(PKG + ".rf_i18n", fromlist=["x"])
            props = __import__(PKG + ".properties", fromlist=["x"])
            ops = __import__(PKG + ".operators", fromlist=["x"])
            ui = __import__(PKG + ".ui", fromlist=["x"])
            bo = __import__(PKG + ".blender_output", fromlist=["x"])
            geo = __import__(PKG + ".core.es_geometry", fromlist=["x"])
            ctx = i18n.CTX
            bad = []
            for cls in props.classes + ops.classes:
                for p, _name in i18n._named_props(cls):
                    if p.translation_context != ctx:
                        bad.append(cls.__name__ + "." + p.identifier)
            for cls in ops.classes:
                if cls.bl_rna.translation_context != ctx:
                    bad.append(cls.__name__)
            if ui.RULEFORGE_PT_main.bl_translation_context != ctx:
                bad.append("panel")
            check("Build has cancel(): Blender can end it cleanly (window "
                  "closed, another file opened)",
                  callable(getattr(ops.RULEFORGE_OT_build, "cancel", None)))
            check("labels use the add-on's own translation context '%s'"
                  % ctx, not bad, ", ".join(bad))
            labels = i18n.label_strings()
            tr = i18n.translations(labels)["it_IT"]
            in_default = sorted(k for (c, k) in tr if c == "*" and k in labels)
            check("no label in Blender's default context (does not change "
                  "Blender's own words)", not in_default,
                  ", ".join(in_default))
            missing = sorted(l for l in labels if (ctx, l) not in tr and
                             l not in ("Rule Forge", "OBJ", "glTF (.glb)",
                                       ".blend", "Sierpinski"))
            check("every label has an Italian text in the context",
                  not missing, ", ".join(missing))
            for msg in (bo.too_large_text(3 * 1024 ** 3),
                        "The spheres were made as instances: as a mesh they "
                        "would need about 9.5 GB of memory"):
                it_msg = i18n.translate_message_it(msg)
                check("Italian message: " + msg[:40] + "...",
                      it_msg != msg, it_msg[:70])
            st = qa_scene.rule_forge
            # memory guard (limit lowered for the test)
            old = geo.MAX_MESH_BYTES
            try:
                geo.MAX_MESH_BYTES = 50 * 1024 ** 2
                t = bpy.data.texts.new("qa_big_boxes.es")
                t.from_string("200 * { x 1 } 200 * { y 1 } box\n")
                st.source_type = "TEXT"
                st.text = t
                try:
                    r = bpy.ops.ruleforge.build(seed=0)
                except RuntimeError as exc:
                    r = {"CANCELLED"}
                check("memory guard: too large a mesh is refused",
                      r == {"CANCELLED"} and "too large" in st.last_error and
                      not bo.result_objects(qa_scene, "qa_big_boxes"),
                      st.last_error[:90])
                t2 = bpy.data.texts.new("qa_big_spheres.es")
                t2.from_string("40 * { x 1 } 40 * { y 1 } 10 * { z 1 } "
                               "sphere\n{ y -2 } box\n")
                st.text = t2
                r = bpy.ops.ruleforge.build(seed=0)
                obs = bo.result_objects(qa_scene, "qa_big_spheres")
                check("memory guard: spheres made as instances instead",
                      r == {"FINISHED"} and any(o.name.endswith(" spheres")
                                                for o in obs) and
                      "instances" in st.last_warnings,
                      "%s, %s" % ([o.name for o in obs],
                                  st.last_warnings[:80]))
            finally:
                geo.MAX_MESH_BYTES = old
            t3 = bpy.data.texts.new("qa_huge_text.es")
            t3.from_string("box\n" + ("// " + "x" * 997 + "\n") *
                           (ops.MAX_FILE_BYTES // 1000 + 1))
            st.text = t3
            try:
                r = bpy.ops.ruleforge.build(seed=0)
            except RuntimeError:
                r = {"CANCELLED"}
            check("a text longer than 5 MB is refused",
                  r == {"CANCELLED"} and "too large" in st.last_error,
                  st.last_error)
    finally:
        try:
            mod.unregister()
        except Exception:
            pass
        bpy.data.scenes.remove(qa_scene)


# ---------------------------------------------------------------------------
def main():
    REPORT["env"] = {"python": sys.version.split()[0],
                     "numpy": np.__version__, "addon": ADDON_DIR,
                     "bpy": None}
    if HAS_BPY:
        import bpy
        REPORT["env"]["bpy"] = bpy.app.version_string
    print("Rule Forge QA - Python %s, numpy %s, Blender %s" % (
        REPORT["env"]["python"], REPORT["env"]["numpy"],
        REPORT["env"]["bpy"] or "not available"))
    test_pure_import()
    test_errors()
    sources = [src for n, src in cases()
               if len(src) < 3000 and not n.startswith("user ")][:8]
    test_fuzz(sources)
    test_semantics()
    test_cases()
    test_compat()
    test_v100()
    if HAS_BPY:
        test_addon()
        test_v100_bpy()
    section("summary")
    n = len(REPORT["checks"]) + len(REPORT["cases"])
    n_skip = sum(1 for c in REPORT["checks"] if c["ok"] is None)
    if n_skip:
        print("  %d skipped (not testable in this Blender)" % n_skip)
    print("  %d checks, %d failed%s" % (n, len(FAILS),
                                         (": " + ", ".join(FAILS)) if FAILS
                                         else ""))
    REPORT["failed"] = FAILS
    if JSON_OUT:
        with open(JSON_OUT, "w") as f:
            json.dump(REPORT, f, indent=1, default=str)
    return 1 if FAILS else 0


if __name__ == "__main__":
    code = main()
    if not HAS_BPY or not hasattr(sys, "_called_from_blender"):
        sys.exit(code)
