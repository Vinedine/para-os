#!/usr/bin/env python3
"""Tests for stage.py: /para-ingest's notes, ledger and run log, written from one run's
routed threads.

    python3 test_stage.py
    py -3 test_stage.py

Standard library only. Every vault, registry and ledger here is synthetic, built in a
temporary folder that stands in for the paraos home.
"""

import contextlib
import copy
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "multi-vault" / "para-ingest" / "scripts"))

from stage import main, safe_subject, stage  # noqa: E402

MAILBOX = "me@example.org"
THREAD = {
    "mailbox": MAILBOX, "source": "gmail", "thread_id": "18c2f0a1b2c3d4e5",
    "subject": "Re: Quarterly report",
    "link": "https://mail.google.com/mail/u/0/#all/18c2f0a1b2c3d4e5",
    "routed": ["alpha"], "reason": "contact: anna@example.org",
    "text": "preview", "own_messages": False,
    "messages": [
        {"message_id": "<m2@example.org>", "from": "Anna Example <anna@example.org>",
         "received": "2026-10-23T11:30:00+00:00", "subject": "Re: Quarterly report",
         "read": "18c2f0a1b2c3d4f0", "text": "Corrected figures."},
        {"message_id": "<m1@example.org>", "from": "Anna Example <anna@example.org>",
         "received": "2026-10-23T09:00:00+00:00", "subject": "Quarterly report",
         "read": "18c2f0a1b2c3d4e5", "text": "First draft attached."},
    ],
}
NOTE_NAME = "20261023 Re Quarterly report 85f8ab.md"
NOTE = """# Re: Quarterly report

- **Source:** gmail (me@example.org)
- **From:** Anna Example <anna@example.org>
- **Received:** 2026-10-23T11:30:00+00:00
- **Routed:** contact: anna@example.org
- **Content:** preview of 2 messages, not the full text; own messages not fetched
- **Link:** https://mail.google.com/mail/u/0/#all/18c2f0a1b2c3d4e5
- **Message id:** 18c2f0a1b2c3d4f0

**Anna Example <anna@example.org>**, 2026-10-23T09:00:00+00:00

First draft attached.

**Anna Example <anna@example.org>**, 2026-10-23T11:30:00+00:00

Corrected figures.
"""


class StageCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "paraos"
        self.home.mkdir()
        registry = []
        for name, active, extra in (("alpha", True, {}), ("beta", True, {}),
                                    ("gamma", False, {}),
                                    ("theirs", True, {"machine": "the studio laptop"})):
            vault = self.root / name
            (vault / "triage").mkdir(parents=True)
            (vault / "CLAUDE.md").write_text("# Vault\n", encoding="utf-8")
            registry.append(dict({"name": name, "path": vault.as_posix(), "kind": "test",
                                  "purpose": f"The {name} vault.", "active": active}, **extra))
        registry.append({"name": "delta", "path": (self.root / "unmounted").as_posix(),
                         "kind": "test", "purpose": "A drive that is not there.",
                         "active": True})
        (self.home / "vaults.json").write_text(json.dumps(registry), encoding="utf-8")

    def run_input(self, mode="write", threads=None, **extra):
        run = {"mode": mode, "started_at": "2026-10-24T12:00:00+00:00",
               "source_plan": {"declaring_vaults": {MAILBOX: ["alpha", "beta"]}},
               "threads": copy.deepcopy([THREAD] if threads is None else threads)}
        run.update(extra)
        return run

    def stage(self, mode="write", threads=None, **extra):
        return stage(self.run_input(mode, threads, **extra), self.home)

    def thread(self, **changes):
        return dict(copy.deepcopy(THREAD), **changes)

    def notes(self, vault="alpha"):
        return sorted(p.name for p in (self.root / vault / "triage").iterdir())

    def ledger(self):
        path = self.home / "cache" / "ingest" / "ledger.json"
        return json.loads(path.read_text(encoding="utf-8"))

    def log(self, summary):
        return json.loads(Path(summary["log"]).read_text(encoding="utf-8"))


