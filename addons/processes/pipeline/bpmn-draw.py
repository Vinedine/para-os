#!/usr/bin/env python3
"""Draw a process's flow from its BPMN 2.0 file, laying the file out first where it has no diagram.

para-os-integration: processes 2026.12.01

    py -3 resources/scripts/bpmn-draw.py <process>.bpmn [--write | --out FILE | --check] [--layout]

The `.bpmn` file beside a process page is the source of its flow. This script does two things
with it:

- **Lays it out**, where the file holds the process (lanes, steps, flows) and no diagram yet:
  each step gets a column by its place in the flow and a row by its lane, each flow a route
  of straight runs, each note the free cell nearest the step it is associated with. The
  diagram is written into the file, so a BPMN editor (Camunda Modeler, bpmn.io) opens it as
  drawn. A file that already holds a diagram keeps it, however it was arranged; `--layout`
  lays it out again and replaces the diagram.
- **Draws the picture** from the file's diagram, as `<process>-flow.svg` beside it: pools and
  lanes, tasks, gateways (a plus marks a parallel one), start, end and intermediate events (an
  arrow marks a link event), notes, and sequence flows, message flows and associations.
  Anything else in the diagram is named in a warning and left out.

The layout is for the light flows a process page holds. A flow that goes back to an earlier
step, or a line that has to cross a step, is drawn and named in a warning: use a link event,
or arrange the file in a BPMN editor, which the next run keeps.

The picture carries a digest of the file it was drawn from: the file's text with every line
ending as a newline, as SHA-256, in a `para-os bpmn: sha256:<hex>` comment. /para-deep-clean
compares it with the file, so a file changed since the picture was drawn is found without
running this script.

Dry run by default: prints what it would do and every warning. --write lays the file out
where it has no diagram and writes the picture beside it, --out writes the picture elsewhere
and leaves the file alone, and --check exits 1 when the picture beside the file is not what
the file draws. Stdlib only, no state, no secret. The picture holds only text from the file.
"""
import argparse
import hashlib
import re
import sys
import textwrap
import xml.etree.ElementTree as ET
from collections import defaultdict
from html import escape
from pathlib import Path
from xml.sax.saxutils import quoteattr

MODEL = "http://www.omg.org/spec/BPMN/20100524/MODEL"
BPMNDI = "http://www.omg.org/spec/BPMN/20100524/DI"
DC = "http://www.omg.org/spec/DD/20100524/DC"
DDI = "http://www.omg.org/spec/DD/20100524/DI"
NS = {"b": MODEL, "di": BPMNDI, "dc": DC, "ddi": DDI}

# The grid a file is laid out on: a column per step, a row per lane.
COL, LANE_H, X0, Y0 = 210, 190, 60, 20
HEAD, POOL = 34, 30            # the band that names a lane, and the one that names a pool
SIZE = {"task": (160, 90), "gateway": (50, 50), "event": (36, 36)}
NOTE_W, NOTE_H = COL - 30, 96
TRACK, GAP = 72, 22            # where a line runs below a row's steps, and before a step
INK = "#3b4652"
MARGIN = 24
DIGEST_RE = re.compile(r"para-os bpmn: sha256:([0-9a-f]{64})")
DIAGRAM_RE = re.compile(r"[ \t]*<((?:\w+:)?)BPMNDiagram\b.*?</\1BPMNDiagram>[ \t]*\r?\n?", re.S)
CLOSE_RE = re.compile(r"</(?:\w+:)?definitions>\s*$")


def local(el):
    return el.tag.rsplit("}", 1)[-1]


def kind(el):
    """What a flow node is drawn as: task, gateway or event; None for anything else."""
    t = local(el)
    if t.endswith("Gateway"):
        return "gateway"
    if t.endswith("Event"):
        return "event"
    if t == "task" or t.endswith("Task") or t in ("subProcess", "callActivity", "transaction"):
        return "task"
    return None


def digest(text):
    plain = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def has_diagram(root):
    return root.find(".//di:BPMNShape", NS) is not None


def label(el):
    return el.get("name") or el.get("id") or local(el)


# --- layout ----------------------------------------------------------------------------------

def crosses(a, b, box):
    """Whether the straight run from a to b passes through the inside of a box."""
    x, y, w, h = box
    return (min(a[0], b[0]) < x + w and max(a[0], b[0]) > x
            and min(a[1], b[1]) < y + h and max(a[1], b[1]) > y)


