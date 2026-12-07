#!/usr/bin/env python3
"""Tests for the processes module's flow script.

    python3 test_bpmn_draw.py

No runner and no dependency beyond unittest. Two things matter most: a file that holds a
diagram is never rearranged, and the digest in the picture is the one /para-deep-clean
computes from the file alone.
"""

import contextlib
import hashlib
import importlib.util
import io
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "bpmn-draw.py"

spec = importlib.util.spec_from_file_location("bpmn_draw", SCRIPT)
bd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bd)

HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n'
        '<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" id="defs" '
        'targetNamespace="http://example.com/bpmn">\n')


def bpmn(body, lanes=None):
    """A file with one process and no diagram: `lanes` is {name: [node ids]}."""
    sets = ""
    if lanes:
        sets = "    <laneSet id=\"ls\">\n" + "".join(
            '      <lane id="lane_%d" name="%s">%s</lane>\n'
            % (n, name, "".join("<flowNodeRef>%s</flowNodeRef>" % i for i in ids))
            for n, (name, ids) in enumerate(lanes.items())) + "    </laneSet>\n"
    return HEAD + '  <process id="order" name="Order to invoice">\n' + sets + body \
        + "  </process>\n</definitions>\n"


ORDER = bpmn(
    '    <startEvent id="start" name="An order comes in"/>\n'
    '    <task id="check" name="Check stock &amp; price"/>\n'
    '    <exclusiveGateway id="gw" name="In stock?"/>\n'
    '    <task id="ship" name="Ship it"/>\n'
    '    <task id="buy" name="Order it from the supplier"/>\n'
    '    <endEvent id="done" name="Invoiced"/>\n'
    '    <sequenceFlow id="f1" sourceRef="start" targetRef="check"/>\n'
    '    <sequenceFlow id="f2" sourceRef="check" targetRef="gw"/>\n'
    '    <sequenceFlow id="f3" sourceRef="gw" targetRef="ship" name="yes"/>\n'
    '    <sequenceFlow id="f4" sourceRef="gw" targetRef="buy" name="no"/>\n'
    '    <sequenceFlow id="f5" sourceRef="buy" targetRef="ship"/>\n'
    '    <sequenceFlow id="f6" sourceRef="ship" targetRef="done"/>\n'
    '    <textAnnotation id="note"><text>Who orders is still to confirm</text></textAnnotation>\n'
    '    <association id="link" sourceRef="note" targetRef="buy"/>\n',
    {"Sales": ["start", "check", "gw", "ship", "done"], "Purchasing": ["buy"]})


def bounds(text):
    root = ET.fromstring(text.encode("utf-8"))
    return {s.get("bpmnElement"): tuple(float(s.find("dc:Bounds", bd.NS).get(k))
                                        for k in ("x", "y", "width", "height"))
            for s in root.iterfind(".//di:BPMNShape", bd.NS)}


def waypoints(text):
    root = ET.fromstring(text.encode("utf-8"))
    return {e.get("bpmnElement"): [(float(w.get("x")), float(w.get("y")))
                                   for w in e.iterfind("ddi:waypoint", bd.NS)]
            for e in root.iterfind(".//di:BPMNEdge", bd.NS)}


