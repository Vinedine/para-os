#!/usr/bin/env python3
"""Draw the systems map from the table of data flows on the IT page.

para-os-integration: it 2026.12.01

    py -3 resources/scripts/systems-map.py <IT page or vault> [--write | --out FILE | --check]

The IT page is the vault's areas/it/brief.md (or README.md), in the shape the it module
ships. Two of its tables are read:

- The table of data flows (From | To | What travels | How | Source): one line per
  row, numbered in table order, a data flow as NIST CSF 2.0 ID.AM-03 means it. How decides the line: it starts with Automatic, By hand,
  Planned or To confirm, and anything after that is detail. A How that starts
  otherwise is drawn as to confirm, with a warning.
- The Systems table (System | Category | ...): a box named like a system shows its
  category, and a system named in no line goes in the band at the foot, "also in
  use, no link known".

Systems joined by automatic data flows form a shaded group: the systems that pass
information on their own. Each drawn line carries its row number and the legend gives what
travels in full, so the picture holds nothing the table does not, and nothing in it
is placed by hand.

The picture carries a digest of the table it was drawn from: each row below the
header and separator, its first four cells as written, joined by tabs, the rows by
newlines, as SHA-256, in a `para-os data-flows: sha256:<hex>` comment. /para-deep-clean
compares it with the page, so a table changed since the picture was drawn is found
without running this script.

The words are English. A page in another language is read, and its picture drawn,
in that language when `it.config.json` beside this script names it under
`languages`, each language a set of the keys of `LANG["en"]` below, any key it leaves
out taken from English; the page's language is the one whose `conn` header its table
of data flows carries. A language may also give /para-deep-clean's `may_change` (a
text) and `no` (a text or a list), which this script does not read.

Dry run by default: prints what it would draw and every warning. --write writes
systems-map.svg beside the page, --out writes elsewhere, and --check exits 1 when the
file beside the page is not what the table draws. Stdlib only, no state, no secret.
The picture holds only text from the page and names neither the vault nor this
script.
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
from collections import defaultdict

CONN_HEADER = ["from", "to", "what travels", "how", "source"]
KINDS = (("auto", "automatic"), ("hand", "by hand"), ("plan", "planned"), ("open", "to confirm"))
KEY_TEXT = {
    "auto": "Automatic: the systems do it",
    "hand": "By hand: a person carries it",
    "plan": "Planned",
    "open": "How it travels is still to confirm",
}
ZONE_KEY = "Shaded: they pass it on their own"

# The words a page and its picture use. English is built in; it.config.json beside this
# script adds others under "languages", read by the header of the page's table of data flows.
LANG = {
    "en": {
        "conn": CONN_HEADER, "sys": ["system", "category"],
        "kinds": dict(KINDS), "key": KEY_TEXT, "zone": ZONE_KEY,
        "how": {"auto": "automatic", "hand": "by hand", "plan": "planned", "open": "to confirm"},
        "line": ("data flow", "data flows"), "group": ("group", "groups"),
        "box": ("system or party", "systems and parties"), "and": "and",
        "groups_sub": (" %s passes information on its own (shaded).",
                       " %s pass information on their own (shaded)."),
        "desc": "%s joined by %s ",
        "groups_desc": "The groups that pass information on their own: %s. ",
        "desc_end": "Each flow carries a number, and the list below the picture gives what travels on it.",
        "title": "How the systems connect", "legend": "Every data flow, by its number",
        "band": "Also in use, no link known",
        "foot": "Drawn from the table of data flows on the IT page", "foot_date": ", as checked on %s.",
        "foot2": "A missing line means nobody has reported a link, not that none exists.",
    },
}
CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "it.config.json")
# The dated line under a page's title, in any language: `_Last checked: 2026-12-04._`.
CHECKED = re.compile(r"^_[^_:\n]{2,40}:\s*(\d{4}-\d{2}-\d{2})", re.M)
DIGEST = "para-os data-flows: sha256:%s"


# How many words each list in a language takes.
SIZES = {"conn": 5, "sys": 2, "line": 2, "group": 2, "box": 2, "groups_sub": 2}
# What a cell's HTML may hold; any other text in angle brackets is the cell's own.
TAGS = re.compile(r"<!--.*?-->|</?(?:wbr|b|i|u|s|a|p|em|strong|code|sub|sup|span|mark|small|kbd|del|ins|"
                  r"div|li|ul|ol|img|hr|font)(?=[\s/>])[^>]*>", re.I | re.S)
BREAK = re.compile(r"<br\s*/?>", re.I)


def load_languages(path=CONFIG):
    """The languages it.config.json adds to English, each merged over English down to the
    words of a set (`kinds`, `how`, `key`); a missing file adds none, and one that does not
    parse, or gives a list the wrong number of words, stops the run."""
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f).get("languages", {}).items()
    except (OSError, ValueError, AttributeError) as e:
        sys.exit("%s does not parse: %s" % (path, e))
    for code, words in items:
        words = words if isinstance(words, dict) else {}
        merged = {}
        for k, en in LANG["en"].items():
            v = words.get(k, en)
            if k == "groups_sub" and isinstance(v, str):    # one text, whatever the count
                v = (v, v)
            if isinstance(en, dict):
                v = dict(en, **{n: w for n, w in (v.items() if isinstance(v, dict) else [])
                                if n in en and isinstance(w, str)})
            elif k in SIZES and not (isinstance(v, (list, tuple)) and len(v) == SIZES[k]
                                     and all(isinstance(w, str) for w in v)):
                sys.exit("%s: languages.%s.%s takes %d words%s" % (
                    path, code, k, SIZES[k], ", or one text" if k == "groups_sub" else ""))
            elif k not in SIZES and not isinstance(v, str):
                sys.exit("%s: languages.%s.%s takes a text" % (path, code, k))
            merged[k] = v
        merged["conn"] = [c.lower() for c in merged["conn"]]
        merged["sys"] = [c.lower() for c in merged["sys"]]
        merged["kinds"] = {k: w.lower() for k, w in merged["kinds"].items()}
        LANG[code] = merged


def digest(rows):
    """The digest of a table's rows as /para-deep-clean computes it from the page."""
    body = "\n".join("\t".join(r[:4]) for r in rows)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