def centre(box):
    return box[0] + box[2] / 2, box[1] + box[3] / 2


def edge_point(box, toward):
    """Where the line from a box's centre to a point leaves the box."""
    x, y, w, h = box
    cx, cy = x + w / 2, y + h / 2
    dx, dy = toward[0] - cx, toward[1] - cy
    if not dx and not dy:
        return cx, cy
    s = min(w / 2 / abs(dx) if dx else float("inf"), h / 2 / abs(dy) if dy else float("inf"))
    return cx + dx * s, cy + dy * s


def lay_out(root):
    """The diagram of the file's first process: (plane, shapes, edges, warnings). `shapes` is
    [(id, x, y, w, h)] in drawing order, `edges` [(id, points)], `plane` the element the
    diagram is of."""
    warnings = []
    processes = root.findall("b:process", NS)
    if not processes:
        raise ValueError("the file holds no process")
    process = processes[0]
    if len(processes) > 1:
        warnings.append("the file holds %d processes: only the first is laid out" % len(processes))

    nodes = [el for el in process if kind(el) and el.get("id")]
    if not nodes:
        raise ValueError("the process holds no steps")
    for el in process:
        if kind(el) and not el.get("id"):
            warnings.append("%s has no id and is not drawn" % label(el))
        elif local(el) == "boundaryEvent":
            warnings.append("%s is attached to a step and is drawn as a step of its own"
                            % label(el))
    ids = [n.get("id") for n in nodes]
    by_id = dict(zip(ids, nodes))
    index = {i: n for n, i in enumerate(ids)}
    lanes = [l for l in process.iter("{%s}lane" % MODEL) if l.find("b:childLaneSet", NS) is None]
    lane_of = {}
    for row, lane in enumerate(lanes):
        for ref in lane.findall("b:flowNodeRef", NS):
            lane_of[(ref.text or "").strip()] = row
    for i in ids:
        if i not in lane_of:
            if lanes:
                warnings.append("%s is in no lane: drawn in the first" % label(by_id[i]))
            lane_of[i] = 0

    flows, out, into = [], defaultdict(list), defaultdict(list)
    for f in process.findall("b:sequenceFlow", NS):
        if not (f.get("id") and f.get("sourceRef") in by_id and f.get("targetRef") in by_id):
            warnings.append("the flow from %s to %s has no id, or an end that is no step, and "
                            "is not drawn" % (f.get("sourceRef"), f.get("targetRef")))
            continue
        flows.append(f)
        out[f.get("sourceRef")].append(f)
        into[f.get("targetRef")].append(f)

    # A flow that closes a loop is set aside, so the rest orders the steps.
    back, state = set(), {}
    for start in [i for i in ids if not into[i]] + ids:
        if start in state:
            continue
        state[start] = 1
        stack = [(start, iter(out[start]))]
        while stack:
            node, rest = stack[-1]
            for f in rest:
                target = f.get("targetRef")
                if state.get(target) == 1:
                    back.add(f)
                elif target not in state:
                    state[target] = 1
                    stack.append((target, iter(out[target])))
                    break
            else:
                state[node] = 2
                stack.pop()

    waiting = {i: sum(1 for f in into[i] if f not in back) for i in ids}
    ready, order = [i for i in ids if not waiting[i]], []
    while ready:
        ready.sort(key=index.get)
        node = ready.pop(0)
        order.append(node)
        for f in out[node]:
            if f not in back:
                waiting[f.get("targetRef")] -= 1
                if not waiting[f.get("targetRef")]:
                    ready.append(f.get("targetRef"))

    col, taken = {}, {}
    for i in order:
        c = max([col[f.get("sourceRef")] + 1 for f in into[i] if f not in back] or [0])
        while (lane_of[i], c) in taken:
            c += 1
        col[i] = c
        taken[(lane_of[i], c)] = i

    pid = process.get("id")
    pool = next((p for p in root.iter("{%s}participant" % MODEL) if p.get("processRef") == pid),
                None)
    left = X0 + (POOL if pool is not None else 0) + (HEAD if lanes else 0)

    def cell(row, c, w, h):
        return (left + c * COL + (COL - w) / 2, Y0 + row * LANE_H + (LANE_H - h) / 2, w, h)

    box = {i: cell(lane_of[i], col[i], *SIZE[kind(by_id[i])]) for i in ids}

    def blocked(row, first, last):
        return any((row, c) in taken for c in range(first, last))

    edges = []
    for f in flows:
        a, b = f.get("sourceRef"), f.get("targetRef")
        ax, ay, aw, ah = box[a]
        bx, by, bw, bh = box[b]
        sy, ty, mid = ay + ah / 2, by + bh / 2, ax + aw / 2
        ra, rb, ca, cb = lane_of[a], lane_of[b], col[a], col[b]
        near = bx - GAP
        if cb <= ca:
            warnings.append("the flow from %s goes back to %s: a link event reads better"
                            % (label(by_id[a]), label(by_id[b])))
            down = rb >= ra
            y = sy + TRACK if down else sy - TRACK
            pts = [(mid, ay + ah if down else ay), (mid, y), (bx + bw / 2, y),
                   (bx + bw / 2, by + bh if y > ty else by)]
        elif ra == rb and not blocked(ra, ca + 1, cb):
            pts = [(ax + aw, sy), (bx, ty)]
        elif ra == rb:
            # Past the step in between: below the row, or above it where another flow of
            # this step already leaves downwards.
            rows_out = [lane_of[g.get("targetRef")] for g in out[a] if g is not f]
            up = any(r > ra for r in rows_out) and not any(r < ra for r in rows_out)
            y = sy - TRACK if up else sy + TRACK
            pts = [(mid, ay if up else ay + ah), (mid, y), (near, y), (near, ty), (bx, ty)]
        elif kind(by_id[a]) == "gateway" and not blocked(rb, ca, cb) and not any(
                (r, ca) in taken for r in range(min(ra, rb) + 1, max(ra, rb))):
            pts = [(mid, ay + ah if ty > sy else ay), (mid, ty), (bx, ty)]
        else:
            # Turn just before the target; just after the source where only that way is clear.
            turn = ax + aw + GAP if blocked(ra, ca + 1, cb) and not blocked(rb, ca + 1, cb) \
                else near
            pts = [(ax + aw, sy), (turn, sy), (turn, ty), (bx, ty)]
        edges.append((f.get("id"), pts))
        for p, q in zip(pts, pts[1:]):
            for other in ids:
                if other not in (a, b) and crosses(p, q, box[other]):
                    warnings.append("the flow from %s to %s runs through %s: arrange the file "
                                    "in a BPMN editor" % (label(by_id[a]), label(by_id[b]),
                                                          label(by_id[other])))

    # Each note takes the free cell no flow runs through that is nearest its step.
    rows = max(1, len(lanes))
    notes = [n for n in root.iter("{%s}textAnnotation" % MODEL) if n.get("id")]
    note_ids = {n.get("id") for n in notes}
    step_of, links = {}, []
    for a in root.iter("{%s}association" % MODEL):
        s, t = a.get("sourceRef"), a.get("targetRef")
        note, step = (s, t) if s in note_ids else (t, s)
        if note in note_ids and step in by_id:
            step_of[note] = step
            if a.get("id"):
                links.append((a.get("id"), note, step))
    for n in notes:
        nid, width = n.get("id"), max([c for _, c in taken] or [-1]) + 1
        free = [(r, c) for c in range(width) for r in range(rows) if (r, c) not in taken
                and not any(crosses(p, q, cell(r, c, NOTE_W, NOTE_H))
                            for _, pts in edges for p, q in zip(pts, pts[1:]))]
        step = step_of.get(nid)
        if step:
            free.sort(key=lambda rc: (abs(rc[1] - col[step]) + abs(rc[0] - lane_of[step]),
                                      rc[1], rc[0]))
        place = free[0] if free else (lane_of[step] if step else 0, width)
        taken[place] = nid
        box[nid] = cell(place[0], place[1], NOTE_W, NOTE_H)
    for aid, note, step in links:
        edges.append((aid, [edge_point(box[note], centre(box[step])),
                            edge_point(box[step], centre(box[note]))]))

    width = max(c for _, c in taken) + 1 if taken else 1
    shapes, band = [], (HEAD if lanes else 0) + width * COL + 20
    if pool is not None and pool.get("id"):
        shapes.append((pool.get("id"), X0, Y0, POOL + band, rows * LANE_H))
    for row, lane in enumerate(lanes):
        if lane.get("id"):
            shapes.append((lane.get("id"), left - HEAD, Y0 + row * LANE_H, band, LANE_H))
    shapes += [(i, *box[i]) for i in ids] + [(n.get("id"), *box[n.get("id")]) for n in notes]
    collaboration = root.find("b:collaboration", NS)
    plane = collaboration.get("id") if pool is not None and collaboration is not None else pid
    return plane, shapes, edges, warnings


