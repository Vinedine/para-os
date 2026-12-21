#!/usr/bin/env python3
"""Tests for global_scan.py. Each pins a rule the script's docstring states: per-vault counts
from brief_scan, the urgent list across vaults with its vault named, the newest proposal, and
the invalid and unreachable entries listed, never dropped.

    python3 test_global_scan.py
    py -3 test_global_scan.py

Standard library only. Every vault and registry here is synthetic, built in a temporary folder.
"""

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "multi-vault" / "para-command-center" / "scripts"))

import global_scan  # noqa: E402
import paraos_clone  # noqa: E402
from global_scan import build_report, calendars_only, main  # noqa: E402
from test_audit_scan import build_clone, build_vault as build_kit_vault  # noqa: E402

TODAY = date(2026, 3, 10)


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def build_vault(root, actions):
    write(root, "CLAUDE.md", "# Fixture Vault Conventions\n\n**Type:** vault\n")
    for p in ("projects", "areas", "archive", "resources", "triage"):
        (Path(root) / p).mkdir(parents=True, exist_ok=True)
    write(root, "projects/site/actions.md", "# site - Actions\n\n" + actions)


class GlobalScan(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "paraos"
        build_vault(self.tmp / "north", "- [ ] Renew the domain 📅 2026-03-08\n"
                                        "- [ ] Send the launch note 🔺 📅 2026-03-10\n"
                                        "- [ ] Brief the copywriter 📅 2026-03-12\n"
                                        "- [ ] Write the case study\n")
        write(self.tmp / "north", "triage/note.md", "A loose note.\n")
        build_vault(self.tmp / "south", "- [ ] Pay the host invoice 🔼 📅 2026-03-09\n")
        self.entries = [
            {"name": "north", "path": str(self.tmp / "north")},
            {"name": "south", "path": str(self.tmp / "south")},
            {"name": "east", "path": str(self.tmp / "east")},
            {"path": str(self.tmp / "north")},
        ]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def report(self):
        return build_report(self.entries, TODAY, str(self.home))

    def test_kit_is_unknown_without_a_clone_and_the_deep_clean_audit_record_is_read(self):
        north = self.report()["vaults"][0]
        self.assertEqual(north["kit"], {"level": "unknown", "verdict": None, "findings": None,
                                        "upgrade": None, "behind": None})
        self.assertIsNone(north["deep_clean_audit"])
        write(self.home, "data/deep-clean/north.audit.json",
              json.dumps({"date": "2026-03-08", "phase": "1", "findings": {"dangling": 5, "wikilinks": 2}, "total": 7}))
        write(self.home, "data/deep-clean/south.audit.json", "{not json")
        north, south = self.report()["vaults"]
        self.assertEqual(north["deep_clean_audit"], {"date": "2026-03-08", "total": 7,
                                                     "findings": {"dangling": 5, "wikilinks": 2}})
        self.assertIsNone(south["deep_clean_audit"])
        write(self.home, "data/deep-clean/south.audit.json", json.dumps({"total": 3}))
        self.assertIsNone(self.report()["vaults"][1]["deep_clean_audit"])

    def test_each_vault_carries_its_own_counts(self):
        north, south = self.report()["vaults"]
        self.assertEqual((north["name"], north["open"], north["overdue"], north["triage"]),
                         ("north", 4, 1, 1))
        self.assertEqual((south["name"], south["open"], south["overdue"]), ("south", 1, 1))
        self.assertIn(north["health"]["level"], ("ok", "watch", "care"))
        self.assertEqual(north["health"]["signals"]["triage"]["items"], 1)

    def test_invalid_and_unreachable_are_listed(self):
        excluded = {(e["name"], e["status"]) for e in self.report()["excluded"]}
        self.assertEqual(excluded, {("east", "UNREACHABLE"), (None, "INVALID")})

    def test_a_vault_another_machine_pulls_keeps_its_counts(self):
        self.entries[0]["machine"] = "the studio laptop"
        north, south = self.report()["vaults"]
        self.assertEqual((north["machine"], north["triage"]), ("the studio laptop", 1))
        self.assertEqual((north["open"], north["overdue"]), (4, 1))
        self.assertEqual(north["health"]["signals"]["triage"]["items"], 1)
        self.assertEqual((south["machine"], south["triage"]), (None, 0))

    def test_a_vault_you_keep_lists_its_dated_tasks(self):
        report = self.report()
        self.assertEqual([v["treatment"] for v in report["vaults"]], ["full", "full"])
        self.assertEqual(sorted((t["vault"], t["effective_date"]) for t in report["tasks"]),
                         [("north", "2026-03-08"), ("north", "2026-03-10"),
                          ("north", "2026-03-12"), ("south", "2026-03-09")])

    def test_a_summary_setting_counts_the_vault_instead_of_listing_it(self):
        self.entries[1]["brief"] = "summary"
        write(self.tmp / "south", "areas/ops/actions.md", "- [ ] Restart the box 🔺 📅 2026-03-10\n")
        report = self.report()
        south = report["summaries"][0]
        self.assertEqual((south["vault"], south["overdue"], south["today"]), ("south", 1, 1))
        self.assertEqual([t["text"] for t in south["top"]], ["Restart the box"])
        self.assertEqual(dict(south["by_area"]), {"site": 1, "ops": 1})
        self.assertFalse([t for t in report["tasks"] if t["vault"] == "south"])

    def test_the_whole_scans_are_kept_only_when_asked_and_only_for_a_vault_you_keep(self):
        self.assertNotIn("scans", self.report())
        self.entries[1]["brief"] = "summary"
        self.roster(me="bo-peeters")
        kept = build_report(self.entries, TODAY, str(self.home), keep_scans=True)["scans"]
        self.assertEqual(sorted(kept), ["south"])
        self.assertEqual(kept["south"]["totals"]["open"], 1)

    def roster(self, me=None):
        write(self.tmp / "north", "CLAUDE.md", "# North\n\n**Type:** client-vault\n\n"
              "## Who writes this vault\n\n| Person | Role | Lane |\n|---|---|---|\n"
              "| [Ann Smet](areas/network/ann-smet.md) | keeper | Sales |\n"
              "| [Bo Peeters](areas/network/bo-peeters.md) | steward | - |\n")
        if me:
            write(self.home, "operator.json", json.dumps({"card": me}))

    def test_a_vault_you_steward_shows_its_health_only(self):
        self.roster(me="bo-peeters")
        north = self.report()["vaults"][0]
        self.assertEqual((north["role"], north["treatment"]), ("steward", "health"))
        self.assertFalse([t for t in self.report()["tasks"] if t["vault"] == "north"])
        self.assertIn("level", north["health"])

    def test_a_roster_that_does_not_name_you_is_health_only(self):
        self.roster()
        north = self.report()["vaults"][0]
        self.assertEqual((north["role"], north["treatment"]), (None, "health"))

    def test_a_calendar_two_vaults_declare_is_read_once(self):
        for vault, kind in (("north", "connector: google-workspace"),
                            ("south", "connector: `google-workspace`")):
            write(self.tmp / vault, "CLAUDE.md",
                  "# V\n\n**Type:** vault\n\n## Agenda sources\n\n"
                  "| Source | Type | Endpoint | Relevant when |\n|---|---|---|---|\n"
                  f"| work | {kind} | `Me@Example.com` | All events |\n")
        report = self.report()
        cals = report["calendars"]
        self.assertEqual([(c["endpoint"], c["vaults"]) for c in cals],
                         [("me@example.com", ["north", "south"])])
        with mock.patch.object(global_scan, "scan") as scanned:
            alone = calendars_only(self.entries, TODAY, str(self.home))
        scanned.assert_not_called()
        self.assertEqual(alone, {k: report[k] for k in ("today", "horizon", "calendars")})

    def test_meetings_in_the_horizon_and_a_recurring_one_rolled_forward(self):
        write(self.tmp / "north", "meetings.md", "\n".join([
            "# Meetings", "", "## Upcoming", "",
            "- 🗓 2026-03-11 10:00\u201311:00 · Kick-off · Ann · Teams",
            "- 🗓 2026-03-01 · Already past",
            "- 🗓 2026-05-01 · Too far out", "", "## Recurring", "",
            "- 🗓 2026-03-02 09:00 · Weekly sync 🔁 every week · Teams",
            "- 🗓 2026-03-03 09:30 · Stand-up · Teams 🔁 every Tuesday", ""]))
        write(self.tmp / "north", "archive/meetings.md", "- 🗓 2026-03-12 · Archived one\n")
        write(self.tmp / "north", ".claude/worktrees/w/meetings.md", "- 🗓 2026-03-12 · A copy\n")
        meetings = self.report()["meetings"]
        self.assertEqual(next(m["end"] for m in meetings if m["title"] == "Kick-off"), "11:00")
        got = [(m["date"], m["start"], m["title"], m["recurring"]) for m in meetings]
        self.assertEqual(got, [
            ("2026-03-10", "09:30", "Stand-up", True),
            ("2026-03-11", "10:00", "Kick-off", False),
            ("2026-03-16", "09:00", "Weekly sync", True),
            ("2026-03-17", "09:30", "Stand-up", True),
            ("2026-03-23", "09:00", "Weekly sync", True),
            ("2026-03-24", "09:30", "Stand-up", True),
            ("2026-03-30", "09:00", "Weekly sync", True)])

    def test_a_cadence_no_reader_counts_shows_the_meeting_once_and_stops_nothing(self):
        write(self.tmp / "north", "meetings.md", "\n".join([
            "- 🗓 2026-03-11 · Retro 🔁 every other week",
            "- 🗓 2026-03-12 · Board 🔁 every first Monday",
            "- 🗓 2026-03-03 · Bi-weekly 🔁 every 2 tuesdays", ""]))
        got = [(m["date"], m["title"], m["recurring"]) for m in self.report()["meetings"]]
        self.assertEqual(got, [("2026-03-11", "Retro", False), ("2026-03-12", "Board", False),
                               ("2026-03-17", "Bi-weekly", True)])

    def test_the_cli_prints_json_and_stops_without_a_registry(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["--paraos-home", str(self.home)]), 3)
        write(self.home, "vaults.json", json.dumps(self.entries))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--paraos-home", str(self.home), "--today", "2026-03-10"]), 0)
        self.assertEqual(len(json.loads(out.getvalue())["vaults"]), 2)


