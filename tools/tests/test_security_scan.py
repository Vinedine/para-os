#!/usr/bin/env python3
"""Tests for security_scan.py, the arithmetic of the it module's /para-security. Each one pins
a rule of the script, which is the specification.

    python3 test_security_scan.py
    py -3 test_security_scan.py

Standard library only. Every fixture is a throwaway vault in a temporary directory: nothing
reads or writes a real vault, and nothing calls a model. The date is passed in, never taken
from the clock.
"""

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "addons" / "it" / ".claude" / "skills" / "para-security" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from security_scan import PAGE, load_core, main, outcomes, percent, scan

TODAY = "2026-03-10"


def run(*argv):
    """main() with its stdout and stderr captured: (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


def put(path, text):
    """Write with LF endings. `Path.write_text` takes no `newline` before Python 3.10."""
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def mix(page):
    """Give every other line of the page a CRLF ending, and return its lines as bytes."""
    lines = page.read_bytes().split(b"\n")
    lines[:-1:2] = [l + b"\r" for l in lines[:-1:2]]
    page.write_bytes(b"\n".join(lines))
    return lines


class Vault(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "CLAUDE.md").write_text("# Vault\n", encoding="utf-8")
        (self.root / "areas" / "it").mkdir(parents=True)
        (self.root / "areas" / "it" / "brief.md").write_text("# IT\n", encoding="utf-8")
        self.page = self.root / PAGE

    def create(self):
        code, out, _ = run("create", "--vault", str(self.root), "--today", TODAY)
        self.assertEqual(code, 0)
        return json.loads(out)

    def set_row(self, oid, status, evidence="seen on the IT page", target="yes"):
        """Rewrite one outcome's row, keeping its outcome text."""
        lines = self.page.read_text(encoding="utf-8").split("\n")
        hit = [i for i, l in enumerate(lines) if l.startswith(f"| **{oid}**")]
        self.assertEqual(len(hit), 1, oid)
        head = lines[hit[0]].split(" | ")[0]
        lines[hit[0]] = f"{head} | {status} | {evidence} | {target} |"
        put(self.page, "\n".join(lines))

    def scan(self, today=TODAY):
        return scan(self.root, today)


class TheCore(unittest.TestCase):
    def test_the_core_is_six_functions_22_categories_and_106_outcomes(self):
        core = load_core()
        self.assertEqual([f["id"] for f in core["functions"]],
                         ["GV", "ID", "PR", "DE", "RS", "RC"])
        self.assertEqual(sum(len(f["categories"]) for f in core["functions"]), 22)
        self.assertEqual(len(outcomes(core)), 106)

    def test_every_outcome_id_is_unique_and_sits_under_its_function(self):
        ids = [oid for _, oid, _ in outcomes(load_core())]
        self.assertEqual(len(ids), len(set(ids)))
        for fid, oid, text in outcomes(load_core()):
            self.assertTrue(oid.startswith(fid + "."), oid)
            self.assertTrue(text and "|" not in text, oid)


class Create(Vault):
    def test_create_writes_every_outcome_as_not_known_and_in_the_target(self):
        self.assertEqual(self.create(), {"created": PAGE, "outcomes": 106})
        doc = self.scan()
        self.assertEqual(doc["problems"], [])
        self.assertEqual(doc["total"]["in_target"], 106)
        self.assertEqual(len(doc["total"]["not_known"]), 106)
        self.assertEqual(doc["total"]["evidenced_pct"], 0)
        self.assertEqual(doc["total"]["if_not_known_met_pct"], 100)
        self.assertEqual(doc["last_checked"], TODAY)

    def test_create_never_writes_over_a_page(self):
        self.page.write_text("mine\n", encoding="utf-8")
        code, _, err = run("create", "--vault", str(self.root))
        self.assertEqual(code, 4)
        self.assertIn("exists", err)
        self.assertEqual(self.page.read_text(encoding="utf-8"), "mine\n")

    def test_scan_and_create_need_the_it_page_and_name_the_module(self):
        (self.root / "areas" / "it" / "brief.md").unlink()
        for command in ("scan", "create"):
            with self.subTest(command):
                code, out, err = run(command, "--vault", str(self.root))
                self.assertEqual((code, out), (3, ""))
                self.assertIn("/para-upgrade --add it", err)

    def test_the_page_is_written_with_lf_endings(self):
        self.create()
        self.assertNotIn(b"\r", self.page.read_bytes())