def diagram_xml(root, plane, shapes, edges):
    """The diagram as text, to go before the file's closing tag. It declares its own
    namespaces, so it fits a file whatever prefixes that file uses."""
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}
    name = re.sub(r"\W", "_", plane or "process")
    out = ['  <bpmndi:BPMNDiagram id="%s_diagram" xmlns:bpmndi="%s" xmlns:dc="%s" xmlns:di="%s">'
           % (name, BPMNDI, DC, DDI),
           '    <bpmndi:BPMNPlane id="%s_plane" bpmnElement=%s>' % (name, quoteattr(plane or ""))]
    for i, x, y, w, h in shapes:
        flat = ' isHorizontal="true"' if local(by_id[i]) in ("lane", "participant") else ""
        out.append('      <bpmndi:BPMNShape id=%s bpmnElement=%s%s><dc:Bounds x="%d" y="%d" '
                   'width="%d" height="%d"/></bpmndi:BPMNShape>'
                   % (quoteattr(i + "_di"), quoteattr(i), flat, round(x), round(y), w, h))
    for i, pts in edges:
        out.append('      <bpmndi:BPMNEdge id=%s bpmnElement=%s>%s</bpmndi:BPMNEdge>'
                   % (quoteattr(i + "_di"), quoteattr(i), "".join(
                       '<di:waypoint x="%d" y="%d"/>' % (round(x), round(y)) for x, y in pts)))
    return "\n".join(out + ["    </bpmndi:BPMNPlane>", "  </bpmndi:BPMNDiagram>"]) + "\n"


