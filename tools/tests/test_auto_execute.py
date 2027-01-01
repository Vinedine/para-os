#!/usr/bin/env python3
"""Tests for auto_execute.py. Each pins a rule its docstring states: every refusal of `run`,
the lines it adds to a page, the quarantine and its manifest, a byte-identical restore that demotes its action, the
ledger both paths write, the promotion offer, the proposal and its item states, and purge.

    python3 test_auto_execute.py
    py -3 test_auto_execute.py

Standard library only. Every vault here is synthetic, built in a temporary folder, and
scanned by the real triage_scan.py, whose saved copy `run` reads.
"""

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "base" / ".claude" / "skills" / "para-triage" / "scripts"))

import auto_execute  # noqa: E402
import triage_scan  # noqa: E402


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


DUP = b"same bytes\n" * 20


def call(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = auto_execute.main([str(a) for a in argv])
    return code, json.loads(out.getvalue())


class Executor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "paraos"
        self.vault = self.tmp / "north"
        write(self.vault, "CLAUDE.md", "# north Vault Conventions\n")
        for p in ("projects", "areas", "triage"):
            (self.vault / p).mkdir(parents=True, exist_ok=True)
        write(self.vault, "triage/dup.pdf", DUP.decode())
        write(self.vault, "projects/site/dup.pdf", DUP.decode())
        write(self.vault, "triage/noise.md", "A newsletter.\n")
        write(self.vault, "triage/invoice.md", "Pay the host by Friday.\n")
        write(self.vault, "triage/linked.md", "Linked from a project.\n")
        write(self.vault, "projects/site/README.md", "See [it](../../triage/linked.md).\n")

    def scan(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            triage_scan.main(["--vault", str(self.vault), "--paraos-home", str(self.home)])
        return json.loads(out.getvalue())["saved_to"]

    def decide(self, rows, name=None):
        name = name or f"{self.vault.name}-decisions.json"
        return write(self.home, f"cache/triage/{name}", json.dumps(rows))

    def switch_on(self, *actions):
        for a in actions:
            self.assertEqual(call("switch", "--vault-name", "north", "--on", a,
                                  "--paraos-home", self.home)[0], 0)

    def run_all(self, rows, cap=25):
        return call("run", "--scan", self.scan(), "--decisions", self.decide(rows),
                    "--cap", cap, "--paraos-home", self.home)

    ROWS = [{"item": "dup.pdf", "action": "Delete (duplicate)",
             "survivor": "projects/site/dup.pdf"},
            {"item": "noise.md", "action": "Dismiss (noise)"},
            {"item": "invoice.md", "action": "Delete (duplicate)", "hold": "money owed"},
            {"item": "linked.md", "action": "Delete (duplicate)"}]

    def test_only_switched_on_unheld_unlinked_items_are_quarantined(self):
        self.switch_on("Delete (duplicate)")
        code, out = self.run_all(self.ROWS)
        self.assertEqual(code, 0)
        self.assertEqual(out["acted"], [{"item": "dup.pdf", "action": "Delete (duplicate)"}])
        reasons = {r["item"]: r["reason"] for r in out["refused"]}
        self.assertIn("not switched on", reasons["noise.md"])
        self.assertEqual(reasons["invoice.md"], "money owed")
        self.assertEqual(reasons["linked.md"], "other files link to it")
        self.assertFalse((self.vault / "triage" / "dup.pdf").exists())
        manifest = json.loads((Path(out["quarantine"]) / "manifest.json").read_text())
        self.assertEqual(manifest["items"][0]["file"]["md5"],
                         auto_execute.hashlib.md5(DUP).hexdigest())
        proposal = Path(out["proposal"]).read_text()
        self.assertIn("| invoice.md | Delete (duplicate) |  | money owed |", proposal)

    def test_refusals_outside_triage_after_a_change_past_the_cap_and_never_types(self):
        self.switch_on("Delete (duplicate)", "Dismiss (noise)")
        saved = self.scan()
        write(self.vault, "triage/noise.md", "Edited after the scan.\n")
        rows = [{"item": "../CLAUDE.md", "action": "Delete (duplicate)"},
                {"item": "noise.md", "action": "Dismiss (noise)"},
                {"item": "dup.pdf", "action": "Add register row"},
                {"item": "invoice.md", "action": "Dismiss (noise)"},
                {"item": "dup.pdf", "action": "Delete (duplicate)"}]
        code, out = call("run", "--scan", saved, "--decisions", self.decide(rows),
                         "--cap", 1, "--paraos-home", self.home)
        reasons = [r["reason"] for r in out["refused"]]
        self.assertEqual(reasons, ["not a loose file of the scan's triage/",
                                   "changed since the scan", "Add register row is never unattended",
                                   "over the run's cap of 1"])
        self.assertEqual([a["item"] for a in out["acted"]], ["invoice.md"])

    def test_a_duplicate_the_scan_finds_no_byte_match_for_is_refused(self):
        self.switch_on("Delete (duplicate)")
        write(self.vault, "areas/mail/sources/full.md", "A filed mail.\n" * 20)
        write(self.vault, "triage/shorter.md", "A filed mail.\n" * 19)
        code, out = self.run_all([{"item": "shorter.md", "action": "Delete (duplicate)",
                                   "survivor": "areas/mail/sources/full.md"}])
        self.assertEqual(out["refused"], [{"item": "shorter.md",
                                           "reason": "no byte match for it stays"}])
        self.assertTrue((self.vault / "triage" / "shorter.md").exists())

    def test_of_two_identical_items_the_second_stays(self):
        self.switch_on("Delete (duplicate)")
        write(self.vault, "triage/a.md", "Only these two.\n" * 20)
        write(self.vault, "triage/b.md", "Only these two.\n" * 20)
        rows = [{"item": n, "action": "Delete (duplicate)"} for n in ("a.md", "b.md")]
        code, out = self.run_all(rows)
        self.assertEqual(out["acted"], [rows[0]])
        self.assertEqual(out["refused"], [{"item": "b.md", "reason": "no byte match for it stays"}])
        self.assertTrue((self.vault / "triage" / "b.md").exists())

    def test_a_match_gone_since_the_scan_is_no_match(self):
        self.switch_on("Delete (duplicate)")
        saved = self.scan()
        os.remove(self.vault / "projects/site/dup.pdf")
        decisions = self.decide([{"item": "dup.pdf", "action": "Delete (duplicate)"}])
        _, out = call("run", "--scan", saved, "--decisions", decisions, "--paraos-home", self.home)
        self.assertEqual(out["acted"], [])
        self.assertTrue((self.vault / "triage" / "dup.pdf").exists())

    def test_a_row_naming_no_item_refuses_the_run_before_anything_moves(self):
        self.switch_on("Dismiss (noise)")
        code, out = self.run_all([{"item": "noise.md", "action": "Dismiss (noise)"},
                                  {"action": "Dismiss (noise)"}])
        self.assertEqual(code, 3)
        self.assertIn("naming no item", out["refused"])
        self.assertTrue((self.vault / "triage" / "noise.md").exists())

    def test_a_run_that_dies_after_a_move_leaves_a_manifest_restore_reads(self):
        self.switch_on("Dismiss (noise)")
        saved = self.scan()
        decisions = self.decide([{"item": n, "action": "Dismiss (noise)"}
                                 for n in ("noise.md", "invoice.md")])
        real = auto_execute.item_record

        def dies_on_the_second(path):
            if path.name == "invoice.md":
                raise RuntimeError("no disk")
            return real(path)

        with mock.patch.object(auto_execute, "item_record", side_effect=dies_on_the_second):
            with self.assertRaises(RuntimeError):
                call("run", "--scan", saved, "--decisions", decisions, "--paraos-home", self.home)
        self.assertFalse((self.vault / "triage" / "noise.md").exists())
        run = next((self.home / "quarantine" / "north").iterdir()).name
        code, _ = call("restore", "--vault-name", "north", "--run", run, "--paraos-home", self.home)
        self.assertEqual(code, 0)
        self.assertTrue((self.vault / "triage" / "noise.md").exists())

    def test_a_run_consumes_its_decisions_file(self):
        self.switch_on("Delete (duplicate)")
        saved = self.scan()
        decisions = self.decide(self.ROWS)
        code, out = call("run", "--scan", saved, "--decisions", decisions,
                         "--paraos-home", self.home)
        self.assertEqual(code, 0)
        self.assertTrue(Path(out["quarantine"], "manifest.json").is_file())
        self.assertFalse(decisions.exists())

    def test_a_decisions_file_older_than_the_scan_is_refused_and_removed(self):
        self.switch_on("Delete (duplicate)")
        decisions = self.decide(self.ROWS)
        old = time.time() - 86400
        os.utime(decisions, (old, old))
        code, out = call("run", "--scan", self.scan(), "--decisions", decisions,
                         "--paraos-home", self.home)
        self.assertEqual(code, 3)
        self.assertIn("not written this run", out["refused"])
        self.assertTrue((self.vault / "triage" / "dup.pdf").exists())
        self.assertFalse(decisions.exists())

    def test_a_file_that_is_no_decisions_file_is_never_removed(self):
        self.switch_on("Delete (duplicate)")
        old = time.time() - 86400
        for rel in ("auto-triage.off", "cache/triage/notes.json", "elsewhere/north-decisions.json",
                    "cache/triage/south-decisions.json"):
            path = write(self.home, rel, "[]")
            os.utime(path, (old, old))
            with self.subTest(rel):
                code, out = call("run", "--scan", self.scan(), "--decisions", path,
                                 "--paraos-home", self.home)
                self.assertEqual(code, 3)
                self.assertIn("refused", out)
                self.assertTrue(path.exists())
                path.unlink()

    def test_another_runs_lock_refuses_the_whole_run(self):
        self.switch_on("Delete (duplicate)")
        write(self.home, "run.lock", json.dumps(
            {"holder": "someone-else", "run": "para-ingest", "since": "now",
             "touched": time.time()}))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "this-run"}):
            code, out = self.run_all(self.ROWS)
        self.assertEqual(code, 3)
        self.assertIn("holds the run lock", out["refused"])
        self.assertTrue((self.vault / "triage" / "dup.pdf").exists())

    def test_the_kill_switch_and_a_shared_vault_refuse_the_whole_run(self):
        self.switch_on("Delete (duplicate)")
        write(self.home, "auto-triage.off", "")
        self.assertEqual(self.run_all(self.ROWS)[0], 3)
        os.remove(self.home / "auto-triage.off")
        write(self.vault, "CLAUDE.md", "# north\n\n## Who writes this vault\n\n| a | b |\n")
        code, out = self.run_all(self.ROWS)
        self.assertEqual(code, 3)
        self.assertIn("roster", out["refused"])
        self.assertTrue((self.vault / "triage" / "dup.pdf").exists())

    def test_restore_is_byte_identical_and_demotes(self):
        self.switch_on("Delete (duplicate)", "Dismiss (noise)")
        _, out = self.run_all(self.ROWS[:2])
        code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                          "--item", "dup.pdf", "--paraos-home", self.home)
        self.assertEqual(code, 0)
        self.assertEqual((self.vault / "triage" / "dup.pdf").read_bytes(), DUP)
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["on"], ["Dismiss (noise)"])
        self.assertEqual(status["runs"][0]["acted"],
                         {"Delete (duplicate)": 1, "Dismiss (noise)": 1})
        chosen = [ln["chosen"] for ln in auto_execute.State(str(self.home), "north").decisions()]
        self.assertEqual(chosen, ["Delete (duplicate)", "Dismiss (noise)", "restored"])
        code, _ = call("restore", "--vault-name", "north", "--run", out["run"],
                       "--item", "dup.pdf", "--paraos-home", self.home)
        self.assertEqual(code, 3)

    def test_the_printed_restore_command_runs_for_a_vault_name_with_a_space(self):
        self.vault = self.vault.rename(self.tmp / "Home Admin")
        call("switch", "--vault-name", "Home Admin", "--on", "Dismiss (noise)",
             "--paraos-home", self.home)
        self.run_all(self.ROWS[1:2])
        _, status = call("status", "--vault-name", "Home Admin", "--paraos-home", self.home)
        printed = status["runs"][0]["restore"]
        self.assertNotIn("\\", printed)
        *launcher, script, command = shlex.split(printed)[:-4]
        self.assertEqual(launcher, ["py", "-3"] if os.name == "nt" else ["python3"])
        self.assertTrue(Path(script).samefile(auto_execute.__file__))
        code, back = call(command, *shlex.split(printed)[-4:], "--paraos-home", self.home)
        self.assertEqual((code, back["restored"][0]["item"]), (0, "noise.md"))

    def test_a_restored_file_whose_bytes_differ_fails(self):
        self.switch_on("Delete (duplicate)")
        _, out = self.run_all(self.ROWS[:1])
        write(out["quarantine"], "files/dup.pdf", "tampered\n")
        code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                          "--paraos-home", self.home)
        self.assertEqual(code, 4)
        self.assertIn("md5", back["failed"][0]["reason"])

    def test_status_names_each_proposed_item_and_record_retires_the_proposal(self):
        _, out = self.run_all(self.ROWS)
        write(self.vault, "triage/invoice.md", "Changed.\n")
        os.remove(self.vault / "triage" / "linked.md")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        states = {i["item"]: i["state"] for i in status["proposal"]["items"]}
        self.assertIsNone(status["nothing_new"])
        args = ("status", "--vault-name", "north", "--vault", self.vault,
                "--paraos-home", self.home)
        self.assertFalse(call(*args)[1]["nothing_new"])
        os.remove(self.vault / "triage" / "invoice.md")
        self.assertTrue(call(*args)[1]["nothing_new"])
        write(self.vault, "triage/invoice.md", "Changed.\n")
        self.assertEqual(states, {"dup.pdf": "unchanged", "noise.md": "unchanged",
                                  "invoice.md": "changed", "linked.md": "missing"})
        for name in ("dup.pdf", "noise.md"):
            os.remove(self.vault / "triage" / name)
        rows = self.decide([{"item": "dup.pdf", "recommended": "Delete (duplicate)",
                             "chosen": "Delete (duplicate)"}], "chosen.json")
        code, rec = call("record", "--vault-name", "north", "--decisions", rows,
                         "--paraos-home", self.home)
        self.assertEqual((code, rec["recorded"]), (0, 1))
        proposal = Path(status["proposal"]["path"])
        self.assertEqual(rec["closed"], [str(proposal.parent / "decided" / proposal.name)])
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertIsNone(status["proposal"])

    def test_record_closes_a_superseded_proposal_and_keeps_one_still_waiting(self):
        _, out = self.run_all(self.ROWS)
        newest = Path(out["proposal"])
        older = newest.parent / "north-20000101-0000.md"
        shutil.copy(newest, older)
        code, rec = call("record", "--vault-name", "north", "--decisions", self.decide([]),
                         "--paraos-home", self.home)
        self.assertEqual(rec["closed"], [str(newest.parent / "decided" / older.name)])
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["proposal"]["path"], str(newest))

    def test_an_item_the_decisions_leave_out_is_proposed_and_is_nothing_new(self):
        args = ("status", "--vault-name", "north", "--vault", self.vault,
                "--paraos-home", self.home)
        self.switch_on("Dismiss (noise)")
        _, out = self.run_all(self.ROWS[:3])
        self.assertEqual(out["skipped"], ["linked.md"])
        _, status = call(*args)
        self.assertIn({"item": "linked.md", "state": "unchanged"}, status["proposal"]["items"])
        self.assertTrue(status["nothing_new"])
        write(self.vault, "triage/linked.md", "Changed.\n")
        self.assertFalse(call(*args)[1]["nothing_new"])

    def test_a_file_changed_or_added_after_the_scan_is_not_proposed_as_left_out(self):
        saved = self.scan()
        write(self.vault, "triage/linked.md", "Changed after the scan.\n")
        write(self.vault, "triage/late.md", "Arrived after the scan.\n")
        _, out = call("run", "--scan", saved, "--decisions", self.decide(self.ROWS[:3]),
                      "--paraos-home", self.home)
        _, status = call("status", "--vault-name", "north", "--vault", self.vault,
                         "--paraos-home", self.home)
        self.assertEqual({i["item"] for i in status["proposal"]["items"]},
                         {"dup.pdf", "noise.md", "invoice.md"})
        self.assertFalse(status["nothing_new"])

    def test_a_left_out_file_that_cannot_be_read_does_not_stop_the_run(self):
        self.switch_on("Dismiss (noise)")
        read = Path.read_bytes

        def held_open(path):
            if path.name == "linked.md":
                raise PermissionError(13, "held open by another program")
            return read(path)

        for since in ("the scan", "the last look at it"):
            with self.subTest(since=since):
                write(self.vault, "triage/noise.md", "Newsletter.\n")
                saved = self.scan()
                scan = json.loads(Path(saved).read_text("utf-8"))
                if since == "the scan":
                    scan["snapshot"] = {p: None if p.endswith("linked.md") else d
                                        for p, d in scan["snapshot"].items()}
                Path(saved).write_text(json.dumps(scan), encoding="utf-8")
                decided = self.decide([r for r in self.ROWS if r["item"] == "noise.md"])
                with mock.patch.object(Path, "read_bytes", held_open) if since == "the scan" else \
                        mock.patch.object(auto_execute, "item_record", side_effect=lambda p, real=auto_execute.item_record:
                                          held_open(p) if p.name == "linked.md" else real(p)):
                    _, out = call("run", "--scan", saved, "--decisions", decided,
                                  "--paraos-home", self.home)
                self.assertEqual([a["item"] for a in out["acted"]], ["noise.md"])
                self.assertNotIn("linked.md", out["skipped"])
                time.sleep(1.1)    # a run is named by its second

    def test_an_empty_decisions_list_proposes_every_item_and_moves_nothing(self):
        self.switch_on("Dismiss (noise)")
        _, out = self.run_all([])
        self.assertEqual((out["acted"], out["quarantine"]), ([], None))
        _, status = call("status", "--vault-name", "north", "--vault", self.vault,
                         "--paraos-home", self.home)
        self.assertEqual(len(status["proposal"]["items"]), 4)
        self.assertTrue(status["nothing_new"])

    def test_a_pdfs_markdown_twin_is_no_new_item(self):
        for name in ("dup.pdf", "noise.md", "invoice.md", "linked.md"):
            os.remove(self.vault / "triage" / name)
        write(self.vault, "triage/scan.pdf", "%PDF\n")
        write(self.vault, "triage/scan.md", "The extracted text.\n")
        self.run_all([{"item": "scan.pdf", "action": "Keep it"}])
        _, status = call("status", "--vault-name", "north", "--vault", self.vault,
                         "--paraos-home", self.home)
        self.assertTrue(status["nothing_new"])

    def test_status_reads_no_proposal_of_a_vault_whose_name_extends_this_one(self):
        write(self.home, "cache/triage/proposals/north-east-20261018-1200.md", "x\n")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertIsNone(status["proposal"])

    def test_an_offer_needs_fifty_decisions_at_ninety_five_percent(self):
        def ledger(accepted, rejected):
            rows = [{"item": f"i{n}", "recommended": "Dismiss (noise)",
                     "chosen": "Dismiss (noise)" if n < accepted else "Leave in triage"}
                    for n in range(accepted + rejected)]
            call("record", "--vault-name", "north", "--decisions",
                 self.decide(rows, "ledger.json"), "--paraos-home", self.home)
            return call("status", "--vault-name", "north", "--paraos-home", self.home)[1]
        self.assertEqual(ledger(45, 0)["offers"], [])
        self.assertEqual(ledger(5, 0)["offers"], ["Dismiss (noise)"])
        self.switch_on("Dismiss (noise)")
        self.assertEqual(call("status", "--vault-name", "north",
                              "--paraos-home", self.home)[1]["offers"], [])

    def test_a_decision_with_no_recommendation_counts_toward_no_offer(self):
        rows = [{"item": f"i{n}", "recommended": "Dismiss (noise)", "chosen": "Dismiss (noise)"}
                for n in range(50)]
        rows.append({"item": "odd", "recommended": None, "chosen": "Dismiss (noise)"})
        call("record", "--vault-name", "north", "--decisions", self.decide(rows),
             "--paraos-home", self.home)
        self.assertEqual(call("status", "--vault-name", "north", "--paraos-home", self.home)
                         [1]["offers"], ["Dismiss (noise)"])

    def note(self, name, sender, marked=""):
        write(self.vault, f"triage/{name}", f"# Club evening\n\n- **Source:** connector "
              f"(Box@Example.org)\n- **From:** Club <{sender}>\n{marked}- **Link:** "
              f"https://m.example/{name}\n\nCome along.\n")

    def record(self, rows, *extra):
        return call("record", "--vault-name", "north", "--decisions",
                    self.decide(rows, "chosen.json"), *extra, "--paraos-home", self.home)[1]

    def noise(self, item, sender, mailbox="box@example.org", chosen="Dismiss (noise)"):
        return {"item": item, "recommended": chosen, "chosen": chosen, "from": sender,
                "mailbox": mailbox}

    def test_unattended_dismissals_of_one_domain_are_offered_as_a_domain_until_the_next_record(self):
        self.note("a.md", "Campaigns@clubapp.example")
        self.note("b.md", "noreply@clubapp.example")
        self.switch_on("Dismiss (noise)")
        _, out = self.run_all([{"item": "a.md", "action": "Dismiss (noise)"},
                               {"item": "b.md", "action": "Dismiss (noise)"}])
        manifest = json.loads((Path(out["quarantine"]) / "manifest.json").read_text())
        self.assertEqual(manifest["items"][0]["from"], "campaigns@clubapp.example")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        [offer] = status["exclusion_offers"]
        self.assertEqual((offer["mailbox"], offer["entry"], offer["items"]),
                         ("box@example.org", {"domain": "clubapp.example"}, ["a.md", "b.md"]))
        self.assertEqual(offer["senders"], ["campaigns@clubapp.example", "noreply@clubapp.example"])
        self.record([{"item": "x", "recommended": "File it", "chosen": "File it"}])
        self.assertEqual(call("status", "--vault-name", "north", "--paraos-home", self.home)
                         [1]["exclusion_offers"], [])

    def test_a_second_noise_dismissal_of_one_address_offers_it_until_the_file_holds_it(self):
        self.assertEqual(self.record([self.noise("a", "x@club.example")])["exclusion_offers"], [])
        self.assertEqual(self.record([self.noise("b", "x@club.example", chosen="Note to triage"),
                                      self.noise("c", "x@club.example", "other@example.org")])
                         ["exclusion_offers"], [])
        [offer] = self.record([self.noise("d", "X@Club.example")])["exclusion_offers"]
        self.assertEqual((offer["entry"], offer["items"]), ({"from": "x@club.example"}, ["a", "d"]))
        code, added = call("add-exclusion", "--mailbox", "box@example.org", "--from",
                           "x@club.example", "--reason", "Club mail. Accepted risk: none",
                           "--paraos-home", self.home)
        self.assertEqual((code, added["backup"]), (0, None))
        self.assertEqual(self.record([self.noise("e", "x@club.example")])["exclusion_offers"], [])

    def test_a_dismissal_the_mailbox_marked_as_a_persons_counts_toward_no_offer(self):
        person = "- **Marked:** CATEGORY_PERSONAL\n"
        self.note("a.md", "ann@firm.example", person)
        self.note("b.md", "bo@firm.example", person)
        self.switch_on("Dismiss (noise)")
        _, out = self.run_all([{"item": "a.md", "action": "Dismiss (noise)"},
                               {"item": "b.md", "action": "Dismiss (noise)"}])
        manifest = json.loads((Path(out["quarantine"]) / "manifest.json").read_text())
        self.assertEqual(manifest["items"][0]["marked"], "category_personal")
        self.assertEqual(call("status", "--vault-name", "north", "--paraos-home", self.home)
                         [1]["exclusion_offers"], [])
        rows = [dict(self.noise("c", "ann@firm.example"), marked="Category_Personal"),
                dict(self.noise("c2", "ann@firm.example"),
                     marked="IMPORTANT, CATEGORY_PERSONAL, INBOX"),
                dict(self.noise("d", "ann@firm.example"), marked="CATEGORY_UPDATES")]
        self.assertEqual(self.record(rows)["exclusion_offers"], [])
        [offer] = self.record([self.noise("e", "ann@firm.example")])["exclusion_offers"]
        self.assertEqual((offer["entry"], offer["items"]), ({"from": "ann@firm.example"}, ["d", "e"]))

    def test_a_sender_held_under_the_mailbox_in_other_case_is_not_offered(self):
        write(self.home, "triage-exclusions.json", json.dumps(
            {"Box@Example.org": [{"from": "x@club.example", "reason": "r"}]}))
        rows = [self.noise("a", "x@club.example"), self.noise("b", "x@club.example")]
        self.assertEqual(self.record(rows)["exclusion_offers"], [])

    def test_record_takes_a_staged_notes_sender_from_the_scan(self):
        self.note("a.md", "news@club.example", "- **Marked:** CATEGORY_UPDATES\n")
        rows = [{"item": "a.md", "recommended": "Dismiss (noise)", "chosen": "Dismiss (noise)"}]
        self.record(rows, "--scan", self.scan())
        line = auto_execute.State(self.home, "north").decisions()[-1]
        self.assertEqual((line["from"], line["mailbox"], line["marked"]),
                         ("news@club.example", "box@example.org", "category_updates"))

    def test_record_keeps_the_operators_why_only_on_a_changed_decision(self):
        self.record([
            {"item": "a.md", "recommended": "Add action", "chosen": "Dismiss (noise)",
             "why": "  club mail never needs an action "},
            {"item": "b.md", "recommended": "File it", "chosen": "File it", "why": "fine"},
            {"item": "c.md", "recommended": "File it", "chosen": "Leave in triage", "why": " "},
            {"item": "d.md", "recommended": "File it", "chosen": "Leave in triage"}])
        lines = {ln["item"]: ln for ln in auto_execute.State(self.home, "north").decisions()}
        self.assertEqual(lines["a.md"]["why"], "club mail never needs an action")
        self.assertEqual([i for i in "bcd" if "why" in lines[f"{i}.md"]], [])

    def test_a_group_domain_on_every_mailbox_holds_its_subdomains(self):
        write(self.home, "triage-exclusions.json", json.dumps(
            {"*": [{"group": "Clubs", "any": [{"domain": "club.example"}], "reason": "r"}]}))
        rows = [self.noise("a", "x@mail.club.example"), self.noise("b", "x@mail.club.example")]
        self.assertEqual(self.record(rows)["exclusion_offers"], [])

    def test_add_exclusion_backs_the_file_up_first_and_refuses_one_that_does_not_parse(self):
        path = self.home / "triage-exclusions.json"
        args = ("add-exclusion", "--mailbox", "Box@Example.org", "--reason", "r",
                "--paraos-home", self.home)
        call(*args, "--domain", "one.example")
        before = path.read_bytes()
        code, out = call(*args, "--domain", "two.example")
        self.assertEqual(code, 0)
        self.assertEqual(Path(out["backup"]).name, f"triage-exclusions.json.bak-"
                         f"{auto_execute.now_stamp()[:8]}")
        self.assertEqual(Path(out["backup"]).read_bytes(), before)
        _, again = call(*args, "--domain", "three.example")
        self.assertEqual(Path(out["backup"]).read_bytes(), before)
        self.assertRegex(Path(again["backup"]).name, r"\.bak-\d{8}-\d{6}$")
        entries = json.loads(path.read_text(encoding="utf-8"))["box@example.org"]
        self.assertEqual([e["domain"] for e in entries], ["one.example", "two.example",
                                                         "three.example"])
        self.assertEqual(set(entries[0]), {"domain", "reason", "added"})
        path.write_text("{ broken", encoding="utf-8")
        self.assertEqual(call(*args, "--domain", "four.example")[0], 3)
        self.assertEqual(path.read_text(encoding="utf-8"), "{ broken")

    def test_only_the_unattended_types_can_be_switched_on(self):
        code, out = call("switch", "--vault-name", "north", "--on", "Add register row",
                         "--paraos-home", self.home)
        self.assertEqual(code, 3)
        self.switch_on("File it", "Update existing", "Add action")

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.vault, check=True, capture_output=True,
                              text=True).stdout

    def init_git(self):
        self.git("init", "-q")
        for kv in ("user.name=t", "user.email=t@example.invalid", "gc.auto=0", "maintenance.auto=false",
                   "core.autocrlf=false"):
            self.git("config", *kv.split("="))   # no detached run writes into .git during cleanup
        self.git("add", "-A")
        self.git("commit", "-qm", "start")

    def test_a_git_vault_is_left_for_the_operator_to_commit(self):
        self.init_git()
        self.switch_on("Delete (duplicate)")
        _, out = self.run_all(self.ROWS[:1])
        self.assertNotIn("commit", out)
        self.assertEqual(self.git("log", "-1", "--format=%s").strip(), "start")
        self.assertEqual(self.git("status", "--porcelain").strip(), "D triage/dup.pdf")
        call("restore", "--vault-name", "north", "--run", out["run"], "--paraos-home", self.home)
        self.assertEqual(self.git("status", "--porcelain"), "")

    FILE = {"item": "linked.md", "action": "File it", "entity": "projects/site",
            "name": "brief.md"}

    def test_file_it_files_into_an_entitys_sources_repoints_its_link_and_commits_those_paths(self):
        self.init_git()
        write(self.vault, "triage/invoice.md", "Paid, the operator notes.\n")
        self.switch_on("File it")
        code, out = self.run_all([self.FILE])
        self.assertEqual((code, out["acted"]), (0, [{"item": "linked.md", "action": "File it"}]))
        self.assertTrue((self.vault / "projects/site/sources/brief.md").is_file())
        self.assertFalse((self.vault / "triage/linked.md").exists())
        self.assertEqual((self.vault / "projects/site/README.md").read_text(),
                         "See [it](sources/brief.md).\n")
        self.assertEqual(self.git("log", "-1", "--format=%h").strip(), out["commit"])
        self.assertEqual(sorted(self.git("show", "--name-only", "--no-renames", "--format=",
                                         "HEAD").split()),
                         ["projects/site/README.md", "projects/site/sources/brief.md",
                          "triage/linked.md"])
        self.assertEqual(self.git("status", "--porcelain").strip(), "M triage/invoice.md")

    def test_file_it_refuses_a_missing_entity_a_bad_name_a_taken_target_and_a_changed_item(self):
        self.init_git()
        for n in "abcdefg":
            write(self.vault, f"triage/{n}.md", f"Item {n}.\n")
        write(self.vault, "projects/site/sources/f.md", "Already filed.\n")
        self.switch_on("File it")
        saved = self.scan()
        write(self.vault, "triage/g.md", "Edited after the scan.\n")
        names = {"a": "a.md", "b": "sub/b.md", "c": "../c.md", "d": ".d.md", "e": "e.txt",
                 "f": "f.md", "g": "g.md"}
        rows = [dict(self.FILE, item=f"{n}.md", name=name) for n, name in names.items()]
        rows[0]["entity"] = "projects/nope"
        code, out = call("run", "--scan", saved, "--decisions", self.decide(rows),
                         "--paraos-home", self.home)
        bad_name = "is not a bare file name with the item's extension"
        self.assertEqual([r["reason"] for r in out["refused"]],
                         ["projects/nope is no project, area or idea of this vault",
                          f"sub/b.md {bad_name}", f"../c.md {bad_name}", f".d.md {bad_name}",
                          f"e.txt {bad_name}", "projects/site/sources/f.md exists",
                          "changed since the scan"])
        self.assertEqual((out["acted"], "commit" in out), ([], False))
        self.assertEqual(self.git("log", "-1", "--format=%s").strip(), "start")
        self.assertTrue(all((self.vault / f"triage/{n}.md").is_file() for n in names))

    def test_file_it_leaves_a_record_with_an_open_box_for_the_operator(self):
        self.init_git()
        boxes = ("- [ ] a", "- Koen\n  - [ ] a", "* [ ] a", "1. [ ] a", "> - [ ] a")
        names = [f"call-{n}.md" for n in range(len(boxes))]
        for name, box in zip(names, boxes):
            write(self.vault, f"triage/{name}", f"# Call\n\n{box}\n")
        write(self.vault, "triage/done.md", "# Call\n\n- [x] a\n\n```\n- [ ] sample\n```\n")
        self.switch_on("File it")
        _, out = self.run_all([dict(self.FILE, item=n, name=n) for n in [*names, "done.md"]])
        self.assertEqual([(r["item"], r["reason"]) for r in out["refused"]],
                         [(n, "it holds an open checkbox, which filing makes a plain bullet") for n in names])
        self.assertEqual([a["item"] for a in out["acted"]], ["done.md"])

    def test_file_it_not_switched_on_outside_git_or_in_a_repo_above_the_vault_is_refused(self):
        self.switch_on("Dismiss (noise)")
        self.assertEqual(self.run_all([self.FILE])[1]["refused"][0]["reason"],
                         "File it is not switched on for this vault")
        self.switch_on("File it")
        outside = "File it runs only in a vault whose root is a git working tree, with no " \
                  "program named in its own git settings"
        self.assertEqual(self.run_all([self.FILE])[1]["refused"][0]["reason"], outside)
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        self.assertEqual(self.run_all([self.FILE])[1]["refused"][0]["reason"], outside)
        self.assertTrue((self.vault / "triage/linked.md").is_file())

    def test_a_name_git_would_read_as_a_pattern_commits_that_file_alone(self):
        write(self.vault, "projects/site/sources/note 1.md", "Filed earlier.\n")
        self.init_git()
        write(self.vault, "projects/site/sources/note 1.md", "The operator's edit.\n")
        self.switch_on("File it")
        _, out = self.run_all([dict(self.FILE, item="noise.md", name="note [1].md")])
        self.assertIsNotNone(out["commit"])
        self.assertEqual(self.git("-c", "core.quotePath=false", "status", "--porcelain").strip(),
                         'M "projects/site/sources/note 1.md"')

    def test_restoring_a_filed_item_moves_it_back_demotes_file_it_and_commits(self):
        self.init_git()
        self.switch_on("File it", "Dismiss (noise)")
        _, out = self.run_all([self.FILE])
        code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                          "--paraos-home", self.home)
        self.assertEqual((code, back["failed"]), (0, []))
        self.assertEqual((self.vault / "triage/linked.md").read_text(), "Linked from a project.\n")
        self.assertEqual((self.vault / "projects/site/README.md").read_text(),
                         "See [it](../../triage/linked.md).\n")
        self.assertEqual(self.git("log", "-1", "--format=%h %s").strip(),
                         f"{back['commit']} Restore unattended triage {out['run']}")
        self.assertEqual(self.git("status", "--porcelain"), "")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["on"], ["Dismiss (noise)"])

    def test_a_filed_item_gone_from_its_entity_is_not_restored(self):
        self.init_git()
        self.switch_on("File it")
        _, out = self.run_all([self.FILE])
        os.remove(self.vault / "projects/site/sources/brief.md")
        code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                          "--paraos-home", self.home)
        self.assertEqual(code, 4)
        self.assertIn("nothing to move", back["failed"][0]["reason"])
        self.assertNotIn("commit", back)

    def test_a_link_file_it_could_not_rewrite_is_reported(self):
        self.init_git()
        self.switch_on("File it")
        link = "../../triage/linked.md"
        (self.vault / "projects/site/README.md").write_bytes(f"café [it]({link}).\n".encode("cp1252"))
        _, out = self.run_all([self.FILE])
        self.assertEqual(out["acted"], [{"item": "linked.md", "action": "File it"}])
        self.assertEqual(out["missed"], [{"item": "linked.md", "file": "projects/site/README.md",
                                          "href": link}])

    def test_a_move_that_fails_holds_its_item_and_the_run_still_writes_its_manifest(self):
        self.init_git()
        self.switch_on("File it", "Dismiss (noise)")
        saved = self.scan()
        decisions = self.decide([{"item": "noise.md", "action": "Dismiss (noise)"}, self.FILE])
        locked = OSError("the file is in use")
        with mock.patch.object(auto_execute, "move", side_effect=locked):
            code, out = call("run", "--scan", saved, "--decisions", decisions,
                             "--paraos-home", self.home)
        self.assertEqual((code, out["acted"]), (0, [{"item": "noise.md",
                                                     "action": "Dismiss (noise)"}]))
        self.assertEqual(out["refused"], [{"item": "linked.md",
                                           "reason": "could not move it: the file is in use"}])
        self.assertTrue(Path(out["quarantine"], "manifest.json").is_file())
        self.assertIn("could not move it", Path(out["proposal"]).read_text())
        self.assertFalse(decisions.exists())

    def test_a_restore_whose_move_fails_reports_it_and_marks_the_rest(self):
        self.switch_on("Delete (duplicate)", "Dismiss (noise)")
        _, out = self.run_all(self.ROWS[:2])
        real = shutil.move

        def locked_unless_noise(src, dst):
            if "noise" not in src:
                raise OSError("the file is in use")
            return real(src, dst)

        with mock.patch.object(auto_execute.shutil, "move", locked_unless_noise):
            code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                              "--paraos-home", self.home)
        self.assertEqual(back["failed"], [{"item": "dup.pdf", "reason": "the file is in use"}])
        self.assertEqual([r["item"] for r in back["restored"]], ["noise.md"])
        code, again = call("restore", "--vault-name", "north", "--run", out["run"],
                           "--paraos-home", self.home)
        self.assertEqual(([r["item"] for r in again["restored"]], again["failed"]),
                         (["dup.pdf"], []))

    def test_a_commit_git_refuses_leaves_the_filed_item_moved_and_says_so(self):
        self.init_git()
        self.switch_on("File it")
        real = auto_execute.git
        with mock.patch.object(auto_execute, "git",
                               lambda root, a: None if "commit" in a else real(root, a)):
            code, out = self.run_all([self.FILE])
        self.assertEqual((code, out["commit"]), (0, None))
        self.assertTrue((self.vault / "projects/site/sources/brief.md").is_file())

    PAGE = ("# Actions\n\n## Open\n\n- [ ] **Chase the permit** with the town hall\n"
            "  - Asked on Monday.\n- [ ] Order the sign\n- [x] Paint \u2705 2026-01-02\n\n"
            "## Later\n\n```markdown\n- [ ] a sample\n```\n")
    PERMIT = "- [ ] **Chase the permit** with the town hall"

    def lines_vault(self, page=PAGE, on=("Update existing", "Add action")):
        write(self.vault, "projects/site/actions.md", page)
        write(self.vault, "projects/site/brief.md", "# Site\n\n- Permit: asked for\n")
        write(self.vault, "areas/network/ana-reyes.md", "# Ana Reyes\n\n## Next actions\n")
        self.init_git()
        for name in ("reply", "ask"):
            self.mail_note(name)
        self.switch_on(*on)

    def mail_note(self, name):
        write(self.vault, f"triage/{name}.md", "\n".join((
            f"# {name}", "", "- **Source:** gmail (me@example.org)",
            "- **From:** Ana Reyes <ana@town.example>", "- **Received:** 2026-01-05T10:00:00+01:00",
            "- **Routed:** north", "- **Content:** the whole thread",
            f"- **Link:** https://mail.google.com/mail/u/0/#all/{name}", "- **Message id:** m1", "",
            "The permit is granted.", "")))

    def line(self, action, text, under, page="projects/site/actions.md"):
        return {"action": action, "page": page, "under": under, "text": text}

    def update(self, text="Permit granted, says the town hall.", under=PERMIT, item="reply.md",
               page="projects/site/actions.md", **more):
        return {"item": item, "action": "Update existing", **more,
                "lines": [self.line("Update existing", text, under, page)]}

    def add(self, text="Collect the permit at the desk", under="## Open", item="ask.md",
            page="projects/site/actions.md"):
        return {"item": item, "action": "Add action",
                "lines": [self.line("Add action", text, under, page)]}

    def page(self, rel="projects/site/actions.md"):
        return (self.vault / rel).read_bytes().decode("utf-8")

    def stamp(self, source):
        return f"_(unattended triage {auto_execute.datetime.now().date().isoformat()}, {source})_"

    def mail(self, name):
        return f"[mail](https://mail.google.com/mail/u/0/#all/{name}) from ana@town.example"

    def refused_line(self, row):
        code, out = self.run_all([row])
        self.assertEqual((code, out["acted"], "commit" in out), (0, [], False))
        self.assertTrue((self.vault / "triage" / row["item"]).is_file())
        return out["refused"][0]["reason"]

    def test_a_note_and_an_action_each_add_one_line_in_one_commit_and_restore_byte_for_byte(self):
        for page in (self.PAGE, self.PAGE.replace("\n", "\r\n"), "\ufeff" + self.PAGE):
            with self.subTest(page=page[:12]):
                for name in ("reply", "ask"):
                    (self.vault / f"triage/{name}.md").unlink(missing_ok=True)
                self.lines_vault(page)
                _, out = self.run_all([self.update(), self.add()])
                eol = "\r\n" if "\r\n" in page else "\n"
                asked = f"  - Asked on Monday.{eol}"
                done = f"- [x] Paint \u2705 2026-01-02{eol}"
                self.assertEqual(self.page(), page.replace(asked, (
                    f"{asked}  - Permit granted, says the town hall. "
                    f"{self.stamp(self.mail('reply'))}{eol}")).replace(done, (
                        f"{done}- [ ] Collect the permit at the desk{eol}"
                        f"  - {self.stamp(self.mail('ask'))}{eol}")))
                self.assertEqual(out["acted"][0], {
                    "item": "reply.md", "action": "Update existing",
                    "wrote": [{"page": "projects/site/actions.md",
                               "text": "Permit granted, says the town hall."}]})
                self.assertFalse((self.vault / "triage/reply.md").exists())
                self.assertEqual(self.git("log", "-1", "--format=%h %s").strip(),
                                 f"{out['commit']} Unattended triage {out['run']}: add 2 line(s)")
                self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD").split(),
                                 ["projects/site/actions.md"])
                _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
                self.assertEqual(len(status["runs"][-1]["wrote"]), 2)
                code, back = call("restore", "--vault-name", "north", "--run", out["run"],
                                  "--paraos-home", self.home)
                self.assertEqual((code, back["failed"], back["lines_left"]), (0, [], []))
                self.assertEqual(self.page(), page)
                self.assertTrue((self.vault / "triage/reply.md").is_file())
                self.assertEqual(self.git("status", "--porcelain", "projects"), "")
                _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
                self.assertEqual(status["on"], [])
                time.sleep(1.1)   # a run is named for its second

    def test_a_line_goes_under_an_empty_heading_a_brief_item_and_past_a_fenced_sample(self):
        self.lines_vault()
        self.mail_note("brief")
        self.mail_note("later")
        _, out = self.run_all([
            self.add(page="areas/network/ana-reyes.md", under="## Next actions"),
            self.add("Ask for the sign's size", item="later.md", under="## Later"),
            self.update(item="brief.md", page="projects/site/brief.md",
                        under="- Permit: asked for")])
        self.assertEqual(out["refused"], [])
        self.assertEqual(self.page("areas/network/ana-reyes.md"),
                         "# Ana Reyes\n\n## Next actions\n\n- [ ] Collect the permit at the desk\n"
                         f"  - {self.stamp(self.mail('ask'))}\n")
        self.assertIn("## Later\n\n- [ ] Ask for the sign's size\n", self.page())
        self.assertIn("- Permit: asked for\n  - Permit granted", self.page("projects/site/brief.md"))

    def test_a_line_is_refused_by_what_it_says(self):
        self.lines_vault()
        for text, why in (
                ("", "empty or over"), ("x" * 301, "empty or over"),
                ("One\n- [ ] two", "a line break"), ("Hid\u202eden", "hidden character"),
                ("See https://pay.example/x", "a web address"), ("See pay.example/x", "a web address"),
                ("See [it](https://pay.example)", "outside the vault"),
                ("See [it](../nope/brief.md)", "which is not there"),
                ("<b>Granted</b>", "markup"), ("They ask \u20ac 40", "an amount"),
                ("They ask 40 euro", "an amount"), ("Call 0475 12 34 56", "a long number"),
                ("Use BE68 5390 0754 7034", "a long number"),
                ("Granted \u2705", "a marker"), ("[x] Granted", "a marker"),
                ("- Granted", "a marker"), ("## Granted", "a marker"),
                ("asked on monday.", "says it already")):
            with self.subTest(text=text[:30]):
                self.assertIn(why, self.refused_line(self.update(text)))
        ok = "Granted 2026-01-05, see [the brief](brief.md) and 20260105 Permit.pdf, room 12"
        self.assertEqual(self.run_all([self.update(ok)])[1]["refused"], [])

    def test_a_line_is_refused_by_where_it_goes(self):
        self.lines_vault()
        write(self.vault, "projects/site/sources/brief.md", "- a source\n")
        for more, why in (
                ({"page": "CLAUDE.md"}, "is no brief"), ({"page": "../north/CLAUDE.md"}, "is no brief"),
                ({"page": "projects/site/../../CLAUDE.md"}, "is no brief"),
                ({"page": "projects/site/README.md"}, "is no brief"),
                ({"page": "projects/site/sources/brief.md"}, "is no brief"),
                ({"page": ""}, "no page"), ({"page": "projects/nope/actions.md"}, "is no brief"),
                ({"page": "areas/network/bo.md"}, "does not exist"),
                ({"under": "- [ ] Nothing like it"}, "0 times"), ({"under": ""}, "0 times"),
                ({"under": "- [ ] a sample"}, "0 times"),
                ({"under": "- [x] Paint \u2705 2026-01-02"}, "open list item only"),
                ({"under": "## Open"}, "open list item only")):
            with self.subTest(**more):
                self.assertIn(why, self.refused_line(self.update(**more)))
        self.assertIn("a heading only", self.refused_line(self.add(under=self.PERMIT)))
        self.assertIn("holds no actions", self.refused_line(self.add(page="projects/site/brief.md")))
        self.assertIn("staged mail note", self.refused_line(self.update(item="noise.md")))
        write(self.vault, "projects/site/actions.md", self.PAGE + "The operator is typing.\n")
        self.assertIn("has not committed", self.refused_line(self.update()))

    def test_an_action_is_refused_at_the_cap_on_a_restricted_card_and_in_a_never_folder(self):
        write(self.vault, "CLAUDE.md", "# north Vault Conventions\n\n"
              "### Where a checkbox may live\n\n| Bucket | `actions.md` | State |\n|---|---|---|\n"
              "| `areas/network/` | relationship only | open |\n| `areas/crm/` | never | elsewhere |\n")
        write(self.vault, "areas/crm/actions.md", "# CRM\n\n## Open\n")
        self.lines_vault("# Actions\n\n## Open\n\n" + "".join(f"- [ ] Step {n}\n" for n in range(8)))
        self.assertIn("cap of 8", self.refused_line(self.add()))
        self.assertIn("not take every action", self.refused_line(
            self.add(page="areas/network/ana-reyes.md", under="## Next actions")))
        self.assertIn("not take every action", self.refused_line(self.add(page="areas/crm/actions.md")))
        wait = "Waiting on [Ana](../../areas/network/ana-reyes.md): the permit (since 2026-01-05)"
        self.assertEqual(self.run_all([self.add(wait)])[1]["refused"], [])

    def test_a_line_needs_its_own_switch_and_a_git_vault(self):
        self.lines_vault(on=("Update existing", "File it"))
        self.assertIn("not switched on", self.refused_line(self.add()))
        for row in (self.line("Add action", "Read it", "## Open"),
                    self.line("Dismiss (noise)", "Read it", "## Open"),
                    self.line(["Add action"], "Read it", "## Open")):
            self.assertIn("not switched on", self.refused_line(dict(self.FILE, lines=[row])))
        for lines in (None, [], "text", ["text"], [self.line("Update existing", "x", "y")] * 11):
            self.refused_line(dict(self.update(), lines=lines))
        shutil.rmtree(self.vault / ".git", ignore_errors=True)
        with mock.patch.object(auto_execute, "in_git", return_value=False):
            self.assertIn("git working tree", self.refused_line(self.update()))

    def test_a_filed_meeting_adds_its_lines_linking_it_and_a_restore_takes_all_back(self):
        self.lines_vault(on=("File it", "Update existing", "Add action"))
        step = "**Change the sign** as agreed \U0001f4c5 2026-02-01"
        row = dict(self.FILE, name="20260105 Town hall - Permit (1).md", lines=[
            self.line("Update existing", "Permit agreed.", self.PERMIT),
            self.line("Add action", step, "## Open"),
            self.line("Update existing", "Green, not blue.", f"- [ ] {step}"),
            self.line("Update existing", "Agreed in the meeting.", "- Permit: asked for",
                      "projects/site/brief.md")])
        _, out = self.run_all([row])
        self.assertEqual((out["refused"], out["missed"]), ([], []))
        self.assertEqual(len(out["acted"][0]["wrote"]), 4)
        link = self.stamp("[20260105 Town hall - Permit (1).md]"
                          "(sources/20260105%20Town%20hall%20-%20Permit%20%281%29.md)")
        self.assertIn(f"  - Permit agreed. {link}\n", self.page())
        self.assertIn(f"- [ ] {step}\n  - {link}\n  - Green, not blue.\n", self.page())
        self.assertIn("file 1 item(s), add 4 line(s)", self.git("log", "-1", "--format=%s"))
        _, back = call("restore", "--vault-name", "north", "--run", out["run"],
                       "--paraos-home", self.home)
        self.assertEqual((back["failed"], back["lines_left"]), ([], []))
        self.assertEqual(back["restored"][0]["demoted"], ["File it", "Update existing", "Add action"])
        self.assertEqual(self.page(), self.PAGE)
        self.assertEqual(self.page("projects/site/brief.md"), "# Site\n\n- Permit: asked for\n")
        self.assertTrue((self.vault / "triage/linked.md").is_file())
        self.assertEqual(self.git("status", "--porcelain", "projects", "triage/linked.md"), "")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["on"], [])

    def test_one_line_refused_holds_the_item_and_writes_nothing(self):
        self.lines_vault(on=("File it", "Update existing", "Add action"))
        row = dict(self.FILE, lines=[self.line("Update existing", "Permit agreed.", self.PERMIT),
                                     self.line("Add action", "Pay 40 euro", "## Open")])
        self.assertIn("an amount", self.refused_line(row))
        self.assertEqual(self.page(), self.PAGE)
        self.assertFalse((self.vault / "projects/site/sources/brief.md").exists())

    def test_a_filed_item_without_lines_needs_no_other_switch(self):
        self.lines_vault(on=("File it",))
        self.assertEqual(self.run_all([self.FILE])[1]["acted"],
                         [{"item": "linked.md", "action": "File it"}])

    def test_a_line_edited_since_stays_and_a_failed_move_takes_or_puts_the_line_back(self):
        self.lines_vault()
        locked = mock.patch.object(auto_execute.shutil, "move", side_effect=OSError("in use"))
        with locked:
            _, out = self.run_all([self.update()])
        self.assertIn("could not move it", out["refused"][0]["reason"])
        self.assertEqual(self.page(), self.PAGE)
        _, out = self.run_all([self.update()])
        written = self.page()
        back = ("restore", "--vault-name", "north", "--run", out["run"], "--paraos-home", self.home)
        with locked:
            self.assertEqual(call(*back)[0], 4)
        self.assertEqual(self.page(), written)
        write(self.vault, "projects/site/actions.md", written.replace("granted", "refused"))
        code, result = call(*back)
        self.assertEqual((code, [r["item"] for r in result["lines_left"]]), (0, ["reply.md"]))
        self.assertIn("Permit refused", self.page())

    def test_a_held_line_is_shown_in_the_proposal(self):
        self.lines_vault()
        _, out = self.run_all([self.update("Granted | today", hold="a deadline")])
        self.assertIn("| reply.md | Update existing; projects/site/actions.md: Granted \\| today |  "
                      "| a deadline |", Path(out["proposal"]).read_text(encoding="utf-8"))

    def test_file_it_reaches_a_part_of_an_entity_with_a_brief_of_its_own(self):
        write(self.vault, "areas/apis/ship/brief.md", "# Ship\n")
        write(self.vault, "areas/apis/loose/notes.md", "No brief.\n")
        write(self.vault, "areas/apis/sources/old/brief.md", "# Old\n")
        self.init_git()
        self.switch_on("File it")
        for entity in ("areas/apis/loose", "areas/apis/sources/old", "areas/apis/../apis/ship",
                       "areas/apis//ship"):
            self.assertIn("is no project", self.refused_line(dict(self.FILE, entity=entity)))
        _, out = self.run_all([dict(self.FILE, entity="areas/apis/ship")])
        self.assertEqual(out["refused"], [])
        self.assertTrue((self.vault / "areas/apis/ship/sources/brief.md").is_file())

    def undo(self, run, *more):
        return call("restore", "--vault-name", "north", "--run", run, *more,
                    "--paraos-home", self.home)[1]

    STEP = "- [ ] Collect the permit at the desk"

    def test_an_older_undo_leaves_an_action_a_later_run_wrote_under(self):
        self.lines_vault()
        self.mail_note("later")
        _, first = self.run_all([self.add()])
        time.sleep(1.1)
        self.switch_on("Update existing", "Add action")
        self.run_all([self.update("Desk opens at nine.", self.STEP, item="later.md")])
        written = self.page()
        back = self.undo(first["run"])
        self.assertEqual(self.page(), written)
        self.assertEqual([ln["item"] for ln in back["lines_left"]], ["ask.md"])

    def later_under(self):
        self.lines_vault()
        self.mail_note("later")
        _, out = self.run_all([self.add(), self.update("Desk opens at nine.", self.STEP,
                                                       item="later.md")])
        return out

    def test_an_item_another_wrote_under_is_undone_after_it(self):
        out = self.later_under()
        written = self.page()
        back = self.undo(out["run"], "--item", "ask.md")
        self.assertEqual((back["restored"], self.page()), ([], written))
        self.assertIn("later.md wrote under its line", back["failed"][0]["reason"])
        for name in ("later.md", "ask.md"):
            self.assertEqual(self.undo(out["run"], "--item", name)["failed"], [])
        self.assertEqual(self.page(), self.PAGE)

    def test_an_item_another_wrote_beside_is_undone_alone(self):
        for first, second in ((self.add(), self.add("Order a new sign", item="second.md")),
                              (self.update(), self.update("The clerk is away.", item="second.md"))):
            with self.subTest(action=first["action"]):
                self.lines_vault()
                self.mail_note("second")
                _, out = self.run_all([first, second])
                back = self.undo(out["run"], "--item", first["item"])
                self.assertEqual((back["failed"], back["lines_left"]), ([], []))
                self.assertNotIn(first["lines"][0]["text"], self.page())
                self.assertIn(second["lines"][0]["text"], self.page())
                time.sleep(1.1)    # a run is named by its second

    def test_an_item_another_wrote_under_past_its_own_note_is_undone_after_it(self):
        self.lines_vault()
        self.mail_note("later")
        mine = self.add()
        mine["lines"].append(self.line("Update existing", "Desk closes at noon.", self.STEP))
        _, out = self.run_all([mine, self.update("Desk opens at nine.", self.STEP, item="later.md")])
        written = self.page()
        back = self.undo(out["run"], "--item", "ask.md")
        self.assertIn("later.md wrote under its line", back["failed"][0]["reason"])
        self.assertEqual(self.page(), written)

    def test_a_note_indented_by_a_tab_under_an_added_note_keeps_it(self):
        self.lines_vault()
        _, out = self.run_all([self.update()])
        text = "Permit granted, says the town hall."
        page = "".join(ln + ("\t- mine\n" if text in ln else "")
                       for ln in self.page().splitlines(keepends=True))
        write(self.vault, "projects/site/actions.md", page)
        self.assertEqual(len(self.undo(out["run"])["lines_left"]), 1)
        self.assertEqual(self.page(), page)

    def test_a_move_git_refused_is_committed_whole_by_the_operator(self):
        self.init_git()
        self.switch_on("File it")
        real = auto_execute.git
        with mock.patch.object(auto_execute, "git",
                               lambda root, a: None if "commit" in a else real(root, a)):
            _, out = self.run_all([self.FILE])
        self.assertIsNone(out["commit"])
        filed = json.loads(Path(out["quarantine"], "manifest.json").read_text("utf-8"))["items"][0]["filed"]
        self.git("commit", "-qam", "mine")
        self.assertIn(filed, self.git("-c", "core.quotePath=false", "ls-tree", "-r", "--name-only", "HEAD"))
        self.assertNotIn("triage/linked.md", self.git("ls-tree", "-r", "--name-only", "HEAD"))

    def test_undoing_a_run_takes_out_the_later_line_first(self):
        out = self.later_under()
        self.assertEqual((self.undo(out["run"])["lines_left"], self.page()), ([], self.PAGE))

    def test_undo_commits_no_edit_of_the_operators_and_no_untracked_note(self):
        self.lines_vault()
        _, out = self.run_all([self.add()])
        write(self.vault, "projects/site/actions.md", self.page() + "- [ ] Half writ\n")
        back = self.undo(out["run"])
        self.assertEqual(self.page(), self.PAGE + "- [ ] Half writ\n")
        self.assertNotIn("Half writ", self.git("log", "-p"))
        self.assertNotIn("triage/ask.md", self.git("log", "--name-only", "--format="))
        self.assertEqual((back["uncommitted"], "commit" in back),
                         (["projects/site/actions.md"], False))

    def test_file_it_and_its_undo_commit_no_page_the_operator_was_editing(self):
        self.init_git()
        readme = "projects/site/README.md"
        write(self.vault, readme, "See [it](../../triage/linked.md).\nHalf writ\n")
        self.switch_on("File it")
        _, out = self.run_all([self.FILE])
        self.assertEqual(self.page(readme), "See [it](sources/brief.md).\nHalf writ\n")
        self.assertNotIn("Half writ", self.git("log", "-p"))
        self.assertEqual(out["uncommitted"], [readme])
        back = self.undo(out["run"])
        self.assertNotIn("Half writ", self.git("log", "-p"))
        self.assertEqual(back["uncommitted"], [readme])

    def test_undo_commits_no_edit_to_a_filed_document(self):
        self.init_git()
        self.switch_on("File it")
        _, out = self.run_all([self.FILE])
        write(self.vault, "projects/site/sources/brief.md", "Half writ\n")
        back = self.undo(out["run"])
        self.assertNotIn("Half writ", self.git("log", "-p"))
        self.assertIn("projects/site/sources/brief.md", back["uncommitted"])

    def test_a_row_with_no_usable_action_holds_its_item_alone(self):
        self.switch_on("Dismiss (noise)", "Delete (duplicate)")
        code, out = self.run_all([self.ROWS[1], {"item": "invoice.md", "action": None},
                                  self.ROWS[0]])
        self.assertEqual((code, [a["item"] for a in out["acted"]]), (0, ["noise.md", "dup.pdf"]))
        self.assertEqual(out["refused"], [{"item": "invoice.md",
                                           "reason": "no action is never unattended"}])

    def test_a_line_is_refused_on_a_page_that_instructs_sessions_or_leaves_the_vault(self):
        self.lines_vault()
        write(self.vault, "areas/network/claude.md", "# Claude\n\n## Next actions\n")
        outside = self.tmp / "outside"
        write(outside, "actions.md", self.PAGE)
        away = self.vault / "areas" / "away"
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(outside), str(away))
        else:
            os.symlink(outside, away, target_is_directory=True)
        for page in ("areas/network/claude.md", "areas/away/actions.md"):
            with self.subTest(page=page):
                self.assertIn("is no brief", self.refused_line(self.add(page=page)))
        self.assertEqual((outside / "actions.md").read_text(encoding="utf-8"), self.PAGE)

    def test_a_refused_commit_is_reported_and_its_undo_leaves_the_page_clean(self):
        self.lines_vault()
        real = auto_execute.git
        with mock.patch.object(auto_execute, "git",
                               lambda root, a: None if "commit" in a else real(root, a)):
            _, out = self.run_all([self.add()])
        self.assertIn("projects/site/actions.md", out["uncommitted"])
        manifest = json.loads(Path(out["quarantine"], "manifest.json").read_text("utf-8"))
        self.assertTrue(manifest["items"][0]["uncommitted"])
        self.undo(out["run"])
        self.assertEqual(self.page(), self.PAGE)
        self.assertEqual(self.git("status", "--porcelain", "projects"), "")

    def test_nothing_a_refused_commit_left_is_in_the_operators_next_commit(self):
        page = "projects/site/actions.md"
        self.lines_vault()
        real = auto_execute.git
        with mock.patch.object(auto_execute, "git",
                               lambda root, a: None if "commit" in a else real(root, a)):
            _, out = self.run_all([self.add()])
        write(self.vault, page, self.page() + "My own line.\n")
        self.undo(out["run"])
        self.git("commit", "-qm", "mine", "--allow-empty")
        self.assertNotIn("Collect the permit", self.git("show", f"HEAD:{page}"))

    def test_undo_after_a_refused_commit_keeps_the_filed_document_in_git(self):
        write(self.vault, ".gitignore", "sources/\n")   # git refuses to add the filed copy
        self.init_git()
        self.switch_on("File it")
        _, out = self.run_all([self.FILE])
        self.assertIsNone(out["commit"])
        self.undo(out["run"])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_undo_takes_a_line_out_of_a_loose_list(self):
        page = "# A\n\n## Open\n\n- [ ] One\n\n  - a detail of One\n"
        self.lines_vault(page)
        _, out = self.run_all([self.add()])
        self.assertNotEqual(self.page(), page)
        self.assertEqual(self.undo(out["run"])["lines_left"], [])
        self.assertEqual(self.page(), page)

    def test_a_restore_whose_commit_is_refused_says_so(self):
        self.lines_vault()
        _, out = self.run_all([self.add()])
        real = auto_execute.git
        with mock.patch.object(auto_execute, "git",
                               lambda root, a: None if "commit" in a else real(root, a)):
            back = self.undo(out["run"])
        self.assertIn("projects/site/actions.md", back["uncommitted"])

    def test_no_line_is_written_inside_an_html_comment(self):
        page = ("# A\n\n## Open\n\n- [ ] One\n<!--\n- [ ] Old\n\n## Later\n-->\n\n"
                "## Next\n\n- [ ] Two <!-- why\n-->\n")
        self.lines_vault(page)
        self.assertIn("0 times", self.refused_line(self.add(under="## Later")))
        self.assertIn("inside a comment", self.refused_line(self.add(under="## Next")))
        self.assertEqual(self.run_all([self.add()])[1]["refused"], [])
        self.assertIn("- [ ] One\n- [ ] Collect the permit at the desk\n", self.page())

    def test_purge_trashes_only_expired_runs(self):
        self.switch_on("Delete (duplicate)")
        _, out = self.run_all(self.ROWS[:1])
        manifest = Path(out["quarantine"]) / "manifest.json"
        with mock.patch.object(auto_execute, "trash", return_value=True) as trash:
            self.assertEqual(call("purge", "--paraos-home", self.home)[1]["trashed"], [])
            old = time.time() - 40 * 86400
            os.utime(manifest, (old, old))
            self.assertEqual(call("purge", "--paraos-home", self.home)[1]["trashed"],
                             [out["quarantine"]])
            trash.assert_called_once()

    def test_a_run_clears_the_oldest_expired_runs_the_operator_was_shown(self):
        self.switch_on("Delete (duplicate)")
        write(self.home, "cache/triage/decisions/south.jsonl",
              '{"date": "2020-02-01", "path": "interactive"}\n')
        runs = [write(self.home, f"quarantine/south/{day}-000000/manifest.json", "{}")
                for day in ("20200101", "20200102", "20200103", "20200301")]
        past = time.time() - 40 * 86400
        for manifest in runs[:2] + runs[3:]:
            os.utime(manifest, (past, past))
        with mock.patch.object(auto_execute, "trash",
                               side_effect=lambda folder, wait: not shutil.rmtree(folder)) as trash:
            with mock.patch.object(auto_execute, "PURGE_MOST", 1):
                self.assertEqual(self.run_all(self.ROWS[:1])[1]["purged"], 1)
            self.assertEqual(self.run_all(self.ROWS[:1])[1]["purged"], 1)
        self.assertEqual([c[0][0].name for c in trash.call_args_list],
                         ["20200101-000000", "20200102-000000"])
        self.assertEqual({c[0][1] for c in trash.call_args_list}, {auto_execute.TRASH_WAIT})
        self.assertTrue(runs[2].is_file() and runs[3].is_file())
        with mock.patch.object(auto_execute, "purge", side_effect=OSError):
            self.assertEqual(self.run_all(self.ROWS[:1])[1]["purged"], 0)