class Counting(Vault):
    def setUp(self):
        super().setUp()
        self.create()

    def test_met_counts_one_partly_a_half_and_the_rest_nothing(self):
        self.set_row("GV.OC-01", "met")
        self.set_row("GV.OC-02", "partly")
        self.set_row("GV.OC-03", "not met")
        total = self.scan()["total"]
        self.assertEqual(total["evidenced"], "1.5")
        self.assertEqual(total["evidenced_pct"], 1)          # 1.5 of 106
        self.assertEqual(total["met"], 1)
        self.assertEqual(total["partly"], ["GV.OC-02"])
        self.assertEqual(total["not_met"], ["GV.OC-03"])
        self.assertEqual(len(total["not_known"]), 103)

    def test_the_ceiling_counts_every_not_known_as_met(self):
        self.set_row("GV.OC-01", "met")
        self.set_row("GV.OC-03", "not met")
        total = self.scan()["total"]
        self.assertEqual(total["if_not_known_met"], "105")   # 1 met and 104 not known
        self.assertEqual(total["if_not_known_met_pct"], 99)

    def test_an_outcome_out_of_the_target_leaves_every_count(self):
        self.set_row("GV.OC-01", "met")
        self.set_row("GV.OC-02", "not known", "", "no: no board to report to")
        total = self.scan()["total"]
        self.assertEqual(total["in_target"], 105)
        self.assertEqual(total["out_of_target"], ["GV.OC-02"])
        self.assertEqual(self.scan()["problems"], [])

    def test_counts_are_kept_per_function(self):
        self.set_row("RC.RP-01", "met")
        self.set_row("RC.RP-02", "partly")
        doc = self.scan()
        recover = next(f for f in doc["functions"] if f["id"] == "RC")
        self.assertEqual(recover["in_target"], 8)
        self.assertEqual(recover["evidenced"], "1.5")
        self.assertEqual(recover["evidenced_pct"], 19)
        govern = next(f for f in doc["functions"] if f["id"] == "GV")
        self.assertEqual(govern["evidenced"], "0")

    def test_a_function_wholly_out_of_the_target_has_no_percentage(self):
        for _, oid, _ in outcomes(load_core()):
            if oid.startswith("RC."):
                self.set_row(oid, "not known", "", "no: nothing to recover")
        recover = next(f for f in self.scan()["functions"] if f["id"] == "RC")
        self.assertEqual(recover["in_target"], 0)
        self.assertIsNone(recover["evidenced_pct"])

    def test_a_half_rounds_up(self):
        self.assertEqual(percent(1, 8), 13)
        self.assertEqual(percent(0.5, 100), 1)
        self.assertEqual(percent(1.5, 100), 2)
        self.assertIsNone(percent(0, 0))

    def test_status_and_target_are_read_whatever_their_case(self):
        self.set_row("GV.OC-01", "Met", target="Yes")
        self.set_row("GV.OC-02", "Not Known", "", "No: out of scope")
        doc = self.scan()
        self.assertEqual(doc["problems"], [])
        self.assertEqual(doc["total"]["met"], 1)