class Preview(StageCase):

    def test_preview_writes_the_run_log_and_nothing_else(self):
        summary = self.stage("preview")
        self.assertEqual(self.notes(), [])
        self.assertFalse((self.home / "cache" / "ingest" / "ledger.json").exists())
        log = self.log(summary)
        self.assertEqual(Path(summary["log"]).parent, self.home / "cache" / "ingest" / "runs")
        self.assertEqual((log["mode"], log["files_written"]), ("preview", []))
        self.assertEqual(log["counts"]["per_vault"], {"alpha": 1, "beta": 0})
        self.assertEqual([d["routed"] for d in log["decisions"]], [["alpha"]])


class Write(StageCase):

    def test_a_write_stages_the_documented_note(self):
        self.stage()
        self.assertEqual(self.notes(), [NOTE_NAME])
        text = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertEqual(text, NOTE)

    def test_a_note_carries_what_the_mailbox_marked_its_newest_message(self):
        thread = self.thread()
        thread["messages"][0]["marked"] = " CATEGORY_UPDATES\n"
        thread["messages"][1]["marked"] = "CATEGORY_PERSONAL"
        self.stage(threads=[thread])
        text = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertEqual(text, NOTE.replace("- **Routed:**",
                                            "- **Marked:** CATEGORY_UPDATES\n- **Routed:**"))

    def test_a_mark_given_as_a_list_or_on_the_thread_is_written_too(self):
        listed = self.thread(thread_id="18c2f0a1b2c3d4e6")
        listed["messages"][0]["marked"] = ["IMPORTANT", "CATEGORY_UPDATES"]
        on_thread = self.thread(thread_id="18c2f0a1b2c3d4e7", marked="CATEGORY_PERSONAL")
        for n, message in enumerate(on_thread["messages"]):
            message["message_id"] = f"<other{n}@example.org>"
        self.stage(threads=[listed, on_thread])
        texts = "".join((self.root / "alpha" / "triage" / name).read_text(encoding="utf-8")
                        for name in self.notes())
        self.assertIn("- **Marked:** IMPORTANT CATEGORY_UPDATES\n", texts)
        self.assertIn("- **Marked:** CATEGORY_PERSONAL\n", texts)

    def test_an_empty_preview_sends_triage_to_the_source(self):
        # Two invoice requests stayed in triage as empty mails, though each had a body.
        thread = self.thread()
        newest, first = thread["messages"]
        first["text"] = ""
        newest["text"] = "\u034f \u00ad\u200c\n\ufeff"    # a sender's padding: nothing shows
        shown = ["\U0001f44d", "\u53d1\u7968", "\u20ac 12", "-"]    # an emoji, a word, a price, a dash
        thread["messages"] += [dict(first, message_id=f"<{n}@example.org>", text=text)
                               for n, text in enumerate(shown)]
        self.stage(threads=[thread])
        note = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertEqual(note.count("(preview empty: read it at source)"), 2)
        self.assertNotIn("(no text)", note)
        for text in shown:
            self.assertIn(f"\n\n{text}\n", note)

    def test_a_write_ledgers_the_thread_on_its_newest_message(self):
        self.stage()
        self.assertEqual(self.ledger(), {
            "mailboxes": {MAILBOX: {"18c2f0a1b2c3d4e5": {
                "routed": ["alpha"], "reason": "contact: anna@example.org",
                "date": "2026-10-23", "subject": "Re: Quarterly report",
                "seen_through": "<m2@example.org>",
                "seen_date": "2026-10-23T11:30:00+00:00"}}},
            "by_message_id": {"<m1@example.org>": ["alpha"], "<m2@example.org>": ["alpha"]}})

    def test_a_write_logs_what_triage_reads_and_keeps_what_it_was_given(self):
        summary = self.stage(sync_runs=[{"vault": "beta", "script": "s.py", "written": 0,
                                         "error": None}], errors=["x: expired"],
                             carry_over=[], resolved=[])
        log = self.log(summary)
        self.assertEqual(Path(summary["log"]).name[:9], "20261024-")
        self.assertEqual(log["mode"], "write")
        self.assertEqual(log["started_at"], "2026-10-24T12:00:00+00:00")
        self.assertEqual(log["files_written"],
                         [(self.root / "alpha" / "triage" / NOTE_NAME).as_posix()])
        self.assertEqual(log["counts"]["per_vault"], {"alpha": 1, "beta": 0})
        self.assertEqual(log["source_plan"],
                         {"declaring_vaults": {MAILBOX: ["alpha", "beta"]}})
        self.assertEqual(log["sync_runs"][0]["vault"], "beta")
        self.assertEqual((log["errors"], log["carry_over"], log["resolved"]),
                         (["x: expired"], [], []))
        self.assertEqual(log["decisions"], [{
            "mailbox": MAILBOX, "thread_id": "18c2f0a1b2c3d4e5",
            "subject": "Re: Quarterly report", "received": "2026-10-23T11:30:00+00:00",
            "routed": ["alpha"], "reason": "contact: anna@example.org", "resurfaced": False,
            "staged": ["alpha"], "suppressed": [], "owed": []}])

    def test_a_second_write_of_the_same_mail_stages_nothing(self):
        self.stage()
        again = self.stage(started_at="2026-10-24T12:05:00+00:00")
        self.assertEqual(self.notes(), [NOTE_NAME])
        log = self.log(again)
        self.assertEqual((log["files_written"], log["counts"]["per_vault"]["alpha"]), ([], 0))

    def test_a_thread_routed_to_two_vaults_is_staged_in_both(self):
        self.stage(threads=[self.thread(routed=["alpha", "beta"])])
        self.assertEqual((self.notes("alpha"), self.notes("beta")), ([NOTE_NAME], [NOTE_NAME]))
        self.assertEqual(self.ledger()["by_message_id"]["<m2@example.org>"], ["alpha", "beta"])

    def test_an_unrouted_thread_is_ledgered_and_staged_nowhere(self):
        log = self.log(self.stage(threads=[self.thread(routed=[], reason="no vault's rules")]))
        self.assertEqual(self.notes(), [])
        entry = self.ledger()["mailboxes"][MAILBOX]["18c2f0a1b2c3d4e5"]
        self.assertEqual((entry["routed"], entry["seen_through"]), ([], "<m2@example.org>"))
        self.assertEqual(self.ledger()["by_message_id"], {})
        self.assertEqual(log["counts"]["unrouted"], {MAILBOX: 1})

    def test_a_sign_in_code_is_ledgered_from_its_keys_alone(self):
        code = {"mailbox": MAILBOX, "thread_id": "18c2f0a1b2c3d4e5", "signin": True,
                "messages": [{"message_id": "<code@example.org>",
                              "received": "2026-10-23T11:30:00+00:00"}]}
        log = self.log(self.stage(threads=[code]))
        self.assertEqual(self.notes(), [])
        entry = self.ledger()["mailboxes"][MAILBOX]["18c2f0a1b2c3d4e5"]
        self.assertEqual((entry["subject"], entry["reason"], entry["seen_through"]),
                         ("sign-in or security code", "sign-in or security code",
                          "<code@example.org>"))
        self.assertEqual(log["counts"]["signin_codes"], {MAILBOX: 1})
        self.assertEqual(log["counts"]["unrouted"], {})

    def test_a_fetch_script_record_passes_as_it_is(self):
        message = {"subject": "Invoice 2611", "from": "billing@hostco.example",
                   "from_name": "HostCo", "received": "2026-10-23T11:30:00+00:00",
                   "preview": "Invoice 2611 is attached.", "id": "t3",
                   "message_id": "<t3@mail.example>"}
        record = dict(message, thread_id="t3", link="https://mail.example/t3",
                      message_count=1, messages=[message], participants=[message["from"]],
                      from_owner=False, read="py resources/scripts/mail.py raw t3",
                      mailbox=MAILBOX, source="mail.py fetch", routed=["alpha"],
                      reason="contact: billing@hostco.example", text="preview",
                      own_messages=False)
        self.stage(threads=[record])
        [name] = self.notes()
        text = (self.root / "alpha" / "triage" / name).read_text(encoding="utf-8")
        self.assertIn("- **From:** HostCo <billing@hostco.example>\n", text)
        self.assertIn("- **Message id:** py resources/scripts/mail.py raw t3\n", text)
        self.assertTrue(text.endswith("\n\nInvoice 2611 is attached.\n"))

    def test_a_vault_not_mounted_is_owed_and_the_thread_not_ledgered(self):
        log = self.log(self.stage(threads=[self.thread(routed=["alpha", "delta"])]))
        self.assertEqual(self.notes(), [NOTE_NAME])
        self.assertEqual(self.ledger()["mailboxes"], {})
        self.assertEqual(self.ledger()["by_message_id"]["<m2@example.org>"], ["alpha"])
        self.assertEqual(log["undelivered"], [{
            "mailbox": MAILBOX, "thread_id": "18c2f0a1b2c3d4e5",
            "subject": "Re: Quarterly report", "routed": ["alpha", "delta"],
            "delivered": ["alpha"], "owed": ["delta"],
            "keys": ["<m1@example.org>", "<m2@example.org>"],
            "received": "2026-10-23T11:30:00+00:00"}])

    def test_the_best_grouped_copy_stages_and_the_other_is_suppressed(self):
        other = self.thread(mailbox="other@example.org", thread_id="AAMkAGI2THREAD",
                            messages=[copy.deepcopy(THREAD["messages"][0])])
        log = self.log(self.stage(threads=[other, THREAD]))
        self.assertEqual(self.notes(), [NOTE_NAME])
        self.assertEqual(log["suppressed"], [{"mailbox": "other@example.org",
                                              "thread_id": "AAMkAGI2THREAD",
                                              "subject": "Re: Quarterly report",
                                              "vaults": ["alpha"]}])
        self.assertEqual(sorted(self.ledger()["mailboxes"]), [MAILBOX, "other@example.org"])

    def test_a_resurfaced_thread_stages_only_what_arrived_after_its_watermark(self):
        first = self.thread(routed=[], reason="no vault's rules",
                            messages=[copy.deepcopy(THREAD["messages"][1])])
        self.stage(threads=[first])
        self.stage(started_at="2026-10-24T13:00:00+00:00")
        text = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertIn("- **Routed:** contact: anna@example.org; resurfaced; previously "
                      "unrouted 2026-10-23, reason: no vault's rules\n", text)
        self.assertIn("- **Content:** preview of 1 message, not the full text; own messages "
                      "not fetched; 1 earlier message left out, already seen\n", text)
        self.assertNotIn("First draft attached.", text)
        entry = self.ledger()["mailboxes"][MAILBOX]["18c2f0a1b2c3d4e5"]
        self.assertEqual((entry["routed"], entry["seen_through"]), (["alpha"], "<m2@example.org>"))

    def test_a_thread_routed_elsewhere_than_on_the_last_run_is_rerouted_in_preview_too(self):
        self.stage("preview")
        again = self.stage("preview", threads=[self.thread(routed=["beta"])],
                           started_at="2026-10-24T13:00:00+00:00")
        self.assertEqual(again["rerouted"], [{"mailbox": MAILBOX, "thread_id": "18c2f0a1b2c3d4e5",
                                              "subject": "Re: Quarterly report",
                                              "before": ["alpha"], "now": ["beta"]}])

    def test_a_thread_routed_for_the_first_time_is_not_rerouted(self):
        first = self.thread(routed=[], reason="no vault's rules",
                            messages=[copy.deepcopy(THREAD["messages"][1])])
        self.stage(threads=[first])
        self.assertEqual(self.stage(started_at="2026-10-24T13:00:00+00:00")["rerouted"], [])

    def test_the_watermark_never_moves_back(self):
        self.stage()
        older = self.thread(routed=[], reason="no vault's rules",
                            messages=[copy.deepcopy(THREAD["messages"][1])])
        self.stage(threads=[older], started_at="2026-10-24T13:00:00+00:00")
        entry = self.ledger()["mailboxes"][MAILBOX]["18c2f0a1b2c3d4e5"]
        self.assertEqual((entry["routed"], entry["seen_through"]), (["alpha"], "<m2@example.org>"))

    def test_a_same_day_restage_takes_the_next_free_name(self):
        triage = self.root / "alpha" / "triage"
        (triage / NOTE_NAME).write_text(NOTE.replace("18c2f0a1b2c3d4f0", "older"),
                                        encoding="utf-8")
        self.stage()
        self.assertEqual(self.notes(), sorted([NOTE_NAME, NOTE_NAME.replace(".md", " 2.md")]))

    def test_a_note_already_on_disk_for_this_message_is_not_written_again(self):
        (self.root / "alpha" / "triage" / NOTE_NAME).write_text(NOTE, encoding="utf-8")
        log = self.log(self.stage())
        self.assertEqual((self.notes(), log["files_written"]), ([NOTE_NAME], []))
        self.assertEqual(self.ledger()["by_message_id"]["<m2@example.org>"], ["alpha"])

    def test_a_note_named_before_a_character_was_dropped_is_still_this_one(self):
        old = NOTE_NAME.replace(" ", " Ann's ", 1)
        (self.root / "alpha" / "triage" / old).write_text(NOTE, encoding="utf-8")
        log = self.log(self.stage())
        self.assertEqual((self.notes(), log["files_written"]), ([old], []))

    def test_a_full_body_with_own_messages_says_so(self):
        self.stage(threads=[self.thread(text="body", own_messages=True)])
        text = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertIn("- **Content:** full text of 2 messages\n", text)

    def test_a_conversation_id_gets_its_line(self):
        self.stage(threads=[self.thread(conversation_id="AAQkAGI2")])
        text = (self.root / "alpha" / "triage" / NOTE_NAME).read_text(encoding="utf-8")
        self.assertIn("- **Message id:** 18c2f0a1b2c3d4f0\n- **Conversation id:** AAQkAGI2\n\n",
                      text)