STROKE = {"auto": "#1f5f7a", "hand": "#c2571a", "plan": "#7a5ea8", "open": "#6b7785"}
INK = {"auto": "#1f5f7a", "hand": "#a8480f", "plan": "#654a93", "open": "#4b5663"}

BOX_W = 210          # box width
PAD = 16             # zone padding around its boxes
COL_W = BOX_W + 2 * PAD
GAP_IN = 58          # between stacked boxes inside a zone
GAP_UNIT = 30        # between units in a column
EDGE = 30            # channel margin each side, room for a badge or an arrow
LANE = 14            # between lanes in a channel
BUS = 16             # between lanes of the bus above the columns
MARGIN = 40
NAME_CHARS = 21
TOP = 132            # first y below the key


# ---------------------------------------------------------------- reading

def plain(s):
    """Markdown cell text to plain text."""
    s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = TAGS.sub("", BREAK.sub(" ", s))
    s = s.replace("**", "").replace("`", "").replace("\\|", "|")
    s = re.sub(r"(?<![\w*])[_*]([^_*]+)[_*](?![\w*])", r"\1", s)
    return " ".join(s.split())


def split_row(line):
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def tables(text):
    """Every table on the page, a table inside a code fence left out as a sample."""
    lines, fenced = [], False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            line = ""
        lines.append("" if fenced else line)
    i = 0
    while i < len(lines) - 1:
        if lines[i].lstrip().startswith("|") and SEP.match(lines[i + 1]):
            head = [plain(c).lower() for c in split_row(lines[i])]
            rows, j = [], i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                rows.append(split_row(lines[j]))
                j += 1
            yield head, rows
            i = j
        else:
            i += 1


def system_name(cell):
    m = re.match(r"\s*\*\*(.+?)\*\*", cell)
    return plain(m.group(1) if m else cell)


def classify(how, lang="en"):
    low = how.lower()
    for kind, _ in KINDS:
        word = LANG[lang]["kinds"][kind]
        if low.startswith(word):
            rest = how[len(word):].strip(" ,;:.")
            if rest.startswith("(") and rest.endswith(")"):
                rest = rest[1:-1]
            return kind, rest
    return None, how


class Line:
    def __init__(self, n, src, dst, kind, what, detail):
        self.n, self.src, self.dst, self.kind = n, src, dst, kind
        self.what, self.detail = what, detail


