# SPDX-License-Identifier: GPL-3.0-or-later
"""EisenScript parser (pure Python + numpy, no bpy).

Independent implementation written from the language description only.

Pipeline: strip comments -> #define preprocessor -> tokenizer -> parser.
Every error is raised as EisenScriptError with the line (and column) where it
was found; the parser never lets a Python exception of another kind escape for
malformed input (see parse()).

Choices where the description is silent or ambiguous (documented here and in
the manual):
- Keywords, transformation names and primitive names are case-insensitive
  (the 2010 reference writes 'box', the Debian manual 'Box'); rule names are
  case-sensitive.
- A primitive name cannot be used as a rule name ('rule box' is an error).
- 'dot' is accepted as a synonym of 'point'.
- Several blocks may precede a call: '{ s 0.5 } 3 * { x 1 } box'. A plain
  block counts as '1 * { ... }'. Repetitions nest, outermost first.
- Inside a rule body only 'set seed N' and 'set seed initial' are actions;
  other 'set' commands in a rule body are ignored with a warning.
- Unknown 'set' commands at top level are kept (for camera/raytracer data)
  and reported as warnings, never as errors: scripts written for the original
  program keep working. Camera settings (translation, rotation, pivot, scale,
  perspective-angle) are also read as numbers into settings['camera'].
- 'set colorpool image:NAME' takes the rest of the line as the file name (it
  may contain spaces or backslashes); the add-on resolves and loads it.
"""
import math
import re

from . import es_math
from .es_colors import parse_color, rgb_to_hsv


class EisenScriptError(Exception):
    """A user-facing error with its position in the script."""

    def __init__(self, message, line=0, col=0):
        super().__init__(message)
        self.message = message
        self.line = line
        self.col = col

    def __str__(self):
        if self.line:
            return "Line %d: %s" % (self.line, self.message)
        return self.message


PRIMITIVES = {
    "box": "box", "grid": "grid", "sphere": "sphere", "line": "line",
    "point": "point", "dot": "point", "triangle": "triangle",
    "cylinder": "cylinder", "tube": "tube", "mesh": "mesh",
    "cylindermesh": "mesh", "template": "template",
}
# Primitive names Structure Synth itself accepts; the others are Rule Forge
# extensions (reported as warnings, and by the strict check).
SS_PRIMITIVES = {"box", "sphere", "dot", "grid", "line", "mesh", "triangle",
                 "template"}

KNOWN_SETS = {"maxdepth", "maxobjects", "minsize", "maxsize", "seed",
              "background", "colorpool", "color", "translation", "rotation",
              "pivot", "scale", "perspective-angle", "syncrandom"}

# Camera settings saved by the original program in front of a script:
# name -> how many numbers
CAMERA_SETS = {"translation": 3, "rotation": 9, "pivot": 3, "scale": 1,
               "perspective-angle": 1}
_NUM_RE = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")

# Limits that keep a hostile or mistyped script from exhausting memory while
# parsing (the interpreter has its own run-time limits).
MAX_REPEAT = 1_000_000
# Longest text after '#define' substitution (a define used inside defines
# can make the text grow very fast)
MAX_TEXT = 20_000_000

# Characters that editors and web pages put in place of a plain space, or
# add invisibly (byte order mark, zero-width spaces): read as space / nothing
_SPACE_CHARS = dict.fromkeys(
    [0x00A0, 0x1680, 0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005,
     0x2006, 0x2007, 0x2008, 0x2009, 0x200A, 0x202F, 0x205F, 0x3000,
     0x2028, 0x2029, 0x0085], " ")
_SPACE_CHARS.update(dict.fromkeys([0xFEFF, 0x200B, 0x200C, 0x200D,
                                   0x2060], None))

# Words of a transformation block (used for clearer error messages)
TRANSFORM_WORDS = {"x", "y", "z", "rx", "ry", "rz", "s", "m", "fx", "fy",
                   "fz", "h", "hue", "sat", "b", "brightness", "a", "alpha",
                   "color", "blend"}


