# SPDX-License-Identifier: GPL-3.0-or-later
"""EisenScript interpreter (pure Python + numpy, no bpy).

Independent implementation written from the language description only.

How it runs
-----------
The structure is built generation by generation (breadth first). All the
states that call the same rule in the same generation are processed together
as numpy arrays, so a generation with 200,000 calls costs a handful of numpy
operations instead of 200,000 Python steps.

A state is: a 4x4 matrix (local frame), a colour (hue, sat, brightness,
alpha), a 64-bit random seed, and one recursion counter for every rule that
has a 'md' limit.

Choices where the description is silent or ambiguous (also in the manual):
- Generations: calls written at top level are generation 1; 'set maxdepth N'
  (default 1000) lets generations 1..N-2 run, as Structure Synth does (it
  counts the top level itself as a generation and stops before N). Primitives are drawn by the rule
  that calls them, so they belong to its generation.
- 'md N' on a rule: the rule may run N times along one branch of calls; the
  next call retires it. With '> other' the retired call runs 'other' instead,
  in the same generation, and the rule's own counter starts again from zero.
  The definition is chosen first (by weight), then its 'md' is checked.
- 'minsize'/'maxsize' are checked when a rule is called (they stop branches),
  not on primitives. Size = length of the unit cube diagonal (1,1,1) in the
  current frame (about 1.73 at the start).
- 'maxobjects' stops the whole construction; the generation being built is
  cut at the limit, so the structure grows evenly. Generations larger than
  STEP_STATES states are processed in pieces (to report progress): which
  objects fall beyond the cut then follows that order (repeatable).
- Randomness: every branch carries its own seed and children derive theirs
  from it (splitmix64). The result therefore does not depend on processing
  order. 'set seed N' inside a rule makes the following calls of that rule
  body random in the same way every time (identical sub-structures);
  'set seed initial' goes back to the seed chosen in the panel.
- Colour: hue adds (wraps at 360); sat, brightness, alpha multiply and are
  clamped to 0..1. 'blend c t' moves the colour towards c in HSV space with
  weight t/(1+t) (t = 1: the two colours weigh the same); the hue moves along
  the shorter arc. The initial colour is red (hue 0, sat 1, brightness 1).

Responsiveness and limits (1.0.0)
- run_iter() also yields None inside long pieces of work (big repetitions,
  long rule bodies), about every YIELD_SECONDS, so that the modal build can
  look at Esc. These pauses do not change the computation.
- Open branches are counted while a generation is built: once more than
  max_pending branches are waiting, further rule calls of that generation are
  not expanded any more (the next generation would stop anyway), so memory
  stays bounded. Primitives of the generation are still made.
- A chain of 'md ... >' substitutions longer than (K + 1)^2 calls, K being
  the number of rules with 'md', can only be endless: such branches are
  stopped with a warning.
"""
import time
from collections import deque

import numpy as np

from .es_colors import hsv_to_rgb_array
from .es_parser import Action, SeedAction

# ---------------------------------------------------------------------------
# Random numbers: splitmix64 on uint64 arrays (wraps around on overflow)
# ---------------------------------------------------------------------------
_U = np.uint64
_GOLD = 0x9E3779B97F4A7C15
_C1 = _U(0xBF58476D1CE4E5B9)
_C2 = _U(0x94D049BB133111EB)
_MASK = (1 << 64) - 1

SALT_CHOICE = 0x51
SALT_COLOR = 0xC0
SALT_LOOP = 0x1009


def mix(x, salt):
    """Derive a new seed array from x (uint64 array) and an integer salt."""
    with np.errstate(over="ignore"):
        z = x + _U(((salt + 1) * _GOLD) & _MASK)
        z = (z ^ (z >> _U(30))) * _C1
        z = (z ^ (z >> _U(27))) * _C2
        return z ^ (z >> _U(31))


def mix_many(x, salts):
    """mix(x, salt) for every salt at once: array (len(salts), len(x)),
    row k equal (bit for bit) to mix(x, salts[k])."""
    add = np.array([((salt + 1) * _GOLD) & _MASK for salt in salts],
                   dtype=np.uint64)
    with np.errstate(over="ignore"):
        z = x[None, :] + add[:, None]
        z = (z ^ (z >> _U(30))) * _C1
        z = (z ^ (z >> _U(27))) * _C2
        return z ^ (z >> _U(31))