def read_page(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    warnings, conn_rows, systems, found, lang = [], None, [], 0, "en"
    for head, rows in tables(text):
        conn_lang = next((k for k, v in LANG.items() if head[:5] == v["conn"]), None)
        if conn_lang:
            found += 1
            conn_rows, lang = rows, conn_lang
        elif any(head[:2] == v["sys"] for v in LANG.values()):
            for r in rows:
                if r and plain(r[0]):
                    systems.append((system_name(r[0]), plain(r[1]) if len(r) > 1 else ""))
    if not found:
        sys.exit("No table of data flows (%s) on %s" % (" | ".join(CONN_HEADER), path))
    if found > 1:
        sys.exit("%d tables of data flows on %s: keep one" % (found, path))
    if "{{" in text:
        warnings.append("the page still holds a {{placeholder}}")
    lines = []
    for n, r in enumerate(conn_rows, 1):
        if len(r) < 4 or not plain(r[0]) or not plain(r[1]):
            warnings.append("row %d: From or To is empty, not drawn" % n)
            continue
        src, dst, what, how = plain(r[0]), plain(r[1]), plain(r[2]), plain(r[3])
        if src.lower() == dst.lower():
            warnings.append("row %d: %s to itself, not drawn" % (n, src))
            continue
        kind, detail = classify(how, lang)
        if kind is None:
            words = [LANG[lang]["kinds"][k].capitalize() for k, _ in KINDS]
            warnings.append("row %d: How %r does not start with %s, %s, %s "
                            "or %s; drawn as to confirm" % ((n, how) + tuple(words)))
            kind = "open"
        lines.append(Line(n, src, dst, kind, what, detail))
    m = CHECKED.search(text)
    return lines, systems, (m.group(1) if m else None), warnings, lang, digest(conn_rows)


# ---------------------------------------------------------------- layout

def layered(nodes, edges, indeg=None):
    """Longest-path layers over edges, cycles broken by a DFS that starts from
    the nodes with the fewest lines coming in, then each node pulled as far
    right as its successors allow. Returns {node: layer}."""
    succ = defaultdict(list)
    for a, b in edges:
        if a != b and b not in succ[a]:
            succ[a].append(b)
    has_pred = {b for a in succ for b in succ[a]}
    state, back = {}, set()

    def dfs(u):
        state[u] = 1
        for v in succ[u]:
            if state.get(v) == 1:
                back.add((u, v))
            elif v not in state:
                dfs(v)
        state[u] = 2

    indeg = indeg or {}
    starts = sorted(nodes, key=lambda n: (n in has_pred, indeg.get(n, 0), nodes.index(n)))
    for u in starts:
        if u not in state:
            dfs(u)
    pred, fwd = defaultdict(list), defaultdict(list)
    for a in nodes:
        for b in succ[a]:
            if (a, b) not in back:
                pred[b].append(a)
                fwd[a].append(b)
    lay = {}

    def depth(u):
        if u not in lay:
            lay[u] = max((depth(p) + 1 for p in pred[u]), default=0)
        return lay[u]

    for u in nodes:
        depth(u)
    changed = True
    while changed:
        changed = False
        for u in sorted(nodes, key=lambda x: -lay[x]):
            if fwd[u]:
                lo = max((lay[p] + 1 for p in pred[u]), default=0)
                want = min(lay[v] for v in fwd[u]) - 1
                if want > lay[u] and want >= lo:
                    lay[u] = want
                    changed = True
    return lay


def wrap(text, width):
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    return lines or [""]


def word_in(needle, hay):
    return re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", hay) is not None


class Box:
    pass


def build(lines, systems):
    warnings = []
    # Nodes, in the order the table first names them.
    name, order = {}, []
    for ln in lines:
        for s in (ln.src, ln.dst):
            k = s.lower()
            if k not in name:
                name[k] = s
                order.append(k)
        ln.u, ln.v = ln.src.lower(), ln.dst.lower()
    for a in order:
        for b in order:
            if a != b and b.startswith(a) and b[len(a)] in " ,(":
                warnings.append("%r and %r look like one system named two ways" % (name[a], name[b]))
    sys_keys = [(s.lower(), c) for s, c in systems]

    def category(k):
        exact = [c for s, c in sys_keys if s == k]
        if exact:
            return exact[0]
        inside = {c for s, c in sys_keys if word_in(s, k)}
        return inside.pop() if len(inside) == 1 else ""

    unlinked = [s for s, c in systems if not any(word_in(s.lower(), k) for k in order)]

    # Groups: joined by automatic lines.
    parent = {k: k for k in order}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for ln in lines:
        if ln.kind == "auto":
            parent[root(ln.u)] = root(ln.v)
    members = defaultdict(list)
    for k in order:
        members[root(k)].append(k)
    units, unit_of = [], {}
    for k in order:
        r = root(k)
        if r not in unit_of:
            unit_of[r] = len(units)
            units.append(members[r])
    unit_of = {k: unit_of[root(k)] for k in order}

    # Inside a group, stack members in the order the lines run.
    indeg = defaultdict(int)
    for ln in lines:
        indeg[ln.v] += 1
    for i, mem in enumerate(units):
        if len(mem) > 1:
            inner = [(ln.u, ln.v) for ln in lines if unit_of[ln.u] == i and unit_of[ln.v] == i]
            lay = layered(mem, inner, indeg)
            mem.sort(key=lambda k: (lay[k], order.index(k)))
    stack = {k: (unit_of[k], mem.index(k)) for mem in units for k in mem}

    # Columns of units.
    uidx = list(range(len(units)))
    uedges = [(unit_of[ln.u], unit_of[ln.v]) for ln in lines if unit_of[ln.u] != unit_of[ln.v]]
    col = layered(uidx, uedges)
    ncols = max(col.values()) + 1
    cols = [[u for u in uidx if col[u] == c] for c in range(ncols)]
    nbrs = defaultdict(list)
    for a, b in uedges:
        nbrs[a].append(b)
        nbrs[b].append(a)
    for _ in range(4):
        for c in list(range(ncols)) + list(range(ncols - 1, -1, -1)):
            pos = {u: (i + 0.5) / len(cl) for cl in cols for i, u in enumerate(cl)}
            cur = {u: i for i, u in enumerate(cols[c])}
            cols[c].sort(key=lambda u: (sum(pos[v] for v in nbrs[u]) / len(nbrs[u])
                                        if nbrs[u] else pos[u], cur[u]))

    # Routes: which sides, which channels.
    for ln in lines:
        cu, cv = col[unit_of[ln.u]], col[unit_of[ln.v]]
        (gu, iu), (gv, iv) = stack[ln.u], stack[ln.v]
        ln.bus = False
        if gu == gv and iv == iu + 1:
            ln.route, ln.sides = "down", ("B", "T")
        elif gu == gv and iv == iu - 1:
            ln.route, ln.sides = "up", ("T", "B")
        elif cu < cv:
            ln.route, ln.sides = "right", ("R", "L")
            ln.chans = [cu] if cv == cu + 1 else [cu, cv - 1]
            ln.bus = cv > cu + 1
        elif cu > cv:
            ln.route, ln.sides = "left", ("L", "R")
            ln.chans = [cu - 1] if cv == cu - 1 else [cu - 1, cv]
            ln.bus = cv < cu - 1
        else:
            ln.route, ln.sides = "loop", ("R", "R")
            ln.chans = [cu]

    # Boxes and their sizes.
    boxes = {}
    ends = defaultdict(list)          # (node, side) -> [(line, 'src'|'dst')]
    for ln in lines:
        ends[(ln.u, ln.sides[0])].append((ln, "src"))
        ends[(ln.v, ln.sides[1])].append((ln, "dst"))
    for k in order:
        b = Box()
        b.key, b.label = k, wrap(name[k], NAME_CHARS)
        b.cat = category(k)
        if b.cat.lower() in ("other", "not known"):
            b.cat = ""
        text_h = 14 + 18 * len(b.label) + (17 if b.cat else 0) + 10
        side_n = max(len(ends[(k, "L")]), len(ends[(k, "R")]))
        b.h = max(text_h, 20 * (side_n + 1), 46)
        boxes[k] = b

    # Channels: lanes per channel and the bus.
    chan_lines = defaultdict(list)
    for ln in lines:
        for c in getattr(ln, "chans", []):
            chan_lines[c].append(ln)
    bus_lines = [ln for ln in lines if ln.bus]
    chan_w = []
    for c in range(ncols):
        n = len(chan_lines[c])
        if c == ncols - 1:
            chan_w.append(2 * EDGE + (n - 1) * LANE if n else 0)
        else:
            chan_w.append(max(64, 2 * EDGE + (n - 1) * LANE) if n else 64)
    xcol = [MARGIN]
    for c in range(ncols - 1):
        xcol.append(xcol[-1] + COL_W + chan_w[c])
    top = TOP + (len(bus_lines) * BUS + 14 if bus_lines else 0)

    # Place units, centring each column on the tallest.
    def unit_h(u):
        mem = units[u]
        h = sum(boxes[k].h for k in mem) + GAP_IN * (len(mem) - 1)
        return h + 2 * PAD if len(mem) > 1 else h

    col_h = [sum(unit_h(u) for u in cl) + GAP_UNIT * (len(cl) - 1) for cl in cols]
    tallest = max(col_h)
    zones = []
    for c, cl in enumerate(cols):
        y = top + (tallest - col_h[c]) / 2
        for u in cl:
            mem = units[u]
            grouped = len(mem) > 1
            y0 = y
            y += PAD if grouped else 0
            for k in mem:
                b = boxes[k]
                b.x, b.y, b.col = xcol[c] + PAD, y, c
                y += b.h + GAP_IN
            y -= GAP_IN
            if grouped:
                y += PAD
                zones.append((xcol[c], y0, COL_W, y - y0))
            y += GAP_UNIT

    # Ports on the left and right sides, ordered by where the other end is.
    def other_y(ln, role):
        if ln.bus:
            return -1e9
        o = boxes[ln.v if role == "src" else ln.u]
        return o.y + o.h / 2

    # Left-side ports sit a little lower than right-side ones, so that two
    # boxes facing each other at the same height do not put their stubs on
    # one line; separate() below catches what this misses.
    for (k, side), lst in ends.items():
        b = boxes[k]
        if side in "LR":
            lst.sort(key=lambda e: (other_y(*e), e[0].n))
            for i, (ln, role) in enumerate(lst):
                y = b.y + b.h * (i + 1) / (len(lst) + 1) + (5 if side == "L" else -5)
                setattr(ln, "sy" if role == "src" else "ty", round(y, 1))
    pairs = defaultdict(list)
    for ln in lines:
        if ln.route in ("down", "up"):
            upper = ln.u if ln.route == "down" else ln.v
            lower = ln.v if ln.route == "down" else ln.u
            pairs[(upper, lower)].append(ln)
    for (upper, lower), lst in pairs.items():
        bu, bl = boxes[upper], boxes[lower]
        for i, ln in enumerate(sorted(lst, key=lambda l: l.n)):
            ln.x = round(bu.x + BOX_W * (i + 1) / (len(lst) + 1), 1)
            if ln.route == "down":
                ln.sy, ln.ty = bu.y + bu.h, bl.y
            else:
                ln.sy, ln.ty = bl.y, bu.y + bu.h

    # Bus lanes: the widest span highest.
    def span(ln):
        return abs(col[unit_of[ln.u]] - col[unit_of[ln.v]])

    for i, ln in enumerate(sorted(bus_lines, key=lambda l: (-span(l), l.n))):
        ln.by = TOP + 8 + i * BUS

    # Lanes in each channel.
    for c, lst in chan_lines.items():
        keyed = []
        for ln in lst:
            # Order lanes so that fewer lines cross: a line running down takes
            # a lane nearer the side it runs to the higher it starts.
            in_src_chan = ln.chans[0] == c
            if ln.bus:
                y1, y2 = (ln.sy, ln.by) if in_src_chan else (ln.by, ln.ty)
            else:
                y1, y2 = ln.sy, ln.ty
            from_left = ln.route in ("right", "loop")
            if ln.route == "loop":
                group, k = 0, abs(y2 - y1)
            elif from_left:
                group, k = 1, (-y1 if y2 > y1 else y1)
            else:
                group, k = 2, (y1 if y2 > y1 else -y1)
            keyed.append(((group, k, ln.n), ln, in_src_chan))
        keyed.sort(key=lambda t: t[0])
        left = xcol[c] + COL_W + EDGE
        for i, (_, ln, in_src_chan) in enumerate(keyed):
            x = left + i * LANE
            if in_src_chan:
                ln.lane1 = x
            if not in_src_chan or len(ln.chans) == 1:
                ln.lane2 = x
    for c in chan_lines:
        separate(chan_lines[c], c, boxes, ends)
    width = xcol[-1] + COL_W + chan_w[-1] + MARGIN
    return dict(boxes=boxes, order=order, zones=zones, lines=lines, units=units,
                width=max(width, 1000), height=top + tallest, unlinked=unlinked,
                warnings=warnings, ncols=ncols)


def separate(lst, c, boxes, ends):
    """Move a port where a stub from the box left of channel c and a stub from
    the box right of it would run along the same horizontal line."""
    def stubs():
        out = []          # (box on the channel's left or right, line, attr, box, x0, x1)
        for ln in lst:
            bu, bv = boxes[ln.u], boxes[ln.v]
            first, last = ln.chans[0] == c, ln.chans[-1] == c
            if ln.route == "right":
                if first:
                    out.append(("L", ln, "sy", bu, bu.x + BOX_W, ln.lane1))
                if last:
                    out.append(("R", ln, "ty", bv, ln.lane2, bv.x))
            elif ln.route == "left":
                if first:
                    out.append(("R", ln, "sy", bu, ln.lane1, bu.x))
                if last:
                    out.append(("L", ln, "ty", bv, bv.x + BOX_W, ln.lane2))
        return out

    def others(stub):
        side = "R" if stub[0] == "L" else "L"   # the box's side that faces the channel
        role = "src" if stub[2] == "sy" else "dst"
        return [getattr(l, "sy" if r == "src" else "ty")
                for l, r in ends[(stub[3].key, side)] if not (l is stub[1] and r == role)]

    def try_move(stub, avoid):
        b = stub[3]
        for d in (8, -8, 12, -12, 16, -16):
            y = avoid + d
            if b.y + 8 <= y <= b.y + b.h - 8 and all(abs(y - o) >= 12 for o in others(stub)):
                setattr(stub[1], stub[2], y)
                return True
        return False

    for _ in range(4):
        moved = False
        st = stubs()
        for a in st:
            for b in st:
                if a[0] == "L" and b[0] == "R" and a[5] > b[4]:
                    ya, yb = getattr(a[1], a[2]), getattr(b[1], b[2])
                    if abs(ya - yb) < 7:
                        moved = try_move(b, ya) or try_move(a, yb) or moved
        if not moved:
            return


def path_points(ln, boxes):
    bu, bv = boxes[ln.u], boxes[ln.v]
    if ln.route in ("down", "up"):
        return [(ln.x, ln.sy), (ln.x, ln.ty)]
    sx = bu.x + BOX_W if ln.sides[0] == "R" else bu.x
    tx = bv.x + BOX_W if ln.sides[1] == "R" else bv.x
    if ln.bus:
        return [(sx, ln.sy), (ln.lane1, ln.sy), (ln.lane1, ln.by),
                (ln.lane2, ln.by), (ln.lane2, ln.ty), (tx, ln.ty)]
    return [(sx, ln.sy), (ln.lane1, ln.sy), (ln.lane1, ln.ty), (tx, ln.ty)]


def badge_at(ln, boxes):
    b = boxes[ln.u]
    if ln.route == "down":
        return ln.x, b.y + b.h + 17
    if ln.route == "up":
        return ln.x, b.y - 17
    if ln.sides[0] == "R":
        return b.x + BOX_W + PAD + 13, ln.sy
    return b.x - PAD - 13, ln.sy


# ---------------------------------------------------------------- drawing

def esc(s):
    return html.escape(s, quote=True)


def plural(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


def joined(items, conj="and"):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " %s " % conj + items[-1]


def render(lay, date, lang="en", drawn_from=None):
    L = LANG[lang]
    boxes, lines = lay["boxes"], lay["lines"]
    counts = {k: sum(1 for l in lines if l.kind == k) for k, _ in KINDS}
    groups = [u for u in lay["units"] if len(u) > 1]
    key = ([("zone", L["zone"])] if groups else []) + [(k, L["key"][k]) for k, _ in KINDS if counts[k]]
    key_x, x = [], MARGIN
    for k, text in key:
        key_x.append(x)
        x += 54 + int(len(text) * 6.8) + 30
    W = int(max(lay["width"], x - 30 + MARGIN))
    names = {k: " ".join(b.label) for k, b in boxes.items()}
    how_words = L["how"]
    tally = ", ".join("%d %s" % (counts[k], how_words[k]) for k, _ in KINDS if counts[k])
    sub = "%s: %s." % (plural(len(lines), *L["line"]), tally)
    if groups:
        sub += L["groups_sub"][len(groups) != 1] % plural(len(groups), *L["group"])
    desc = L["desc"] % (plural(len(boxes), *L["box"]), sub)
    if groups:
        desc += L["groups_desc"] % "; ".join(
            joined((names[k] for k in g), L["and"]) for g in groups)
    desc += L["desc_end"]

    # Legend and band sizes, to know the height.
    colw = (W - 2 * MARGIN - 40) / 2
    chars = int((colw - 30) / 6.9)
    entries = []
    for ln in lines:
        head = "%s → %s:" % (ln.src, ln.dst)
        text = head + " " + ln.what + (" (%s)" % ln.detail if ln.detail else "")
        entries.append((ln, len(head), wrap(text, chars)))
    half = (len(entries) + 1) // 2
    leg_cols = [entries[:half], entries[half:]]
    leg_h = max(sum(18 * len(e[2]) + 8 for e in lc) for lc in leg_cols) if entries else 0
    band = wrap(", ".join(lay["unlinked"]), int((W - 2 * MARGIN - 230) / 6.9)) if lay["unlinked"] else []
    y_leg = lay["height"] + 48
    y_band = y_leg + 30 + leg_h + 16
    band_h = 22 + 18 * len(band) if band else 0
    y_foot = y_band + band_h + (26 if band else 10)
    H = int(y_foot + 32)

    o = []
    w = o.append
    w('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" role="img" '
      'aria-labelledby="map-title map-desc" font-family="\'Segoe UI\', \'Helvetica Neue\', Arial, sans-serif">'
      % (W, H, W, H))
    w('  <title id="map-title">%s</title>' % esc(L["title"]))
    w('  <desc id="map-desc">%s</desc>' % esc(desc))
    w('')
    w('  <!-- Drawn from the table of data flows on the IT page. Change the table and draw again: '
      'an edit made here by hand is lost. -->')
    if drawn_from:
        w('  <!-- %s -->' % (DIGEST % drawn_from))
    w('')
    w('  <defs>')
    w('    <style>')
    w('      .title { font-size: 28px; font-weight: 700; fill: #1f2a37; }')
    w('      .sub   { font-size: 16px; fill: #4b5663; }')
    w('      .key   { font-size: 14px; fill: #1f2a37; }')
    w('      .zone  { fill: #e8f1f5; stroke: #b7cdd8; stroke-width: 1.25; }')
    w('      .box   { fill: #ffffff; stroke: #8fa3af; stroke-width: 1.25; }')
    w('      .name  { font-size: 15px; font-weight: 700; fill: #1f2a37; }')
    w('      .desc  { font-size: 12.5px; fill: #4b5663; }')
    w('      .band  { fill: #f4f4f0; stroke: #d3d3cb; stroke-width: 1.25; }')
    w('      .bh    { font-size: 14px; font-weight: 700; fill: #1f2a37; }')
    w('      .leg   { font-size: 13px; fill: #1f2a37; }')
    w('      .note  { font-size: 13px; fill: #5b6673; }')
    w('      .num   { font-size: 11px; font-weight: 700; text-anchor: middle; }')
    w('      .auto  { stroke: %s; stroke-width: 2.5; fill: none; }' % STROKE["auto"])
    w('      .hand  { stroke: %s; stroke-width: 2.5; fill: none; stroke-dasharray: 8 6; }' % STROKE["hand"])
    w('      .plan  { stroke: %s; stroke-width: 3; fill: none; stroke-dasharray: 0.5 7; '
      'stroke-linecap: round; }' % STROKE["plan"])
    w('      .open  { stroke: %s; stroke-width: 2.5; fill: none; }' % STROKE["open"])
    w('    </style>')
    for k, _ in KINDS:
        w('    <marker id="a-%s" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="12" markerHeight="12" '
          'markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="%s"/>'
          '</marker>' % (k, STROKE[k]))
    w('  </defs>')
    w('')
    w('  <rect width="%d" height="%d" fill="#ffffff"/>' % (W, H))
    w('  <text class="title" x="%d" y="48">%s</text>' % (MARGIN, esc(L["title"])))
    w('  <text class="sub" x="%d" y="76">%s</text>' % (MARGIN, esc(sub)))
    w('')
    w('  <g id="key">')
    for (k, text), x in zip(key, key_x):
        if k == "zone":
            w('    <rect class="zone" x="%d" y="94" width="44" height="20" rx="5"/>' % x)
        else:
            w('    <line class="%s" x1="%d" y1="104" x2="%d" y2="104" marker-end="url(#a-%s)"/>'
              % (k, x, x + 44, k))
        w('    <text class="key" x="%d" y="109">%s</text>' % (x + 54, esc(text)))
    w('  </g>')
    w('')
    w('  <g id="groups">')
    for (zx, zy, zw, zh) in lay["zones"]:
        w('    <rect class="zone" x="%g" y="%g" width="%g" height="%g" rx="12"/>' % (zx, zy, zw, zh))
    w('  </g>')
    w('')
    w('  <g id="boxes">')
    for k in lay["order"]:
        b = boxes[k]
        w('    <rect class="box" x="%g" y="%g" width="%d" height="%g" rx="8"/>' % (b.x, b.y, BOX_W, b.h))
        ty = b.y + 22
        for part in b.label:
            w('    <text class="name" x="%g" y="%g">%s</text>' % (b.x + 14, ty, esc(part)))
            ty += 18
        if b.cat:
            w('    <text class="desc" x="%g" y="%g">%s</text>' % (b.x + 14, ty - 1, esc(b.cat)))
    w('  </g>')
    w('')
    w('  <g id="lines">')
    for ln in lines:
        pts = path_points(ln, boxes)
        d = "M%g,%g " % pts[0] + " ".join("L%g,%g" % p for p in pts[1:])
        w('    <path class="%s" d="%s" marker-end="url(#a-%s)"/>' % (ln.kind, d, ln.kind))
    for ln in lines:
        bx, by = badge_at(ln, boxes)
        w('    <circle cx="%g" cy="%g" r="9.5" fill="#ffffff" stroke="%s" stroke-width="2"/>'
          % (bx, by, STROKE[ln.kind]))
        w('    <text class="num" x="%g" y="%g" fill="%s">%d</text>' % (bx, by + 4, INK[ln.kind], ln.n))
    w('  </g>')
    w('')
    w('  <g id="legend">')
    w('    <text class="bh" x="%d" y="%g">%s</text>' % (MARGIN, y_leg, esc(L["legend"])))
    for ci, lc in enumerate(leg_cols):
        lx = MARGIN + ci * (colw + 40)
        ly = y_leg + 30
        for ln, bold, parts in lc:
            w('    <circle cx="%g" cy="%g" r="9.5" fill="#ffffff" stroke="%s" stroke-width="2"/>'
              % (lx + 10, ly - 4.5, STROKE[ln.kind]))
            w('    <text class="num" x="%g" y="%g" fill="%s">%d</text>' % (lx + 10, ly - 0.5, INK[ln.kind], ln.n))
            pos = 0
            for part in parts:
                cut = max(0, min(len(part), bold - pos))
                spans = ""
                if cut:
                    spans += '<tspan font-weight="700">%s</tspan>' % esc(part[:cut])
                spans += esc(part[cut:])
                w('    <text class="leg" x="%g" y="%g">%s</text>' % (lx + 28, ly, spans))
                pos += len(part) + 1
                ly += 18
            ly += 8
    w('  </g>')
    if band:
        w('')
        w('  <g id="no-link-known">')
        w('    <rect class="band" x="%d" y="%g" width="%d" height="%g" rx="10"/>'
          % (MARGIN, y_band, W - 2 * MARGIN, band_h))
        w('    <text class="bh" x="%d" y="%g">%s</text>' % (MARGIN + 18, y_band + 26, esc(L["band"])))
        for i, part in enumerate(band):
            w('    <text class="leg" x="%d" y="%g">%s</text>' % (MARGIN + 230, y_band + 26 + 18 * i, esc(part)))
        w('  </g>')
    w('')
    foot = L["foot"]
    foot += L["foot_date"] % date if date else "."
    w('  <text class="note" x="%d" y="%g">%s</text>' % (MARGIN, y_foot, esc(foot)))
    w('  <text class="note" x="%d" y="%g">%s</text>' % (MARGIN, y_foot + 18, esc(L["foot2"])))
    w('</svg>')
    return "\n".join(o) + "\n"


# ---------------------------------------------------------------- main

def find_page(arg):
    if os.path.isfile(arg):
        return arg
    for rel in ("areas/it/brief.md", "areas/it/README.md", "brief.md", "README.md"):
        p = os.path.join(arg, rel)
        if os.path.isfile(p):
            return p
    sys.exit("No IT page at %s (looked for areas/it/brief.md and areas/it/README.md)" % arg)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Draw systems-map.svg from the table of data flows on an IT page.")
    ap.add_argument("page", help="the IT page, or the vault that holds areas/it/")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="write systems-map.svg beside the page")
    mode.add_argument("--out", help="write the picture to this file instead")
    mode.add_argument("--check", action="store_true",
                      help="exit 1 when systems-map.svg beside the page is not what the table draws")
    a = ap.parse_args()
    load_languages()
    page = find_page(a.page)
    lines, systems, date, warnings, lang, drawn_from = read_page(page)
    if not lines:
        for wmsg in warnings:
            print("  warning: " + wmsg)
        sys.exit("The table of data flows on %s has no flow to draw" % page)
    lay = build(lines, systems)
    svg = render(lay, date, lang, drawn_from)
    target = os.path.join(os.path.dirname(os.path.abspath(page)), "systems-map.svg")
    warnings += lay["warnings"]

    if a.check:
        # Current is what the table draws; a new date on the page alone changes nothing
        # drawn, so the picture is drawn again with the date it carries.
        try:
            with open(target, encoding="utf-8") as f:
                old = f.read().replace("\r\n", "\n")
        except FileNotFoundError:
            old = None
        drawn = old and re.search(r'<text class="note"[^>]*>[^<]*?(\d{4}-\d{2}-\d{2})', old)
        same = old == (render(lay, drawn.group(1), lang, drawn_from) if drawn else svg)
        print("%s: %s" % (target, "matches the table" if same else "NOT what the table draws; run with --write"))
        for wmsg in warnings:
            print("  warning: " + wmsg)
        return 0 if same else 1

    groups = [u for u in lay["units"] if len(u) > 1]
    names = {k: " ".join(b.label) for k, b in lay["boxes"].items()}
    print("IT page: %s" % page)
    print("Data flows: %d; boxes: %d in %d columns" % (len(lines), len(lay["boxes"]), lay["ncols"]))
    for g in groups:
        print("  group: %s" % joined(names[k] for k in g))
    if lay["unlinked"]:
        print("No link known: %s" % ", ".join(lay["unlinked"]))
    for wmsg in warnings:
        print("  warning: " + wmsg)
    out = a.out or (target if a.write else None)
    if out:
        with open(out, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print("Wrote %s" % out)
    else:
        print("Dry run: --write writes %s" % target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