class OutsideNames(unittest.TestCase):
    """A name or a link a mail suggested, checked before anything is opened or moved."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "north"
        write(self.root, "projects/site/brief.md", "# Site\n")
        write(self.root, "triage/mail.md", "Hello.\n")
        write(self.root.parent, "other/secret.md", "x\n")

    def refusal(self, name):
        return auto_execute.filing_refusal(
            self.root, {"entity": "projects/site", "name": name}, "mail.md", {"projects/site"})

    def test_nothing_is_filed_under_a_name_sessions_read_as_instructions(self):
        self.assertIsNone(self.refusal("20300101 Acme - Offer.md"))
        for name in ("CLAUDE.md", "claude.md", "CLAUDE.local.md", "AGENTS.md"):
            self.assertIn("instructions", self.refusal(name) or "", name)

    def test_nothing_is_filed_through_a_sources_folder_that_leads_out(self):
        sources, outside = self.root / "projects/site/sources", self.root.parent / "other"
        if os.name == "nt":    # a junction, which needs no right to make
            subprocess.run(["cmd", "/c", "mklink", "/J", str(sources), str(outside)],
                           check=True, capture_output=True)
        else:
            sources.symlink_to(outside, target_is_directory=True)
        self.assertIn("outside the vault", self.refusal("20300101 Acme - Offer.md") or "")

    def test_a_link_out_of_the_vault_is_refused_before_it_is_opened(self):
        page = self.root / "projects/site/brief.md"
        self.assertIsNone(auto_execute.text_refusal(self.root, page, "See [it](../../triage/mail.md)"))
        with mock.patch.object(Path, "exists", side_effect=AssertionError("opened")):
            windows = ["%5C%5Cnohost%5Cshare%5Cx.md"] if os.name == "nt" else []
            for href in ["//nohost/share/x.md", "../../../other/secret.md", *windows]:
                self.assertIn("outside the vault",
                              auto_execute.text_refusal(self.root, page, f"See [it]({href})"), href)


class RegistryPolicy(Executor):
    """#913: the policy lives in the registry entry, the demotions in the cache."""

    def register(self, **extra):
        write(self.home, "vaults.json", json.dumps([dict({"name": "north", "path": str(self.vault)}, **extra)]))

    def registry(self):
        return json.loads((self.home / "vaults.json").read_text(encoding="utf-8"))

    def test_switch_writes_the_registry_entry_and_a_backup(self):
        self.register()
        self.switch_on("Dismiss (noise)")
        self.assertEqual(self.registry()[0]["auto_triage"], ["Dismiss (noise)"])
        self.assertTrue(list(self.home.glob("vaults.json.bak-*")))
        self.assertFalse((self.home / "auto-triage.json").exists())

    def test_a_restore_writes_only_the_cache(self):
        self.register(auto_triage=["Delete (duplicate)", "Dismiss (noise)"])
        _, out = self.run_all(self.ROWS[:2])
        before = (self.home / "vaults.json").read_bytes()
        code, _ = call("restore", "--vault-name", "north", "--run", out["run"],
                       "--item", "dup.pdf", "--paraos-home", self.home)
        self.assertEqual(code, 0)
        self.assertEqual((self.home / "vaults.json").read_bytes(), before)
        demoted = json.loads((self.home / "cache" / "auto-triage" / "demoted.json").read_text(encoding="utf-8"))
        self.assertEqual([d["action"] for d in demoted["north"]], ["Delete (duplicate)"])
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["on"], ["Dismiss (noise)"])
        self.switch_on("Delete (duplicate)")
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(sorted(status["on"]), ["Delete (duplicate)", "Dismiss (noise)"])

    def test_migrate_moves_the_older_file_without_losing_anything(self):
        self.register()
        write(self.home, "auto-triage.json", json.dumps({
            "north": {"on": ["Dismiss (noise)"], "demoted": [{"action": "Delete (duplicate)", "run": "r1"}]},
            "gone": {"on": ["Dismiss (noise)"], "demoted": []}}))
        code, out = call("migrate", "--paraos-home", self.home)
        self.assertEqual((code, out["migrated"], out["kept"]), (0, ["north"], ["gone"]))
        self.assertEqual(self.registry()[0]["auto_triage"], ["Dismiss (noise)"])
        demoted = json.loads((self.home / "cache" / "auto-triage" / "demoted.json").read_text(encoding="utf-8"))
        self.assertEqual(demoted["north"][0]["run"], "r1")
        self.assertTrue((self.home / "auto-triage.json.migrated").exists())
        self.assertEqual(list(json.loads((self.home / "auto-triage.json").read_text(encoding="utf-8"))), ["gone"])

    def test_a_second_migrate_takes_the_vault_the_first_kept(self):
        self.register()
        write(self.home, "auto-triage.json", json.dumps({
            "north": {"on": ["Dismiss (noise)"], "demoted": []},
            "gone": {"on": ["Dismiss (noise)"], "demoted": []}}))
        call("migrate", "--paraos-home", self.home)
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)},
                                                    {"name": "gone", "path": str(self.tmp)}]))
        code, out = call("migrate", "--paraos-home", self.home)
        self.assertEqual((code, out["migrated"], out["kept"]), (0, ["gone"], []))
        self.assertFalse((self.home / "auto-triage.json").exists())
        kept = json.loads((self.home / "auto-triage.json.migrated").read_text(encoding="utf-8"))
        self.assertEqual(sorted(kept), ["gone", "north"])

    def test_a_vault_without_the_key_still_reads_the_older_file(self):
        self.register()
        write(self.home, "auto-triage.json", json.dumps({"north": {"on": ["Dismiss (noise)"], "demoted": []}}))
        _, status = call("status", "--vault-name", "north", "--paraos-home", self.home)
        self.assertEqual(status["on"], ["Dismiss (noise)"])


# RegistryPolicy borrows the fixture; the inherited tests run once, in Executor.
for name in [n for n in vars(Executor) if n.startswith("test_")]:
    setattr(RegistryPolicy, name, None)


if __name__ == "__main__":
    unittest.main()