def laid_out(text):
    """The file's text with a diagram laid out from its process, in place of any it held."""
    root = ET.fromstring(text.encode("utf-8"))
    plane, shapes, edges, warnings = lay_out(root)
    bare = DIAGRAM_RE.sub("", text)
    close = CLOSE_RE.search(bare)
    if not close:
        raise ValueError("the file does not end on </definitions>")
    xml = diagram_xml(root, plane, shapes, edges)
    if "\r\n" in text:
        xml = xml.replace("\n", "\r\n")
    head = bare[:close.start()]
    if head and not head.endswith("\n"):
        head += "\r\n" if "\r\n" in text else "\n"
    return head + xml + bare[close.start():], warnings


# --- the picture -----------------------------------------------------------------------------

def lines(text, width):
    out = []
    for part in text.split("\n"):
        out += textwrap.wrap(part, max(width, 4)) or [""]
    return out


def text_block(x, y, text, width, size=13, anchor="middle", weight="400"):
    ls = lines(text, width)
    y0 = y - (len(ls) - 1) * (size + 3) / 2
    spans = "".join('<tspan x="%.0f" y="%.0f">%s</tspan>' % (x, y0 + n * (size + 3), escape(l))
                    for n, l in enumerate(ls))
    return ('<text font-size="%d" font-weight="%s" text-anchor="%s" dominant-baseline="middle" '
            'fill="%s">%s</text>' % (size, weight, anchor, INK, spans))