class Carried(StageCase):
    """What ingest_scan.py's re-check carries in: the threads earlier runs still owe."""

    OTHER = {"mailbox": MAILBOX, "thread_id": "18c2f0a1b2c3d4aa", "subject": "Lease",
             "routed": ["alpha", "delta"], "delivered": ["alpha"], "owed": ["delta"],
             "keys": ["<lease@example.org>"], "received": "2026-10-20T09:00:00+00:00"}
    SAME = dict(OTHER, thread_id=THREAD["thread_id"], subject="Re: Quarterly report",
                keys=["<m1@example.org>"], received="2026-10-23T09:00:00+00:00")

    def test_a_thread_this_run_did_not_fetch_stays_owed(self):
        summary = self.stage(undelivered=[self.OTHER])
        self.assertEqual((summary["undelivered"], summary["resolved"]), ([self.OTHER], []))
        self.assertEqual(self.log(summary)["undelivered"], [self.OTHER])

    def test_a_thread_this_run_delivered_is_resolved(self):
        summary = self.stage(undelivered=[self.SAME], resolved=[self.OTHER])
        self.assertEqual((summary["undelivered"], summary["resolved"]),
                         ([], [self.OTHER, self.SAME]))

    def test_a_thread_owed_again_keeps_only_this_runs_record(self):
        summary = self.stage(threads=[self.thread(routed=["alpha", "delta"])],
                             undelivered=[self.SAME])
        self.assertEqual([(u["thread_id"], u["keys"]) for u in summary["undelivered"]],
                         [(THREAD["thread_id"], ["<m1@example.org>", "<m2@example.org>"])])

    def test_a_preview_resolves_nothing(self):
        summary = self.stage("preview", undelivered=[self.SAME])
        self.assertEqual((summary["undelivered"], summary["resolved"]), ([self.SAME], []))

    def test_carry_over_reaches_the_output_and_the_log(self):
        carry = [{"mailbox": MAILBOX, "thread_id": "x", "subject": "Old", "routed": ["alpha"],
                  "received": "2026-10-01T09:00:00+00:00", "days": 25}]
        summary = self.stage(carry_over=carry)
        self.assertEqual((summary["carry_over"], self.log(summary)["carry_over"]),
                         (carry, carry))