class Layout(unittest.TestCase):
    def test_every_step_lane_note_and_flow_gets_a_place(self):
        laid, warnings = bd.laid_out(ORDER)
        self.assertEqual(warnings, [])
        self.assertEqual(set(bounds(laid)), {"lane_0", "lane_1", "start", "check", "gw", "ship",
                                             "buy", "done", "note"})
        self.assertEqual(set(waypoints(laid)), {"f1", "f2", "f3", "f4", "f5", "f6", "link"})

    def test_a_step_stands_right_of_every_step_that_leads_to_it_in_its_own_lane(self):
        b = bounds(bd.laid_out(ORDER)[0])
        centre = lambda i: (b[i][0] + b[i][2] / 2, b[i][1] + b[i][3] / 2)
        for before, after in (("start", "check"), ("check", "gw"), ("gw", "buy"),
                              ("buy", "ship"), ("ship", "done")):
            self.assertLess(centre(before)[0], centre(after)[0])
        self.assertEqual(centre("start")[1], centre("ship")[1])
        self.assertGreater(centre("buy")[1], centre("gw")[1])
        lane = b["lane_1"]
        self.assertTrue(lane[1] < centre("buy")[1] < lane[1] + lane[3])

    def test_two_steps_never_share_a_cell(self):
        text = bpmn('    <exclusiveGateway id="gw"/>\n    <task id="a"/>\n    <task id="b"/>\n'
                    '    <sequenceFlow id="f1" sourceRef="gw" targetRef="a"/>\n'
                    '    <sequenceFlow id="f2" sourceRef="gw" targetRef="b"/>\n')
        laid, warnings = bd.laid_out(text)
        b = bounds(laid)
        self.assertNotEqual(b["a"], b["b"])
        # The flow to the further one goes round the nearer one, not through it.
        self.assertEqual(warnings, [])
        self.assertEqual(len(waypoints(laid)["f2"]), 5)

    def test_a_note_takes_a_free_cell_by_its_step_that_no_flow_runs_through(self):
        laid, _ = bd.laid_out(ORDER)
        b, flows = bounds(laid), waypoints(laid)
        self.assertLessEqual(abs(b["note"][0] - b["buy"][0]), bd.COL)
        for i, pts in flows.items():
            if i != "link":
                self.assertFalse(any(bd.crosses(p, q, b["note"]) for p, q in zip(pts, pts[1:])))
        self.assertEqual(len(flows["link"]), 2)

    def test_a_flow_that_goes_back_is_drawn_and_named(self):
        text = bpmn('    <task id="a" name="Draft"/>\n    <task id="b" name="Review"/>\n'
                    '    <sequenceFlow id="f1" sourceRef="a" targetRef="b"/>\n'
                    '    <sequenceFlow id="f2" sourceRef="b" targetRef="a"/>\n')
        laid, warnings = bd.laid_out(text)
        self.assertEqual(warnings,
                         ["the flow from Review goes back to Draft: a link event reads better"])
        self.assertEqual(len(waypoints(laid)["f2"]), 4)

    def test_what_the_layout_leaves_out_is_named(self):
        text = bpmn('    <task id="a" name="Pack"/>\n    <task name="Label"/>\n'
                    '    <boundaryEvent id="late" name="Too late" attachedToRef="a"/>\n'
                    '    <dataStoreReference id="store"/>\n'
                    '    <sequenceFlow id="f1" sourceRef="a" targetRef="store"/>\n')
        self.assertEqual(bd.laid_out(text)[1], [
            "Label has no id and is not drawn",
            "Too late is attached to a step and is drawn as a step of its own",
            "the flow from a to store has no id, or an end that is no step, and is not drawn"])

    def test_a_process_with_no_steps_is_refused(self):
        with self.assertRaisesRegex(ValueError, "no steps"):
            bd.laid_out(bpmn(""))

    def test_a_step_in_no_lane_is_named(self):
        text = bpmn('    <task id="a" name="Pack"/>\n', {"Warehouse": []})
        self.assertEqual(bd.laid_out(text)[1], ["Pack is in no lane: drawn in the first"])

    def test_a_pool_wraps_its_lanes_and_the_diagram_is_of_the_collaboration(self):
        text = ORDER.replace('  <process id="order"',
                             '  <collaboration id="co"><participant id="pool" name="The shop" '
                             'processRef="order"/></collaboration>\n  <process id="order"')
        laid, _ = bd.laid_out(text)
        b = bounds(laid)
        self.assertEqual(b["pool"][0] + bd.POOL, b["lane_0"][0])
        self.assertEqual(b["pool"][3], b["lane_0"][3] + b["lane_1"][3])
        self.assertIn('bpmnElement="co"', laid)

    def test_a_file_with_prefixes_and_windows_line_endings_keeps_both(self):
        text = ('<?xml version="1.0"?>\r\n<bpmn:definitions xmlns:bpmn="%s" id="d">\r\n'
                '  <bpmn:process id="p"><bpmn:task id="a" name="Pack"/></bpmn:process>\r\n'
                '</bpmn:definitions>\r\n' % bd.MODEL)
        laid, _ = bd.laid_out(text)
        self.assertEqual(set(bounds(laid)), {"a"})
        self.assertTrue(laid.endswith("</bpmn:definitions>\r\n"))
        self.assertNotIn("\n", laid.replace("\r\n", ""))

    def test_laying_out_again_replaces_the_diagram(self):
        once, _ = bd.laid_out(ORDER)
        twice, _ = bd.laid_out(once)
        self.assertEqual(once, twice)
        self.assertEqual(twice.count("<bpmndi:BPMNDiagram"), 1)

    def test_a_file_with_no_process_is_refused(self):
        with self.assertRaises(ValueError):
            bd.laid_out(HEAD + "</definitions>\n")