def clean_text(text):
    """Line ends as '\\n'; no-break and other special spaces as plain
    spaces; byte order mark and zero-width characters removed."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.translate(_SPACE_CHARS)


# --------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------
class Transform:
    """A precompiled { ... } block: one 4x4 matrix and a list of colour ops."""
    __slots__ = ("matrix", "color_ops", "is_identity", "brace")

    def __init__(self, matrix, color_ops, brace=None):
        self.matrix = matrix
        self.color_ops = tuple(color_ops)
        # (line, k): the block opens at the k-th '{' of that line (used to
        # rewrite the script for Structure Synth)
        self.brace = brace
        self.is_identity = (not self.color_ops
                            and bool((matrix == es_math.identity()).all()))


class Action:
    """A call: zero or more repeated blocks, then a rule or a primitive."""
    __slots__ = ("loops", "target", "is_primitive", "tag", "triangle", "line",
                 "forms", "written")

    def __init__(self, loops, target, is_primitive, tag, triangle, line,
                 forms=(), written=""):
        self.loops = loops            # list of (count, Transform)
        self.target = target          # rule name or canonical primitive name
        self.is_primitive = is_primitive
        self.tag = tag                # material tag ('' if none)
        self.triangle = triangle      # 3x3 local points for 'triangle'
        self.line = line
        self.forms = tuple(forms)     # 'loop' (N * {..}) or 'plain' ({..})
        self.written = written        # primitive name as written (lower)


class SeedAction:
    """'set seed N' / 'set seed initial' inside a rule body."""
    __slots__ = ("value", "line")

    def __init__(self, value, line):
        self.value = value            # int, or None for 'initial'
        self.line = line


class RuleDef:
    __slots__ = ("name", "weight", "maxdepth", "retire_to", "body", "line")

    def __init__(self, name, line):
        self.name = name
        self.weight = 1.0
        self.maxdepth = None
        self.retire_to = None
        self.body = []
        self.line = line


class Script:
    """Result of parsing."""

    def __init__(self):
        self.rules = {}           # name -> [RuleDef, ...]
        self.start = []           # top-level actions (and seed actions)
        self.settings = {}        # interpreted top-level settings
        self.extra_settings = []  # (name, raw text, line): camera, raytracer...
        self.defines = {}         # name -> value text (after overrides)
        self.sliders = []         # (name, kind, min, max, default text, line)
        self.warnings = []        # (line, message)
        self.image_pools = {}     # line -> image file name (colorpool image:)

    def warn(self, line, message):
        self.warnings.append((line, message))


# --------------------------------------------------------------------------
# Comments and preprocessor
# --------------------------------------------------------------------------
def strip_comments(text):
    """Replace // and /* */ comments by spaces, keeping every newline."""
    out = []
    i = 0
    n = len(text)
    line = 1
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            j = text.find("\n", i)
            if j < 0:
                j = n
            out.append(" " * (j - i))
            i = j
        elif c == "/" and i + 1 < n and text[i + 1] == "*":
            j = text.find("*/", i + 2)
            if j < 0:
                raise EisenScriptError("Comment '/*' is never closed", line)
            chunk = text[i:j + 2]
            line += chunk.count("\n")
            out.append("".join("\n" if ch == "\n" else " " for ch in chunk))
            i = j + 2
        else:
            if c == "\n":
                line += 1
            out.append(c)
            i += 1
    return "".join(out)


_DEFINE_RE = re.compile(r"^\s*#define\s+([A-Za-z_][A-Za-z0-9_]*)\s*(.*?)\s*$")
_IMAGE_POOL_RE = re.compile(
    r"^(\s*set\s+colorpool\s+)image\s*:\s*(.*?)\s*$", re.I)
IMAGE_TOKEN = "__image_pool__"
_SLIDER_RE = re.compile(
    r"\(\s*(float|int)\s*:\s*(-?[0-9.]+)\s*-\s*(-?[0-9.]+)\s*\)\s*$", re.I)


def preprocess(text, script, overrides=None):
    """Apply #define lines. Returns the text with define lines blanked."""
    overrides = overrides or {}
    lines = text.split("\n")
    defines = []          # (name, compiled regex, value) in order
    for idx, raw in enumerate(lines):
        lineno = idx + 1
        im = _IMAGE_POOL_RE.match(raw)
        if im:
            name = im.group(2).strip().strip('"').strip("'")
            if not name:
                raise EisenScriptError("'image:' needs the name of an image "
                                       "file", lineno)
            script.image_pools[lineno] = name
            lines[idx] = im.group(1) + IMAGE_TOKEN
            continue
        if raw.lstrip().lower().startswith("#javascript"):
            raise EisenScriptError(
                "This is a JavaScript file for the builder of Structure Synth "
                "(#javascript), not an EisenScript script: it cannot be "
                "built", lineno)
        if raw.lstrip().startswith("#"):
            stripped = raw.strip()
            if stripped.lower().startswith("#define"):
                m = _DEFINE_RE.match(raw)
                if not m:
                    raise EisenScriptError("Malformed #define", lineno)
                name, value = m.group(1), m.group(2)
                sm = _SLIDER_RE.search(value)
                if sm:
                    value = value[:sm.start()].strip()
                    try:
                        lo, hi = float(sm.group(2)), float(sm.group(3))
                    except ValueError:
                        raise EisenScriptError(
                            "Malformed slider range in #define", lineno)
                    script.sliders.append(
                        (name, sm.group(1).lower(), lo, hi, value, lineno))
                if name in overrides:
                    value = str(overrides[name])
                # Earlier defines may be used inside a later value.
                for _n, rx, v in defines:
                    value = rx.sub(v, value)
                if not value:
                    script.warn(lineno, "#define %s has no value" % name)
                if len(value) > MAX_TEXT:
                    raise EisenScriptError(
                        "#define %s is too long after substitution" % name,
                        lineno)
                script.defines[name] = value
                defines.append((name, re.compile(r"\b%s\b" % re.escape(name)),
                                value))
                # Longer names first so that 'ab' is not replaced inside 'abc'
                # (\b already protects most cases).
                defines.sort(key=lambda d: -len(d[0]))
                lines[idx] = ""
                continue
            first = stripped.split()[0]
            if parse_color(first) is None:
                raise EisenScriptError(
                    "Unknown preprocessor command '%s' (only #define is "
                    "known)" % first, lineno)
        if defines:
            s = raw
            for _n, rx, v in defines:
                s = rx.sub(v, s)
                if len(s) > MAX_TEXT:
                    raise EisenScriptError(
                        "The line is too long after #define substitution",
                        lineno)
            lines[idx] = s
    out = "\n".join(lines)
    if len(out) > MAX_TEXT:
        raise EisenScriptError("The script is too long after #define "
                               "substitution")
    return out


