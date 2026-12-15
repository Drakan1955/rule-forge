# SPDX-License-Identifier: GPL-3.0-or-later
"""Strict Structure Synth check and normalisation (pure Python + numpy).

Rule Forge accepts a little more than Structure Synth. The forms below are
refused by Structure Synth; they come from tests with the original program
and from its 38 example files (none of which uses them):

- a plain block { ... } in a call that has other blocks, e.g.
      19 * { rz 10 } { x 4 } box     -> "Expected a rule name or a new loop
                                         after the transformation list"
  Structure Synth accepts a call with only loops (N * { ... }) or with one
  plain block alone. normalize() rewrites such a plain block as
  '1 * { ... }', which means the same thing.
- primitives that Structure Synth does not have: cylinder, tube, point
  (Structure Synth calls it 'dot'), cylindermesh. These cannot be rewritten
  without changing the shape: they are reported.

normalize() works on the original text (comments and layout are kept): each
plain block is found as the k-th '{' of its line, the same position the
parser recorded.
"""
from .es_parser import (EisenScriptError, all_actions, clean_text,
                        compatibility_issues, parse, strip_comments)

MESSAGES = {
    "blocks": "a plain block { ... } together with other blocks",
    "primitive": "primitive '%s' does not exist in Structure Synth",
}


def check(text):
    """[(line, kind, detail)] of the forms Structure Synth refuses.
    Raises EisenScriptError if the script itself has errors."""
    return compatibility_issues(parse(text))


def describe(issue):
    line, kind, detail = issue
    msg = MESSAGES[kind] % detail if "%s" in MESSAGES[kind] else MESSAGES[kind]
    return line, msg


def _plain_blocks_to_fix(script):
    out = set()
    for a in all_actions(script):
        if len(a.forms) > 1 and "plain" in a.forms:
            for form, (_count, tr) in zip(a.forms, a.loops):
                if form == "plain" and tr.brace is not None:
                    out.add(tr.brace)
    return out


def normalize(text):
    """Return (new text, number of blocks rewritten, remaining issues).

    Plain blocks that Structure Synth would refuse become '1 * { ... }'.
    Remaining issues are the ones that cannot be rewritten (primitives).
    Raises EisenScriptError if the script has errors."""
    norm = clean_text(text)
    script = parse(norm)
    targets = _plain_blocks_to_fix(script)
    if not targets:
        return norm, 0, compatibility_issues(script)
    clean = strip_comments(norm)
    clean_lines = clean.split("\n")
    starts = [0]
    for ln in clean_lines[:-1]:
        starts.append(starts[-1] + len(ln) + 1)
    offsets = []
    for line, k in targets:
        if not 0 < line <= len(clean_lines):
            continue
        row = clean_lines[line - 1]
        idx = -1
        for _ in range(k + 1):
            idx = row.find("{", idx + 1)
            if idx < 0:
                break
        if idx >= 0:
            offsets.append(starts[line - 1] + idx)
    out = norm
    for off in sorted(offsets, reverse=True):
        out = out[:off] + "1 * " + out[off:]
    try:
        new_script = parse(out)
    except EisenScriptError:
        return norm, 0, compatibility_issues(script)
    remaining = compatibility_issues(new_script)
    if any(kind == "blocks" for _l, kind, _d in remaining) or \
            sum(1 for _ in all_actions(new_script)) != \
            sum(1 for _ in all_actions(script)):
        # the positions did not match (e.g. a '{' inside a #define value):
        # leave the text as it was and report
        return norm, 0, compatibility_issues(script)
    return out, len(offsets), remaining