class Picture(unittest.TestCase):
    def setUp(self):
        self.laid, _ = bd.laid_out(ORDER)
        self.svg, self.warnings, self.counts = bd.draw(self.laid)

    def test_it_counts_what_it_drew(self):
        self.assertEqual(self.counts, {"lanes": 2, "steps": 6, "flows": 6})
        self.assertEqual(self.warnings, [])

    def test_text_from_the_file_is_escaped(self):
        self.assertIn("Check stock &amp;", self.svg)
        ET.fromstring(self.svg.encode("utf-8"))

    def test_it_carries_the_digest_of_the_file_whatever_its_line_endings(self):
        want = hashlib.sha256(self.laid.encode("utf-8")).hexdigest()
        self.assertEqual(bd.DIGEST_RE.search(self.svg).group(1), want)
        windows, _, _ = bd.draw(self.laid.replace("\n", "\r\n"))
        self.assertEqual(bd.DIGEST_RE.search(windows).group(1), want)

    def test_it_holds_only_text_from_the_file(self):
        text = re.sub(r"<[^>]+>", " ", self.svg.split("</desc>")[1])
        for word in text.split():
            self.assertIn(word.replace("&amp;", "&"), ORDER)

    def test_a_link_event_and_a_parallel_gateway_are_drawn(self):
        text = bpmn('    <parallelGateway id="gw"/>\n'
                    '    <intermediateThrowEvent id="go" name="To billing">'
                    '<linkEventDefinition id="l"/></intermediateThrowEvent>\n'
                    '    <sequenceFlow id="f1" sourceRef="gw" targetRef="go"/>\n')
        svg, warnings, counts = bd.draw(bd.laid_out(text)[0])
        self.assertEqual((warnings, counts["steps"]), ([], 2))
        self.assertEqual(svg.count("<circle"), 2)
        self.assertEqual(svg.count('stroke-width="2.5"'), 1)

    def test_what_it_cannot_draw_is_named(self):
        text = self.laid.replace("</process>", '<dataObjectReference id="doc" name="Order form"/>'
                                 "</process>").replace(
            "    </bpmndi:BPMNPlane>", '      <bpmndi:BPMNShape id="doc_di" bpmnElement="doc">'
            '<dc:Bounds x="0" y="0" width="36" height="50"/></bpmndi:BPMNShape>\n'
            "    </bpmndi:BPMNPlane>")
        self.assertEqual(bd.draw(text)[1], ["Order form (dataObjectReference) is not drawn"])

    def test_a_file_with_no_diagram_is_refused(self):
        with self.assertRaises(ValueError):
            bd.draw(ORDER)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.src = Path(self.tmp.name) / "order-to-invoice.bpmn"
        self.src.write_text(ORDER, encoding="utf-8", newline="\n")
        self.picture = self.src.with_name("order-to-invoice-flow.svg")

    def run_script(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = bd.main([str(self.src), *args])
        return code, out.getvalue()

    def read(self, path):
        with open(path, encoding="utf-8", newline="") as f:
            return f.read()

    def test_a_dry_run_writes_nothing(self):
        code, out = self.run_script()
        self.assertEqual(code, 0)
        self.assertIn("6 steps in 2 lanes, 6 flows", out)
        self.assertIn("would lay the file out and draw order-to-invoice-flow.svg", out)
        self.assertEqual(self.read(self.src), ORDER)
        self.assertFalse(self.picture.exists())

    def test_write_lays_the_file_out_once_and_then_leaves_it_alone(self):
        self.assertEqual(self.run_script("--write")[0], 0)
        laid = self.read(self.src)
        self.assertIn("<bpmndi:BPMNDiagram", laid)
        self.assertNotIn("\r", self.read(self.picture))
        moved = laid.replace('<dc:Bounds x="', '<dc:Bounds x="1', 1)
        self.src.write_text(moved, encoding="utf-8", newline="")
        code, out = self.run_script("--write")
        self.assertNotIn("laid out", out)
        self.assertEqual(self.read(self.src), moved)
        self.assertEqual(self.run_script("--layout", "--write")[0], 0)
        self.assertEqual(self.read(self.src), laid)

    def test_a_byte_order_mark_stays_and_is_no_part_of_the_digest(self):
        self.src.write_text("\ufeff" + ORDER, encoding="utf-8", newline="\n")
        self.run_script("--write")
        laid = self.read(self.src)
        self.assertTrue(laid.startswith("\ufeff<?xml"))
        want = hashlib.sha256(laid[1:].encode("utf-8")).hexdigest()
        self.assertEqual(bd.DIGEST_RE.search(self.read(self.picture)).group(1), want)
        self.assertEqual(self.run_script("--check")[0], 0)

    def test_the_picture_is_of_the_file_as_written(self):
        self.run_script("--write")
        want = hashlib.sha256(self.read(self.src).encode("utf-8")).hexdigest()
        self.assertEqual(bd.DIGEST_RE.search(self.read(self.picture)).group(1), want)

    def test_check_tells_a_picture_that_is_behind(self):
        self.assertEqual(self.run_script("--check")[0], 1)
        self.run_script("--write")
        self.assertEqual(self.run_script("--check")[0], 0)
        self.src.write_text(self.read(self.src).replace("Ship it", "Ship it today"),
                            encoding="utf-8", newline="")
        code, out = self.run_script("--check")
        self.assertEqual((code, out.strip()),
                         (1, "order-to-invoice-flow.svg: is not what the file draws"))
        self.picture.unlink()
        self.assertIn("is missing", self.run_script("--check")[1])

    def test_out_writes_elsewhere_and_leaves_the_file_alone(self):
        other = Path(self.tmp.name) / "elsewhere.svg"
        self.assertEqual(self.run_script("--out", str(other))[0], 0)
        self.assertEqual(self.read(self.src), ORDER)
        self.assertFalse(self.picture.exists())
        want = hashlib.sha256(ORDER.encode("utf-8")).hexdigest()
        self.assertEqual(bd.DIGEST_RE.search(self.read(other)).group(1), want)

    def test_a_file_that_is_not_bpmn_exits_2(self):
        self.src.write_text("not xml", encoding="utf-8")
        self.assertEqual(self.run_script("--write")[0], 2)
        self.src.unlink()
        self.assertEqual(self.run_script()[0], 2)


if __name__ == "__main__":
    unittest.main()