def seed_from_int(value):
    return mix(np.array([value & _MASK], dtype=np.uint64), 0x7777)[0]


def rand01(z):
    return (z >> _U(11)).astype(np.float64) * (1.0 / 9007199254740992.0)


# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
def _rgb_to_hsv_array(rgb):
    r, g, b = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    mx = rgb.max(axis=1)
    mn = rgb.min(axis=1)
    d = mx - mn
    safe = np.where(d > 0, d, 1.0)
    h = np.where(mx == r, np.mod(60.0 * (g - b) / safe, 360.0),
                 np.where(mx == g, 60.0 * (b - r) / safe + 120.0,
                          60.0 * (r - g) / safe + 240.0))
    h = np.where(d > 0, h, 0.0)
    s = np.where(mx > 0, d / np.where(mx > 0, mx, 1.0), 0.0)
    return np.stack([h, s, mx], axis=1)


def sample_pool(pool, seeds):
    """Random HSV colours (n, 3) from a colour pool, one per seed."""
    n = seeds.shape[0]
    z = mix(seeds, SALT_COLOR)
    kind = pool[0]
    if kind == "randomrgb":
        rgb = np.stack([rand01(z), rand01(mix(z, 1)), rand01(mix(z, 2))],
                       axis=1)
        return _rgb_to_hsv_array(rgb)
    if kind == "greyscale":
        out = np.zeros((n, 3))
        out[:, 2] = rand01(z)
        return out
    if kind in ("list", "hsv"):
        cols = np.array(pool[1], dtype=np.float64)
        idx = np.minimum((rand01(z) * len(cols)).astype(np.int64),
                         len(cols) - 1)
        return cols[idx]
    out = np.ones((n, 3))          # randomhue
    out[:, 0] = rand01(z) * 360.0
    return out


def apply_color(c, ops, seeds, pool):
    c = c.copy()
    for op in ops:
        k = op[0]
        if k == "h":
            c[:, 0] = np.mod(c[:, 0] + op[1], 360.0)
        elif k == "sat":
            c[:, 1] = np.clip(c[:, 1] * op[1], 0.0, 1.0)
        elif k == "b":
            c[:, 2] = np.clip(c[:, 2] * op[1], 0.0, 1.0)
        elif k == "a":
            c[:, 3] = np.clip(c[:, 3] * op[1], 0.0, 1.0)
        elif k == "color":
            c[:, 0:3] = op[1]
        elif k == "random":
            c[:, 0:3] = sample_pool(pool, seeds)
        elif k == "blend":
            th, ts, tv = op[1]
            t = max(op[2], 0.0)
            w = t / (1.0 + t)
            d = np.mod(th - c[:, 0] + 180.0, 360.0) - 180.0
            c[:, 0] = np.mod(c[:, 0] + d * w, 360.0)
            c[:, 1] = c[:, 1] + (ts - c[:, 1]) * w
            c[:, 2] = c[:, 2] + (tv - c[:, 2]) * w
    return c


# ---------------------------------------------------------------------------
# State batches
# ---------------------------------------------------------------------------
class Batch:
    __slots__ = ("m", "c", "seed", "cnt")

    def __init__(self, m, c, seed, cnt):
        self.m = m        # (n, 4, 4) float64
        self.c = c        # (n, 4) float64: hue, sat, brightness, alpha
        self.seed = seed  # (n,) uint64
        self.cnt = cnt    # (n, K) int32 recursion counters

    def __len__(self):
        return self.m.shape[0]

    def take(self, idx):
        return Batch(self.m[idx], self.c[idx], self.seed[idx], self.cnt[idx])

    @staticmethod
    def concat(batches):
        if len(batches) == 1:
            return batches[0]
        return Batch(np.concatenate([b.m for b in batches]),
                     np.concatenate([b.c for b in batches]),
                     np.concatenate([b.seed for b in batches]),
                     np.concatenate([b.cnt for b in batches]))