def draw(text):
    """(picture, warnings, counts) for a file's text, from its diagram."""
    root = ET.fromstring(text.encode("utf-8"))
    by_id = {el.get("id"): el for el in root.iter() if el.get("id")}
    warnings, shapes, edges = [], [], []
    for s in root.iterfind(".//di:BPMNShape", NS):
        el, b = by_id.get(s.get("bpmnElement")), s.find("dc:Bounds", NS)
        if el is not None and b is not None:
            shapes.append((el, *[float(b.get(k)) for k in ("x", "y", "width", "height")]))
    for e in root.iterfind(".//di:BPMNEdge", NS):
        el = by_id.get(e.get("bpmnElement"))
        pts = [(float(w.get("x")), float(w.get("y"))) for w in e.iterfind("ddi:waypoint", NS)]
        if el is not None and len(pts) > 1:
            edges.append((el, pts))
    if not shapes:
        raise ValueError("the file holds no diagram")

    xs = [v for _, x, y, w, h in shapes for v in (x, x + w)] + [p[0] for _, ps in edges for p in ps]
    ys = [v for _, x, y, w, h in shapes for v in (y, y + h)] + [p[1] for _, ps in edges for p in ps]
    ox, oy = min(xs) - MARGIN, min(ys) - MARGIN
    W, H = max(xs) + MARGIN - ox, max(ys) + MARGIN - oy
    process = root.find("b:process", NS)
    o = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%d %d %d %d" width="%d" height="%d" '
         'font-family="Segoe UI, Helvetica, Arial, sans-serif">' % (ox, oy, W, H, W, H),
         "<!-- para-os bpmn: sha256:%s -->" % digest(text),
         "<title>%s</title>" % escape(process.get("name", "") if process is not None else ""),
         "<desc>Drawn from the BPMN file beside it, which is the source.</desc>",
         '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" '
         'markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="%s"/>'
         '</marker></defs>' % INK,
         '<rect x="%d" y="%d" width="%d" height="%d" fill="#ffffff"/>' % (ox, oy, W, H)]

    ends = {p for _, pts in edges for p in (pts[0], pts[-1])}
    depth = {"participant": 0, "lane": 1}
    counts = {"lanes": 0, "steps": 0, "flows": 0}
    for el, x, y, w, h in sorted(shapes, key=lambda s: depth.get(local(s[0]), 2)):
        t, name, k = local(el), el.get("name", ""), kind(el)
        cx, cy = x + w / 2, y + h / 2
        if t in ("lane", "participant"):
            counts["lanes"] += t == "lane"
            band = HEAD if t == "lane" else POOL
            o.append('<rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" fill="#f7f8fa" '
                     'stroke="%s" stroke-width="1"/>' % (x, y, w, h, INK))
            o.append('<rect x="%.0f" y="%.0f" width="%d" height="%.0f" fill="#e6eaef" '
                     'stroke="%s" stroke-width="1"/>' % (x, y, band, h, INK))
            bx = x + band / 2
            o.append('<g transform="rotate(-90 %.0f %.0f)">%s</g>'
                     % (bx, cy, text_block(bx, cy, name, int(h / 7.2), 13, weight="600")))
        elif k == "task":
            counts["steps"] += 1
            o.append('<rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" rx="10" fill="#ffffff" '
                     'stroke="%s" stroke-width="1.5"/>' % (x, y, w, h, INK))
            o.append(text_block(cx, cy, name, int(w / 7.2)))
        elif k == "gateway":
            counts["steps"] += 1
            o.append('<path d="M%.0f,%.0f L%.0f,%.0f L%.0f,%.0f L%.0f,%.0f z" fill="#fff7e0" '
                     'stroke="%s" stroke-width="1.5"/>' % (cx, y, x + w, cy, cx, y + h, x, cy, INK))
            if t == "parallelGateway":
                o.append('<path d="M%.0f,%.0f L%.0f,%.0f M%.0f,%.0f L%.0f,%.0f" stroke="%s" '
                         'stroke-width="2.5"/>' % (cx - w / 4, cy, cx + w / 4, cy,
                                                   cx, cy - h / 4, cx, cy + h / 4, INK))
            # The name goes above the gateway; below it when a flow uses its top point; to its
            # upper left when flows use both its top and its bottom point.
            top, bottom = (cx, y) in ends, (cx, y + h) in ends
            if top and bottom:
                o.append(text_block(x - 2, cy - 8 - len(lines(name, 14)) * 8, name, 14, 12,
                                    anchor="end", weight="600"))
            else:
                n = len(lines(name, 22))
                o.append(text_block(cx, y + h + 14 + n * 8 if top else y - 8 - n * 8, name, 22, 12,
                                    weight="600"))
        elif k == "event":
            counts["steps"] += 1
            end, start = t == "endEvent", t == "startEvent"
            o.append('<circle cx="%.0f" cy="%.0f" r="%.0f" fill="%s" stroke="%s" '
                     'stroke-width="%s"/>' % (cx, cy, w / 2, "#fde8e8" if end else "#e6f4ea"
                                              if start else "#ffffff", INK, "3.5" if end else "1.5"))
            if not (end or start):
                o.append('<circle cx="%.0f" cy="%.0f" r="%.0f" fill="none" stroke="%s" '
                         'stroke-width="1.5"/>' % (cx, cy, w / 2 - 4, INK))
            if el.find("b:linkEventDefinition", NS) is not None:
                o.append('<path d="M%.0f,%.0f L%.0f,%.0f" stroke="%s" stroke-width="2" '
                         'marker-end="url(#arr)"/>' % (cx - w / 4, cy, cx + w / 4, cy, INK))
            o.append(text_block(cx, y + h + 26, name, 20, 12))
        elif t == "textAnnotation":
            o.append('<rect x="%.0f" y="%.0f" width="%.0f" height="%.0f" fill="#fff9c4" '
                     'stroke="#c9b300" stroke-width="1"/>' % (x, y, w, h))
            o.append(text_block(cx, cy, el.findtext("b:text", "", NS), int(w / 6.4), 12))
        else:
            warnings.append("%s (%s) is not drawn" % (label(el), t))
    for el, pts in edges:
        t = local(el)
        d = "M" + " L".join("%.0f,%.0f" % p for p in pts)
        if t in ("association", "dataInputAssociation", "dataOutputAssociation"):
            o.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.2" '
                     'stroke-dasharray="2 4"/>' % (d, INK))
            continue
        counts["flows"] += 1
        o.append('<path d="%s" fill="none" stroke="%s" stroke-width="1.5"%s '
                 'marker-end="url(#arr)"/>' % (d, INK, ' stroke-dasharray="7 4"'
                                               if t == "messageFlow" else ""))
        if el.get("name"):
            (x1, y1), (x2, y2) = pts[0], pts[1]
            lx, ly = (x1 + 22, y1 - 10) if y1 == y2 else (x1 + 16, y1 + (18 if y2 > y1 else -14))
            o.append(text_block(lx, ly, el.get("name"), 12, 12, weight="600"))
    return "\n".join(o + ["</svg>"]) + "\n", warnings, counts