class Problems(Vault):
    def setUp(self):
        super().setUp()
        self.create()

    def kinds(self):
        return {(p["kind"], p["id"]) for p in self.scan()["problems"]}

    def edit(self, old, new):
        text = self.page.read_text(encoding="utf-8")
        self.assertIn(old, text)
        put(self.page, text.replace(old, new, 1))

    def test_a_judged_status_needs_evidence(self):
        self.set_row("GV.OC-01", "met", "")
        self.assertIn(("no_evidence", "GV.OC-01"), self.kinds())
        total = self.scan()["total"]
        self.assertEqual((total["met"], total["in_target"]), (0, 105))

    def test_a_status_outside_the_four_is_not_counted(self):
        self.set_row("GV.OC-01", "mostly")
        self.assertIn(("bad_status", "GV.OC-01"), self.kinds())
        self.assertEqual(self.scan()["total"]["in_target"], 105)

    def test_a_target_of_no_needs_its_reason(self):
        self.set_row("GV.OC-01", "not known", "", "no")
        self.assertIn(("target_no_without_reason", "GV.OC-01"), self.kinds())

    def test_a_target_that_is_neither_yes_nor_no(self):
        self.set_row("GV.OC-01", "met", target="maybe")
        self.assertIn(("bad_target", "GV.OC-01"), self.kinds())

    def test_a_removed_outcome_is_reported_missing(self):
        lines = [l for l in self.page.read_text(encoding="utf-8").split("\n")
                 if not l.startswith("| **PR.DS-11**")]
        put(self.page, "\n".join(lines))
        self.assertIn(("missing_outcome", "PR.DS-11"), self.kinds())

    def test_an_id_the_core_does_not_have(self):
        self.edit("| **GV.OC-01**", "| **GV.ZZ-01**")
        kinds = self.kinds()
        self.assertIn(("unknown_id", "GV.ZZ-01"), kinds)
        self.assertIn(("missing_outcome", "GV.OC-01"), kinds)

    def test_an_id_twice_counts_once(self):
        text = self.page.read_text(encoding="utf-8")
        row = next(l for l in text.split("\n") if l.startswith("| **GV.OC-01**"))
        put(self.page, text.replace(row, row + "\n" + row, 1))
        self.assertIn(("duplicate_id", "GV.OC-01"), self.kinds())
        self.assertEqual(self.scan()["total"]["in_target"], 106)

    def test_a_reworded_outcome_is_flagged_and_still_counted(self):
        self.edit("The organizational mission is understood", "We know our mission")
        self.assertIn(("outcome_reworded", "GV.OC-01"), self.kinds())
        self.assertEqual(self.scan()["total"]["in_target"], 106)

    def test_a_row_of_the_wrong_width_is_not_counted(self):
        self.set_row("GV.OC-01", "met", "a | b")
        self.assertIn(("malformed_row", "GV.OC-01"), self.kinds())

    def test_an_escaped_pipe_in_the_evidence_is_one_cell(self):
        self.set_row("GV.OC-01", "met", r"a \| b")
        self.assertEqual(self.scan()["problems"], [])

    def test_a_problem_carries_its_line(self):
        self.set_row("GV.OC-01", "mostly")
        problem = self.scan()["problems"][0]
        line = self.page.read_text(encoding="utf-8").split("\n")[problem["line"] - 1]
        self.assertTrue(line.startswith("| **GV.OC-01**"))