class _Stop(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------
class Result:
    """Output of a run: primitive instances grouped by kind."""

    def __init__(self):
        # kind -> dict(matrix=(n,3,4) f32, color=(n,4) f32 sRGB+alpha,
        #              tag=(n,) int16, points=(n,3,3) f32 for triangles)
        self.prims = {}
        self.tags = [""]            # tag index 0 = no tag
        self.objects = 0
        self.generations = 0
        self.stop_reason = "done"   # done, maxdepth, maxobjects, limit, pending
        self.warnings = []          # (line, message)
        self.elapsed = 0.0
        self.background = None
        self.settings = {}
        self.extra_settings = []
        self.skipped = {}           # unsupported primitive -> count
        self.dropped = 0            # states dropped for overflowing numbers

    def count(self, kind):
        p = self.prims.get(kind)
        return 0 if p is None else p["matrix"].shape[0]


# States processed between two progress reports inside one generation
STEP_STATES = 65_536

# Longest stretch of work between two yields of run_iter() (seconds)
YIELD_SECONDS = 0.03

# Frames with coordinates beyond this are dropped (they would overflow the
# float32 mesh and mean the script scales without limit).
MAX_COORD = 1e12

STOP_TEXT = {
    "done": "Finished: no calls left",
    "maxdepth": "Stopped at maxdepth",
    "maxobjects": "Stopped at maxobjects",
    "limit": "Stopped at the object limit",
    "pending": "Stopped: too many open branches",
}


# ---------------------------------------------------------------------------
# Interpreter
# ---------------------------------------------------------------------------
class Interpreter:
    """Run a parsed Script.

    seed:          the seed of the panel ('set seed' in the script wins,
                   'set seed initial' goes back to this one)
    object_limit:  hard limit on objects, whatever the script says
    max_pending:   hard limit on open branches in one generation (memory)
    """

    def __init__(self, script, seed=0, object_limit=1_000_000,
                 max_pending=2_000_000, max_depth_default=1000, images=None):
        self.script = script
        st = script.settings
        self.initial_seed = int(seed)
        self.maxdepth = st.get("maxdepth", max_depth_default)
        script_max = st.get("maxobjects")
        self.object_limit = int(object_limit)
        if script_max is None or script_max > self.object_limit:
            self.maxobjects = self.object_limit
            self.limit_is_panel = True
        else:
            self.maxobjects = script_max
            self.limit_is_panel = False
        self.minsize = st.get("minsize")
        self.maxsize = st.get("maxsize")
        self.pool = st.get("colorpool", ("randomhue",))
        self._pool_warning = None
        if self.pool[0] == "image":
            # images: {file name: (n, 3) RGB 0..1, sRGB} given by the caller
            pixels = (images or {}).get(self.pool[1])
            if pixels is None or len(pixels) == 0:
                self._pool_warning = ("Image '%s' for the colour pool not "
                                      "found: 'randomhue' is used instead"
                                      % self.pool[1])
                self.pool = ("randomhue",)
            else:
                rgb = np.clip(np.asarray(pixels, dtype=np.float64)
                              .reshape(-1, 3), 0.0, 1.0)
                self.pool = ("hsv", _rgb_to_hsv_array(rgb))
        self.max_pending = int(max_pending)
        # one recursion counter per rule name that has an 'md' somewhere
        self.md_col = {}
        for name, defs in script.rules.items():
            if any(rd.maxdepth is not None for rd in defs):
                self.md_col[name] = len(self.md_col)
        self.K = len(self.md_col)
        # rule choice tables
        self.choice = {}
        for name, defs in script.rules.items():
            w = np.array([rd.weight for rd in defs], dtype=np.float64)
            with np.errstate(over="ignore"):
                if not np.isfinite(w.sum()):   # huge weights: same ratios
                    w = w / w.max()
            if w.sum() <= 0:
                w = np.zeros(len(defs))
                w[0] = 1.0
            self.choice[name] = np.cumsum(w) / w.sum()
        self.result = Result()
        self._chunks = {}
        self._tag_index = {"": 0}
        # longest possible finite chain of 'md ... >' substitutions
        self.max_hops = (self.K + 1) ** 2
        self._pending_count = 0       # open branches of the next generation
        self._overflow = False        # more than max_pending: stop next gen.
        self._endless = 0             # branches stopped in endless chains
        self._clock = time.perf_counter()

    def _pause(self):
        """True when it is time to yield (long work between two yields)."""
        now = time.perf_counter()
        if now - self._clock >= YIELD_SECONDS:
            self._clock = now
            return True
        return False

    # -- emission ----------------------------------------------------------
    def _emit(self, action, b):
        b = self._finite(b)
        n = len(b)
        res = self.result
        if action.target == "template":
            return
        if action.target in ("mesh",):
            res.skipped[action.target] = res.skipped.get(action.target, 0) + n
            return
        remaining = self.maxobjects - res.objects
        stop = None
        if n > remaining:
            b = b.take(slice(0, remaining))
            n = remaining
            stop = "limit" if self.limit_is_panel else "maxobjects"
        if n > 0:
            tag = self._tag_index.setdefault(action.tag, len(self._tag_index))
            if tag == len(res.tags):
                res.tags.append(action.tag)
            rgb = hsv_to_rgb_array(b.c)
            col = np.empty((n, 4), dtype=np.float32)
            col[:, :3] = rgb
            col[:, 3] = b.c[:, 3]
            chunk = {"matrix": b.m[:, :3, :].astype(np.float32),
                     "color": col,
                     "tag": np.full(n, tag, dtype=np.int16)}
            if action.target == "triangle":
                local = np.array(action.triangle, dtype=np.float64)   # (3,3)
                pts = np.einsum("nij,kj->nki", b.m[:, :3, :3], local) \
                    + b.m[:, None, :3, 3]
                chunk["points"] = pts.astype(np.float32)
            self._chunks.setdefault(action.target, []).append(chunk)
            res.objects += n
        if stop:
            raise _Stop(stop)

    # -- expansion of a call -------------------------------------------------
    def _expand(self, action, b, seeds):
        """Apply the repeated blocks of 'action' (generator: yields None
        during long repetitions). Returns a Batch (or None)."""
        m, c, cnt = b.m, b.c, b.cnt
        for count, tr in action.loops:
            n = m.shape[0]
            if count == 0 or n == 0:
                return None
            total = n * count
            if total > self.max_pending:
                raise _Stop("pending")
            if count == 1:
                m = m @ tr.matrix if not tr.is_identity else m
                seeds = mix(seeds, SALT_LOOP + 1)
                if tr.color_ops:
                    c = apply_color(c, tr.color_ops, seeds, self.pool)
                continue
            # copy i of every state: row block i-1 (same order as before)
            ms = np.empty((count,) + m.shape, dtype=m.dtype)
            cs = np.empty((count,) + c.shape, dtype=c.dtype)
            ss = mix_many(seeds, range(SALT_LOOP + 1, SALT_LOOP + count + 1))
            cur_m, cur_c = m, c
            for i in range(1, count + 1):
                cur_m = cur_m @ tr.matrix
                if tr.color_ops:
                    cur_c = apply_color(cur_c, tr.color_ops, ss[i - 1],
                                        self.pool)
                ms[i - 1] = cur_m
                cs[i - 1] = cur_c
                if self._pause():
                    yield None
            m = ms.reshape((-1,) + m.shape[1:])
            c = cs.reshape((-1,) + c.shape[1:])
            seeds = ss.reshape(-1)
            cnt = np.tile(cnt, (count, 1))
        return Batch(m, c, seeds, cnt)

    def _check_pending(self, action, n):
        """Raise _Stop('pending') where _expand would, without expanding."""
        for count, _tr in action.loops:
            if count == 0 or n == 0:
                return
            n = n * count
            if n > self.max_pending:
                raise _Stop("pending")

    def _run_body(self, body, b, next_gen):
        n = len(b)
        cur = b.seed
        for k, item in enumerate(body):
            if isinstance(item, SeedAction):
                v = self.initial_seed if item.value is None else item.value
                cur = np.full(n, seed_from_int(v), dtype=np.uint64)
                continue
            if self._pause():
                yield None
            if self._overflow and not item.is_primitive:
                # the next generation will not run anyway: only check what
                # expanding the call would have stopped (same results)
                self._check_pending(item, n)
                continue
            child_seeds = mix(cur, k + 1)
            if item.loops:
                cb = yield from self._expand(item, b, child_seeds)
                if cb is None:
                    continue
            else:
                cb = Batch(b.m, b.c, child_seeds, b.cnt)
            if item.is_primitive:
                self._emit(item, cb)
            else:
                next_gen.append((item.target, cb))
                self._pending_count += len(cb)
                if self._pending_count > self.max_pending:
                    self._overflow = True

    # -- one rule call (a batch of states) -----------------------------------
    def _finite(self, b):
        """Drop states whose frame overflowed (inf/NaN or absurdly large)."""
        flat = b.m.reshape(len(b), -1)
        good = np.isfinite(flat).all(axis=1) & \
            (np.abs(flat).max(axis=1) < MAX_COORD)
        if good.all():
            return b
        self.result.dropped += int((~good).sum())
        return b.take(good)

    def _call(self, name, b, next_gen, same_gen, hops=0):
        """Run rule 'name' on a batch (generator). Retired calls with '>'
        go to same_gen as (rule, batch, hops)."""
        b = self._finite(b)
        if len(b) == 0:
            return
        # size limits stop branches
        if self.minsize is not None or self.maxsize is not None:
            diag = np.linalg.norm(b.m[:, :3, :3].sum(axis=2), axis=1)
            keep = np.ones(len(b), dtype=bool)
            if self.minsize is not None:
                keep &= diag >= self.minsize
            if self.maxsize is not None:
                keep &= diag <= self.maxsize
            if not keep.all():
                b = b.take(keep)
                if len(b) == 0:
                    return
        defs = self.script.rules[name]
        if len(defs) == 1:
            groups = [(defs[0], b)]
        else:
            r = rand01(mix(b.seed, SALT_CHOICE))
            idx = np.searchsorted(self.choice[name], r, side="right")
            idx = np.minimum(idx, len(defs) - 1)
            groups = []
            for d_i, rd in enumerate(defs):
                sel = np.nonzero(idx == d_i)[0]
                if sel.size:
                    groups.append((rd, b.take(sel)))
        col = self.md_col.get(name)
        for rd, g in groups:
            if col is not None:
                newc = g.cnt[:, col] + 1
                if rd.maxdepth is not None:
                    retired = newc > rd.maxdepth
                    if retired.any():
                        if rd.retire_to is not None:
                            rb = g.take(retired)
                            rb.cnt = rb.cnt.copy()
                            rb.cnt[:, col] = 0
                            same_gen.append((rd.retire_to, rb, hops + 1))
                        live = ~retired
                        if not live.any():
                            continue
                        g = g.take(live)
                        newc = newc[live]
                cnt = g.cnt.copy()
                cnt[:, col] = newc
                g = Batch(g.m, g.c, g.seed, cnt)
            yield from self._run_body(rd.body, g, next_gen)

    # -- main loop -------------------------------------------------------------
    def run_iter(self):
        """Generator: yields a progress dict after each generation."""
        with np.errstate(over="ignore", invalid="ignore"):
            yield from self._run_iter()

    def _run_iter(self):
        t0 = time.perf_counter()
        sc = self.script
        res = self.result
        res.warnings = list(sc.warnings)
        if self._pool_warning:
            res.warnings.append((0, self._pool_warning))
        res.background = sc.settings.get("background")
        res.settings = dict(sc.settings)
        res.extra_settings = list(sc.extra_settings)
        start_seed = sc.settings.get("seed", self.initial_seed)
        if start_seed is None:
            start_seed = self.initial_seed
        s0 = np.array([seed_from_int(start_seed)], dtype=np.uint64)
        c0 = np.array([[0.0, 1.0, 1.0, 1.0]])
        if "initial_color" in sc.settings:
            from .es_colors import rgb_to_hsv
            c0[0, :3] = rgb_to_hsv(*sc.settings["initial_color"])
        elif sc.settings.get("initial_color_random"):
            c0[0, :3] = sample_pool(self.pool, mix(s0, 99))[0]
        start = Batch(np.eye(4)[None].copy(), c0, s0,
                      np.zeros((1, self.K), dtype=np.int32))
        gen = 0
        pending = []
        try:
            yield from self._run_body(sc.start, start, pending)
            # Structure Synth counts the top-level calls as generation 1 and
            # stops before generation 'maxdepth': rules run in generations
            # 1..maxdepth-2 of ours (measured: maxdepth 10 -> 8 boxes in a
            # chain, Default.es 2382 objects)
            gen_limit = max(int(self.maxdepth) - 2, 0)
            while pending:
                if gen >= gen_limit:
                    res.stop_reason = "maxdepth"
                    break
                gen += 1
                res.generations = gen
                total = sum(len(b) for _, b in pending)
                if self._overflow or total > self.max_pending:
                    raise _Stop("pending")
                self._pending_count = 0
                # group by rule name, keeping first-seen order
                order = []
                groups = {}
                for name, b in pending:
                    if name not in groups:
                        groups[name] = []
                        order.append(name)
                    groups[name].append(b)
                work = deque((nm, Batch.concat(groups[nm]), 0)
                             for nm in order)
                nxt = []
                while work:
                    name, b, hops = work.popleft()
                    if hops > self.max_hops:
                        # only an endless chain of substitutions gets here
                        self._endless += len(b)
                        continue
                    if len(b) > STEP_STATES:
                        # big generations are processed in pieces, with a
                        # progress report in between. The structure is the
                        # same; only the order of the objects changes, which
                        # matters when 'maxobjects' cuts this generation
                        # (the cut stays repeatable for a given seed)
                        work.appendleft((name, b.take(slice(STEP_STATES,
                                                            None)), hops))
                        b = b.take(slice(0, STEP_STATES))
                        same = []
                        yield from self._call(name, b, nxt, same, hops)
                        if same:
                            work.extend(same)
                        yield {"generation": gen, "objects": res.objects,
                               "pending": sum(len(x) for _, x in nxt),
                               "elapsed": time.perf_counter() - t0}
                        continue
                    same = []
                    yield from self._call(name, b, nxt, same, hops)
                    if same:
                        work.extend(same)
                pending = nxt
                yield {"generation": gen, "objects": res.objects,
                       "pending": sum(len(b) for _, b in pending),
                       "elapsed": time.perf_counter() - t0}
        except _Stop as stop:
            res.stop_reason = stop.reason
        self._finish()
        res.elapsed = time.perf_counter() - t0
        if res.stop_reason == "limit":
            res.warnings.append(
                (0, "Stopped at the object limit (%d objects)"
                 % self.maxobjects))
        elif res.stop_reason == "pending":
            res.warnings.append(
                (0, "Stopped at generation %d: more than %d open branches. "
                 "Add 'set maxdepth', 'set maxobjects' or 'md' limits"
                 % (res.generations, self.max_pending)))
        if self._endless:
            res.warnings.append((0, "Endless chain of 'md ... >' "
                                 "substitutions: %d branches stopped"
                                 % self._endless))
        if res.dropped:
            res.warnings.append((0, "%d branches dropped: their coordinates "
                                 "grew beyond %.0e (unbounded scaling?)"
                                 % (res.dropped, MAX_COORD)))
        for kind, n in res.skipped.items():
            res.warnings.append((0, "%d '%s' primitives skipped (not "
                                 "supported yet)" % (n, kind)))

    def _finish(self):
        res = self.result
        for kind, chunks in self._chunks.items():
            out = {}
            for key in chunks[0]:
                out[key] = np.concatenate([ch[key] for ch in chunks])
            res.prims[kind] = out
        self._chunks = {}

    def run(self):
        for _ in self.run_iter():
            pass
        return self.result


def run_script(text, seed=0, object_limit=1_000_000, overrides=None,
               max_pending=2_000_000, images=None):
    """Parse and run in one call. Raises EisenScriptError on script errors."""
    from .es_parser import parse
    script = parse(text, overrides)
    return Interpreter(script, seed=seed, object_limit=object_limit,
                       max_pending=max_pending, images=images).run()