class Refusals(StageCase):

    def assert_refused(self, run, words):
        with self.assertRaises(ValueError) as refused:
            stage(run, self.home)
        self.assertIn(words, str(refused.exception))
        self.assertEqual(self.notes(), [])
        self.assertFalse((self.home / "cache" / "ingest" / "runs").exists())

    def test_a_write_under_another_runs_lock_is_refused(self):
        (self.home / "run.lock").write_text(json.dumps(
            {"holder": "someone-else", "run": "para-triage", "since": "now",
             "touched": time.time()}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "this-run"}):
            self.assert_refused(self.run_input(), "holds the run lock")
            self.assertIn("preview", self.stage(mode="preview")["mode"])

    def test_a_route_to_a_vault_this_machine_does_not_ingest_is_refused(self):
        for vault in ("gamma", "nowhere", "theirs"):
            with self.subTest(vault=vault):
                self.assert_refused(self.run_input(threads=[self.thread(routed=[vault])]),
                                    f"thread 1: routed to {vault}")

    def test_a_routed_thread_missing_what_its_note_needs_is_refused(self):
        for field in ("link", "source", "text", "own_messages"):
            with self.subTest(field=field):
                thread = self.thread()
                del thread[field]
                self.assert_refused(self.run_input(threads=[thread]), f"thread 1: no {field}")

    def test_a_routed_thread_with_no_read_for_its_newest_message_is_refused(self):
        thread = self.thread()
        del thread["messages"][0]["read"]
        self.assert_refused(self.run_input(threads=[thread]),
                            "thread 1: no read for its newest message")

    def test_a_message_no_key_or_instant_fits_is_refused(self):
        thread = self.thread()
        thread["messages"][0].update(message_id="", received="yesterday")
        self.assert_refused(self.run_input(threads=[thread]), "thread 1 message 1:")

    def test_an_unknown_mode_is_refused(self):
        self.assert_refused(self.run_input(mode="dry"), "mode")

    def test_a_ledger_that_does_not_parse_is_refused_untouched(self):
        path = self.home / "cache" / "ingest" / "ledger.json"
        path.parent.mkdir(parents=True)
        path.write_text("not json", encoding="utf-8")
        self.assert_refused(self.run_input(), "ledger")
        self.assertEqual(path.read_text(encoding="utf-8"), "not json")

    def test_no_registry_is_refused(self):
        (self.home / "vaults.json").unlink()
        self.assert_refused(self.run_input(), "registry")

    def test_a_thread_with_no_routing_decision_is_refused(self):
        self.assert_refused(self.run_input(threads=[self.thread(routed=None, reason=None)]),
                            "thread 1: no routing decision")