# --- command line ----------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description="Draw a process's flow from its BPMN 2.0 file.")
    ap.add_argument("bpmn", help="the process's .bpmn file")
    ap.add_argument("--layout", action="store_true",
                    help="lay the file out again, replacing the diagram it holds")
    how = ap.add_mutually_exclusive_group()
    how.add_argument("--write", action="store_true",
                     help="write the picture beside the file, laying the file out first "
                          "where it has no diagram")
    how.add_argument("--out", help="write the picture here and leave the file alone")
    how.add_argument("--check", action="store_true",
                     help="exit 1 when the picture beside the file is not what the file draws")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    src = Path(args.bpmn)
    picture = src.with_name(src.stem + "-flow.svg")
    try:
        with open(src, encoding="utf-8", newline="") as f:
            text = f.read()
        mark, text = text[:1] if text[:1] == "\ufeff" else "", text.lstrip("\ufeff")
        root = ET.fromstring(text.encode("utf-8"))
        lay = args.layout or not has_diagram(root)
        if args.check:
            if lay:
                print("%s: %s" % (src.name, "--layout does not go with --check" if args.layout
                                  else "holds no diagram yet: run with --write"))
                return 1
            svg, warnings, counts = draw(text)
            drawn = picture.read_text(encoding="utf-8") if picture.is_file() else None
            same = drawn is not None and drawn.replace("\r\n", "\n") == svg
            print("%s: %s" % (picture.name, "is what the file draws" if same else
                              "is not what the file draws" if drawn is not None else "is missing"))
            return 0 if same else 1
        laid, warnings = laid_out(text) if lay else (text, [])
        # Without --write the file stays as it is, and the picture says which text it is of.
        svg, more, counts = draw(laid)
        if lay and not args.write:
            svg = DIGEST_RE.sub("para-os bpmn: sha256:" + digest(text), svg)
    except (OSError, ValueError, ET.ParseError) as e:
        print("%s: %s" % (src.name, e), file=sys.stderr)
        return 2

    print("%s: %d steps in %d lanes, %d flows" % (src.name, counts["steps"], counts["lanes"],
                                                  counts["flows"]))
    for w in warnings + more:
        print("warning: " + w)
    if args.write:
        if lay:
            with open(src, "w", encoding="utf-8", newline="") as f:
                f.write(mark + laid)
            print("laid out: " + src.name)
        with open(picture, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print("written: " + picture.name)
    elif args.out:
        with open(args.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print("written: " + args.out)
    else:
        print(("would lay the file out and " if lay else "would ") + "draw " + picture.name
              + ": add --write")
    return 0


if __name__ == "__main__":
    sys.exit(main())