# --------------------------------------------------------------------------
# Tokenizer
# --------------------------------------------------------------------------
NUM, NAME, COLOR, SYM, EOF = "number", "name", "colour", "symbol", "end"

_TOKEN_RE = re.compile(r"""
    (?P<ws>[ \t\r\f\v]+)
  | (?P<nl>\n)
  | (?P<num>[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<color>\#[0-9A-Za-z]+)
  | (?P<name>[A-Za-z_](?:[A-Za-z0-9_]|[.\-](?=[A-Za-z]))*
             (?:::[A-Za-z0-9_](?:[A-Za-z0-9_]|[.\-](?=[A-Za-z]))*)*)
  | (?P<sym>[{}*>\[\];,:()])
""", re.X)


def _unexpected_char(ch):
    if ch == "\ufffd":
        return ("Unexpected character '\ufffd' (the file is probably not "
                "saved as UTF-8)")
    if not ch.isprintable() or ch.isspace():
        return "Unexpected invisible character U+%s" % ("%04X" % ord(ch))
    if ch.isalpha():
        return ("Unexpected character '%s' (names may use only the "
                "letters a-z, digits and _)" % ch)
    return "Unexpected character '%s'" % ch


def _check_finite(value, written, line, col):
    if not math.isfinite(value):
        raise EisenScriptError("Number out of range: '%s'" % written,
                               line, col)


class Token:
    __slots__ = ("kind", "text", "line", "col", "value")

    def __init__(self, kind, text, line, col, value=None):
        self.kind = kind
        self.text = text
        self.line = line
        self.col = col
        self.value = value

    def __repr__(self):
        return "Token(%s,%r,%d)" % (self.kind, self.text, self.line)


_EXPR_CHARS = set("0123456789.+-*/()eE")
_SIGNED_PAREN = re.compile(r"(?P<sparen>[+-]\()")
_PLAIN_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\Z")
_NUM_AT = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _scan_expression(text, pos):
    """End of the longest run that can be a number or an arithmetic
    expression written without spaces ('1/3', '360/30', '(1+2)*0.5')."""
    n = len(text)
    j = pos
    depth = 0
    while j < n and text[j] in _EXPR_CHARS:
        c = text[j]
        if c in "eE":
            prev = text[j - 1] if j > pos else ""
            nxt = text[j + 1] if j + 1 < n else ""
            if not ((prev.isdigit() or prev == ".")
                    and (nxt.isdigit() or nxt in "+-")):
                break
        elif c == "(":
            depth += 1
        elif c == ")":
            if depth == 0:
                break
            depth -= 1
        j += 1
    # '3*' before '{' is a repetition, not an expression
    while j > pos and text[j - 1] in "+-*/":
        j -= 1
    return j


def evaluate_expression(expr):
    """Value of + - * / ( ) expressions of numbers (own parser, no Python
    evaluation).
    Raises ValueError (malformed) or ZeroDivisionError."""
    pos = [0]

    def peek():
        return expr[pos[0]] if pos[0] < len(expr) else ""

    def number():
        m = _NUM_AT.match(expr, pos[0])
        if not m:
            raise ValueError(expr)
        pos[0] = m.end()
        return float(m.group())

    def factor():
        c = peek()
        if c in "+-":
            pos[0] += 1
            v = factor()
            return -v if c == "-" else v
        if c == "(":
            pos[0] += 1
            v = add()
            if peek() != ")":
                raise ValueError(expr)
            pos[0] += 1
            return v
        return number()

    def mul():
        v = factor()
        while peek() in ("*", "/") and peek():
            op = peek()
            pos[0] += 1
            w = factor()
            v = v * w if op == "*" else v / w
        return v

    def add():
        v = mul()
        while peek() in ("+", "-") and peek():
            op = peek()
            pos[0] += 1
            w = mul()
            v = v + w if op == "+" else v - w
        return v

    value = add()
    if pos[0] != len(expr):
        raise ValueError(expr)
    return value