class History(Vault):
    def setUp(self):
        super().setUp()
        self.create()
        self.set_row("GV.OC-01", "met")

    def add_history(self, row):
        text = self.page.read_text(encoding="utf-8")
        head = "|---|---|---|---|---|---|---|---|\n"
        put(self.page, text.replace(head, head + row + "\n", 1))

    def test_the_first_run_has_a_row_and_nothing_to_compare(self):
        h = self.scan()["history"]
        self.assertEqual(h["row"], f"| {TODAY} | 1% (1 of 106) | 100% | 1 | 0 | 0 | 105 | 0 |")
        self.assertIsNone(h["previous"])
        self.assertIsNone(h["change_points"])
        self.assertFalse(h["replaces_last"])

    def test_a_later_run_is_compared_with_the_last_row(self):
        self.add_history("| 2026-01-05 | 0% (0 of 106) | 100% | 0 | 0 | 0 | 106 | 0 |")
        h = self.scan()["history"]
        self.assertEqual(h["previous"], {"date": "2026-01-05", "evidenced_pct": 0})
        self.assertEqual(h["change_points"], 1)

    def test_a_second_run_on_one_day_replaces_its_row_and_is_compared_with_the_day_before(self):
        self.add_history("| 2026-01-05 | 3% (3 of 106) | 100% | 3 | 0 | 0 | 103 | 0 |\n"
                         f"| {TODAY} | 0% (0 of 106) | 100% | 0 | 0 | 0 | 106 | 0 |")
        h = self.scan()["history"]
        self.assertTrue(h["replaces_last"])
        self.assertEqual(h["previous"], {"date": "2026-01-05", "evidenced_pct": 3})
        self.assertEqual(h["change_points"], -2)

    def test_a_row_with_no_percentage_is_still_a_row(self):
        self.add_history(f"| {TODAY} | - (0 of 0) | - | 0 | 0 | 0 | 0 | 106 |")
        h = self.scan()["history"]
        self.assertTrue(h["replaces_last"])
        self.assertIsNone(h["change_points"])

    def test_the_last_of_several_rows_is_the_one_compared(self):
        self.add_history("| 2026-01-05 | 40% (42 of 106) | 100% | 42 | 0 | 0 | 64 | 0 |\n"
                         "| 2026-02-05 | 3% (3 of 106) | 100% | 3 | 0 | 0 | 103 | 0 |")
        self.assertEqual(self.scan()["history"]["change_points"], -2)


class Page(Vault):
    def test_no_page_is_a_state_not_an_error(self):
        code, out, _ = run("scan", "--vault", str(self.root), "--today", TODAY)
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertFalse(doc["exists"])
        self.assertNotIn("total", doc)

    def test_the_scan_emits_only_what_the_skill_reads(self):
        self.create()
        self.assertEqual(sorted(self.scan()), ["exists", "functions", "history", "last_checked",
                                               "problems", "standard", "total"])

    def test_a_dated_line_with_an_impossible_date_is_read_as_written(self):
        self.create()
        text = self.page.read_text(encoding="utf-8").replace(TODAY, "2026-13-45")
        put(self.page, text)
        self.assertEqual(self.scan()["last_checked"], "2026-13-45")

    def test_a_page_without_its_dated_line(self):
        self.create()
        text = self.page.read_text(encoding="utf-8").replace(f"_Last checked: {TODAY}._", "")
        put(self.page, text)
        doc = self.scan()
        self.assertIsNone(doc["last_checked"])

    def test_the_scan_writes_nothing(self):
        self.create()
        before = self.page.read_bytes()
        run("scan", "--vault", str(self.root), "--today", TODAY)
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in (self.root / "areas" / "it").iterdir()),
                         ["brief.md", "security.md"])


