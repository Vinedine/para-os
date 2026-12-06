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


class Vault(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "CLAUDE.md").write_text("# Vault\n", encoding="utf-8")
        (self.root / "areas" / "it").mkdir(parents=True)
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

    def test_create_needs_the_it_area(self):
        shutil.rmtree(self.root / "areas" / "it")
        code, _, _ = run("create", "--vault", str(self.root))
        self.assertEqual(code, 3)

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

    def test_a_second_run_on_one_day_replaces_its_row_and_is_compared_with_it(self):
        self.add_history("| 2026-01-05 | 3% (3 of 106) | 100% | 3 | 0 | 0 | 103 | 0 |\n"
                         f"| {TODAY} | 0% (0 of 106) | 100% | 0 | 0 | 0 | 106 | 0 |")
        h = self.scan()["history"]
        self.assertTrue(h["replaces_last"])
        self.assertEqual(h["previous"], {"date": TODAY, "evidenced_pct": 0})
        self.assertEqual(h["change_points"], 1)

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
                         ["security.md"])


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


if __name__ == "__main__":
    unittest.main()