def tokenize(text):
    tokens = []
    pos = 0
    line = 1
    line_start = 0
    n = len(text)
    while pos < n:
        m = _TOKEN_RE.match(text, pos)
        if text[pos] in "+-" and pos + 1 < n and text[pos + 1] == "(":
            m = _SIGNED_PAREN.match(text, pos)      # '-(1/3)'
        if not m:
            raise EisenScriptError(_unexpected_char(text[pos]), line,
                                   pos - line_start + 1)
        kind = m.lastgroup
        s = m.group()
        col = pos - line_start + 1
        if kind in ("num", "sparen") or (kind == "sym" and s == "("):
            end = _scan_expression(text, pos)
            expr = text[pos:end]
            stop = text[end] if end < n else ""
            after = text[end + 1] if end + 1 < n else ""
            if stop in "+-*/" and stop and (after.isalpha() or after == "_"):
                # '360/steps' where 'steps' is not a #define
                k = end + 1
                while k < n and (text[k].isalnum() or text[k] == "_"):
                    k += 1
                raise EisenScriptError(
                    "'%s' in an expression is not a number or a #define"
                    % text[end + 1:k], line, col)
            if stop == "/":
                k = end + 1
                while k < n and not text[k].isspace() and text[k] not in "{}":
                    k += 1
                raise EisenScriptError("Malformed expression '%s'"
                                       % text[pos:k], line, col)
            if expr and not _PLAIN_NUMBER.match(expr):
                try:
                    value = evaluate_expression(expr)
                except ZeroDivisionError:
                    raise EisenScriptError("Division by zero in '%s'" % expr,
                                           line, col)
                except ValueError:
                    raise EisenScriptError("Malformed expression '%s'" % expr,
                                           line, col)
                _check_finite(value, expr, line, col)
                tokens.append(Token(NUM, expr, line, col, value))
                pos = end
                continue
        if kind == "nl":
            line += 1
            line_start = m.end()
        elif kind == "num":
            # A number glued to letters ('2x', '800x600') is not a number.
            end = m.end()
            if end < n and (text[end].isalpha() or text[end] == "_"):
                j = end
                while j < n and (text[j].isalnum() or text[j] in "_.-"):
                    j += 1
                tokens.append(Token(NAME, text[pos:j], line, col))
                pos = j
                continue
            value = float(s)
            _check_finite(value, s, line, col)
            tokens.append(Token(NUM, s, line, col, value))
        elif kind == "color":
            tokens.append(Token(COLOR, s, line, col))
        elif kind == "name":
            tokens.append(Token(NAME, s, line, col))
        elif kind == "sym":
            tokens.append(Token(SYM, s, line, col))
        pos = m.end()
    tokens.append(Token(EOF, "", line, pos - line_start + 1))
    return tokens


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------
class _Parser:
    def __init__(self, tokens, script, lines=()):
        self.t = tokens
        self.i = 0
        self.script = script
        self.lines = lines

    # helpers -------------------------------------------------------------
    def peek(self, k=0):
        j = min(self.i + k, len(self.t) - 1)
        return self.t[j]

    def next(self):
        tok = self.t[self.i]
        if tok.kind != EOF:
            self.i += 1
        return tok

    def error(self, message, tok=None):
        tok = tok or self.peek()
        raise EisenScriptError(message, tok.line, tok.col)

    def expect_sym(self, s):
        tok = self.next()
        if tok.kind != SYM or tok.text != s:
            self.error("Expected '%s' but found %s" % (s, _describe(tok)), tok)
        return tok

    def number(self, what):
        tok = self.next()
        if tok.kind != NUM:
            self.error("%s: expected a number but found %s"
                       % (what, _describe(tok)), tok)
        return tok.value

    def integer(self, what):
        tok = self.peek()
        v = self.number(what)
        if v != int(v):
            self.error("%s: expected a whole number but found %s"
                       % (what, tok.text), tok)
        return int(v)

    def is_sym(self, s, k=0):
        tok = self.peek(k)
        return tok.kind == SYM and tok.text == s

    def is_word(self, w, k=0):
        tok = self.peek(k)
        return tok.kind == NAME and tok.text.lower() == w

    # script --------------------------------------------------------------
    def parse(self):
        sc = self.script
        while self.peek().kind != EOF:
            if self.is_word("rule"):
                self.rule()
            elif self.is_word("set"):
                self.top_set()
            else:
                item = self.action(top_level=True)
                sc.start.append(item)

    def rule(self):
        kw = self.next()
        tok = self.next()
        if tok.kind != NAME:
            self.error("'rule' must be followed by a rule name, found %s"
                       % _describe(tok), tok)
        name = tok.text
        if "::" in name:
            self.error("A rule name cannot contain '::'", tok)
        if name.lower() in PRIMITIVES:
            self.error("'%s' is a built-in primitive and cannot be used as "
                       "a rule name" % name, tok)
        if name.lower() in ("rule", "set"):
            self.error("'%s' is a reserved word" % name, tok)
        rd = RuleDef(name, kw.line)
        while not self.is_sym("{"):
            mt = self.peek()
            if mt.kind == EOF:
                self.error("Rule '%s': missing '{'" % name, mt)
            w = mt.text.lower() if mt.kind == NAME else None
            if w in ("md", "maxdepth"):
                self.next()
                rd.maxdepth = self.integer("Rule '%s' maxdepth" % name)
                if rd.maxdepth < 0:
                    self.error("maxdepth cannot be negative", mt)
                if self.is_sym(">"):
                    self.next()
                    t2 = self.next()
                    if t2.kind != NAME:
                        self.error("'>' must be followed by a rule name", t2)
                    rd.retire_to = t2.text
            elif w in ("w", "weight"):
                self.next()
                rd.weight = self.number("Rule '%s' weight" % name)
                if rd.weight < 0:
                    self.error("A weight cannot be negative", mt)
            else:
                self.error("Rule '%s': unexpected %s before '{' (allowed: "
                           "md, maxdepth, w, weight)" % (name, _describe(mt)),
                           mt)
        open_tok = self.expect_sym("{")
        while not self.is_sym("}"):
            if self.peek().kind == EOF:
                self.error("Rule '%s' (line %d): missing '}'"
                           % (name, open_tok.line), self.peek())
            if self.is_word("set"):
                item = self.body_set()
                if item is not None:
                    rd.body.append(item)
            elif self.is_word("rule"):
                self.error("Rule '%s' (line %d): missing '}' before the next "
                           "rule" % (name, open_tok.line))
            else:
                rd.body.append(self.action(top_level=False))
        self.expect_sym("}")
        self.script.rules.setdefault(name, []).append(rd)

    # set -----------------------------------------------------------------
    def _set_value_tokens(self):
        """Read the raw value of a set command: one token or a [ ... ] list."""
        if self.is_sym("["):
            start = self.next()
            parts = []
            while not self.is_sym("]"):
                tok = self.next()
                if tok.kind == EOF or tok.line != start.line and tok.kind == SYM \
                        and tok.text in "{}":
                    self.error("'[' is never closed", start)
                parts.append(tok.text)
            self.next()
            return "[" + " ".join(parts) + "]", start
        tok = self.next()
        if tok.kind == EOF or (tok.kind == SYM and tok.text in "{}"):
            self.error("'set' needs a value", tok)
        return tok.text, tok

    def top_set(self):
        kw = self.next()
        ntok = self.next()
        if ntok.kind != NAME:
            self.error("'set' must be followed by a setting name", ntok)
        name = ntok.text.lower()
        sc = self.script
        if name == "seed":
            vtok = self.next()
            if vtok.kind == NAME and vtok.text.lower() == "initial":
                sc.settings["seed"] = None
                sc.start.append(SeedAction(None, kw.line))
            elif vtok.kind == NUM and vtok.value == int(vtok.value):
                sc.settings["seed"] = int(vtok.value)
            else:
                self.error("'set seed' needs a whole number or 'initial'", vtok)
            return
        if name in ("maxdepth", "maxobjects"):
            v = self.integer("set " + name)
            if v < 0:
                self.error("set %s cannot be negative" % name, ntok)
            sc.settings[name] = v
            return
        if name in ("minsize", "maxsize"):
            v = self.number("set " + name)
            if v < 0:
                self.error("set %s cannot be negative" % name, ntok)
            sc.settings[name] = v
            return
        if name == "background":
            vtok = self.next()
            rgb = parse_color(vtok.text) if vtok.kind in (COLOR, NAME) else None
            if rgb is None:
                self.error("Unknown colour %s" % _describe(vtok), vtok)
            sc.settings["background"] = rgb
            return
        if name == "colorpool":
            vtok = self.next()
            sc.settings["colorpool"] = self.colorpool(vtok)
            return
        if name == "color":
            vtok = self.next()
            if vtok.kind == NAME and vtok.text.lower() == "random":
                sc.settings["initial_color_random"] = True
                return
            rgb = parse_color(vtok.text) if vtok.kind in (COLOR, NAME) else None
            if rgb is None:
                self.error("Unknown colour %s" % _describe(vtok), vtok)
            sc.settings["initial_color"] = rgb
            return
        raw, _ = self._set_value_tokens()
        sc.extra_settings.append((name, raw, kw.line))
        if name in CAMERA_SETS:
            nums = [float(x) for x in _NUM_RE.findall(raw)]
            want = CAMERA_SETS[name]
            if len(nums) != want:
                sc.warn(kw.line, "'set %s' needs %d numbers: ignored"
                        % (name, want))
            else:
                sc.settings.setdefault("camera", {})[name] = \
                    nums if want > 1 else nums[0]
        elif name not in KNOWN_SETS and not name.startswith("raytracer::"):
            sc.warn(kw.line, "Unknown setting 'set %s' ignored" % ntok.text)

    def body_set(self):
        kw = self.next()
        ntok = self.next()
        if ntok.kind == NAME and ntok.text.lower() == "seed":
            vtok = self.next()
            if vtok.kind == NAME and vtok.text.lower() == "initial":
                return SeedAction(None, kw.line)
            if vtok.kind == NUM and vtok.value == int(vtok.value):
                return SeedAction(int(vtok.value), kw.line)
            self.error("'set seed' needs a whole number or 'initial'", vtok)
        if ntok.kind != NAME:
            self.error("'set' must be followed by a setting name", ntok)
        self._set_value_tokens()
        self.script.warn(kw.line, "'set %s' inside a rule is ignored (only "
                         "'set seed' acts inside rules)" % ntok.text)
        return None

    def colorpool(self, vtok):
        # Schemes: randomhue, randomrgb, greyscale/grayscale,
        # list:a,b,c   image:file.png
        if vtok.kind != NAME:
            self.error("Unknown colour pool %s" % _describe(vtok), vtok)
        if vtok.text == IMAGE_TOKEN:
            return ("image", self.script.image_pools[vtok.line])
        low = vtok.text.lower()
        if low in ("randomhue", "randomrgb", "greyscale", "grayscale"):
            return ("greyscale" if low == "grayscale" else low,)
        if low == "list" and self.is_sym(":"):
            self.next()
            colours = []
            while True:
                ct = self.next()
                rgb = parse_color(ct.text) if ct.kind in (COLOR, NAME) else None
                if rgb is None:
                    self.error("Unknown colour %s in colour list"
                               % _describe(ct), ct)
                colours.append(rgb_to_hsv(*rgb))
                if self.is_sym(","):
                    self.next()
                    continue
                break
            return ("list", tuple(colours))
        self.error("Unknown colour pool '%s' (allowed: randomhue, randomrgb, "
                   "greyscale, list:...)" % vtok.text, vtok)

    # actions -------------------------------------------------------------
    def action(self, top_level):
        first = self.peek()
        loops = []
        forms = []
        while True:
            tok = self.peek()
            if tok.kind == NUM:
                count = self.integer("Repetition count")
                if count < 0:
                    self.error("A repetition count cannot be negative", tok)
                if count > MAX_REPEAT:
                    self.error("Repetition count %d is too large (maximum %d)"
                               % (count, MAX_REPEAT), tok)
                if not self.is_sym("*"):
                    self.error("A number at the start of a call must be "
                               "followed by '*' (as in 3 * { x 1 } box)")
                self.next()
                if not self.is_sym("{"):
                    self.error("Expected '{' after '*'")
                loops.append((count, self.transform()))
                forms.append("loop")
            elif tok.kind == SYM and tok.text == "{":
                loops.append((1, self.transform()))
                forms.append("plain")
            else:
                break
        tok = self.next()
        if tok.kind != NAME:
            if tok.kind == EOF:
                self.error("The script ends in the middle of a call", tok)
            if tok.kind == SYM and tok.text == "}":
                self.error("Unexpected '}'" + ("" if not top_level else
                           " (there is no rule to close here)"), tok)
            self.error("Expected a rule name or a primitive but found %s"
                       % _describe(tok), tok)
        if tok.text.lower() in ("rule", "set"):
            self.error("'%s' cannot follow a transformation block" % tok.text,
                       tok)
        name, _, tag = tok.text.partition("::")
        prim = PRIMITIVES.get(name.lower())
        if prim is None and name.lower() in TRANSFORM_WORDS and \
                self.peek().kind == NUM and not self.is_sym("*", 1):
            # '{ x 1 box }' style: a transformation outside its block
            self.error("'%s' is a transformation: it goes inside a block "
                       "{ ... } before the call, as in { %s %s } box"
                       % (tok.text, tok.text, self.peek().text), tok)
        tri = None
        if prim == "triangle":
            tri = self.triangle_points(tok)
        elif tag and prim is None:
            self.script.warn(tok.line, "Tag '::%s' on rule '%s' ignored (tags "
                             "apply to primitives)" % (tag, name))
            tag = ""
        if prim is not None:
            return Action(loops, prim, True, tag, tri, tok.line, forms,
                          name.lower())
        return Action(loops, name, False, "", None, tok.line, forms)

    def triangle_points(self, name_tok):
        if not self.is_sym("["):
            self.error("'triangle' needs its points: triangle[x,y,z;x,y,z;"
                       "x,y,z]", name_tok)
        self.next()
        pts = []
        cur = []
        while True:
            tok = self.next()
            if tok.kind == NUM:
                cur.append(tok.value)
            elif tok.kind == SYM and tok.text in (",",):
                continue
            elif tok.kind == SYM and tok.text in (";", "]"):
                if len(cur) != 3:
                    self.error("Each triangle point needs 3 numbers", tok)
                pts.append(cur)
                cur = []
                if tok.text == "]":
                    break
            else:
                self.error("Unexpected %s in triangle points"
                           % _describe(tok), tok)
        if len(pts) != 3:
            self.error("A triangle needs exactly 3 points", name_tok)
        return pts

    def transform(self):
        open_tok = self.expect_sym("{")
        brace = None
        if 0 < open_tok.line <= len(self.lines):
            brace = (open_tok.line,
                     self.lines[open_tok.line - 1][:open_tok.col - 1]
                     .count("{"))
        m = es_math.identity()
        cops = []
        while not self.is_sym("}"):
            tok = self.next()
            if tok.kind == EOF:
                self.error("Block '{' (line %d) is never closed"
                           % open_tok.line, tok)
            if tok.kind != NAME:
                if tok.kind == SYM and tok.text == "," and \
                        self.peek().kind == NUM and self.i >= 2 and \
                        self.t[self.i - 2].kind == NUM:
                    self.error("Unexpected ',' inside a transformation "
                               "block (decimals are written with a point: "
                               "%s.%s)" % (self.t[self.i - 2].text,
                                           self.peek().text), tok)
                self.error("Unexpected %s inside a transformation block"
                           % _describe(tok), tok)
            op = tok.text.lower()
            if op in ("x", "y", "z"):
                v = self.number(op)
                d = [0.0, 0.0, 0.0]
                d["xyz".index(op)] = v
                m = m @ es_math.translate(*d)
            elif op in ("rx", "ry", "rz"):
                m = m @ es_math.rotate(op[1], self.number(op))
            elif op == "s":
                vals = [self.number("s")]
                k = 0
                while self.peek(k).kind == NUM:
                    k += 1
                if k >= 2:
                    vals.append(self.number("s"))
                    vals.append(self.number("s"))
                elif k == 1:
                    self.error("'s' takes 1 or 3 numbers, not 2", tok)
                if len(vals) == 1:
                    vals = vals * 3
                m = m @ es_math.scale(*vals)
            elif op == "m":
                vals = [self.number("m") for _ in range(9)]
                m = m @ es_math.matrix3(vals)
            elif op in ("fx", "fy", "fz"):
                m = m @ es_math.mirror(op[1])
            elif op in ("h", "hue"):
                cops.append(("h", self.number(op)))
            elif op == "sat":
                cops.append(("sat", self.number(op)))
            elif op in ("b", "brightness"):
                cops.append(("b", self.number(op)))
            elif op in ("a", "alpha"):
                cops.append(("a", self.number(op)))
            elif op == "color":
                ct = self.next()
                if ct.kind == NAME and ct.text.lower() == "random":
                    cops.append(("random",))
                else:
                    rgb = parse_color(ct.text) if ct.kind in (COLOR, NAME) \
                        else None
                    if rgb is None:
                        self.error("Unknown colour %s" % _describe(ct), ct)
                    cops.append(("color", rgb_to_hsv(*rgb)))
            elif op == "blend":
                ct = self.next()
                rgb = parse_color(ct.text) if ct.kind in (COLOR, NAME) else None
                if rgb is None:
                    self.error("Unknown colour %s" % _describe(ct), ct)
                strength = self.number("blend strength")
                cops.append(("blend", rgb_to_hsv(*rgb), strength))
            else:
                name = tok.text.partition("::")[0].lower()
                if name in PRIMITIVES or name in ("rule", "set"):
                    self.error("'%s' inside a transformation block: the "
                               "block '{' (line %d) is not closed before it"
                               % (tok.text, open_tok.line), tok)
                self.error("Unknown transformation '%s'" % tok.text, tok)
        self.next()
        return Transform(m, cops, brace)


