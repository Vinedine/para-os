#!/usr/bin/env python3
"""Tests for brief_scan.py. Each one pins a rule the skill states in prose.

    python3 test_brief_scan.py
    py -3 test_brief_scan.py

Standard library only, so a vault that runs the skill can run its tests. Every fixture is
a throwaway vault in a temporary directory: nothing reads or writes a real vault, and
nothing calls a model. The date is passed in, never taken from the clock, so a run in a
year's time scores what it scores now.

What the shared library owns is tested beside it, in
`test_paraos_vault.py`: name matching, fenced lines, markers, file
dates, hygiene sweeps. What is tested here is what the brief itself decides, and what the
two produce together.
"""

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "base" / ".claude" / "skills" / "para-daily-brief" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brief_scan
from brief_scan import OPEN_ITEM_CAP, main, review_window, scan


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def build_vault(root):
    """One project, one area, one contact, an idea and a triage item."""
    write(root, "README.md", "# Vault\n\n## Vision\n\nShip good work.\n")
    write(root, "projects/acme-website/actions.md", "\n".join([
        "# acme-website - Actions",
        "",
        "## Build",
        "- [ ] Late thing 📅 2026-09-01",
        "- [ ] Due today 🔺 📅 2026-09-21",
        "- [ ] This week 📅 2026-09-24",
        "- [ ] Next month 📅 2026-10-15",
        "- [ ] Far out 📅 2026-12-31",
        "- [ ] No date at all",
        "- [x] Done already 📅 2026-08-01",
        "",
        "## Recurring",
        "- [ ] Weekly review 🔁 every week 📅 2026-08-10",
        "",
    ]) + "\n")
    write(root, "areas/business/actions.md", "\n".join([
        "# business - Actions",
        "",
        "## Next actions",
        "- [ ] Gated until later 🛫 2026-12-01 📅 2026-12-05",
        "- [ ] Gate already open 🛫 2026-01-01 📅 2026-09-19",
        "- [ ] Scheduled only ⏳ 2026-09-23",
        "- [ ] Broken marker 📅 2026-13-45",
        "",
    ]) + "\n")
    write(root, "areas/network/jan-janssen.md",
          "# Jan Janssen\n\n## Next actions\n- [ ] Reply to Jan about acme website 📅 2026-09-10\n")
    write(root, "resources/ideas/orchard-labs/brief.md",
          "# orchard-labs\n\n**Stage:** Taste\n\nSome prose.\n")
    write(root, "triage/.gitkeep", "")
    write(root, "triage/20260919 Something - Note.md", "note\n")
    return root


TODAY = date(2026, 9, 21)