class Judge(Vault):
    def setUp(self):
        super().setUp()
        self.create()
        self.rows = self.root / "rows.json"

    def judge(self, rows):
        put(self.rows, rows if isinstance(rows, str) else json.dumps(rows))
        return run("judge", "--vault", str(self.root), "--rows", str(self.rows))

    def row(self, oid):
        return next(l for l in self.page.read_text(encoding="utf-8").split("\n")
                    if l.startswith(f"| **{oid}**"))

    def test_judge_writes_the_rows_named_and_no_other_line(self):
        before = self.page.read_text(encoding="utf-8").split("\n")
        code, out, _ = self.judge({
            "GV.OC-01": {"status": "met", "evidence": "the mission is on the IT page"},
            "PR.AA-03": {"status": "Partly", "evidence": "off on one", "target": "no: none here"}})
        self.assertEqual((code, json.loads(out)), (0, {"judged": 2}))
        after = self.page.read_text(encoding="utf-8").split("\n")
        self.assertEqual(sum(a != b for a, b in zip(before, after)), 2)
        self.assertEqual(len(before), len(after))
        self.assertNotIn(b"\r", self.page.read_bytes())
        self.assertTrue(self.row("GV.OC-01").endswith("| met | the mission is on the IT page | yes |"))
        doc = self.scan()
        self.assertEqual(doc["problems"], [])
        self.assertEqual(doc["total"]["met"], 1)
        self.assertEqual(doc["total"]["out_of_target"], ["PR.AA-03"])

    def test_a_key_left_out_keeps_the_cell(self):
        self.set_row("GV.OC-01", "met", "first seen", "no: not ours")
        self.assertEqual(self.judge({"GV.OC-01": {"status": "partly"}})[0], 0)
        self.assertTrue(self.row("GV.OC-01").endswith("| partly | first seen | no: not ours |"))

    def test_the_outcome_text_is_written_from_the_core(self):
        put(self.page, self.page.read_text(encoding="utf-8").replace(
            "| **GV.OC-01** The organizational mission", "| **GV.OC-01** Our mission"))
        self.assertEqual([p["kind"] for p in self.scan()["problems"]], ["outcome_reworded"])
        self.assertEqual(self.judge({"GV.OC-01": {"status": "not known"}})[0], 0)
        self.assertEqual(self.scan()["problems"], [])

    def test_one_row_that_would_be_a_problem_refuses_the_whole_file(self):
        good = {"GV.OC-02": {"status": "met", "evidence": "seen"}}
        before = self.page.read_bytes()
        for bad, says in (
                ({"XX.YY-99": {"status": "met", "evidence": "seen"}}, "not an outcome of the Core"),
                ({"GV.OC-01": {"status": "done", "evidence": "seen"}}, "is not one of"),
                ({"GV.OC-01": {"status": "met"}}, "met with no evidence"),
                ({"GV.OC-01": {"status": "met", "evidence": "one\ntwo"}}, "more than one line"),
                ({"GV.OC-01": {"target": "maybe"}}, "neither yes nor no"),
                ({"GV.OC-01": {"target": "no"}}, "neither yes nor no"),
                ({"GV.OC-01": {"status": "met", "evidence": "one\rtwo"}}, "more than one line"),
                ({"GV.OC-01": {"target": "no: one\rtwo"}}, "neither yes nor no"),
                ({"GV.OC-01": {"evidence": None}}, "not text"),
                ({"GV.OC-01": {"statu": "met", "evidence": "seen"}}, "statu is not a cell"),
                ({"GV.OC-01": {"status": "met", "evidence": 3}}, "not text")):
            with self.subTest(says):
                code, out, err = self.judge({**good, **bad})
                self.assertEqual((code, out), (5, ""))
                self.assertIn(next(iter(bad)), err)
                self.assertIn(says, err)
                self.assertEqual(self.page.read_bytes(), before)

    def test_an_id_the_page_does_not_hold_once(self):
        text = self.page.read_text(encoding="utf-8")
        row = self.row("GV.OC-01") + "\n"
        for page, times in ((text.replace(row, row + row), "2 times"),
                            (text.replace(row, ""), "0 times")):
            with self.subTest(times):
                put(self.page, page)
                code, _, err = self.judge({"GV.OC-01": {"status": "not known"}})
                self.assertEqual(code, 5)
                self.assertIn(times, err)

    def test_a_row_of_the_wrong_width_needs_all_three_cells(self):
        put(self.page, self.page.read_text(encoding="utf-8").replace(
            self.row("GV.OC-01"), self.row("GV.OC-01") + " extra |"))
        self.assertEqual(self.judge({"GV.OC-01": {"status": "not known"}})[0], 5)
        code, _, _ = self.judge({"GV.OC-01": {"status": "not known", "evidence": "",
                                              "target": "yes"}})
        self.assertEqual(code, 0)
        self.assertEqual(self.scan()["problems"], [])

    def test_a_pipe_in_the_evidence_is_escaped_once(self):
        for evidence in ("a | b", r"a \| b"):
            with self.subTest(evidence):
                self.assertEqual(self.judge(
                    {"GV.OC-01": {"status": "met", "evidence": evidence}})[0], 0)
                self.assertTrue(self.row("GV.OC-01").endswith(r"| met | a \| b | yes |"))
                self.assertEqual(self.scan()["problems"], [])

    def test_a_pipe_in_the_target_is_escaped_once(self):
        for target in ("no: a | b", r"no: a \| b"):
            with self.subTest(target):
                self.assertEqual(self.judge({"GV.OC-01": {"target": target}})[0], 0)
                self.assertTrue(self.row("GV.OC-01").endswith(r"| not known | | no: a \| b |"))
                self.assertEqual(self.scan()["problems"], [])

    def test_a_pipe_in_the_status_of_a_row_out_of_the_target_is_escaped(self):
        self.assertEqual(self.judge(
            {"GV.OC-01": {"status": "a | b", "target": "no: not ours"}})[0], 0)
        self.assertTrue(self.row("GV.OC-01").endswith(r"| a \| b | | no: not ours |"))
        self.assertEqual(self.scan()["problems"], [])

    def test_a_reason_after_a_no_break_space(self):
        self.assertEqual(self.judge({"GV.OC-01": {"target": "no: no team"}})[0], 0)
        doc = self.scan()
        self.assertEqual((doc["problems"], doc["total"]["out_of_target"]), ([], ["GV.OC-01"]))

    def test_a_page_of_mixed_endings_stays_mixed(self):
        before = mix(self.page)
        self.assertEqual(self.judge({"GV.OC-01": {"status": "met", "evidence": "seen"}})[0], 0)
        after = self.page.read_bytes().split(b"\n")
        changed = [n for n, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual((len(before), len(changed)), (len(after), 1))
        self.assertEqual(before[changed[0]].endswith(b"\r"), after[changed[0]].endswith(b"\r"))

    def test_a_row_out_of_the_target_is_not_asked_for_a_status_or_evidence(self):
        self.set_row("GV.OC-01", "n/a", "", "no: not ours")
        self.assertEqual(self.scan()["problems"], [])
        self.assertEqual(self.judge({"GV.OC-01": {"target": "no: nobody to ask"}})[0], 0)
        self.assertTrue(self.row("GV.OC-01").endswith("| n/a | | no: nobody to ask |"))
        self.assertEqual(self.judge({"GV.OC-01": {"status": "met"}})[0], 0)
        self.assertEqual(self.scan()["problems"], [])
        self.assertEqual(self.judge({"GV.OC-01": {"target": "yes"}})[0], 5)

    def test_a_page_with_crlf_endings_keeps_them(self):
        before = self.page.read_bytes().replace(b"\n", b"\r\n")
        self.page.write_bytes(before)
        self.assertEqual(self.judge({"GV.OC-01": {"status": "met", "evidence": "seen"}})[0], 0)
        after = self.page.read_bytes()
        self.assertEqual(after.count(b"\r\n"), after.count(b"\n"))
        self.assertEqual(sum(a != b for a, b in zip(before.split(b"\n"), after.split(b"\n"))), 1)
        self.assertEqual(before.count(b"\n"), after.count(b"\n"))
        self.assertTrue(self.row("GV.OC-01").endswith("| met | seen | yes |"))

    def test_a_rows_file_with_a_byte_order_mark_is_read(self):
        self.rows.write_bytes(b"\xef\xbb\xbf" + json.dumps(
            {"GV.OC-01": {"status": "not met", "evidence": "seen"}}).encode("utf-8"))
        self.assertEqual(run("judge", "--vault", str(self.root), "--rows", str(self.rows))[0], 0)
        self.assertTrue(self.row("GV.OC-01").endswith("| not met | seen | yes |"))

    def test_a_rows_file_that_is_missing_or_not_an_object_of_rows(self):
        code, _, err = run("judge", "--vault", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("--rows", err)
        self.assertEqual(run("judge", "--vault", str(self.root), "--rows",
                             str(self.root / "none.json"))[0], 2)
        for rows in ("not json", "[]", '{"GV.OC-01": "met"}'):
            with self.subTest(rows):
                self.assertEqual(self.judge(rows)[0], 2)


class Count(Vault):
    LATER = "2026-04-02"

    def setUp(self):
        super().setUp()
        self.create()
        self.set_row("GV.OC-01", "met")

    def count(self, today=TODAY):
        code, out, err = run("count", "--vault", str(self.root), "--today", today)
        return code, json.loads(out), err

    def text(self):
        return self.page.read_text(encoding="utf-8")

    def history_rows(self):
        block = self.text().split("### History")[1].split("## Current profile")[0]
        return [l for l in block.split("\n") if l.startswith("| 20")]

    def test_count_writes_what_the_scan_counted(self):
        code, doc, _ = self.count(self.LATER)
        self.assertEqual(code, 0)
        text = self.text()
        self.assertIn("|---|---|---|---|\n"
                      "| Govern (GV) | 31 | 3% (1 of 31) | 100% |\n"
                      "| Identify (ID) | 21 | 0% (0 of 21) | 100% |\n", text)
        self.assertIn("| Recover (RC) | 8 | 0% (0 of 8) | 100% |\n"
                      "| **All** | 106 | 1% (1 of 106) | 100% |\n\n### History", text)
        self.assertEqual(self.history_rows(), [doc["history"]["row"]])
        self.assertIn(f"# Security profile\n\n_Last checked: {self.LATER}._\n\nHow the business", text)
        self.assertNotIn(TODAY, text)
        self.assertNotIn(b"\r", self.page.read_bytes())
        self.assertEqual(self.scan(self.LATER)["problems"], [])

    def test_count_changes_no_row_of_the_profile(self):
        profile = lambda: self.text().split("## Current profile")[1]
        rows = profile()
        self.count()
        self.assertEqual(profile(), rows)

    def test_a_second_count_on_one_day_replaces_its_rows(self):
        self.count()
        self.set_row("GV.OC-02", "met")
        code, doc, _ = self.count()
        self.assertEqual(code, 0)
        self.assertTrue(doc["history"]["replaces_last"])
        self.assertEqual(self.history_rows(),
                         [f"| {TODAY} | 2% (2 of 106) | 100% | 2 | 0 | 0 | 104 | 0 |"])
        self.assertEqual(self.text().count("| **All** |"), 1)
        self.assertEqual(self.text().count("| Govern (GV) |"), 1)

    def test_a_later_day_adds_its_row_after_the_last(self):
        self.count()
        self.set_row("GV.OC-02", "partly")
        _, doc, _ = self.count(self.LATER)
        self.assertEqual(doc["history"]["change_points"], 0)
        self.assertEqual([r.split(" | ")[0] for r in self.history_rows()],
                         [f"| {TODAY}", f"| {self.LATER}"])

    def test_what_stands_between_the_two_tables_is_kept(self):
        tier = "**Tier 1, Partial.** Managed case by case."
        put(self.page, self.text().replace("\n### History", f"\n{tier}\n\n### History"))
        self.count()
        self.count(self.LATER)
        self.assertEqual(self.text().count(f"| 100% |\n\n{tier}\n\n### History"), 1)

    def test_a_function_out_of_the_target_shows_no_percentage(self):
        for _, oid, _ in outcomes(load_core()):
            if oid.startswith("RC."):
                self.set_row(oid, "not known", "", "no: nothing to recover")
        self.assertEqual(self.count()[0], 0)
        self.assertIn("| Recover (RC) | 0 | - (0 of 0) | - |", self.text())

    def test_count_writes_nothing_while_a_problem_is_left(self):
        self.set_row("GV.OC-02", "done")
        before = self.page.read_bytes()
        code, doc, err = self.count(self.LATER)
        self.assertEqual(code, 5)
        self.assertEqual([p["kind"] for p in doc["problems"]], ["bad_status"])
        self.assertIn("nothing written", err)
        self.assertEqual(self.page.read_bytes(), before)

    def test_count_needs_both_tables_on_the_page(self):
        for head, name in (("| Function | In target |", "Score"), ("| Date | Evidenced |", "History")):
            with self.subTest(name):
                put(self.page, self.text().replace(head, "| Was | here |", 1))
                before = self.page.read_bytes()
                code, _, err = self.count(self.LATER)
                self.assertEqual(code, 5)
                self.assertIn(f"the {name} table is not on the page", err)
                self.assertEqual(self.page.read_bytes(), before)

    def test_a_table_without_its_rule_line_still_gets_its_rows(self):
        put(self.page, self.text().replace("proves met |\n|---|---|---|---|\n", "proves met |\n", 1))
        self.assertEqual(self.count()[0], 0)
        self.assertIn("proves met |\n| Govern (GV) | 31 |", self.text())

    def test_count_finds_a_table_whose_header_a_formatter_padded(self):
        pad = lambda line: "| " + " | ".join(c.strip().ljust(24) for c in line[1:-1].split("|")) + " |"
        text = self.text().replace("\n|---|---|---|---|\n", "\n| --- | :-- | --- | --: |\n", 1)
        for head in ("| Function | In target |", "| Date | Evidenced |"):
            line = next(l for l in text.split("\n") if l.startswith(head))
            text = text.replace(line, pad(line), 1)
        put(self.page, text)
        code, doc, _ = self.count(self.LATER)
        self.assertEqual(code, 0)
        self.assertIn("| --- | :-- | --- | --: |\n| Govern (GV) | 31 | 3% (1 of 31) | 100% |\n",
                      self.text())
        self.assertEqual(self.history_rows(), [doc["history"]["row"]])

    def test_count_keeps_the_crlf_endings_of_a_page(self):
        self.page.write_bytes(self.page.read_bytes().replace(b"\n", b"\r\n"))
        profile = lambda: self.page.read_bytes().split(b"## Current profile")[1]
        rows = profile()
        self.assertEqual(self.count(self.LATER)[0], 0)
        raw = self.page.read_bytes()
        self.assertEqual(raw.count(b"\r\n"), raw.count(b"\n"))
        self.assertIn(b"| **All** | 106 | 1% (1 of 106) | 100% |\r\n\r\n### History", raw)
        self.assertIn(f"_Last checked: {self.LATER}._\r\n".encode("utf-8"), raw)
        self.assertEqual(profile(), rows)

    def test_count_leaves_a_page_of_mixed_endings_mixed(self):
        before = Counter(mix(self.page))
        self.assertEqual(self.count(self.LATER)[0], 0)
        after = Counter(self.page.read_bytes().split(b"\n"))
        self.assertEqual([l.rstrip(b"\r") for l in before - after],
                         [f"_Last checked: {TODAY}._".encode("utf-8")])
        self.assertEqual(sum((after - before).values()), 9)    # 7 Score rows, 1 History, the date


class Calls(Vault):
    def test_a_folder_that_is_no_vault(self):
        (self.root / "CLAUDE.md").unlink()
        code, _, err = run("scan", "--vault", str(self.root))
        self.assertEqual(code, 2)
        self.assertIn("not a vault root", err)

    def test_a_date_that_is_no_date(self):
        code, _, err = run("scan", "--vault", str(self.root), "--today", "tomorrow")
        self.assertEqual(code, 2)
        self.assertIn("not a date", err)

    def test_without_a_date_the_clock_dates_the_run(self):
        code, _, _ = run("create", "--vault", str(self.root))
        self.assertEqual(code, 0)
        code, out, _ = run("scan", "--vault", str(self.root))
        self.assertEqual(code, 0)
        doc = json.loads(out)
        self.assertRegex(doc["history"]["row"], r"^\| \d{4}-\d{2}-\d{2} \|")

    def test_judge_and_count_need_the_page(self):
        for command in (("judge", "--rows", "rows.json"), ("count",)):
            with self.subTest(command[0]):
                code, _, err = run(*command, "--vault", str(self.root))
                self.assertEqual(code, 3)
                self.assertIn("`create` comes first", err)


if __name__ == "__main__":
    unittest.main()