def _describe(tok):
    if tok.kind == EOF:
        return "the end of the script"
    return "'%s'" % tok.text


def _validate(script):
    if not script.start:
        raise EisenScriptError("The script has no start call (write the "
                               "name of a rule or a primitive at top level)")
    rules = script.rules

    def check(action):
        if isinstance(action, Action) and not action.is_primitive \
                and action.target not in rules:
            raise EisenScriptError("Rule '%s' is not defined" % action.target,
                                   action.line)

    for a in script.start:
        check(a)
    for defs in rules.values():
        for rd in defs:
            for a in rd.body:
                check(a)
            if rd.retire_to is not None:
                if rd.retire_to.lower() in PRIMITIVES:
                    raise EisenScriptError(
                        "After '>' a rule name is needed, not a primitive",
                        rd.line)
                if rd.retire_to not in rules:
                    raise EisenScriptError(
                        "Rule '%s' is not defined (used after '>')"
                        % rd.retire_to, rd.line)
        if sum(rd.weight for rd in defs) <= 0:
            script.warn(defs[0].line, "All definitions of rule '%s' have "
                        "weight 0: the first one is always used" % defs[0].name)
    for a in script.start:
        if isinstance(a, Action) and a.is_primitive and a.target in ("mesh",
                                                                      "tube"):
            pass
    unsupported = set()
    for defs in rules.values():
        for rd in defs:
            for a in rd.body:
                if isinstance(a, Action) and a.is_primitive \
                        and a.target in ("mesh",):
                    unsupported.add((a.target, a.line))
    for a in script.start:
        if isinstance(a, Action) and a.is_primitive and a.target == "mesh":
            unsupported.add((a.target, a.line))
    for name, line in sorted(unsupported, key=lambda x: x[1]):
        script.warn(line, "Primitive '%s' is not supported yet and is "
                    "skipped" % name)