class VaultCase(unittest.TestCase):
    """A temporary vault root per test, removed afterwards."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def task(self, report, text):
        return [t for t in report["tasks"] if t["text"] == text][0]

    def lanes(self, report):
        return {t["text"]: t["lane"] for t in report["tasks"]}


class Lanes(VaultCase):

    def setUp(self):
        super().setUp()
        build_vault(self.root)
        self.report = scan(self.root, TODAY)

    def test_every_lane_lands_where_the_date_says(self):
        got = self.lanes(self.report)
        self.assertEqual(got["Late thing"], "overdue")
        self.assertEqual(got["Due today"], "today")
        self.assertEqual(got["This week"], "this_week")
        self.assertEqual(got["Next month"], "next_30")
        self.assertEqual(got["Far out"], "later")
        self.assertEqual(got["No date at all"], "undated")
        self.assertEqual(got["Weekly review"], "recurring")

    def test_a_future_start_gate_waits_and_a_past_one_does_not(self):
        got = self.lanes(self.report)
        self.assertEqual(got["Gated until later"], "waiting")
        self.assertEqual(got["Gate already open"], "overdue")

    def test_a_scheduled_date_counts_when_there_is_no_due_date(self):
        self.assertEqual(self.lanes(self.report)["Scheduled only"], "this_week")

    def test_a_malformed_date_lands_in_undated(self):
        task = self.task(self.report, "Broken marker")
        self.assertEqual(task["lane"], "undated")
        self.assertTrue(task["malformed_date"])

    def test_a_recurring_item_with_a_past_date_is_also_flagged_overdue(self):
        task = self.task(self.report, "Weekly review")
        self.assertEqual((task["lane"], task["also_lane"]), ("recurring", "overdue"))

    def test_a_recurring_item_due_today_joins_the_today_lane_but_not_its_total(self):
        write(self.root, "areas/ops/actions.md",
              "# ops\n\n## Recurring\n- [ ] Prune the log 🔁 every month 📅 2026-09-21\n")
        report = scan(self.root, TODAY)
        task = self.task(report, "Prune the log")
        self.assertEqual((task["lane"], task["also_lane"]), ("recurring", "today"))
        self.assertIn({"file": "areas/ops/actions.md", "line": 4}, report["lanes"]["today"])
        self.assertIn({"file": "areas/ops/actions.md", "line": 4}, report["lanes"]["recurring"])
        self.assertEqual(self.task(report, "Weekly review")["also_lane"], "overdue")
        self.assertIsNone(self.task(report, "Due today")["also_lane"])

    def test_an_overdue_recurring_item_joins_the_overdue_lane_and_its_total(self):
        weekly = self.task(self.report, "Weekly review")["line"]
        overdue = [(i["file"], i["line"]) for i in self.report["lanes"]["overdue"]]
        self.assertIn(("projects/acme-website/actions.md", weekly), overdue)
        self.assertEqual(self.report["totals"]["overdue"], len(overdue))

    def test_the_totals_and_the_entity_rows_count_alike(self):
        # An overdue recurring item was in no entity's overdue count, and a wait in no total.
        write(self.root, "areas/ops/actions.md",
              "# ops\n\n- [ ] Waiting on [Ray](../network/ray.md): the quote (since 2026-09-01)\n")
        report = scan(self.root, TODAY)
        t = report["totals"]
        self.assertEqual(t["overdue"] + t["upcoming"] + t["waiting_on"] + t["undated"], t["open"])
        for key in ("overdue", "upcoming", "waiting_on", "undated"):
            self.assertEqual(sum(r[key] for r in report["entities"]), t[key], key)

    def test_a_task_keeps_its_priority_and_its_heading(self):
        task = self.task(self.report, "Due today")
        self.assertEqual(task["priority"], "🔺")
        self.assertEqual(task["section"], "Build")


class WhatCounts(VaultCase):

    def test_a_checkbox_inside_a_fence_never_reaches_the_totals(self):
        write(self.root, "projects/docs/actions.md", "\n".join([
            "# docs", "", "- [ ] Real work", "", "```markdown",
            "- [ ] Sample from a template", "```", "",
        ]) + "\n")
        self.assertEqual([t["text"] for t in scan(self.root, TODAY)["tasks"]], ["Real work"])

    def test_archive_and_resources_never_feed_the_totals(self):
        write(self.root, "projects/live/actions.md", "# live\n\n- [ ] Open one\n")
        write(self.root, "archive/projects/old/actions.md", "# old\n\n- [ ] Left open\n")
        write(self.root, "resources/playbook/actions.md", "# playbook\n\n- [ ] Misfiled\n")
        got = scan(self.root, TODAY)
        self.assertEqual(got["totals"]["open"], 1)
        self.assertEqual(got["flags"]["misplaced"]["archive"][0]["open"], 1)
        self.assertEqual(got["flags"]["misplaced"]["resources"][0]["open"], 1)

    def test_an_open_card_checkbox_is_misplaced_where_the_network_row_says_never(self):
        write(self.root, "CLAUDE.md", "# V\n\n### Where a checkbox may live\n\n"
              "| Bucket | `actions.md` | State |\n|---|---|---|\n"
              "| `areas/network/` | **never** | a checkbox on a card is a filing error |\n")
        write(self.root, "areas/network/ann-smet.md",
              "# Ann Smet\n\n## Next actions\n\n- [ ] Send Ann the deck\n- [x] Thanked ✅ 2026-09-01\n")
        got = scan(self.root, TODAY)["flags"]["misplaced"]
        self.assertEqual(got["areas/network"], [{"file": "areas/network/ann-smet.md", "open": 1}])
        self.assertNotIn("closed", got)


class HealthFlags(VaultCase):

    def test_the_cap_flag_fires_one_past_the_cap(self):
        # The vault rule: a file holds at most the cap; at it, adding means closing first.
        items = "\n".join(f"- [ ] Item {n}" for n in range(OPEN_ITEM_CAP + 1))
        write(self.root, "projects/busy/actions.md", f"# busy\n\n{items}\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["over_threshold"],
                         [{"file": "projects/busy/actions.md", "open": OPEN_ITEM_CAP + 1}])

    def test_a_wait_of_twenty_days_is_flagged_and_one_of_three_is_only_listed(self):
        write(self.root, "projects/acme/actions.md", "# acme\n\n"
              "- [ ] Waiting on [Ann Smet](../../areas/network/ann-smet.md): the signed copy "
              "(since 2026-09-01)\n"
              "- [ ] Waiting on Jan: the export (since 2026-09-18)\n")
        got = scan(self.root, TODAY)
        self.assertEqual(sorted(e["line"] for e in got["lanes"]["waiting_on"]), [3, 4])
        self.assertEqual(got["flags"]["waiting_too_long"],
                         [{"file": "projects/acme/actions.md", "line": 3, "person": "Ann Smet",
                           "what": "the signed copy", "days": 20}])
        self.assertNotIn("undated", got["lanes"])

    def test_an_open_box_carrying_a_done_date_is_flagged_not_overdue(self):
        write(self.root, "projects/acme/actions.md", "# acme\n\n"
              "- [ ] Send the signed offer 📅 2026-09-10 ✅ 2026-09-14\n"
              "- [ ] Book the venue 📅 2026-09-30\n")
        got = scan(self.root, TODAY)
        self.assertEqual([t["text"] for t in got["tasks"]], ["Book the venue"])
        self.assertEqual(got["totals"]["overdue"], 0)
        self.assertEqual(got["flags"]["unticked"],
                         [{"file": "projects/acme/actions.md", "line": 3, "done": "2026-09-14"}])
        self.assertEqual(scan(self.root, TODAY, entity="acme")["flags"]["unticked"],
                         got["flags"]["unticked"])

    def test_waits_stay_out_of_the_cap(self):
        items = "\n".join(f"- [ ] Item {n}" for n in range(OPEN_ITEM_CAP))
        waits = "\n".join(f"- [ ] Waiting on Jan: part {n} (since 2026-09-20)" for n in range(3))
        write(self.root, "projects/busy/actions.md", f"# busy\n\n{items}\n{waits}\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["over_threshold"], [])

    def test_an_action_asking_for_a_deep_clean_already_run_is_flagged(self):
        home = self.root / "home"
        write(self.root, "areas/ops/actions.md", "# ops\n\n"
              "- [ ] Run the deep clean 📅 2026-09-18\n- [ ] Plan the next deep clean 📅 2026-10-20\n"
              "- [ ] Clean the office\n- [ ] Next deep clean 🛫 2026-10-20\n"
              "- [ ] Waiting on Ann: price of the carpet deep clean (since 2026-09-20)\n\n## Recurring\n- [ ] Deep clean 🔁 every month 📅 2026-09-20\n")
        asked = lambda: scan(self.root, TODAY, paraos_home=home)["flags"]["deep_clean_asked"]
        self.assertIsNone(asked())
        write(home, f"data/deep-clean/{self.root.name}.txt", "2026-09-19\n")
        self.assertEqual(asked(), {"last": "2026-09-19",
                                   "items": [{"file": "areas/ops/actions.md", "line": 3}]})
        write(home, f"data/deep-clean/{self.root.name}.txt", "2026-07-01\n")
        self.assertIsNone(asked())

    def test_a_file_at_the_cap_stays_quiet(self):
        items = "\n".join(f"- [ ] Item {n}" for n in range(OPEN_ITEM_CAP))
        write(self.root, "projects/busy/actions.md", f"# busy\n\n{items}\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["over_threshold"], [])

    def test_open_boxes_outside_the_action_files_are_flagged_unless_frozen(self):
        write(self.root, "projects/acme/log.md", "# Log\n\n- [ ] Proposed: chase the host\n")
        write(self.root, "projects/acme/sources/20260901 Call.md",
              "# Call\n\nThis is a frozen record.\n\n- [ ] Next step from the room\n")
        got = scan(self.root, TODAY)["flags"]["stray_checkboxes"]
        self.assertEqual(got, [{"file": "projects/acme/log.md", "open": 1}])

    def test_a_date_blown_by_more_than_a_month_reads_as_never_real(self):
        build_vault(self.root)
        worst = scan(self.root, TODAY)["flags"]["falsely_overdue"]
        self.assertTrue(worst)
        self.assertGreater(worst[0]["days"], 30)

    def test_a_recurrence_counts_the_periods_it_is_behind(self):
        build_vault(self.root)
        stale = scan(self.root, TODAY)["flags"]["stale_recurrence"]
        self.assertEqual(stale[0]["cadence"], "every week")
        self.assertEqual(stale[0]["periods_behind"], 6)

    def test_exactly_one_period_behind_is_not_yet_stale(self):
        write(self.root, "areas/ops/actions.md", "# ops\n\n## Recurring\n"
              "- [ ] Weekly sync 🔁 every week 📅 2026-09-14\n"
              "- [ ] Weekly report 🔁 every week 📅 2026-09-13\n")
        stale = scan(self.root, TODAY)["flags"]["stale_recurrence"]
        self.assertEqual([(s["date"], s["periods_behind"]) for s in stale],
                         [("2026-09-13", 1)])

    def test_an_undated_majority_is_reported_with_both_numbers(self):
        items = "\n".join(f"- [ ] Item {n}" for n in range(5))
        write(self.root, "projects/vague/actions.md",
              f"# vague\n\n{items}\n- [ ] Six 📅 2026-09-25\n"
              "- [ ] Seven 📅 2026-09-26\n- [ ] Eight 📅 2026-09-27\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["undated_majority"],
                         {"undated": 5, "open": 8})

    def test_a_new_vaults_bootstrap_actions_are_not_an_undated_majority(self):
        # The bootstrap writes four undated vault-setup actions; day zero is not a backlog.
        items = "\n".join(f"- [ ] Phase {n}" for n in range(1, 5))
        write(self.root, "projects/vault-setup/actions.md", f"# vault-setup\n\n{items}\n")
        self.assertIsNone(scan(self.root, TODAY)["flags"]["undated_majority"])

    def test_an_over_grown_brief_reaches_the_flags(self):
        write(self.root, "projects/wordy/actions.md", "# wordy\n\n- [ ] One\n")
        write(self.root, "projects/wordy/brief.md", "# wordy\n" + ("line\n" * 600))
        self.assertEqual(scan(self.root, TODAY)["flags"]["over_grown_briefs"][0]["lines"], 601)

    def test_an_over_grown_brief_under_a_scope_is_that_entitys_alone(self):
        write(self.root, "projects/wordy/actions.md", "# wordy\n\n- [ ] One\n")
        write(self.root, "projects/wordy/brief.md", "# wordy\n" + ("line\n" * 600))
        write(self.root, "projects/other/actions.md", "# other\n\n- [ ] Two\n")
        write(self.root, "projects/other/brief.md", "# other\n" + ("line\n" * 700))
        got = scan(self.root, TODAY, entity="wordy")["flags"]["over_grown_briefs"]
        self.assertEqual([b["file"] for b in got], ["projects/wordy/brief.md"])

    def test_a_project_with_only_closed_items_has_nothing_open_and_a_recurring_area_does(self):
        write(self.root, "projects/stalled/actions.md", "# stalled\n\n- [x] Kicked off\n")
        write(self.root, "areas/home/actions.md",
              "# home\n\n## Recurring\n- [ ] Check the boiler 🔁 every year 📅 2026-11-01\n")
        got = scan(self.root, TODAY)["flags"]["nothing_open"]
        self.assertEqual([(e["bucket"], e["label"]) for e in got], [("P", "stalled")])
        self.assertIsNotNone(got[0]["touched"])

    def test_an_entity_with_no_action_file_leads_the_nothing_open_list(self):
        write(self.root, "projects/stalled/actions.md", "# stalled\n\n- [x] Kicked off\n")
        write(self.root, "areas/garden/brief.md", "# garden\n")
        got = scan(self.root, TODAY)["flags"]["nothing_open"]
        self.assertEqual([(e["path"], e["touched"]) for e in got][0], ("areas/garden", None))
        self.assertEqual([e["path"] for e in got], ["areas/garden", "projects/stalled"])

    def test_a_folder_the_checkbox_table_declares_never_is_not_flagged_nothing_open(self):
        write(self.root, "CLAUDE.md", "# V\n\n### Where a checkbox may live\n\n"
              "| Bucket | `actions.md` | State |\n|---|---|---|\n"
              "| `areas/capital/` | never | generated elsewhere; its work lives there |\n")
        write(self.root, "areas/capital/README.md", "# capital\n")
        write(self.root, "areas/garden/README.md", "# garden\n")
        got = scan(self.root, TODAY)["flags"]["nothing_open"]
        self.assertEqual([e["path"] for e in got], ["areas/garden"])

    def test_a_never_folders_generated_actions_file_counts_in_nothing(self):
        write(self.root, "CLAUDE.md", "# V\n\n### Where a checkbox may live\n\n"
              "| Bucket | `actions.md` | State |\n|---|---|---|\n"
              "| `areas/support/` | never | mirrored from the ticket tracker |\n")
        write(self.root, "areas/support/actions.md", "# support\n\n" + "".join(
            f"- [ ] Ticket {n} 📅 2026-01-01\n" for n in range(40)))
        write(self.root, "projects/live/actions.md", "# live\n\n- [ ] Open one\n")
        got = scan(self.root, TODAY)
        self.assertEqual(got["totals"]["open"], 1)
        self.assertEqual(got["flags"]["over_threshold"], [])
        self.assertEqual(got["flags"]["falsely_overdue"], [])
        self.assertEqual(got["lanes"].get("overdue", []), [])
        self.assertEqual([k for k, rows in got["flags"]["misplaced"].items() if rows], ["areas/support"])
        write(self.root, "areas/support/log.md", "# Log\n\n- [ ] Ticket 41\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["stray_checkboxes"], [])

    def test_a_box_below_never_contact_cards_is_still_a_stray_one(self):
        write(self.root, "CLAUDE.md", "# Vault\n\n### Where a checkbox may live\n\n"
              "| Bucket | `actions.md` | State |\n|---|---|---|\n| `areas/network/` | never | none |\n")
        write(self.root, "areas/network/acme/notes.md", "# Notes\n\n- [ ] Call Ann\n")
        self.assertEqual([r["file"] for r in scan(self.root, TODAY)["flags"]["stray_checkboxes"]],
                         ["areas/network/acme/notes.md"])

    def test_open_work_anywhere_under_an_entity_or_in_a_contact_file_keeps_it_off(self):
        write(self.root, "areas/properties/main-street-4/actions.md",
              "# main-street-4\n\n- [ ] Index the rent 📅 2027-01-01\n")
        write(self.root, "areas/network/jan-janssen.md", "# Jan\n\n## Next actions\n_None currently._\n")
        self.assertEqual(scan(self.root, TODAY)["flags"]["nothing_open"], [])


class AggregationAndScope(VaultCase):

    def test_contact_files_aggregate_into_one_network_row(self):
        write(self.root, "areas/network/jan-janssen.md",
              "# Jan\n\n## Next actions\n- [ ] Call Jan\n")
        write(self.root, "areas/network/ann-peeters.md",
              "# Ann\n\n## Next actions\n- [ ] Mail Ann\n")
        self.assertEqual(scan(self.root, TODAY)["entities"],
                         [{"bucket": "A", "label": "network", "open": 2, "overdue": 0,
                           "upcoming": 0, "waiting_on": 0, "undated": 2, "files": 2, "bar": 10}])

    def test_the_bar_width_rounds_half_up(self):
        write(self.root, "projects/big/actions.md",
              "# big\n\n" + "".join(f"- [ ] Item {n}\n" for n in range(12)))
        write(self.root, "projects/small/actions.md",
              "# small\n\n" + "".join(f"- [ ] Item {n}\n" for n in range(3)))
        bars = {r["label"]: r["bar"] for r in scan(self.root, TODAY)["entities"]}
        self.assertEqual(bars, {"big": 10, "small": 3})

    def test_the_three_counts_always_partition_the_open_count(self):
        build_vault(self.root)
        report = scan(self.root, TODAY)
        for row in report["entities"]:
            self.assertEqual(row["overdue"] + row["upcoming"] + row["waiting_on"] + row["undated"],
                             row["open"])
        totals = report["totals"]
        self.assertEqual(totals["overdue"] + totals["upcoming"] + totals["waiting_on"] + totals["undated"],
                         totals["open"])

    def test_a_wait_on_someone_is_open_but_never_upcoming(self):
        write(self.root, "projects/acme/actions.md", "# acme\n\n"
              "- [ ] Waiting on Jan: the export (since 2026-09-18)\n"
              "- [ ] Book the venue 📅 2026-09-30\n")
        self.assertEqual(scan(self.root, TODAY)["totals"],
                         {"open": 2, "overdue": 0, "upcoming": 1, "waiting_on": 1, "undated": 0})

    def test_a_dotted_name_scopes_the_whole_scan_to_one_project(self):
        build_vault(self.root)
        write(self.root, "projects/para-os-2026-09-04/actions.md", "# rev\n\n- [ ] Ship it\n")
        got = scan(self.root, TODAY, entity="Para OS 2026.09.04")
        self.assertEqual(got["entity"]["status"], "resolved")
        self.assertEqual([t["text"] for t in got["tasks"]], ["Ship it"])

    def test_an_entity_scope_counts_only_its_own_file(self):
        build_vault(self.root)
        got = scan(self.root, TODAY, entity="acme-website")
        self.assertEqual({t["file"] for t in got["tasks"]},
                         {"projects/acme-website/actions.md"})

    def test_a_mention_in_someone_elses_file_never_joins_the_totals(self):
        build_vault(self.root)
        got = scan(self.root, TODAY, entity="acme-website")
        self.assertEqual([m["file"] for m in got["mentioned_elsewhere"]],
                         ["areas/network/jan-janssen.md"])
        self.assertTrue(all(t["file"] != "areas/network/jan-janssen.md" for t in got["tasks"]))

    def test_the_vault_wide_flags_are_skipped_under_an_entity_scope(self):
        build_vault(self.root)
        flags = scan(self.root, TODAY, entity="acme-website")["flags"]
        self.assertIsNone(flags["misplaced"])
        self.assertIsNone(flags["undated_majority"])
        self.assertIsNone(flags["nothing_open"])

    def test_an_unresolved_name_returns_no_tasks_at_all(self):
        build_vault(self.root)
        got = scan(self.root, TODAY, entity="nothing-like-this")
        self.assertEqual(got["entity"]["status"], "unresolved")
        self.assertEqual(got["tasks"], [])
        self.assertEqual(got["totals"]["open"], 0)

    def test_an_archived_name_reports_its_home_and_no_tasks(self):
        write(self.root, "projects/live/actions.md", "# live\n\n- [ ] Open one\n")
        write(self.root, "archive/projects/old-build/brief.md", "# shipped\n")
        got = scan(self.root, TODAY, entity="old build")
        self.assertEqual(got["entity"]["elsewhere"][0]["path"], "archive/projects/old-build")
        self.assertEqual(got["tasks"], [])


class MentionsElsewhere(VaultCase):

    def test_a_single_token_name_is_not_matched_by_a_word_in_its_text(self):
        write(self.root, "areas/network/jan-janssen.md",
              "# Jan Janssen\n\n## Next actions\n- [ ] Call Jan\n")
        write(self.root, "areas/business/actions.md",
              "# business - Actions\n\n## Next actions\n"
              "- [ ] Follow up on the partner programme application\n")
        got = scan(self.root, TODAY, entity="network")
        self.assertEqual(got["mentioned_elsewhere"], [])

    def test_a_single_token_name_is_matched_by_a_link_into_its_folder(self):
        write(self.root, "areas/network/jan-janssen.md",
              "# Jan Janssen\n\n## Next actions\n- [ ] Call Jan\n")
        write(self.root, "areas/business/actions.md",
              "# business - Actions\n\n## Next actions\n"
              "- [ ] Loop in [Jan](../network/jan-janssen.md) before the demo\n")
        got = scan(self.root, TODAY, entity="network")
        self.assertEqual([m["file"] for m in got["mentioned_elsewhere"]],
                         ["areas/business/actions.md"])

    def test_a_later_link_into_a_folder_carrying_parentheses_is_read_whole(self):
        write(self.root, "projects/plan(v2)/actions.md", "# p\n\n- [ ] Ship it\n")
        write(self.root, "areas/business/actions.md",
              "# business - Actions\n\n## Next actions\n"
              "- [ ] See [x](https://example.com) and [p](../../projects/plan(v2)/actions.md)\n")
        got = scan(self.root, TODAY, entity="plan(v2)")
        self.assertEqual([m["file"] for m in got["mentioned_elsewhere"]],
                         ["areas/business/actions.md"])

    def test_a_multi_token_name_is_matched_by_its_bare_name_in_text(self):
        write(self.root, "projects/para-os-2026-09-04/actions.md", "# rev\n\n- [ ] Ship it\n")
        write(self.root, "areas/network/jan-janssen.md",
              "# Jan Janssen\n\n## Next actions\n- [ ] Ask Jan whether he wants a "
              "walkthrough of the para-os-2026-09-04 quickstart\n")
        got = scan(self.root, TODAY, entity="para-os-2026-09-04")
        self.assertEqual([m["file"] for m in got["mentioned_elsewhere"]],
                         ["areas/network/jan-janssen.md"])

    def test_a_link_to_a_longer_sibling_folder_is_not_a_mention(self):
        write(self.root, "projects/acme-website/actions.md", "# a\n\n- [ ] Ship it\n")
        write(self.root, "projects/acme-website-v2/brief.md", "# v2\n")
        write(self.root, "areas/business/actions.md",
              "# business - Actions\n\n## Next actions\n"
              "- [ ] Scope [the rebuild](../../projects/acme-website-v2/brief.md)\n"
              "- [ ] Plan the acme-website-v2 kickoff\n")
        got = scan(self.root, TODAY, entity="acme-website")
        self.assertEqual(got["mentioned_elsewhere"], [])

    def test_a_single_token_name_matches_only_by_link_never_by_the_word_alone(self):
        write(self.root, "projects/quill/actions.md", "# quill\n\n- [ ] Ship it\n")
        write(self.root, "areas/business/actions.md",
              "# business - Actions\n\n## Next actions\n- [ ] Mention quill in the newsletter\n")
        write(self.root, "areas/network/jan-janssen.md",
              "# Jan Janssen\n\n## Next actions\n"
              "- [ ] See [notes](../../projects/quill/actions.md) before calling Jan\n")
        got = scan(self.root, TODAY, entity="quill")
        self.assertEqual([m["file"] for m in got["mentioned_elsewhere"]],
                         ["areas/network/jan-janssen.md"])


class IdeasAndTriage(VaultCase):

    def test_the_ideas_lane_carries_each_idea_with_its_stage(self):
        build_vault(self.root)
        idea = scan(self.root, TODAY)["ideas"][0]
        self.assertEqual(idea["name"], "orchard-labs")
        self.assertEqual(idea["stage"], "Taste")
        self.assertFalse(idea["dormant"])

    def test_a_long_stage_is_cut_to_its_first_sentence_without_link_syntax(self):
        write(self.root, "resources/ideas/jv/brief.md", "# jv\n\n**Stage:** idea (JV in "
              "planning. Not launched). **The name** moved to [the hub](../../../areas/hub/"
              "brief.md) on 2026-09-02.\n")
        write(self.root, "resources/ideas/hub/brief.md", "# hub\n\n**Stage:** Proposal, "
              "see [the offer](../../../areas/offer (v2).md) and e.g. the call\n")
        stages = {i["name"]: i["stage"] for i in scan(self.root, TODAY)["ideas"]}
        self.assertEqual(stages["jv"], "idea (JV in planning. Not launched)")
        self.assertEqual(stages["hub"], "Proposal, see the offer and e.g. the call")

    def test_a_full_stop_before_a_number_ends_no_sentence_and_emphasis_drops(self):
        write(self.root, "resources/ideas/fund/brief.md", "# fund\n\nWaiting on the p. 12 "
              "statement _(per the listing)_. Then decide.\n\nAsk for nr. 4 and revisit when "
              "the statement is in, see p. 3. Then decide.\n")
        idea = next(i for i in scan(self.root, TODAY)["ideas"] if i["name"] == "fund")
        self.assertEqual(idea["stage"], "Waiting on the p. 12 statement (per the listing)")
        self.assertEqual(idea["revisit"],
                         "Ask for nr. 4 and revisit when the statement is in, see p. 3")

    def test_ideas_touched_the_same_day_list_by_name(self):
        for name in ("zeta", "alpha", "mid"):
            write(self.root, f"resources/ideas/{name}/brief.md", f"# {name}\n")
        self.assertEqual([i["name"] for i in scan(self.root, TODAY)["ideas"]],
                         ["alpha", "mid", "zeta"])

    def test_triage_reaches_the_report(self):
        build_vault(self.root)
        self.assertEqual(scan(self.root, TODAY)["triage"],
                         ["20260919 Something - Note.md"])

    def test_a_folder_in_triage_is_one_item_with_its_file_count(self):
        build_vault(self.root)
        write(self.root, "triage/scans/a.pdf", "x")
        write(self.root, "triage/scans/2026/b.pdf", "x")
        write(self.root, "triage/scans/.DS_Store", "x")
        write(self.root, "triage/empty/.gitkeep", "")
        write(self.root, "triage/synced/desktop.ini", "x")
        write(self.root, "triage/repo/.git/config", "x")
        got = scan(self.root, TODAY)
        self.assertEqual(got["triage"], ["20260919 Something - Note.md", "scans/"])
        self.assertEqual(got["triage_preview"]["scans/"], {"subject": "scans/ (2 files)"})

    def test_an_idea_carries_its_stage_date_its_revisit_sentence_and_what_names_it(self):
        build_vault(self.root)
        write(self.root, "resources/ideas/acme-deal/brief.md", "\n".join([
            "# Acme deal", "", "**Stage:** Qualified (since 2026-09-01; prices hold to 2026-10-31)",
            "", "Some prose about it. Revisit when [Jan](../../../areas/network/jan.md) has "
            "replied, or by month end. Then decide.", ""]))
        write(self.root, "areas/business/actions.md", "# b\n\n"
              "- [ ] Call about [the deal](../../resources/ideas/acme-deal/brief.md) 📅 2026-09-25\n"
              "- [ ] Send the acme deal deck\n- [ ] Unrelated thing\n")
        idea = next(i for i in scan(self.root, TODAY)["ideas"] if i["name"] == "acme-deal")
        self.assertEqual(idea["since"], "2026-09-01")
        self.assertEqual(idea["revisit"], "Revisit when Jan has replied, or by month end")
        self.assertEqual(idea["actions"], [{"file": "areas/business/actions.md", "line": 3},
                                           {"file": "areas/business/actions.md", "line": 4}])

    def test_an_idea_without_a_since_date_or_trigger_carries_none(self):
        build_vault(self.root)
        idea = scan(self.root, TODAY)["ideas"][0]
        self.assertEqual((idea["since"], idea["revisit"], idea["actions"]), (None, None, []))

    def test_a_triage_note_previews_its_sender_and_title(self):
        build_vault(self.root)
        write(self.root, "triage/20260920 Mail - Hello.md", "\n".join([
            "---", "source: gmail", "---", "# Re: Hello", "",
            "- **From:** Jan Janssen <jan@be.example>", "- **Received:** 2026-09-20", "",
            "**2026-09-20, Jan to Sam**", "", "Plus: one thing.", "Second line.", "",
            "Later paragraph."]))
        got = scan(self.root, TODAY)["triage_preview"]["20260920 Mail - Hello.md"]
        self.assertEqual(got, {"from": "Jan Janssen <jan@be.example>", "subject": "Re: Hello"})

    def test_an_eml_previews_its_headers_and_other_formats_have_none(self):
        build_vault(self.root)
        write(self.root, "triage/m.eml", "From: Ann <ann@be.example>\nSubject: Quote\n"
              "Content-Type: text/plain; charset=utf-8\n\nHello,\n\nthe quote is attached.\n")
        (self.root / "triage" / "scan.docx").write_bytes(b"PK\x03\x04")
        got = scan(self.root, TODAY)["triage_preview"]
        self.assertEqual(got["m.eml"], {"from": "Ann <ann@be.example>", "subject": "Quote"})
        self.assertNotIn("scan.docx", got)

    def test_a_sign_in_code_or_reset_link_is_marked_auth_and_never_previewed(self):
        build_vault(self.root)
        write(self.root, "triage/20260920 Your code 1a2b3c.md",
              "# Your code\n\n- **From:** Shop <noreply@shop.example>\n\n"
              "Your verification code is 482913.\n")
        write(self.root, "triage/reset.eml", "From: Bank <noreply@bank.example>\n"
              "Subject: Account notice\nContent-Type: text/plain; charset=utf-8\n\n"
              "Reset your password: https://bank.example/reset?token=9f8e7d\n")
        (self.root / "triage" / "Your sign-in link 774411.pdf").write_bytes(b"%PDF-1.4")
        got = scan(self.root, TODAY)["triage_preview"]
        for name in ("20260920 Your code 1a2b3c.md", "reset.eml", "Your sign-in link 774411.pdf"):
            self.assertEqual(got[name], {"auth": True}, name)
        for secret in ("482913", "9f8e7d", "noreply@"):
            self.assertNotIn(secret, json.dumps(got))

    def test_a_booking_confirmation_code_is_not_a_sign_in_code(self):
        build_vault(self.root)
        write(self.root, "triage/booking.md", "# Your booking\n\n"
              "Your booking confirmation code is K7Q2. The invoice is attached.\n")
        got = scan(self.root, TODAY)["triage_preview"]["booking.md"]
        self.assertNotIn("auth", got)

    def test_a_pdf_previews_through_its_markdown_twin(self):
        build_vault(self.root)
        (self.root / "triage" / "invoice.pdf").write_bytes(b"%PDF-1.4")
        write(self.root, "triage/invoice.md", "# Invoice 42\n\nAmount due by Friday.\n")
        got = scan(self.root, TODAY)["triage_preview"]
        self.assertEqual(got["invoice.pdf"], {"subject": "Invoice 42"})

    def test_an_entity_scope_asks_neither_question(self):
        build_vault(self.root)
        got = scan(self.root, TODAY, entity="acme-website")
        self.assertNotIn("ideas", got)
        self.assertNotIn("triage", got)
        self.assertNotIn("lifecycles", got)


class LifecycleCounts(VaultCase):

    def test_one_line_per_lifecycle_with_counts_by_live_stage(self):
        write(self.root, "CLAUDE.md", "\n".join([
            "# Vault", "", "## Deal lifecycle", "",
            "| Stage | PARA home |", "|---|---|",
            "| Lead | `areas/business/leads.md` (row) |",
            "| Qualified | `resources/ideas/<company>/` |",
            "| Lost | `archive/ideas/<company>/` |", "",
        ]) + "\n")
        write(self.root, "areas/business/leads.md", "\n".join([
            "# Leads", "", "## Open", "",
            "| Company | Stage |", "|---|---|", "| Acme | Lead |",
            "", "## Closed", "",
            "| Company | Stage |", "|---|---|", "| Old Co | Lead |", "",
        ]) + "\n")
        write(self.root, "resources/ideas/beta/brief.md", "# Beta\n\n**Stage:** Qualified\n")
        write(self.root, "archive/ideas/gone/brief.md", "# Gone\n\n**Stage:** Lost\n")
        lc = scan(self.root, TODAY)["lifecycles"][0]
        self.assertEqual(lc["heading"], "Deal lifecycle")
        self.assertEqual(lc["counts"], [{"stage": "Lead", "count": 1},
                                        {"stage": "Qualified", "count": 1}])

    def test_a_register_stage_reads_the_way_the_pipeline_reads_it(self):
        write(self.root, "CLAUDE.md", "\n".join([
            "# Vault", "", "## Deal lifecycle", "",
            "| Stage | PARA home |", "|---|---|",
            "| Lead, Qualified | `areas/business/leads.md` (row) |",
            "| Negotiating | |", "",
        ]) + "\n")
        write(self.root, "areas/business/leads.md", "\n".join([
            "# Leads", "", "| Company | stage |", "|---|---|",
            "| Acme | Qualified - since 2026-09-01 |", "| Beta | Lead (since 2026-09-02) |", "",
        ]) + "\n")
        lc = scan(self.root, TODAY)["lifecycles"][0]
        self.assertEqual(lc["counts"], [{"stage": "Lead", "count": 1},
                                        {"stage": "Qualified", "count": 1},
                                        {"stage": "Negotiating", "count": 0}])

    def test_a_vault_with_no_lifecycle_carries_an_empty_list(self):
        build_vault(self.root)
        self.assertEqual(scan(self.root, TODAY)["lifecycles"], [])


def build_people_vault(root):
    """Two deals championed by one contact, a third by another, and actions owed both ways."""
    write(root, "CLAUDE.md", "\n".join([
        "# Vault", "", "## Deal lifecycle", "",
        "| Stage | PARA home |", "|---|---|",
        "| Lead | `areas/business/leads.md` (row) |",
        "| Proposal | `resources/ideas/<company>/` |",
        "| Won | `projects/<company>/` |", "",
    ]) + "\n")
    write(root, "areas/business/leads.md", "\n".join([
        "# Leads", "", "## Open", "",
        "| Company | Champion | Stage | Next step | Last touch |", "|---|---|---|---|---|",
        "| Gamma | [Piet](../network/piet-peeters.md) | Lead (since 2026-09-11) | - | "
        "2026-09-15, intro call |", "",
    ]) + "\n")
    for name in ("acme", "beta"):
        write(root, f"resources/ideas/{name}/brief.md",
              f"# {name}\n\n**Stage:** Proposal (since 2026-09-01)\n"
              f"**Champion:** [An](../../../areas/network/an-aerts.md)\n"
              f"**Last touch:** 2026-09-1{len(name)}, sent the proposal\n")
    write(root, "projects/delta/brief.md", "# delta\n\n**Champion:** [Piet](../../areas/network/piet-peeters.md)\n")
    write(root, "projects/delta/actions.md", "# delta\n\n## Next actions\n"
          "- [ ] Draft the plan 📅 2026-09-30\n")
    write(root, "areas/network/an-aerts.md", "\n".join([
        "# An Aerts", "", "**Kind:** **Prospect**", "", "## Next actions",
        "- [ ] Chase the acme signature 📅 2026-09-25",
        "  - for [acme](../../resources/ideas/acme/brief.md)",
        "- [ ] Waiting on [An](an-aerts.md): the beta budget (since 2026-09-05)",
        "- [x] Thanked An ✅ 2026-09-18", "",
    ]) + "\n")
    write(root, "areas/network/piet-peeters.md", "# Piet Peeters\n\n## Next actions\n"
          "- [ ] Send Piet the case study 📅 2026-09-24\n")
    write(root, "areas/network/nobody.md", "# Nobody\n\nNothing open.\n")
    write(root, "areas/business/actions.md", "# business\n\n## Next actions\n"
          "- [ ] Call [Piet](../network/piet-peeters.md) about the 11:00 slot 📅 2026-09-22\n")
    return root


class Dashboard(VaultCase):
    """What the dashboard reads beyond the brief: who each action is owed to, the people
    with something open either way, and every live staged entity."""

    def setUp(self):
        super().setUp()
        self.report = scan(build_people_vault(self.root), TODAY)

    def owed(self, text):
        return self.task(self.report, text)["owed_to"]

    def test_an_action_is_owed_to_its_card_a_card_it_links_or_its_projects_champion(self):
        self.assertEqual(self.owed("Send Piet the case study"), "piet-peeters")
        self.assertEqual(self.owed("Call [Piet](../network/piet-peeters.md) about the 11:00 slot"), "piet-peeters")
        self.assertEqual(self.owed("Draft the plan"), "piet-peeters")

    def test_a_card_the_brief_links_on_another_field_is_not_owed_its_tasks(self):
        write(self.root, "projects/house/brief.md",
              "# house\n\n**Source:** [Piet](../../areas/network/piet-peeters.md)\n")
        write(self.root, "projects/house/actions.md", "# house\n\n## Next actions\n"
              "- [ ] Book the survey 📅 2026-09-30\n")
        report = scan(self.root, TODAY)
        self.assertIsNone(self.task(report, "Book the survey")["owed_to"])
        self.assertEqual(self.task(report, "Draft the plan")["owed_to"], "piet-peeters")

    def test_links_include_the_indented_detail_lines(self):
        t = self.task(self.report, "Chase the acme signature")
        self.assertEqual(t["links"], ["resources/ideas/acme/brief.md"])

    def test_a_contact_with_two_deals_lends_a_step_only_to_the_deal_it_names(self):
        items = {i["name"]: i for i in self.report["pipeline_items"]}
        self.assertEqual(items["acme"]["next_step"], "Chase the acme signature")
        self.assertIsNone(items["beta"]["next_step"])
        self.assertEqual((items["acme"]["contact"], items["acme"]["since"],
                          items["acme"]["last_touch"], items["acme"]["last_touch_note"]),
                         ("an-aerts", "2026-09-01", "2026-09-14", "sent the proposal"))

    def test_a_register_row_keeps_its_own_step_and_a_dash_is_none(self):
        gamma = next(i for i in self.report["pipeline_items"] if i["name"] == "Gamma")
        self.assertEqual((gamma["contact"], gamma["since"], gamma["last_touch"]),
                         ("piet-peeters", "2026-09-11", "2026-09-15"))
        # A lone contact lends its soonest card item to the one entity it champions.
        self.assertEqual(gamma["next_step"], "Send Piet the case study")

    def test_a_link_in_a_next_step_reads_as_its_label(self):
        write(self.root, "areas/network/piet-peeters.md", "# Piet Peeters\n\n## Next actions\n"
              "- [ ] Send [Piet](piet-peeters.md) the [quote](../../resources/quote (signed).pdf) 📅 2026-09-24\n")
        items = {i["name"]: i for i in scan(self.root, TODAY)["pipeline_items"]}
        self.assertEqual(items["Gamma"]["next_step"], "Send Piet the quote")

    def test_people_owed_both_ways_with_the_latest_touch_and_its_source(self):
        rows = {p["person"]: p for p in self.report["people"]}
        self.assertNotIn("nobody", rows)
        an = rows["an-aerts"]
        self.assertEqual((an["name"], an["kind"], an["owe"], an["owe_next_due"], an["waiting"],
                          an["waiting_since"]),
                         ("An Aerts", "prospect", 1, "2026-09-25", 1, "2026-09-05"))
        self.assertEqual((an["last_touch"], an["last_touch_from"]), ("2026-09-18", "closed action"))
        piet = rows["piet-peeters"]
        self.assertEqual((piet["owe"], piet["entity"]["name"], piet["last_touch_from"]),
                         (3, "Gamma", "Gamma"))

    def test_an_entity_scope_carries_none_of_it(self):
        got = scan(self.root, TODAY, entity="delta")
        self.assertNotIn("people", got)
        self.assertNotIn("pipeline_items", got)


def build_review_vault(root):
    """A week to review against TODAY: closes inside and outside it and one undated, a due
    date it let pass, stage changes in it and before it, and dated log entries."""
    write(root, "CLAUDE.md", "\n".join([
        "# Vault", "", "## Deal lifecycle", "",
        "| Stage | PARA home |", "|---|---|",
        "| Lead | `areas/business/leads.md` (row) |",
        "| Qualified | `resources/ideas/<company>/` |",
        "| Lost | `archive/ideas/<company>/` |", "",
    ]) + "\n")
    write(root, "projects/acme-website/actions.md", "\n".join([
        "# acme-website - Actions", "", "## Build",
        "- [ ] Slipped this week 📅 2026-09-17",
        "- [ ] Slipped long ago 📅 2026-08-01",
        "- [ ] Due today 📅 2026-09-21",
        "- [ ] Still ahead 📅 2026-09-25",
        "- [x] Closed this week ✅ 2026-09-18",
        "- [x] Closed on the first day ✅ 2026-09-15",
        "- [x] Closed the day before ✅ 2026-09-14",
        "- [x] Closed with no date",
        "- [-] Dropped this week 🔼 📅 2026-09-30 ❌ 2026-09-17 (dropped: the client declined)",
        "- [-] Dropped before it ❌ 2026-09-14 (dropped: too late)",
        "- [-] Dropped with no date",
        "", "```markdown", "- [x] A sample close ✅ 2026-09-18", "```", "",
    ]) + "\n")
    write(root, "areas/network/jan-janssen.md",
          "# Jan Janssen\n\n## History\n- [x] Thanked Jan ✅ 2026-09-16\n\n"
          "## Next actions\n_None currently._\n")
    write(root, "areas/garden/brief.md", "# garden\n")
    write(root, "archive/projects/old-site/actions.md",
          "# old-site\n\n- [x] Shipped the old site ✅ 2026-09-16\n- [x] An archived undated close\n")
    write(root, "areas/business/leads.md", "\n".join([
        "# Leads", "", "## Open", "",
        "| Company | Stage |", "|---|---|",
        "| [Acme](https://acme.example) | Lead (since 2026-09-16) |",
        "| Beta | Lead (since 2026-08-01) |", "",
        "## Closed", "",
        "| Company | Stage |", "|---|---|", "| Old Co | Lead (since 2026-09-19) |", "",
    ]) + "\n")
    write(root, "resources/ideas/gamma/brief.md", "# gamma\n\n**Stage:** Qualified (since 2026-09-20)\n")
    write(root, "resources/ideas/eps/brief.md", "# eps\n\n**Stage:** Qualified (since 2026-09-01)\n")
    write(root, "resources/ideas/zeta/brief.md", "# zeta\n\n**Stage:** Qualified\n")
    write(root, "archive/ideas/delta/brief.md", "# delta\n\n**Stage:** Lost (since 2026-09-17)\n")
    write(root, "projects/acme-website/brief.md", "\n".join([
        "# acme-website", "", "## Development log", "",
        "- **2026-09-16** - Chose the hosted checkout over a custom cart.",
        "- 2026-09-02: Kept the old URL structure.", "",
        "### 2026-09-19", "", "Dropped the blog migration from scope.", "",
        "## Status", "", "- 2026-09-18 A status line, not a log entry.", "",
    ]) + "\n")
    write(root, "projects/acme-website/sources/20260917 Kickoff.md",
          "# Kickoff\n\n## Decisions\n\n- 2026-09-17 A meeting record, not the log.\n")
    write(root, "areas/business/decision-log.md",
          "# Decision log\n\n| Date | Decision |\n|---|---|\n| 2026-09-20 | Raised the day rate |\n")
    return root


class Review(VaultCase):

    def setUp(self):
        super().setUp()
        build_review_vault(self.root)

    def review(self, window="week", **kw):
        return scan(self.root, TODAY, review=window, **kw)["review"]

    def done_texts(self, review):
        return {i["text"] for row in review["done"]["by_entity"] for i in row["items"]}

    def test_a_week_is_the_seven_days_ending_today_and_a_month_the_thirty(self):
        self.assertEqual(review_window("week", TODAY),
                         {"start": "2026-09-15", "end": "2026-09-21", "days": 7})
        self.assertEqual(review_window("month", TODAY)["start"], "2026-08-23")
        self.assertEqual(review_window("2026-09-01", TODAY),
                         {"start": "2026-09-01", "end": "2026-09-21", "days": 21})

    def test_a_window_that_names_no_past_date_is_refused(self):
        for arg in ("fortnight", "2026-09-22", "2026-13-01", ""):
            self.assertIsNone(review_window(arg, TODAY), arg)

    def test_only_a_close_dated_inside_the_window_is_done(self):
        got = self.review()
        self.assertEqual(self.done_texts(got),
                         {"Closed this week", "Closed on the first day", "Thanked Jan",
                          "Shipped the old site"})
        self.assertEqual(got["done"]["count"], 4)

    def test_a_close_with_no_date_is_counted_and_never_given_one(self):
        got = self.review()["done"]
        self.assertEqual(got["undated"], 1)
        self.assertNotIn("Closed with no date", self.done_texts(self.review()))

    def test_a_drop_is_counted_apart_from_a_close_with_its_reason(self):
        got = self.review()["dropped"]
        self.assertEqual((got["count"], got["undated"]), (1, 1))
        item = got["by_entity"][0]["items"][0]
        self.assertEqual((item["text"], item["dropped"], item["reason"]),
                         ("Dropped this week", "2026-09-17", "the client declined"))
        self.assertNotIn("Dropped this week", self.done_texts(self.review()))
        self.assertNotIn("Dropped this week", [t["text"] for t in scan(self.root, TODAY)["tasks"]])

    def test_done_groups_by_entity_and_an_archived_entity_says_so(self):
        rows = {(r["bucket"], r["label"]): r for r in self.review()["done"]["by_entity"]}
        self.assertEqual(rows[("P", "acme-website")]["count"], 2)
        self.assertEqual(rows[("A", "network")]["items"][0]["person"], "jan-janssen")
        self.assertTrue(rows[("P", "old-site")]["archived"])
        self.assertFalse(rows[("P", "acme-website")]["archived"])

    def test_slipped_is_a_due_date_inside_the_window_that_is_still_open(self):
        got = self.review()["slipped"]
        self.assertEqual([(s["text"], s["due"], s["days_late"]) for s in got],
                         [("Slipped this week", "2026-09-17", 4)])

    def test_moved_counts_every_stage_entered_in_the_window_a_terminal_one_included(self):
        lc = self.review()["moved"][0]
        self.assertEqual(lc["heading"], "Deal lifecycle")
        self.assertEqual(lc["count"], 4)
        self.assertEqual([(e["name"], e["stage"], e["since"], e["terminal"], e["closed"])
                          for e in lc["entities"]],
                         [("Acme", "Lead", "2026-09-16", False, False),
                          ("delta", "Lost", "2026-09-17", True, True),
                          ("Old Co", "Lead", "2026-09-19", False, True),
                          ("gamma", "Qualified", "2026-09-20", False, False)])

    def test_a_lifecycle_where_nothing_moved_still_has_its_line(self):
        lc = self.review("2026-09-21")["moved"][0]
        self.assertEqual((lc["heading"], lc["count"], lc["entities"]), ("Deal lifecycle", 0, []))

    def test_decisions_are_dated_log_entries_inside_the_window(self):
        got = self.review()["decisions"]
        self.assertEqual([(d["date"], d["text"], d["file"]) for d in got], [
            ("2026-09-16", "Chose the hosted checkout over a custom cart.",
             "projects/acme-website/brief.md"),
            ("2026-09-19", "Dropped the blog migration from scope.",
             "projects/acme-website/brief.md"),
            ("2026-09-20", "Raised the day rate", "areas/business/decision-log.md"),
        ])

    def test_only_a_development_log_is_read_never_a_call_log_or_a_backlog(self):
        write(self.root, "areas/ops/brief.md", "\n".join([
            "# ops", "", "## Call log", "- 2026-09-17 Called the host.", "",
            "## Backlog", "- 2026-09-18 Someday, the migration.", "",
            "## Development log (newest first)", "- 2026-09-18 Moved to the managed host.", "",
        ]) + "\n")
        got = [d["text"] for d in self.review()["decisions"] if d["file"] == "areas/ops/brief.md"]
        self.assertEqual(got, ["Moved to the managed host."])

    def test_stuck_reuses_the_overdue_lane_and_the_entities_with_nothing_open(self):
        got = self.review()["stuck"]
        overdue = [t["text"] for t in scan(self.root, TODAY)["tasks"] if t["lane"] == "overdue"]
        self.assertEqual(len(got["overdue"]), len(overdue))
        self.assertEqual(got["no_next_step"], ["business", "garden"])

    def test_stuck_names_the_oldest_overdue_item(self):
        self.assertEqual(self.review()["stuck"]["oldest"],
                         {"file": "projects/acme-website/actions.md", "line": 5})

    def test_one_entity_is_reviewed_on_its_own_files_alone(self):
        got = self.review(entity="acme-website")
        self.assertEqual(self.done_texts(got), {"Closed this week", "Closed on the first day"})
        self.assertEqual(got["done"]["undated"], 1)
        self.assertEqual([s["text"] for s in got["slipped"]], ["Slipped this week"])
        self.assertEqual({d["file"] for d in got["decisions"]}, {"projects/acme-website/brief.md"})
        self.assertEqual(got["moved"][0]["count"], 0)
        self.assertEqual(got["stuck"]["no_next_step"], [])

    def test_a_name_that_resolves_to_nothing_gets_no_review(self):
        self.assertIsNone(self.review(entity="nothing-like-this"))

    def test_no_review_block_without_the_scope(self):
        self.assertNotIn("review", scan(self.root, TODAY))


class SilentSources(VaultCase):
    """A source's newest delivery to this vault, read from its own ledger in a temporary
    PARAOS_HOME, against the cadence its Triage sources row declares."""

    GRANOLA = "| granola | sync-script 🔁 every week | `resources/scripts/granola.js` | Meetings. |"

    def setUp(self):
        super().setUp()
        self.vault = self.root / "vault"
        self.home = self.root / "home"
        build_vault(self.vault)

    def declare(self, *rows):
        write(self.vault, "CLAUDE.md", "# Vault\n\n## Triage sources\n\n"
              "| Source | Type | Endpoint | Relevant when |\n|---|---|---|---|\n"
              + "".join(r + "\n" for r in rows))

    def ledger(self, rel, data):
        write(self.home, rel, data if isinstance(data, str) else json.dumps(data))

    def notes(self, vault, *names):
        return {f"{vault.name}-{i}": str(vault / "triage" / n) for i, n in enumerate(names)}

    def silent(self, **kw):
        return scan(self.vault, TODAY, paraos_home=self.home, **kw)["flags"]["silent_sources"]

    def test_a_source_quiet_for_longer_than_its_cadence_is_flagged(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json", {
            **self.notes(self.vault, "20260901 Kickoff.md", "20260912 Review.md"),
            **self.notes(self.root / "other-vault", "20260920 Routed elsewhere.md")})
        self.assertEqual([(s["source"], s["newest"], s["days"], s["cadence"]) for s in self.silent()],
                         [("granola", "2026-09-12", 9, "every week")])

    def test_a_source_outside_the_vault_has_no_ledger_looked_for(self):
        row = {"kind": "sync-script", "mailbox": None}
        with mock.patch.object(Path, "is_file", return_value=False) as opened:
            for path in ("//host.example/share/granola.js", r"\\host.example\share\granola.js"):
                self.assertIsNone(brief_scan.delivered(self.vault, dict(row, path=path), self.home))
        opened.assert_not_called()

    def test_a_source_heard_from_within_its_cadence_is_not_flagged(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json", self.notes(self.vault, "20260918 Standup.md"))
        self.assertEqual(self.silent(), [])

    def test_a_row_with_no_cadence_or_a_source_with_no_ledger_is_not_checked(self):
        self.declare("| granola | sync-script | `resources/scripts/granola.js` | Meetings. |",
                     "| pocket | sync-script 🔁 every week | `resources/scripts/pocket.py` | Calls. |")
        self.ledger("data/granola/synced.json", self.notes(self.vault, "20260101 Old.md"))
        self.assertEqual(self.silent(), [])

    def test_a_date_later_than_today_never_makes_a_source_current(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json",
                    self.notes(self.vault, "20260901 Real.md", "20261231 Corrupt.md"))
        self.assertEqual([s["newest"] for s in self.silent()], ["2026-09-01"])

    def test_an_unreadable_ledger_is_flagged_never_passed(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json", "{not json")
        got = self.silent()
        self.assertEqual([(s["source"], s["newest"], s["error"]) for s in got],
                         [("granola", None, "unreadable")])

    def test_the_ledger_in_the_vault_counts_whichever_machine_wrote_it(self):
        self.declare(self.GRANOLA)
        write(self.vault, "resources/scripts/granola.synced.json", json.dumps(
            {"a": "D:/Other machine/vault/triage/20260901 Kickoff.md"}))
        self.ledger("data/granola/synced.json", self.notes(self.vault, "20260905 Older here.md"))
        self.assertEqual([(s["newest"], s["ledger"].endswith("resources/scripts/granola.synced.json"))
                          for s in self.silent()], [("2026-09-05", True)])

    def test_the_older_cache_copy_of_a_ledger_is_read_too(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json", self.notes(self.vault, "20260901 Early.md"))
        self.ledger("cache/granola/synced.json", self.notes(self.vault, "20260919 Late.md"))
        self.assertEqual(self.silent(), [])

    def test_a_mailbox_reads_what_ingest_routed_to_this_vault(self):
        self.declare("| work | connector: google-workspace 🔁 every 2 weeks | "
                     "`ann@example.com` | Clients. |")
        self.ledger("cache/ingest/ledger.json", {"by_message_id": {}, "mailboxes": {
            "ann@example.com": {
                "t1": {"routed": ["vault"], "seen_date": "2026-09-02T10:00:00+02:00"},
                "t2": {"routed": ["other-vault"], "seen_date": "2026-09-20T10:00:00+02:00"}}}})
        self.assertEqual([(s["source"], s["newest"], s["days"]) for s in self.silent()],
                         [("work", "2026-09-02", 19)])

    def test_a_mailbox_reads_the_registry_name_where_the_folder_differs(self):
        self.declare("| work | connector: google-workspace 🔁 every 2 weeks | "
                     "`ann@example.com` | Clients. |")
        write(self.home, "vaults.json", json.dumps([{"name": "Work", "path": str(self.vault)}]))
        self.ledger("cache/ingest/ledger.json", {"by_message_id": {}, "mailboxes": {
            "ann@example.com": {"t1": {"routed": ["Work"],
                                       "seen_date": "2026-09-02T10:00:00+02:00"}}}})
        self.assertEqual([s["newest"] for s in self.silent()], ["2026-09-02"])

    def test_an_entity_scope_does_not_check_silence(self):
        self.declare(self.GRANOLA)
        self.ledger("data/granola/synced.json", self.notes(self.vault, "20260901 Old.md"))
        self.assertIsNone(self.silent(entity="acme-website"))


class Unattended(VaultCase):
    """The newest unattended triage run under the vault's registry name, and a proposal."""

    def setUp(self):
        super().setUp()
        self.vault = self.root / "vault"
        self.home = self.root / "home"
        build_vault(self.vault)

    def unattended(self):
        return scan(self.vault, TODAY, paraos_home=self.home)["unattended"]

    def test_none_without_a_run_or_a_proposal(self):
        self.assertIsNone(self.unattended())

    def test_the_newest_run_is_counted_under_the_registry_name(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        items = [{"action": "Dismiss (noise)"}, {"action": "Dismiss (noise)"},
                 {"action": "Delete (duplicate)"}]
        write(self.home, "quarantine/north/20260101-0700/manifest.json", '{"items": []}')
        write(self.home, "quarantine/north/20260102-0700/manifest.json",
              json.dumps({"items": items}))
        write(self.home, "quarantine/north/20260103-0700/manifest.json", "not json")
        self.assertEqual(self.unattended(), {"run": "20260103-0700", "acted": {},
                                             "proposal_waiting": False})
        (self.home / "quarantine/north/20260103-0700/manifest.json").unlink()
        self.propose("north-20260102-0700")
        self.assertEqual(self.unattended(), {
            "run": "20260102-0700", "acted": {"Dismiss (noise)": 2, "Delete (duplicate)": 1},
            "proposal_waiting": True})

    def propose(self, name):
        held = write(self.vault, "triage/held.md", "Held for the operator.\n")
        manifest = {"root": str(self.vault), "items": [
            {"item": "held.md", "md5": hashlib.md5(held.read_bytes()).hexdigest()}]}
        write(self.home, f"cache/triage/proposals/{name}.md",
              f"# Waiting\n\n```json\n{json.dumps(manifest)}\n```\n")
        return held

    def test_a_proposal_whose_items_left_triage_is_not_waiting(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        self.propose("north-20260102-0700").unlink()
        self.assertEqual(self.unattended(), {"run": "20260102-0700", "acted": {},
                                             "proposal_waiting": False})

    def test_a_newer_run_that_only_proposed_dates_the_row_and_acted_nothing(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        write(self.home, "quarantine/north/20260101-070000/manifest.json",
              json.dumps({"items": [{"action": "Dismiss (noise)"}]}))
        write(self.home, "cache/triage/proposals/decided/north-20260105-0616.md", "x\n")
        self.assertEqual(self.unattended(), {"run": "20260105-0616", "acted": {},
                                             "proposal_waiting": False})

    def test_a_run_that_acted_and_proposed_counts_what_it_acted_on(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        write(self.home, "quarantine/north/20260105-061612/manifest.json",
              json.dumps({"items": [{"action": "Dismiss (noise)"}]}))
        self.propose("north-20260105-0616")
        self.assertEqual(self.unattended(), {"run": "20260105-061612",
                                             "acted": {"Dismiss (noise)": 1},
                                             "proposal_waiting": True})

    def test_a_proposal_of_a_vault_whose_name_extends_this_one_is_not_waiting(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        write(self.home, "cache/triage/proposals/north-east-20260102-0700.md", "x\n")
        self.assertIsNone(self.unattended())


class DeepCleanDue(VaultCase):
    """The day a /para-deep-clean pass last ran, where that is over a month ago or never."""

    def setUp(self):
        super().setUp()
        self.vault = self.root / "vault"
        self.home = self.root / "home"
        build_vault(self.vault)

    def due(self, **kw):
        return scan(self.vault, TODAY, paraos_home=self.home, **kw)["flags"]["deep_clean_due"]

    def test_never_run_is_due_with_no_date(self):
        self.assertEqual(self.due(), {"last": None, "days": None})

    def test_a_run_within_the_month_is_not_due(self):
        write(self.home, "data/deep-clean/vault.txt", "2026-08-22\n")
        self.assertIsNone(self.due())

    def test_an_older_run_under_the_registry_name_is_due_with_its_age(self):
        write(self.home, "vaults.json", json.dumps([{"name": "north", "path": str(self.vault)}]))
        write(self.home, "data/deep-clean/vault.txt", "2026-09-20\n")
        write(self.home, "data/deep-clean/north.txt", "2026-08-21\n")
        self.assertEqual(self.due(), {"last": "2026-08-21", "days": 31})

    def test_a_vault_stamp_from_another_machine_is_a_recent_run(self):
        write(self.vault, "resources/logs/deep-clean.txt", "2026-09-20\n")
        self.assertIsNone(self.due())

    def test_the_newer_of_the_vault_and_machine_stamps_counts(self):
        write(self.vault, "resources/logs/deep-clean.txt", "2026-08-01\n")
        write(self.home, "data/deep-clean/vault.txt", "2026-08-11\n")
        self.assertEqual(self.due(), {"last": "2026-08-11", "days": 41})
        write(self.vault, "resources/logs/deep-clean.txt", "2026-08-15\n")
        self.assertEqual(self.due(), {"last": "2026-08-15", "days": 37})

    def test_an_entity_scope_does_not_check_it(self):
        self.assertIsNone(self.due(entity="acme-website"))


class Health(VaultCase):
    """The vault's health card: one level per signal, and the worst of the counted ones."""

    def setUp(self):
        super().setUp()
        self.vault = self.root / "vault"
        self.home = self.root / "home"
        build_vault(self.vault)
        self.today = date.today()

    def card(self, model=None):
        return scan(self.vault, self.today, paraos_home=self.home, model=model)["health"]

    def arrived(self, rel, days):
        """When `rel` arrived, and the folders above it, patched: no call sets a change time on
        every platform."""
        stamp = datetime.combine(self.today - timedelta(days=days), time(12)).timestamp()
        names, real = Path(rel).parts, Path.stat

        def stat(path, *args, **kwargs):
            st = real(path, *args, **kwargs)
            if Path(path).name not in names:
                return st
            fields = {k: getattr(st, k) for k in dir(st) if k.startswith("st_")}
            return SimpleNamespace(**dict(fields, st_ctime=stamp))
        return mock.patch.object(Path, "stat", stat)

    def test_an_old_triage_item_needs_care_and_a_new_one_is_ok(self):
        self.assertEqual(self.card()["signals"]["triage"]["level"], "ok")
        with self.arrived("triage/20260919 Something - Note.md", 20):
            got = self.card()["signals"]["triage"]
        self.assertEqual((got["level"], got["items"], got["oldest_days"]), ("care", 1, 20))

    def test_an_item_ages_from_its_arrival_not_its_modified_date(self):
        old = datetime(2005, 6, 1, 12).timestamp()
        os.utime(self.vault / "triage/20260919 Something - Note.md", (old, old))
        self.assertLess(self.card()["signals"]["triage"]["oldest_days"], 2)

    def test_a_quiet_vault_the_operator_only_stewards_asks_who_should_use_it(self):
        self.assertIn("my open actions", self.card()["signals"]["last_edit"]["fix"])
        write(self.home, "operator.json", '{"card": "an-aerts"}')
        for role, words in (("Member", "my open actions"), ("Steward", "Ask who should be using it.")):
            write(self.vault, "CLAUDE.md", "# A vault\n\n## Who writes this vault\n\n"
                  "| Person | Role |\n|---|---|\n"
                  "| [Jan](areas/network/jan-janssen.md) | Keeper |\n"
                  f"| [An](areas/network/an-aerts.md) | {role} |\n")
            self.assertIn(words, self.card()["signals"]["last_edit"]["fix"])

    def test_a_pile_of_new_items_reads_watch(self):
        for n in range(20):
            write(self.vault, f"triage/note {n}.md", "x\n")
        self.assertEqual(self.card()["signals"]["triage"]["level"], "watch")

    def test_the_deep_clean_stamp_reads_by_its_age(self):
        got = self.card()["signals"]["deep_clean"]
        self.assertEqual((got["level"], got["last"], got["days"]), ("watch", None, None))
        for days, want in ((10, "ok"), (40, "watch"), (70, "care")):
            stamp = (self.today - timedelta(days=days)).isoformat()
            write(self.home, "data/deep-clean/vault.txt", stamp + "\n")
            self.assertEqual(self.card()["signals"]["deep_clean"]["level"], want, days)

    def test_with_no_clone_the_template_is_not_judged(self):
        self.assertEqual(self.card()["signals"]["template"]["level"], "unknown")

    def test_the_template_counts_the_revisions_the_vault_has_not_had(self):
        clone = self.home / "para-os"
        git = lambda *a: subprocess.run(   # no detached run writes into .git during cleanup
            ["git", "-C", str(clone), "-c", "gc.auto=0", "-c", "maintenance.auto=false", *a],
            check=True, capture_output=True)
        write(clone, "CHANGELOG.md", "".join(f"## 2026.10.0{n}\n\nEntry.\n\n" for n in (3, 2, 1)))
        write(clone, "base/CLAUDE.md.template", "# V\n\n<!-- para-os-template: 2026.10.03 -->\n")
        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x")
        git("update-ref", "refs/remotes/origin/stable", "HEAD")
        write(self.vault, "CLAUDE.md", "# V\n\n<!-- para-os-template: 2026.10.01 -->\n")
        got = self.card()["signals"]["template"]
        self.assertEqual((got["level"], got["vault"], got["master"], got["behind"]),
                         ("watch", "2026.10.01", "2026.10.03", 2))
        write(self.vault, "CLAUDE.md", "# V" + chr(10))
        write(self.vault, ".claude/para-os/core.md", "# C" + chr(10) + "<!-- para-os-template: 2026.10.03 -->" + chr(10))
        on_two_files = self.card()["signals"]["template"]
        self.assertEqual((on_two_files["vault"], on_two_files["behind"]), ("2026.10.03", 0))

    def test_waits_past_two_weeks_are_counted(self):
        since = (self.today - timedelta(days=30)).isoformat()
        write(self.vault, "areas/business/actions.md",
              "".join(f"- [ ] Waiting on Jan: part {n} (since {since})\n" for n in range(3)))
        got = self.card()["signals"]["waits"]
        self.assertEqual((got["level"], got["count"]), ("care", 3))

    def test_every_signal_says_what_to_type(self):
        for key, signal in self.card()["signals"].items():
            self.assertRegex(signal["fix"], r"^Type [`\"]", key)

    def test_a_folder_in_triage_ages_by_the_oldest_file_inside(self):
        write(self.vault, "triage/scans/deep/letter.pdf", "x")
        write(self.vault, "triage/scans/new.pdf", "x")
        with self.arrived("triage/scans/deep/letter.pdf", 20):
            got = self.card()["signals"]["triage"]
        self.assertEqual((got["level"], got["items"], got["oldest_days"]), ("care", 2, 20))
        # /para-triage asks nothing about a folder, so the fix names the folder.
        self.assertEqual(got["fix"], 'Type `/para-triage`. Type "go through triage/scans/ with me".')

    def test_an_older_creation_date_counts_from_the_newest_folder_above_it(self):
        write(self.vault, "triage/photos/2011/beach.jpg", "x")
        for creation, photos, want in ((True, 6, 6), (True, 5573, 30), (False, 6, 5573)):
            with self.subTest(creation=creation, photos=photos), \
                    mock.patch("brief_scan.CTIME_IS_CREATION", creation), \
                    self.arrived("triage/photos/2011/beach.jpg", 5573), \
                    self.arrived("triage/photos", photos), self.arrived("triage", 30):
                self.assertEqual(self.card()["signals"]["triage"]["oldest_days"], want)

    def test_skills_read_by_their_review_stamp(self):
        write(self.vault, ".claude/skills/alpha/SKILL.md",
              "---\nname: alpha\n---\n<!-- reviewed with: model-one -->\n")
        write(self.vault, ".claude/skills/beta/SKILL.md", "---\nname: beta\n---\n")
        got = self.card(model="model-two")["signals"]["skills"]
        self.assertEqual((got["level"], got["not_recorded"], got["other_model"]),
                         ("watch", ["beta"], ["alpha"]))
        write(self.vault, ".claude/skills/beta/SKILL.md",
              "---\nname: beta\n---\n<!-- reviewed with: model-one -->\n")
        for stamped in ("model-one", "model-one[1m]"):
            write(self.vault, ".claude/skills/beta/SKILL.md",
                  f"---\nname: beta\n---\n<!-- reviewed with: {stamped} -->\n")
            for running in ("model-one", "model-one[1m]"):
                with self.subTest(stamped=stamped, running=running):
                    self.assertEqual(self.card(model=running)["signals"]["skills"]["level"], "ok")

    def test_the_overall_level_leaves_out_skills_and_auto_triage(self):
        write(self.home, "data/deep-clean/vault.txt", self.today.isoformat() + "\n")
        write(self.vault, ".claude/skills/beta/SKILL.md", "---\nname: beta\n---\n")
        held = write(self.vault, "triage/held.md", "Held.\n")
        manifest = {"root": str(self.vault), "items": [
            {"item": "held.md", "md5": hashlib.md5(held.read_bytes()).hexdigest()}]}
        write(self.home, "cache/triage/proposals/vault-20260101-0700.md",
              f"```json\n{json.dumps(manifest)}\n```\n")
        card = self.card()
        self.assertEqual((card["signals"]["skills"]["level"],
                          card["signals"]["auto_triage"]["level"]), ("watch", "watch"))
        self.assertEqual(card["level"], "ok")

    def test_an_entity_scope_has_no_card(self):
        self.assertNotIn("health", scan(self.vault, self.today, entity="acme-website",
                                        paraos_home=self.home))


class CommandLineCase(unittest.TestCase):
    """The command the skill runs: one JSON document, and a usage error for a bad argument."""

    def test_the_command_prints_the_scan_and_refuses_a_bad_argument(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = build_vault(Path(tmp) / "vault")
            done = subprocess.run([sys.executable, str(SCRIPTS / "brief_scan.py"), "--vault",
                                   str(vault), "--today", "2026-09-21", "--paraos-home", tmp],
                                  capture_output=True)
            self.assertEqual(json.loads(done.stdout.decode("utf-8"))["today"], "2026-09-21")
            for bad in (["--today", "21/09"], ["--review", "fortnight"], ["--vault", tmp + "/no"]):
                with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                    main(["--vault", str(vault)] + bad)


if __name__ == "__main__":
    unittest.main(verbosity=1)