class KitSignal(unittest.TestCase):
    """The Kit signal against a para-os clone in the default place, built by the audit
    suite's own fixture: three released revisions and 2026.10.02 in development."""

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.home = cls.tmp / "paraos"
        (cls.home / "para-os").mkdir(parents=True)
        build_clone(cls.home / "para-os")
        cls.entries = []
        for name, kw in (("current", {}), ("one-behind", {"marker": "2026.09.05"}),
                         ("two-behind", {"marker": "2026.09.01"}),
                         ("stale-skill", {"skill_version": 1}),
                         ("ahead", {"marker": "2026.10.02"})):
            build_kit_vault(cls.tmp / name, **kw)
            cls.entries.append({"name": name, "path": str(cls.tmp / name)})

    def kits(self, home=None):
        report = build_report(self.entries, TODAY, str(home or self.home))
        return {v["name"]: v["kit"] for v in report["vaults"]}

    def test_a_vault_is_listed_once_however_many_scans_read_it(self):
        # A bulk archive folder was listed by every scan in turn, four times per build.
        vault = self.tmp / "bulk"
        build_kit_vault(vault)
        for i in range(3):
            write(vault, f"archive/export/part/{i}.pdf", "x")
        bulk = os.path.normcase(str(vault / "archive" / "export" / "part"))
        listed, real = [], os.scandir

        def scandir(path="."):
            if os.path.normcase(os.path.abspath(os.fspath(path))) == bulk:
                listed.append(path)
            return real(path)

        with mock.patch("os.scandir", side_effect=scandir):
            sorted(vault.rglob("*"))
            once = len(listed)
            del listed[:]
            report = build_report([{"name": "bulk", "path": str(vault)}], TODAY, str(self.home))
        self.assertNotEqual(report["vaults"][0]["kit"]["level"], "unknown")
        self.assertEqual(len(listed), once)

    def test_every_vault_is_audited_inside_one_clone_session(self):
        sessions = []
        real = global_scan.audit_scan.audit_vault

        def audit(*args):
            sessions.append(paraos_clone._SESSION)
            return real(*args)

        with mock.patch.object(global_scan.audit_scan, "audit_vault", side_effect=audit):
            self.kits()
        self.assertTrue(sessions[0] is not None and all(s is sessions[0] for s in sessions))

    def test_each_vault_carries_the_audits_findings_and_a_level(self):
        kits = self.kits()
        self.assertEqual(kits["current"], {"level": "ok", "verdict": "equal", "findings": 0,
                                           "upgrade": 0, "behind": 0})
        self.assertEqual(kits["one-behind"], {"level": "watch", "verdict": "behind",
                                              "findings": 1, "upgrade": 1, "behind": 1})
        self.assertEqual((kits["two-behind"]["level"], kits["two-behind"]["behind"]), ("care", 2))
        self.assertEqual(kits["stale-skill"], {"level": "watch", "verdict": "equal",
                                               "findings": 1, "upgrade": 1, "behind": 0})
        self.assertEqual((kits["ahead"]["level"], kits["ahead"]["verdict"]), ("unknown", "ahead"))

    def test_the_audit_is_told_the_operator_s_card(self):
        write(self.home, "operator.json", json.dumps({"card": "ann-smet"}))
        self.addCleanup((self.home / "operator.json").unlink)
        with mock.patch.object(global_scan.audit_scan, "audit_vault",
                               side_effect=OSError) as audit:
            self.kits()
        self.assertEqual({call.args[-1] for call in audit.call_args_list}, {"ann-smet"})

    def test_a_clone_the_audit_cannot_open_or_a_vault_it_cannot_check_is_unknown(self):
        other = self.tmp / "other-home"
        (other / "para-os").mkdir(parents=True)
        self.assertEqual({k["level"] for k in self.kits(other).values()}, {"unknown"})
        with mock.patch.object(global_scan.audit_scan, "audit_vault", side_effect=OSError):
            self.assertEqual({k["level"] for k in self.kits().values()}, {"unknown"})


if __name__ == "__main__":
    unittest.main()