def all_actions(script):
    """Every Action of the script (top level first, then the rules)."""
    for a in script.start:
        if isinstance(a, Action):
            yield a
    for defs in script.rules.values():
        for rd in defs:
            for a in rd.body:
                if isinstance(a, Action):
                    yield a


def compatibility_issues(script):
    """Forms Rule Forge accepts but Structure Synth refuses:
    [(line, kind, detail)] with kind 'blocks' or 'primitive'."""
    out = []
    for a in all_actions(script):
        if len(a.forms) > 1 and "plain" in a.forms:
            out.append((a.line, "blocks", ""))
        if a.is_primitive and a.written and a.written not in SS_PRIMITIVES:
            out.append((a.line, "primitive", a.written))
    return out


def _compatibility_warnings(script):
    seen = set()
    for line, kind, detail in compatibility_issues(script):
        if (line, kind, detail) in seen:
            continue
        seen.add((line, kind, detail))
        if kind == "blocks":
            script.warn(line, "Structure Synth does not accept a plain block "
                        "{ ... } together with other blocks: write "
                        "'1 * { ... }' (Save .es does it)")
        else:
            script.warn(line, "'%s' is a Rule Forge extension: Structure "
                        "Synth has no such primitive" % detail)
    if any(a.is_primitive and a.target == "template"
           for a in all_actions(script)):
        script.warn(0, "template::... commands are only for the export "
                    "templates of Structure Synth: ignored")