class Decisions(StageCase):
    """ingest_scan.py's run file leaves the threads it could not decide `routed: null`, with
    their `candidates`; the model's decisions fill them in."""

    def undecided(self, **changes):
        return self.thread(**dict({"routed": None, "reason": None,
                                   "candidates": ["alpha", "beta"]}, **changes))

    def decide(self, threads, decisions):
        return stage(self.run_input(threads=threads), self.home, decisions=decisions)

    def decision(self, **changes):
        return dict({"mailbox": MAILBOX, "thread_id": THREAD["thread_id"], "routed": ["beta"],
                     "reason": "rule: beta Relevant when"}, **changes)

    def test_a_decision_routes_an_undecided_thread(self):
        summary = self.decide([self.undecided()], [self.decision()])
        self.assertEqual(summary["counts"]["per_vault"], {"alpha": 0, "beta": 1})
        self.assertEqual(self.log(summary)["decisions"][0]["reason"], "rule: beta Relevant when")

    def test_a_sign_in_code_is_flagged_on_any_thread(self):
        summary = self.decide([self.thread()], [{"mailbox": MAILBOX,
                                                 "thread_id": THREAD["thread_id"],
                                                 "signin": True}])
        self.assertEqual(summary["counts"]["signin_codes"], {MAILBOX: 1})
        self.assertEqual(self.notes(), [])

    def test_a_route_outside_the_candidates_is_refused(self):
        with self.assertRaises(ValueError) as refused:
            self.decide([self.undecided(candidates=["alpha"])], [self.decision()])
        self.assertIn("beta is not among its candidates", str(refused.exception))

    def test_a_reason_naming_a_vault_it_is_not_routed_to_is_refused(self):
        for reason in ("rule: alpha Relevant when", "purpose: Alpha",
                       "contact: anna@example.org (alpha, beta); rule: alpha Relevant when"):
            with self.subTest(reason=reason), self.assertRaises(ValueError) as refused:
                self.decide([self.undecided()], [self.decision(reason=reason)])
            self.assertIn("its reason names alpha, which it is not routed to",
                          str(refused.exception))

    def test_a_reason_naming_only_vaults_it_is_routed_to_passes(self):
        for n, reason in enumerate(("purpose: beta", "rule: misc Relevant when",
                                    "contact: anna@example.org (alpha, beta); "
                                    "rule: beta Relevant when")):
            with self.subTest(reason=reason):
                run = self.run_input("preview", threads=[self.undecided()],
                                     started_at=f"2026-10-24T12:00:0{n}+00:00")
                summary = stage(run, self.home, decisions=[self.decision(reason=reason)])
                self.assertEqual(summary["counts"]["per_vault"]["beta"], 1)

    def test_a_vault_whose_name_begins_another_is_not_read_into_it(self):
        registry = json.loads((self.home / "vaults.json").read_text(encoding="utf-8"))
        (self.home / "vaults.json").write_text(
            json.dumps(registry + [dict(registry[1], name="beta team")]), encoding="utf-8")
        summary = self.decide([self.undecided(candidates=["alpha", "beta team"])],
                              [self.decision(routed=["beta team"],
                                             reason="rule: beta team Relevant when")])
        self.assertEqual(summary["counts"]["per_vault"]["beta team"], 1)

    def test_a_decision_on_a_decided_thread_is_refused(self):
        with self.assertRaises(ValueError) as refused:
            self.decide([self.thread()], [self.decision()])
        self.assertIn("already decided", str(refused.exception))

    def test_a_decision_for_no_thread_in_the_run_is_refused(self):
        with self.assertRaises(ValueError) as refused:
            self.decide([self.undecided()], [self.decision(), self.decision(thread_id="x")])
        self.assertIn("no thread x", str(refused.exception))

    def test_a_decision_that_is_no_object_or_has_no_reason_is_refused(self):
        for decision, words in (("beta", "not an object"),
                                (self.decision(reason=""), "a routed list and a reason")):
            with self.subTest(words=words), self.assertRaises(ValueError) as refused:
                self.decide([self.undecided()], [decision])
            self.assertIn(words, str(refused.exception))

    def test_the_command_refuses_a_decisions_file_that_is_no_list(self):
        run, decisions = self.root / "run.json", self.root / "decisions.json"
        run.write_text(json.dumps(self.run_input(threads=[self.undecided()])), encoding="utf-8")
        decisions.write_text("{}", encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            main([str(run), "--decisions", str(decisions), "--paraos-home", str(self.home)])
        self.assertEqual(stop.exception.code, 2)

    def test_an_undecided_thread_left_without_a_decision_is_refused(self):
        with self.assertRaises(ValueError) as refused:
            self.decide([self.undecided()], [])
        self.assertIn("no routing decision", str(refused.exception))

    def test_the_command_reads_the_decisions_file(self):
        run, decisions = self.root / "run.json", self.root / "decisions.json"
        run.write_text(json.dumps(self.run_input(threads=[self.undecided()])), encoding="utf-8")
        decisions.write_text(json.dumps([self.decision()]), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(run), "--decisions", str(decisions),
                         "--paraos-home", str(self.home)])
        self.assertEqual((code, json.loads(out.getvalue())["counts"]["per_vault"]["beta"]), (0, 1))