def parse(text, overrides=None):
    """Parse EisenScript text. Returns a Script or raises EisenScriptError.

    overrides: optional {define name: value} used instead of the values
    written in '#define' lines (for the panel sliders).
    """
    script = Script()
    try:
        text = clean_text(text)
        clean = strip_comments(text)
        clean = preprocess(clean, script, overrides)
        tokens = tokenize(clean)
        _Parser(tokens, script, clean.split("\n")).parse()
        _validate(script)
        _compatibility_warnings(script)
    except EisenScriptError:
        raise
    except RecursionError:
        raise EisenScriptError("The script is nested too deeply")
    except Exception as exc:  # never let a malformed script crash the caller
        raise EisenScriptError("Internal parser error: %s: %s"
                               % (type(exc).__name__, exc))
    return script


def has_random_parts(script):
    """True if the seed can change the result: a rule with several
    definitions (random choice) or a random colour."""
    if script.settings.get("initial_color_random"):
        return True
    if any(len(defs) > 1 for defs in script.rules.values()):
        return True
    actions = list(script.start)
    for defs in script.rules.values():
        for d in defs:
            actions.extend(d.body)
    return any(op[0] == "random"
               for a in actions if hasattr(a, "loops")     # not SeedAction
               for _count, tr in a.loops for op in tr.color_ops)


def fixed_seed(script):
    """The seed written at top level ('set seed N'), or None.

    With a fixed seed the panel seed has no effect ('set seed initial' at top
    level does not fix it)."""
    seed = script.settings.get("seed")
    return seed if isinstance(seed, int) else None