class SafeSubject(unittest.TestCase):

    def test_path_hostile_characters_become_spaces_collapsed(self):
        self.assertEqual(safe_subject('Re: a/b\\c *d?* "e" <f>|g'), "Re a b c d e f g")

    def test_edges_a_filesystem_refuses_are_trimmed_and_length_capped(self):
        self.assertEqual(safe_subject(" .Invoice. "), "Invoice")
        self.assertEqual(len(safe_subject("x" * 200)), 80)

    def test_characters_a_shell_reads_inside_quotes_become_spaces(self):
        self.assertEqual(safe_subject("a $(b) `c`; d's \u2018e\u2019 \u201cf\u201d"),
                         "a (b) c d s e f")

    def test_no_subject_still_names_a_note(self):
        self.assertEqual(safe_subject("  "), "no subject")


class CommandLine(StageCase):

    def run_main(self, run):
        path = self.root / "run.json"
        path.write_text(json.dumps(run), encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(path), "--paraos-home", str(self.home)])
        return code, json.loads(out.getvalue())

    def test_the_command_prints_the_summary_with_its_log(self):
        code, summary = self.run_main(self.run_input())
        self.assertEqual(code, 0)
        self.assertTrue(Path(summary["log"]).is_file())
        self.assertEqual(summary["counts"]["per_vault"], {"alpha": 1, "beta": 0})

    def test_the_command_refuses_bad_input_with_exit_2(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as stop:
            self.run_main(self.run_input(mode="dry"))
        self.assertEqual(stop.exception.code, 2)


class ExclusionsInStageTests(unittest.TestCase):
    """stage.py applies triage-exclusions.json itself: a dropped thread writes no note, reaches
    the ledger as excluded, is counted apart from the unrouted, and the run log carries the
    counts per entry, zero included, with whether the file applied."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name) / "home"
        self.vault = Path(self.tmp.name) / "alpha"
        (self.vault / "triage").mkdir(parents=True)
        (self.vault / "CLAUDE.md").write_text("# Alpha\n", encoding="utf-8")
        (self.home).mkdir(parents=True)
        (self.home / "vaults.json").write_text(json.dumps([
            {"name": "alpha", "path": str(self.vault), "purpose": "Everything.", "active": True}]), encoding="utf-8")
        (self.home / "triage-exclusions.json").write_text(json.dumps({
            MAILBOX: [{"from": "noreply@shop.test", "reason": "receipts"}],
            "*": [{"group": "Class list", "any": [{"domain": "school.test"}], "reason": "class mail"},
                  {"subject_contains": "lottery", "reason": "noise"}]}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_with(self, *threads, mode="write"):
        run = {"mode": mode, "started_at": "2026-10-23T12:00:00+00:00",
               "source_plan": {"declaring_vaults": {MAILBOX: ["alpha"]}}, "threads": list(threads)}
        return stage(copy.deepcopy(run), paraos_home=str(self.home))

    def thread(self, thread_id, sender, subject):
        t = copy.deepcopy(THREAD)
        t["thread_id"] = thread_id
        t["subject"] = subject
        for m in t["messages"]:
            m["from"] = sender
            m["subject"] = subject
        return t

    def test_an_excluded_thread_writes_no_note_and_is_ledgered_as_excluded(self):
        receipt = self.thread("aaaa1111", "Shop <noreply@shop.test>", "Receipt")
        school = self.thread("bbbb2222", "teacher@school.test", "Trip")
        kept = self.thread("cccc3333", "Anna Example <anna@example.org>", "Quarterly report")
        result = self.run_with(receipt, school, kept)
        names = sorted(p.name for p in (self.vault / "triage").iterdir())
        self.assertEqual(len(names), 1)
        self.assertIn("Quarterly report", names[0])
        self.assertEqual(result["counts"]["excluded"], {MAILBOX: 2})
        self.assertEqual(result["counts"]["unrouted"], {})
        self.assertEqual(result["exclusions_applied"],
                         {"by_entry": {MAILBOX: {"from noreply@shop.test": 1},
                                       "*": {"Class list": 1, "subject_contains lottery": 0}},
                          "dropped": 2, "file": "applied"})
        ledger = json.loads((self.home / "cache" / "ingest" / "ledger.json").read_text(encoding="utf-8"))
        held = ledger["mailboxes"][MAILBOX]
        self.assertEqual(held["aaaa1111"]["routed"], [])
        self.assertEqual(held["aaaa1111"]["reason"], "excluded: from noreply@shop.test")
        self.assertEqual(held["bbbb2222"]["reason"], "excluded: Class list")
        self.assertEqual(held["cccc3333"]["routed"], ["alpha"])
        log = json.loads(Path(result["log"]).read_text(encoding="utf-8"))
        self.assertEqual(log["exclusions_applied"]["dropped"], 2)
        self.assertEqual([d["reason"] for d in log["decisions"] if d["thread_id"] == "aaaa1111"],
                         ["excluded: from noreply@shop.test"])

    def test_a_file_that_does_not_parse_applies_nothing_and_the_log_says_so(self):
        (self.home / "triage-exclusions.json").write_text("{not json", encoding="utf-8")
        result = self.run_with(self.thread("aaaa1111", "Shop <noreply@shop.test>", "Receipt"))
        self.assertEqual(len(list((self.vault / "triage").iterdir())), 1)
        self.assertEqual(result["counts"]["excluded"], {})
        self.assertEqual(result["exclusions_applied"]["by_entry"], {})
        self.assertEqual(result["exclusions_applied"]["dropped"], 0)
        self.assertIn("applies nothing", result["exclusions_applied"]["file"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
