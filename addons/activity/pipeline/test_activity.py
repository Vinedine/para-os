#!/usr/bin/env python3
"""Tests for the activity integration's pure functions.

    python3 test_activity.py

No runner and no dependency beyond unittest. The cases that matter are the redaction
ones: everything else here is filename arithmetic, but a redaction bug writes a client's
file contents into a log and nothing downstream would ever notice.
"""

import datetime
import importlib.util
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "activity.py"

# The per-person override lives in PARAOS_HOME, so no test, and no hook a test fires, reads the
# real one.
_HOME = tempfile.TemporaryDirectory()
os.environ["PARAOS_HOME"] = _HOME.name

# The ledger's locks live in the temp folder, so this module's tests get one of their own, for
# the hooks they fire as much as for the tests themselves, and put the real one back after.
_TEMP_VARS = ("TMPDIR", "TEMP", "TMP")
_saved = {}


def setUpModule():
    _saved["dir"] = tempfile.TemporaryDirectory()
    _saved["env"] = {name: os.environ.get(name) for name in _TEMP_VARS}
    _saved["tempdir"] = tempfile.tempdir
    for name in _TEMP_VARS:
        os.environ[name] = _saved["dir"].name
    tempfile.tempdir = _saved["dir"].name


def tearDownModule():
    tempfile.tempdir = _saved["tempdir"]
    for name, value in _saved["env"].items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    _saved["dir"].cleanup()

spec = importlib.util.spec_from_file_location("activity", SCRIPT)
ledger = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ledger)

ROOT = Path("/vault").resolve()


class TestRedaction(unittest.TestCase):
    def test_file_path_is_relative_to_the_vault(self):
        got = ledger.redact_tool_input("Read", {"file_path": str(ROOT / "areas" / "x.md")}, ROOT)
        self.assertEqual(got, "areas/x.md")

    def test_path_outside_the_vault_is_kept_verbatim(self):
        # Not silently dropped: reading outside the vault is a real signal about how
        # someone works, and hiding it would make the ledger quietly wrong.
        got = ledger.redact_tool_input("Read", {"file_path": "/elsewhere/notes.md"}, ROOT)
        self.assertIn("elsewhere", got)

    def test_bash_keeps_only_the_first_token(self):
        got = ledger.redact_tool_input(
            "Bash", {"command": "curl -H 'Authorization: Bearer sk-secret' https://x"}, ROOT
        )
        self.assertEqual(got, "curl")

    def test_powershell_keeps_only_the_first_token_and_never_a_secret(self):
        for command, want in (
                ("Invoke-WebRequest -Headers @{Authorization='Bearer sk-secret'} https://x",
                 "Invoke-WebRequest"),
                ("cd 'C:/My Vault'; py resources/scripts/export.py --write", "py"),
                ("$env:TOKEN='sk-live-123'; py run.py", None)):
            with self.subTest(command=command):
                got = ledger.redact_tool_input("PowerShell", {"command": command}, ROOT)
                self.assertEqual(got, want)

    def test_bash_skips_leading_environment_assignments(self):
        got = ledger.redact_tool_input(
            "Bash", {"command": "OPENAI_API_KEY=sk-live-123 DEBUG=1 python run.py"}, ROOT)
        self.assertEqual(got, "python")

    def test_bash_skips_quoted_assignment_values_holding_spaces(self):
        got = ledger.redact_tool_input(
            "Bash", {"command": "TOKEN=\"sk live 123\" NOTE='a b' node sync.js"}, ROOT)
        self.assertEqual(got, "node")

    def test_bash_skips_a_leading_cd_pushd_or_export(self):
        for command in ('cd "/vaults/My Vault" && py resources/scripts/export.py --write',
                        "cd /vaults/a; py export.py",
                        "pushd 'C:/My Vault' && py export.py",
                        "export TOKEN=sk-live-123; py export.py",
                        'cd /v && export A=1 B="x y" && py export.py'):
            with self.subTest(command=command):
                self.assertEqual(ledger.redact_tool_input("Bash", {"command": command}, ROOT), "py")

    def test_a_bare_cd_is_still_recorded_as_cd(self):
        self.assertEqual(ledger.redact_tool_input("Bash", {"command": "cd /vaults/a"}, ROOT), "cd")

    def test_bash_of_only_assignments_records_nothing(self):
        for command in ("OPENAI_API_KEY=sk-live-123", "A=1 B='two words'", "TOKEN=\"unclosed sk-live"):
            with self.subTest(command=command):
                self.assertIsNone(ledger.redact_tool_input("Bash", {"command": command}, ROOT))

    def test_bash_with_an_empty_command_records_nothing(self):
        self.assertIsNone(ledger.redact_tool_input("Bash", {"command": "   "}, ROOT))

    def test_grep_keeps_the_pattern(self):
        got = ledger.redact_tool_input("Grep", {"pattern": "invoice"}, ROOT)
        self.assertEqual(got, "invoice")

    def test_a_grep_for_a_mail_address_keeps_the_pattern_without_it(self):
        for pattern in ("from: sam.doe@example.com", r"from:.*sam\.doe@example\.com"):
            with self.subTest(pattern=pattern):
                got = ledger.redact_tool_input("Grep", {"pattern": pattern}, ROOT)
                self.assertTrue(got.endswith("[redacted: address]"), got)
                self.assertNotIn("doe", got)

    def test_grep_with_a_path_still_keeps_the_pattern(self):
        # `path` scopes a Grep/Glob search to a folder - a common combination. The pattern,
        # what was searched for, is the signal worth keeping, not the folder it was scoped to.
        got = ledger.redact_tool_input(
            "Grep", {"pattern": "invoice", "path": "areas/finance"}, ROOT)
        self.assertEqual(got, "invoice")

    def test_skill_records_the_skill_name(self):
        # "Skill" alone says a skill ran,
        # never which, so the capabilities nobody used could not be found.
        got = ledger.redact_tool_input("Skill", {"skill": "para-triage", "args": "apply"}, ROOT)
        self.assertEqual(got, "para-triage")

    def test_subagent_records_its_type_and_not_its_prompt(self):
        got = ledger.redact_tool_input(
            "Task", {"subagent_type": "Explore", "prompt": "confidential brief text"}, ROOT
        )
        self.assertEqual(got, "Explore")

    def test_unknown_tool_records_nothing_from_its_input(self):
        # The default has to be silence: an MCP tool's arguments can hold a mail body.
        got = ledger.redact_tool_input(
            "mcp__mail__search", {"query": "salary review", "body": "confidential"}, ROOT
        )
        self.assertIsNone(got)

    def test_non_dict_input_is_survivable(self):
        self.assertIsNone(ledger.redact_tool_input("Read", "not-a-dict", ROOT))


class TestRecord(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(ledger.DEFAULTS)

    def test_tool_response_never_reaches_the_record(self):
        event = {
            "hook_event_name": "PostToolUse",
            "session_id": "s1",
            "tool_name": "Read",
            "tool_input": {"file_path": str(ROOT / "a.md")},
            "tool_response": "the entire contents of a client file",
        }
        record = ledger.build_record(event, ROOT, self.cfg, "2026-08-29T10:00:00")
        self.assertNotIn("the entire contents", json.dumps(record))

    def test_prompt_is_truncated_to_the_configured_length(self):
        cfg = {"record_prompts": True, "prompt_max_chars": 10}
        event = {"hook_event_name": "UserPromptSubmit", "prompt": "x" * 50}
        record = ledger.build_record(event, ROOT, cfg, "2026-08-29T10:00:00")
        self.assertEqual(len(record["prompt"]), 10)

    def test_prompts_can_be_switched_off_entirely(self):
        cfg = {"record_prompts": False, "prompt_max_chars": 500}
        event = {"hook_event_name": "UserPromptSubmit", "prompt": "sensitive question"}
        record = ledger.build_record(event, ROOT, cfg, "2026-08-29T10:00:00")
        self.assertNotIn("prompt", record)

    def test_a_slash_command_survives_prompts_being_off(self):
        # A slash command is expanded, never issued as a tool call, so this is the only
        # place it appears. Dropping it with the prose would leave the privacy setting
        # unable to answer the question the ledger exists for.
        cfg = {"record_prompts": False, "prompt_max_chars": 500}
        event = {"hook_event_name": "UserPromptExpansion", "prompt": "/para-triage apply"}
        record = ledger.build_record(event, ROOT, cfg, "2026-08-29T10:00:00")
        self.assertEqual(record["prompt"], "/para-triage")

    def prompt_of(self, text, root=ROOT):
        event = {"hook_event_name": "UserPromptSubmit", "prompt": text}
        return ledger.build_record(event, root, self.cfg, "2026-08-29T10:00:00")["prompt"]

    def test_a_path_outside_the_vault_in_a_prompt_is_recorded_as_outside(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = (Path(tmp) / "vault").resolve()
            elsewhere = Path(tmp).resolve() / "Sam Doe" / "Documents" / "private letter.pdf"
            for typed in (str(elsewhere), f'"{elsewhere}"', f"@{elsewhere}"):
                with self.subTest(typed=typed):
                    got = self.prompt_of(f"summarise {typed} for me", root)
                    self.assertNotIn("Sam", got)
                    self.assertIn("<outside the vault>", got)
                    self.assertTrue(got.startswith("summarise "))

    def test_a_path_on_another_computer_is_never_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            shared = r"\\host.example\share\quote.xlsx"
            with mock.patch.object(Path, "resolve") as resolved:
                self.assertFalse(ledger.inside_vault(shared, root))
                for path in (shared, "//host.example/share/quote.xlsx"):
                    self.assertEqual(ledger.relative_to_vault(path, root), path)
            resolved.assert_not_called()

    def test_a_path_inside_the_vault_in_a_prompt_is_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inside = root / "projects" / "acme" / "brief.md"
            self.assertEqual(self.prompt_of(f"tidy {inside} please", root),
                             f"tidy {inside} please")

    def test_a_path_past_the_kept_length_is_never_resolved(self):
        # Resolving a long pasted path costs the hook most of a second on Windows.
        text = "x" * self.cfg["prompt_max_chars"] + " C:/Users/Sam Doe/private.pdf"
        with mock.patch.object(ledger, "inside_vault", wraps=ledger.inside_vault) as resolved:
            got = self.prompt_of(text)
        resolved.assert_not_called()
        self.assertEqual(got, "x" * self.cfg["prompt_max_chars"])

    def test_the_cut_counts_the_prompt_as_redacted(self):
        # Four attached files with long paths once used up the whole limit before the words.
        with tempfile.TemporaryDirectory() as tmp:
            root = (Path(tmp) / "vault").resolve()
            folder = Path(tmp).resolve() / "Client Files" / ("Jane Smith " * 12).strip()
            attached = " ".join(f'"{folder / f"scan {i}.pdf"}"' for i in range(4))
            text = f"{attached} which of these is the signed offer?"
            cfg = dict(self.cfg, prompt_max_chars=len(text) // 2)
            event = {"hook_event_name": "UserPromptSubmit", "prompt": text}
            got = ledger.build_record(event, root, cfg, "2026-08-29T10:00:00")["prompt"]
            self.assertEqual(got, " ".join(["<outside the vault>"] * 4)
                             + " which of these is the signed offer?")

    def test_a_mail_address_in_a_prompt_is_masked(self):
        cases = {
            "reply to sam.doe@example.com and cc Jane-Smith+sales@mail.example.co.uk":
                "reply to [redacted: address] and cc [redacted: address]",
            "<jane@example.com> wrote": "<[redacted: address]> wrote",
            "read @projects/acme/brief.md and mail it": "read @projects/acme/brief.md and mail it",
        }
        long_run = "_" * 50000
        started = time.monotonic()
        self.assertEqual(ledger.mask_tokens(long_run), long_run)
        self.assertLess(time.monotonic() - started, 1)
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.prompt_of(text), want)

    def test_a_leading_notice_is_left_out_before_the_cut(self):
        # The desktop app opens a voice request with a notice longer than the kept length.
        notice = "<system-reminder>\n" + "This request was dictated. " * 30 + "\n</system-reminder>"
        for prompt, want in (
                (f"{notice}\n\nfile the invoice from acme", "file the invoice from acme"),
                (f"{notice}{notice} file it", "file it"),
                (f"file it <system-reminder>x</system-reminder>",
                 "file it <system-reminder>x</system-reminder>")):
            with self.subTest(prompt=prompt[-30:]):
                self.assertEqual(self.prompt_of(prompt), want)
        cfg = {"record_prompts": False, "prompt_max_chars": 500}
        event = {"hook_event_name": "UserPromptSubmit", "prompt": f"{notice} /para-triage"}
        self.assertEqual(ledger.build_record(event, ROOT, cfg, "x")["prompt"], "/para-triage")

    def test_a_slash_command_and_a_url_are_not_paths(self):
        for text in ("/para-new projects/acme", "read https://example.com/a/b and/or c/d"):
            with self.subTest(text=text):
                self.assertEqual(self.prompt_of(text), text)

    def test_a_secret_in_a_prompt_is_masked(self):
        cases = {
            "use sk-fake-0123456789abcdefFAKE to call it": "use [redacted: token] to call it",
            "shpat_0000fake0000fake0000fake0000fake": "[redacted: token]",
            "token=xox" + "b-0000000000-fakefakefakefake": "token=[redacted: token]",
            "ghp_FAKE0000fake0000FAKE0000fake0000FAKE": "[redacted: token]",
            "github_pat_FAKE0000fake0000FAKE": "[redacted: token]",
            "key AKIAIOSFODNN7EXAMPLE": "key [redacted: token]",
            "secret wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY ok": "secret [redacted: token] ok",
            "hash 0123456789abcdef0123456789abcdef01234567": "hash [redacted: token]",
            "open https://app.example.com/portal/home?ses=Zx9fake&lang=en please":
                "open https://app.example.com/portal/home[redacted: query] please",
            "see https://app.example.com/#/login?ses=Zx9fake":
                "see https://app.example.com/#/login[redacted: query]",
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.prompt_of(text), want)

    def test_plain_text_in_a_prompt_is_not_masked(self):
        for text in ("what is overdue in projects/acme this week",
                     "move the meeting of 2026-11-26 to next Tuesday",
                     "/para-archive acme-website-redesign-2026-phase-2",
                     "file it under archive/meetings/20261102-acme-kickoff-notes",
                     "pneumonoultramicroscopicsilicovolcanoconiosis is a word",
                     "is https://example.com/status down?",
                     "can you open https://example.com/page?"):
            with self.subTest(text=text):
                self.assertEqual(self.prompt_of(text), text)

    def test_a_long_path_inside_the_vault_is_not_masked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            inside = (root / "projects" / "acme2026" / "sources" / "kickoff-notes").as_posix()
            self.assertEqual(self.prompt_of(f"read {inside}", root), f"read {inside}")

    def test_a_secret_the_kept_length_cuts_is_masked_whole(self):
        text = "key wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"
        cfg = dict(self.cfg, prompt_max_chars=text.index("/K7"))
        event = {"hook_event_name": "UserPromptSubmit", "prompt": text}
        got = ledger.build_record(event, ROOT, cfg, "2026-08-29T10:00:00")["prompt"]
        self.assertNotIn("wJalr", got)

    def test_empty_fields_are_dropped_rather_than_written_as_null(self):
        event = {"hook_event_name": "SessionEnd", "session_id": "s1", "reason": "clear"}
        record = ledger.build_record(event, ROOT, self.cfg, "2026-08-29T10:00:00")
        self.assertEqual(set(record), {"at", "event", "session", "reason"})


class TestConfig(unittest.TestCase):
    def test_config_is_read_from_the_conventional_name_beside_the_script(self):
        # `<integration>.config.json` beside the script, per the scripts convention: the
        # secret uses the bare `<name>.json`, and one name across two trust zones is how a
        # credential ends up in a synced folder. Asserted so a rename cannot drift silently.
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            (script.with_name("activity.config.json")).write_text(
                json.dumps({"record_prompts": False}), encoding="utf-8")
            self.assertFalse(ledger.load_config(script)["record_prompts"])

    def test_an_unreadable_config_falls_back_to_the_defaults(self):
        # Fail open, like everything else here: a broken config must not stop a session.
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            script.with_name("activity.config.json").write_text("{not json", encoding="utf-8")
            self.assertEqual(ledger.load_config(script), dict(ledger.DEFAULTS, retention_days=0))

    def test_a_setting_of_the_wrong_type_falls_back_to_its_default(self):
        # A string where a number belongs reaches arithmetic before the line is written,
        # and the catch-all in __main__ would swallow the whole record. The ledger would
        # stop, silently, and read as a vault nobody uses.
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            script.with_name("activity.config.json").write_text(
                json.dumps({"touched_slack_ms": "2s", "touched_max_files": 5}),
                encoding="utf-8")
            cfg = ledger.load_config(script)
            self.assertEqual(cfg["touched_slack_ms"], ledger.DEFAULTS["touched_slack_ms"])
            self.assertEqual(cfg["touched_max_files"], 5)   # the valid one still applies

    def test_a_config_that_is_not_an_object_falls_back_to_the_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            script.with_name("activity.config.json").write_text(
                '[{"record_prompts": false}]', encoding="utf-8")
            self.assertEqual(ledger.load_config(script), dict(ledger.DEFAULTS, retention_days=0))


class TestRetentionSetting(unittest.TestCase):
    """A retention the hook cannot read keeps every day: a typing error never deletes one."""

    def days(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            if text is not None:
                script.with_name("activity.config.json").write_text(text, encoding="utf-8")
            return ledger.load_config(script)["retention_days"]

    def test_no_config_or_no_setting_keeps_thirty_days(self):
        self.assertEqual(self.days(None), 30)
        self.assertEqual(self.days('{"record_prompts": false}'), 30)

    def test_the_vault_sets_its_own_number_and_zero_keeps_everything(self):
        self.assertEqual(self.days('{"retention_days": 365}'), 365)
        self.assertEqual(self.days('{"retention_days": 0}'), 0)

    def test_a_config_saved_with_a_byte_order_mark_is_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "activity.py"
            script.touch()
            script.with_name("activity.config.json").write_text(
                '{"retention_days": 7}', encoding="utf-8-sig")
            self.assertEqual(ledger.load_config(script)["retention_days"], 7)

    def test_a_setting_or_a_file_that_cannot_be_read_keeps_everything(self):
        for text in ('{"retention_days": "365"}', '{"retention_days": 365.0}',
                     '{"retention_days": true}', '{"retention_days": null}',
                     '{"retention_days": 365,}', '[365]'):
            with self.subTest(text=text):
                self.assertEqual(self.days(text), 0)


class TestPersonalOverride(unittest.TestCase):
    """`activity.json` in PARAOS_HOME is one person's, on one machine, outside the vault."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.script = scaffold_vault(Path(tmp.name) / "vault")
        self.mine, self.theirs = Path(tmp.name) / "mine", Path(tmp.name) / "theirs"
        self.mine.mkdir()
        self.theirs.mkdir()

    def record_prompts(self, home, vault=None, person=None):
        if vault is not None:
            self.script.with_name("activity.config.json").write_text(
                json.dumps({"record_prompts": vault}), encoding="utf-8")
        if person is not None:
            (home / "activity.json").write_text(
                json.dumps({"record_prompts": person}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"PARAOS_HOME": str(home)}):
            return ledger.load_config(self.script)["record_prompts"]

    def test_a_personal_false_drops_prompts_on_that_machine_only(self):
        self.assertFalse(self.record_prompts(self.mine, person=False))
        self.assertTrue(self.record_prompts(self.theirs))

    def test_the_stricter_of_the_two_wins(self):
        self.assertFalse(self.record_prompts(self.mine, vault=False, person=True))

    def test_the_hook_keeps_only_the_slash_command_for_that_person(self):
        (self.mine / "activity.json").write_text('{"record_prompts": false}', encoding="utf-8")
        with mock.patch.dict(os.environ, {"PARAOS_HOME": str(self.mine)}):
            fire(self.script, {"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                               "prompt": "a private question"})
            fire(self.script, {"hook_event_name": "UserPromptSubmit", "session_id": "s1",
                               "prompt": "/para-triage apply"})
        lines = session_lines(self.root)
        self.assertNotIn("prompt", lines[0])
        self.assertEqual(lines[1]["prompt"], "/para-triage")


class TestPaths(unittest.TestCase):
    def test_user_slug_is_filename_safe(self):
        self.assertEqual(ledger.user_slug({"USERNAME": "Sofie Vermeulen"}), "sofie-vermeulen")

    def test_user_slug_falls_back_rather_than_failing(self):
        self.assertEqual(ledger.user_slug({}), "unknown")

    def test_one_file_per_session_per_user_per_day(self):
        path = ledger.log_path(ROOT, "ann", "7638d0d5-03df-47ba", "20260829")
        self.assertEqual(path.name, "20260829-ann-7638d0d5.jsonl")
        self.assertEqual(path.parent.name, "sessions")

    def test_a_missing_session_id_still_produces_a_filename(self):
        path = ledger.log_path(ROOT, "ann", None, "20260829")
        self.assertEqual(path.name, "20260829-ann-nosessio.jsonl")

    def test_vault_root_is_two_levels_above_the_script(self):
        got = ledger.vault_root("/v/resources/scripts/activity.py")
        self.assertEqual(got.name, "v")


def scaffold_vault(tmp):
    """A vault holding an installed copy of the hook, at `<vault>/resources/scripts/`.

    Module-level because every end-to-end test needs it: the hook resolves its vault from
    its own location, so it can only be exercised from a real directory layout.
    """
    root = Path(tmp).resolve()
    scripts = root / "resources" / "scripts"
    scripts.mkdir(parents=True)
    script = scripts / "activity.py"
    script.write_bytes(SCRIPT.read_bytes())
    return root, script


def fire(script, event):
    """One hook invocation, the way Claude Code makes it: the event as UTF-8 JSON on stdin,
    whatever code page the system reads text with, here Windows' own."""
    subprocess.run([sys.executable, str(script)], check=False, capture_output=True,
                   input=json.dumps(event, ensure_ascii=False).encode("utf-8", "surrogatepass"),
                   env=dict(os.environ, PYTHONIOENCODING="cp1252"))


def session_lines(root):
    """Every record the hook wrote, from the one session file it should have made."""
    logs = list((root / "resources" / "logs" / "sessions").glob("*.jsonl"))
    assert len(logs) == 1, f"expected one session file, got {len(logs)}"
    return [json.loads(x) for x in logs[0].read_text(encoding="utf-8").splitlines() if x.strip()]


class TestTouchScanSelection(unittest.TestCase):
    """Which events get a filesystem scan at all.

    A tool that already names its file needs no scan; scanning it would record the same
    path twice and make every write look like two.
    """

    def test_bash_is_scanned_because_its_writes_are_invisible(self):
        self.assertTrue(ledger.wants_touch_scan("PostToolUse", "Bash"))

    def test_a_failed_tool_call_is_still_scanned(self):
        # A script can write half its output and then exit non-zero. Those files exist.
        self.assertTrue(ledger.wants_touch_scan("PostToolUseFailure", "Bash"))

    def test_write_is_not_scanned_because_it_already_names_its_path(self):
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "Write"))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "Edit"))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "NotebookEdit"))

    def test_a_read_only_tool_is_not_scanned(self):
        # Not just wasted work. On a synced library something lands a file every few
        # seconds, so scanning a read attributes other people's writes to the reader.
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "Read"))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "Grep"))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "WebFetch"))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "ToolSearch"))

    def test_a_subagent_is_not_scanned(self):
        # A subagent runs the hook for its own tools, so scanning it in the parent double-counts.
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", "Task"))

    def test_an_mcp_tool_is_scanned(self):
        self.assertTrue(ledger.wants_touch_scan("PostToolUse", "mcp__x__write_thing"))

    def test_non_tool_events_are_not_scanned(self):
        self.assertFalse(ledger.wants_touch_scan("UserPromptSubmit", None))
        self.assertFalse(ledger.wants_touch_scan("SessionEnd", None))

    def test_a_tool_event_that_names_no_tool_is_not_scanned(self):
        # Nothing to attribute the files to, so a scan would only produce noise.
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", None))
        self.assertFalse(ledger.wants_touch_scan("PostToolUse", ""))


class TestTouchedPaths(unittest.TestCase):
    """The fix for the blind spot: files a Bash-invoked script wrote.

    The hook only ever sees a command's first token, so a script that writes sixty files
    is recorded as `py`. This scan closes that gap by asking the filesystem what moved
    while the tool was running.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, relpath, age_s=0.0):
        p = self.root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
        if age_s:
            old = time.time() - age_s
            os.utime(p, (old, old))
        return p

    def test_a_file_written_inside_the_window_is_found(self):
        self._write("resources/customers/ku-leuven.md")
        paths, total = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertIn("resources/customers/ku-leuven.md", paths)
        self.assertEqual(total, 1)

    def test_a_file_older_than_the_window_is_ignored(self):
        self._write("areas/network/jan.md", age_s=3600)
        paths, total = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, [])
        self.assertEqual(total, 0)

    def test_the_ledger_itself_is_never_reported(self):
        # Without this the hook logs its own log file on every single call, forever.
        self._write("resources/logs/sessions/20260904-user-abc.jsonl")
        paths, _ = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, [])

    def test_noise_directories_are_skipped(self):
        self._write("__pycache__/activity.cpython-312.pyc")
        self._write(".git/index")
        self._write("node_modules/pkg/index.js")
        paths, _ = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, [])

    def test_a_vault_folder_named_logs_is_not_noise(self):
        # Only the ledger's own folder is excluded, by path. Skipping every directory
        # called `logs` would also hide a project that keeps one, for no stated reason.
        self._write("projects/x/logs/run-2026-09-04.md")
        paths, _ = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, ["projects/x/logs/run-2026-09-04.md"])

    def test_office_lock_files_are_skipped(self):
        # Opening a .docx in Word creates one of these next to it; it is not an edit.
        self._write("projects/x/~$brief.docx")
        paths, _ = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, [])

    def test_paths_are_vault_relative_and_posix(self):
        self._write("projects/jan-handover-workshops/actions.md")
        paths, _ = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual(paths, ["projects/jan-handover-workshops/actions.md"])

    def test_the_list_is_capped_but_the_true_count_survives(self):
        # One script run can write dozens of files. The cap keeps one ledger line from
        # becoming a page; the count keeps the fact.
        for i in range(10):
            self._write(f"resources/customers/c{i:02d}.md")
        paths, total = ledger.touched_paths(self.root, time.time() - 30, 4)
        self.assertEqual(len(paths), 4)
        self.assertEqual(total, 10)

    def test_a_missing_root_fails_open(self):
        paths, total = ledger.touched_paths(self.root / "gone", time.time() - 30, 40)
        self.assertEqual((paths, total), ([], 0))

    def test_an_unreadable_file_does_not_abort_the_scan(self):
        self._write("areas/a.md")
        self._write("areas/b.md")
        real_scandir = os.scandir

        class Flaky:
            """A DirEntry whose stat() fails, as one the sync client holds a handle on does."""

            def __init__(self, entry):
                self._e = entry

            def __getattr__(self, name):
                return getattr(self._e, name)

            def is_dir(self, **kw):
                return self._e.is_dir(**kw)

            def stat(self, *a, **kw):
                if self._e.name == "a.md":
                    raise OSError("locked by the sync client")
                return self._e.stat(*a, **kw)

        class Scan:
            def __init__(self, path):
                self._entries = [Flaky(e) for e in real_scandir(path)]

            def __enter__(self):
                return iter(self._entries)

            def __exit__(self, *exc):
                return False

        with mock.patch("os.scandir", side_effect=Scan):
            paths, total = ledger.touched_paths(self.root, time.time() - 30, 40)
        self.assertEqual((paths, total), (["areas/b.md"], 1))


class TestTouchedEndToEnd(unittest.TestCase):
    def test_a_bash_event_records_the_file_a_script_just_wrote(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            # Age the script itself so the assertion is about the customer file, not about
            # the copy this test just made.
            old = time.time() - 7200
            os.utime(script, (old, old))

            written = root / "resources" / "customers" / "umicore.md"
            written.parent.mkdir(parents=True, exist_ok=True)
            written.write_text("# Umicore", encoding="utf-8")

            event = {
                "hook_event_name": "PostToolUse",
                "session_id": "abcdef1234",
                "tool_name": "Bash",
                "tool_input": {"command": "py export.py --write"},
                "duration_ms": 4200,
            }
            fire(script, event)

            line = session_lines(root)[0]
            self.assertEqual(line["target"], "py")     # unchanged: still the first token only
            self.assertIn("resources/customers/umicore.md", line["touched"])

    def test_a_write_event_reports_no_touched_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            target = root / "areas" / "finance" / "brief.md"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("# Finance", encoding="utf-8")

            event = {
                "hook_event_name": "PostToolUse",
                "session_id": "abcdef1234",
                "tool_name": "Write",
                "tool_input": {"file_path": str(target)},
                "duration_ms": 30,
            }
            fire(script, event)

            line = session_lines(root)[0]
            self.assertEqual(line["target"], "areas/finance/brief.md")
            self.assertNotIn("touched", line)

    def test_record_touched_false_skips_the_filesystem_scan(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            script.with_name("activity.config.json").write_text('{"record_touched": false}', encoding="utf-8")
            written = root / "new.md"
            written.write_text("content", encoding="utf-8")
            event = {
                "hook_event_name": "PostToolUse",
                "session_id": "abc",
                "tool_name": "Bash",
                "tool_input": {"command": "echo hi"},
                "duration_ms": 100,
            }
            fire(script, event)
            line = session_lines(root)[0]
            self.assertNotIn("touched", line)


class TestSessionSummary(unittest.TestCase):
    """What replaces a `reason` field that never varies.

    `reason` is the harness's, not ours: its five documented values are clear, resume,
    logout, prompt_input_exit and other, and a client may report `other` for every ending.
    The ledger cannot make that field truthful, so it answers the question the field was
    meant to answer - did this session do anything, and did it stop mid-request - from
    evidence it owns.
    """

    def _rec(self, event, at, **kw):
        r = {"event": event, "at": at}
        r.update(kw)
        return r

    def test_counts_come_from_the_session_own_lines(self):
        records = [
            self._rec("SessionStart", "2026-09-04T10:00:00"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:05", prompt="do it"),
            self._rec("PostToolUse", "2026-09-04T10:00:06", tool="Bash"),
            self._rec("PostToolUse", "2026-09-04T10:00:07", tool="Write"),
            self._rec("PostToolUseFailure", "2026-09-04T10:00:08", tool="Bash"),
            self._rec("PermissionDenied", "2026-09-04T10:00:09", tool="Bash"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:01:00")
        self.assertEqual(s["prompts"], 1)
        self.assertEqual(s["tools"], 3)      # two PostToolUse plus the failure
        self.assertEqual(s["writes"], 1)
        self.assertEqual(s["failures"], 1)
        self.assertEqual(s["denials"], 1)
        self.assertEqual(s["duration_s"], 60)

    def test_a_script_write_counts_even_though_no_write_tool_ran(self):
        # The whole point of `touched`: work done by a Bash-invoked script is still work.
        records = [
            self._rec("SessionStart", "2026-09-04T10:00:00"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:01", prompt="build them"),
            self._rec("PostToolUse", "2026-09-04T10:00:02", tool="Bash",
                      touched=["resources/customers/a.md"]),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:10")
        self.assertEqual(s["writes"], 1)

    def test_a_failed_write_is_not_counted_as_a_write(self):
        # `writes: 0` is how a reader finds a session that produced nothing. A session
        # whose every Write failed is exactly that session, and must not report otherwise.
        records = [
            self._rec("SessionStart", "2026-09-04T10:00:00"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:01", prompt="save it"),
            self._rec("PostToolUseFailure", "2026-09-04T10:00:02", tool="Write"),
            self._rec("PostToolUseFailure", "2026-09-04T10:00:03", tool="Edit"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:10")
        self.assertEqual(s["writes"], 0)
        self.assertEqual(s["failures"], 2)

    def test_a_failed_call_that_still_touched_files_counts(self):
        # The other half: a script can write half its output and then exit non-zero.
        records = [
            self._rec("SessionStart", "2026-09-04T10:00:00"),
            self._rec("PostToolUseFailure", "2026-09-04T10:00:02", tool="Bash",
                      touched=["resources/customers/a.md"]),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:10")
        self.assertEqual(s["writes"], 1)

    def test_a_session_nobody_typed_into_is_explicit_rather_than_inferred(self):
        # Most sessions in a real ledger can look like this. Left implicit, every count downstream
        # is wrong; stated here, a reader can exclude them by reading one field.
        records = [self._rec("SessionStart", "2026-09-04T10:00:00")]
        s = ledger.summarise_session(records, "2026-09-04T10:00:01")
        self.assertEqual(s["prompts"], 0)
        self.assertEqual(s["tools"], 0)

    def test_tool_calls_after_the_last_prompt_are_counted_separately(self):
        records = [
            self._rec("UserPromptSubmit", "2026-09-04T10:00:00", prompt="first"),
            self._rec("PostToolUse", "2026-09-04T10:00:01", tool="Bash"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:02", prompt="second"),
            self._rec("PostToolUse", "2026-09-04T10:00:03", tool="Bash"),
            self._rec("PostToolUse", "2026-09-04T10:00:04", tool="Bash"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:05")
        self.assertEqual(s["last_prompt_tools"], 2)

    def test_a_final_prompt_that_produced_nothing_reads_as_zero(self):
        records = [
            self._rec("UserPromptSubmit", "2026-09-04T10:00:00", prompt="first"),
            self._rec("PostToolUse", "2026-09-04T10:00:01", tool="Bash"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:02", prompt="are you there"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:03")
        self.assertEqual(s["last_prompt_tools"], 0)

    def test_a_slash_command_counts_as_a_prompt(self):
        # An expansion is how a skill invocation arrives; it is not a second prompt on top
        # of a submit, so the two must not both count for one request.
        records = [
            self._rec("UserPromptExpansion", "2026-09-04T10:00:00", prompt="/para-triage"),
            self._rec("PostToolUse", "2026-09-04T10:00:01", tool="Bash"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:02")
        self.assertEqual(s["prompts"], 1)

    def test_an_expansion_and_its_submit_under_one_prompt_id_count_once(self):
        # A slash command fires both events under one id. Counting events would double every
        # skill invocation in the vault; counting ids keeps two real requests at two.
        records = [
            self._rec("UserPromptExpansion", "2026-09-04T10:00:00", prompt="/para-triage",
                      prompt_id="p1"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:00", prompt="/para-triage",
                      prompt_id="p1"),
            self._rec("PostToolUse", "2026-09-04T10:00:01", tool="Bash"),
            self._rec("UserPromptSubmit", "2026-09-04T10:00:02", prompt="and the rest",
                      prompt_id="p2"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:03")
        self.assertEqual(s["prompts"], 2)
        self.assertEqual(s["last_prompt_tools"], 0)

    def test_an_unparseable_timestamp_does_not_lose_the_counts(self):
        records = [
            self._rec("UserPromptSubmit", "not-a-timestamp", prompt="x"),
            self._rec("PostToolUse", "also-not", tool="Bash"),
        ]
        s = ledger.summarise_session(records, "2026-09-04T10:00:02")
        self.assertEqual(s["prompts"], 1)
        self.assertNotIn("duration_s", s)

    def test_reading_a_missing_ledger_file_fails_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(ledger.read_session_records(Path(tmp) / "nope.jsonl"), [])

    def test_a_truncated_final_line_is_skipped_not_fatal(self):
        # The hook fails open mid-write, so a half line is a normal end-of-file artifact.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text('{"event":"UserPromptSubmit","at":"2026-09-04T10:00:00"}\n'
                         '{"event":"PostToo', encoding="utf-8")
            records = ledger.read_session_records(p)
            self.assertEqual(len(records), 1)

    def test_blank_lines_and_lines_that_are_not_records_are_skipped(self):
        # A sync client's merge can leave blank lines, and valid JSON is not always an object.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "s.jsonl"
            p.write_text('\n[1, 2]\n"a string"\n'
                         '{"event":"UserPromptSubmit","at":"2026-09-04T10:00:00"}\n\n',
                         encoding="utf-8")
            self.assertEqual(ledger.read_session_records(p),
                             [{"event": "UserPromptSubmit", "at": "2026-09-04T10:00:00"}])


class TestSessionEndEndToEnd(unittest.TestCase):
    def test_session_end_carries_a_summary_of_the_session_before_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            sid = "abcdef1234"
            fire(script, {"hook_event_name": "SessionStart", "session_id": sid,
                                "source": "startup"})
            fire(script, {"hook_event_name": "UserPromptSubmit", "session_id": sid,
                                "prompt": "file the invoice"})
            fire(script, {"hook_event_name": "PostToolUse", "session_id": sid,
                                "tool_name": "Read",
                                "tool_input": {"file_path": str(root / "a.md")},
                                "duration_ms": 12})
            fire(script, {"hook_event_name": "SessionEnd", "session_id": sid,
                                "reason": "other"})

            logs = list((root / "resources" / "logs" / "sessions").glob("*.jsonl"))
            lines = [json.loads(x) for x in
                     logs[0].read_text(encoding="utf-8").splitlines() if x.strip()]
            end = lines[-1]
            self.assertEqual(end["event"], "SessionEnd")
            self.assertEqual(end["reason"], "other")   # still recorded, still the harness's
            self.assertEqual(end["summary"]["prompts"], 1)
            self.assertEqual(end["summary"]["tools"], 1)
            self.assertEqual(end["summary"]["writes"], 0)

    def test_a_session_with_no_prompt_says_so_at_its_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            sid = "beefbeef99"
            fire(script, {"hook_event_name": "SessionStart", "session_id": sid,
                                "source": "startup"})
            fire(script, {"hook_event_name": "SessionEnd", "session_id": sid,
                                "reason": "other"})

            logs = list((root / "resources" / "logs" / "sessions").glob("*.jsonl"))
            lines = [json.loads(x) for x in
                     logs[0].read_text(encoding="utf-8").splitlines() if x.strip()]
            self.assertEqual(lines[-1]["summary"]["prompts"], 0)

    def test_a_tool_event_carries_no_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            fire(script, {"hook_event_name": "PostToolUse", "session_id": "s1",
                                "tool_name": "Read",
                                "tool_input": {"file_path": str(root / "a.md")},
                                "duration_ms": 5})
            line = session_lines(root)[0]
            self.assertNotIn("summary", line)

    def test_record_summary_false_skips_summarising(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            script.with_name("activity.config.json").write_text('{"record_summary": false}', encoding="utf-8")
            fire(script, {"hook_event_name": "SessionEnd", "session_id": "s1", "reason": "other"})
            line = session_lines(root)[0]
            self.assertNotIn("summary", line)


class TestRetention(unittest.TestCase):
    """prune() deletes whole day files past the retention, and nothing else."""

    TODAY = datetime.datetime(2026, 3, 31, 9, 0)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve() / "resources" / "logs" / "sessions"
        self.folder.mkdir(parents=True)

    def day(self, days_ago, tail="ann-abcd1234.jsonl", folder=None):
        stamp = (self.TODAY - datetime.timedelta(days=days_ago)).strftime("%Y%m%d")
        path = (folder or self.folder) / f"{stamp}-{tail}"
        path.write_text('{"event": "SessionStart"}\n', encoding="utf-8")
        return path

    def names(self):
        return sorted(p.name for p in self.folder.iterdir())

    def test_days_past_the_retention_are_deleted_and_the_rest_kept(self):
        gone = [self.day(31), self.day(31, "bob-ffff0000.jsonl"), self.day(400)]
        kept = [self.day(0), self.day(1), self.day(30)]
        ledger.prune(self.folder, self.TODAY, 30)
        self.assertEqual(self.names(), sorted(p.name for p in kept))
        self.assertFalse(any(p.exists() for p in gone))

    def test_a_sync_clients_conflict_copy_of_a_day_file_goes_with_its_day(self):
        self.day(31, "ann-abcd1234 (1).jsonl")
        self.day(31, "ann-abcd1234-conflict.jsonl")
        ledger.prune(self.folder, self.TODAY, 30)
        self.assertEqual(self.names(), [])

    def test_zero_or_less_keeps_everything(self):
        self.day(31)
        self.day(4000)
        for days in (0, -1, 10 ** 7, 10 ** 12):
            with self.subTest(days=days):
                ledger.prune(self.folder, self.TODAY, days)
                self.assertEqual(len(self.names()), 2)

    def test_a_retention_reaching_back_before_the_year_1000_keeps_everything(self):
        # Compared as dates: a platform may write a year under 1000 with three digits.
        self.day(31)
        ledger.prune(self.folder, self.TODAY, 500000)
        self.assertEqual(len(self.names()), 1)

    def test_a_file_that_is_not_a_day_file_is_never_deleted(self):
        foreign = ["README.md", "notes.jsonl", "20200101.jsonl", "20200101-ann-abcd1234.jsonl.bak",
                   "20200101-ann-abcd1234.json", "x20200101-ann-abcd1234.jsonl",
                   "20201340-ann-abcd1234.jsonl", "2020-01-01-ann-abcd1234.jsonl"]
        for name in foreign:
            (self.folder / name).write_text("kept", encoding="utf-8")
        folder_named_like_a_day = self.folder / "20200101-ann-abcd1234.jsonl.d"
        folder_named_like_a_day.mkdir()
        as_a_folder = self.folder / "20200102-ann-abcd1234.jsonl"
        as_a_folder.mkdir()
        (as_a_folder / "inside.txt").write_text("kept", encoding="utf-8")
        below = self.day(400, folder=folder_named_like_a_day)
        above = self.day(400, folder=self.folder.parent)
        ledger.prune(self.folder, self.TODAY, 30)
        self.assertEqual(self.names(), sorted(foreign + [folder_named_like_a_day.name,
                                                         as_a_folder.name]))
        self.assertTrue(below.exists() and above.exists())
        self.assertTrue((as_a_folder / "inside.txt").exists())

    def test_a_file_that_cannot_be_deleted_is_left_and_the_others_still_go(self):
        held = self.day(40)
        self.day(41, "bob-ffff0000.jsonl")
        real = os.unlink

        def unlink(path, *a, **kw):
            if Path(path).name == held.name:
                raise PermissionError("held by the sync client")
            return real(path, *a, **kw)

        with mock.patch("os.unlink", side_effect=unlink):
            ledger.prune(self.folder, self.TODAY, 30)
        self.assertEqual(self.names(), [held.name])

    def test_a_folder_that_is_missing_or_cannot_be_listed_does_not_raise(self):
        ledger.prune(self.folder / "gone", self.TODAY, 30)
        self.day(40)
        with mock.patch("os.scandir", side_effect=PermissionError("locked")):
            ledger.prune(self.folder, self.TODAY, 30)
        self.assertEqual(len(self.names()), 1)


class TestHookInProcess(unittest.TestCase):
    """main() run in this process against an installed copy's location.

    The end-to-end tests above fire a copy in a subprocess, which is the real invocation but
    leaves the arithmetic inside main() unmeasured. These pin that arithmetic: the file a line
    lands in, the window the scan looks back over, and the cap on what it lists.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.script = scaffold_vault(tmp.name)
        self.age(self.script)

    @staticmethod
    def age(path, seconds=7200):
        old = time.time() - seconds
        os.utime(path, (old, old))

    def write(self, relpath, age_s=0):
        p = self.root / relpath
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x", encoding="utf-8")
        if age_s:
            self.age(p, age_s)
        return p

    def configure(self, **settings):
        cfg = self.script.with_name("activity.config.json")
        cfg.write_text(json.dumps(settings), encoding="utf-8")
        self.age(cfg)

    def run_hook(self, event, user="Ann Smith"):
        with mock.patch.object(ledger, "__file__", str(self.script)), \
                mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(
                    json.dumps(event).encode("utf-8")))), \
                mock.patch.dict(os.environ, {"USERNAME": user}):
            ledger.main()

    @staticmethod
    def bash(duration_ms, session="abcdef123456"):
        return {"hook_event_name": "PostToolUse", "session_id": session, "tool_name": "Bash",
                "tool_input": {"command": "py export.py"}, "duration_ms": duration_ms}

    def test_the_file_is_named_for_the_day_the_writer_and_the_session(self):
        days = {time.strftime("%Y%m%d")}
        self.run_hook({"hook_event_name": "UserPromptSubmit", "session_id": "abcdef123456",
                       "prompt": "hi"})
        days.add(time.strftime("%Y%m%d"))          # a run that straddles midnight
        names = [p.name for p in (self.root / "resources" / "logs" / "sessions").iterdir()]
        self.assertEqual(len(names), 1)
        self.assertIn(names[0], {f"{d}-ann-smith-abcdef12.jsonl" for d in days})

    def test_an_event_that_is_not_a_named_event_writes_nothing(self):
        for event in ({"session_id": "abc", "prompt": "no hook_event_name"}, [1, 2, 3]):
            with self.subTest(event=event):
                self.run_hook(event)
                self.assertFalse((self.root / "resources" / "logs").exists())

    def test_the_scan_window_reaches_back_over_the_tools_own_duration(self):
        # A ten-minute script wrote its first file long before the hook fired; the same file
        # after a 100 ms call is somebody else's.
        self.write("resources/customers/early.md", age_s=300)
        self.write("areas/stale.md", age_s=3600)
        self.run_hook(self.bash(duration_ms=600000))
        self.run_hook(self.bash(duration_ms=100))
        long_run, short_run = session_lines(self.root)
        self.assertEqual(long_run["touched"], ["resources/customers/early.md"])
        self.assertNotIn("touched_total", long_run)       # nothing was capped
        self.assertNotIn("touched", short_run)

    def test_a_capped_touched_list_keeps_the_true_count(self):
        self.configure(touched_max_files=2)
        for i in range(5):
            self.write(f"resources/customers/c{i}.md")
        self.run_hook(self.bash(duration_ms=1000))
        line = session_lines(self.root)[0]
        self.assertEqual(line["touched"], ["resources/customers/c0.md", "resources/customers/c1.md"])
        self.assertEqual(line["touched_total"], 5)

    def old_day(self, days_ago=45):
        stamp = (datetime.datetime.now() - datetime.timedelta(days=days_ago)).strftime("%Y%m%d")
        return self.write(f"resources/logs/sessions/{stamp}-ann-smith-0ld0ld0l.jsonl")

    def test_a_session_start_deletes_the_days_past_the_retention_and_records_itself(self):
        old, recent = self.old_day(45), self.old_day(5)
        self.run_hook({"hook_event_name": "SessionStart", "session_id": "abcdef123456"})
        self.assertFalse(old.exists())
        self.assertTrue(recent.exists())
        [own] = (self.root / "resources" / "logs" / "sessions").glob("*-abcdef12.jsonl")
        line = json.loads(own.read_text(encoding="utf-8"))
        self.assertEqual(line["event"], "SessionStart")
        self.assertTrue(line["python"].startswith(platform.python_version() + " "))

    def test_only_the_session_start_names_the_python(self):
        self.run_hook({"hook_event_name": "UserPromptSubmit", "session_id": "abcdef123456",
                       "prompt": "hi"})
        self.assertNotIn("python", session_lines(self.root)[0])

    def test_the_python_is_its_version_and_its_path_without_a_home_folder(self):
        cases = {
            "C:\\Users\\Sam Doe\\AppData\\Local\\Programs\\Python\\python.exe":
                "3.12.4 ~/AppData/Local/Programs/Python/python.exe",
            "/home/sam/.pyenv/shims/python3": "3.12.4 ~/.pyenv/shims/python3",
            "/usr/bin/python3": "3.12.4 /usr/bin/python3",
            "": "3.12.4 ?",
        }
        if os.name != "nt":
            cases.pop(next(iter(cases)))
        for executable, want in cases.items():
            with self.subTest(executable=executable):
                self.assertEqual(ledger.interpreter(executable, "3.12.4"), want)

    def test_no_other_event_deletes_anything(self):
        old = self.old_day()
        for name in ("UserPromptSubmit", "PostToolUse", "SessionEnd"):
            self.run_hook({"hook_event_name": name, "session_id": "abcdef123456"})
        self.assertTrue(old.exists())

    def test_a_retention_of_zero_or_one_that_cannot_be_read_keeps_every_day(self):
        old = self.old_day(4000)
        for settings in ({"retention_days": 0}, {"retention_days": "30"}):
            with self.subTest(settings=settings):
                self.configure(**settings)
                self.run_hook({"hook_event_name": "SessionStart", "session_id": "abcdef123456"})
                self.assertTrue(old.exists())

    def test_a_longer_retention_keeps_what_the_default_would_delete(self):
        old = self.old_day(45)
        self.configure(retention_days=60)
        self.run_hook({"hook_event_name": "SessionStart", "session_id": "abcdef123456"})
        self.assertTrue(old.exists())

    def test_a_delete_that_fails_still_records_the_session_start(self):
        old = self.old_day()
        with mock.patch("os.unlink", side_effect=PermissionError("held by the sync client")):
            self.run_hook({"hook_event_name": "SessionStart", "session_id": "abcdef123456"})
        self.assertTrue(old.exists())
        self.assertEqual(len(list((self.root / "resources" / "logs" / "sessions").glob(
            "*-abcdef12.jsonl"))), 1)

    def test_a_session_end_summarises_its_own_session_only(self):
        # One file per session is what keeps concurrent sessions from reading as one.
        for sid, prompts in (("aaaa1111", 1), ("bbbb2222", 3)):
            for i in range(prompts):
                self.run_hook({"hook_event_name": "UserPromptSubmit", "session_id": sid,
                               "prompt": f"request {i}"})
        self.run_hook({"hook_event_name": "SessionEnd", "session_id": "aaaa1111",
                       "reason": "other"})
        sessions = self.root / "resources" / "logs" / "sessions"
        [own] = sessions.glob("*-aaaa1111.jsonl")
        end = json.loads(own.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(end["event"], "SessionEnd")
        self.assertEqual(end["summary"]["prompts"], 1)


class TestFailOpen(unittest.TestCase):
    """The contract that keeps a hook from becoming an outage."""

    def _run(self, payload):
        return subprocess.run(
            [sys.executable, str(SCRIPT)],
            input=payload, capture_output=True, text=True,
        )

    def test_malformed_json_exits_zero(self):
        self.assertEqual(self._run("{not json").returncode, 0)

    def test_empty_stdin_exits_zero(self):
        self.assertEqual(self._run("").returncode, 0)

    def test_unknown_event_shape_exits_zero(self):
        self.assertEqual(self._run(json.dumps([1, 2, 3])).returncode, 0)

    def test_interactive_stdin_returns_without_blocking(self):
        # A tty read blocks forever; a manual invocation with nothing piped must not hang.
        with mock.patch.object(sys, "stdin") as fake_stdin:
            fake_stdin.isatty.return_value = True
            ledger.main()
            fake_stdin.buffer.read.assert_not_called()


class TestEndToEnd(unittest.TestCase):
    def test_a_prompt_is_recorded_as_typed_whatever_the_systems_code_page(self):
        for typed in ("the \u201cnew\u201d plan", "\u00c1rea, caf\u00e9, \u0141\u00f3d\u017a", "done \U0001f389"):
            with self.subTest(typed=ascii(typed)), tempfile.TemporaryDirectory() as tmp:
                root, script = scaffold_vault(tmp)
                fire(script, {"hook_event_name": "UserPromptSubmit", "session_id": "abcdef1234",
                              "prompt": typed})
                self.assertEqual([r["prompt"] for r in session_lines(root)], [typed])

    def test_half_an_emoji_costs_that_character_and_not_the_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            subprocess.run([sys.executable, str(script)], capture_output=True, input=(
                b'{"hook_event_name": "UserPromptSubmit", "session_id": "abcdef1234", '
                b'"prompt": "cut \\ud83d"}'))
            self.assertEqual([r["prompt"] for r in session_lines(root)], ["cut ?"])

    def test_a_real_event_lands_as_one_jsonl_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, script = scaffold_vault(tmp)
            fire(script, {
                "hook_event_name": "UserPromptSubmit",
                "session_id": "abcdef1234",
                "prompt": "file the invoice",
                "cwd": str(root),
            })

            lines = session_lines(root)
            self.assertEqual(len(lines), 1)
            line = lines[0]
            self.assertEqual(line["event"], "UserPromptSubmit")
            self.assertEqual(line["prompt"], "file the invoice")


class TestConcurrentAppend(unittest.TestCase):
    """Parallel tool calls fire their hooks at once, and each appends to the session's one
    ledger file: every line has to arrive whole, on Windows too."""

    def test_processes_appending_at_once_leave_every_line_whole(self):
        procs, lines = 8, 300
        code = ("import importlib.util, json, sys\n"
                "s = importlib.util.spec_from_file_location('activity', sys.argv[1])\n"
                "m = importlib.util.module_from_spec(s); s.loader.exec_module(m)\n"
                "for i in range(int(sys.argv[4])):\n"
                "    m.append_line(sys.argv[2], json.dumps({'p': sys.argv[3], 'i': i,"
                " 'pad': 'x' * 80}) + '\\n')\n")
        with tempfile.TemporaryDirectory(prefix="a ledger ") as tmp:
            path = Path(tmp) / "20260105-ann-abcd1234.jsonl"
            kids = [subprocess.Popen([sys.executable, "-c", code, str(SCRIPT), str(path),
                                      str(p), str(lines)]) for p in range(procs)]
            self.assertEqual([k.wait(timeout=120) for k in kids], [0] * procs)
            rows = path.read_text(encoding="utf-8").splitlines()
        broken = []
        for row in rows:
            try:
                json.loads(row)
            except ValueError:
                broken.append(row)
        self.assertEqual((len(rows), broken[:2]), (procs * lines, []))

    def test_a_lock_held_past_the_wait_is_ignored_and_the_line_written_anyway(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "20260105-ann-abcd1234.jsonl"
            hung = os.open(ledger.lock_path(path), os.O_RDWR | os.O_CREAT)
            try:
                self.assertTrue(ledger.take_lock(hung))
                start = time.monotonic()
                with mock.patch.object(ledger, "LOCK_WAIT_S", 0.1):
                    ledger.append_line(path, "whole\n")
                waited = time.monotonic() - start
                ledger.release_lock(hung)
            finally:
                os.close(hung)
            self.assertEqual((path.read_text(encoding="utf-8"), waited >= 0.1), ("whole\n", True))

    def test_a_lock_that_cannot_be_made_still_lets_the_line_through(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "20260105-ann-abcd1234.jsonl"
            blocker = Path(tmp) / "not a folder"
            blocker.write_text("")
            with mock.patch.object(ledger, "lock_dir", return_value=str(blocker / "locks")):
                ledger.append_line(path, "whole\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "whole\n")

    def test_lock_files_two_days_old_go_and_the_rest_stay(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(ledger, "lock_dir", return_value=tmp):
            now = time.time()
            for name, age_days in (("old.lock", 3), ("today.lock", 1), ("notes.txt", 3)):
                (Path(tmp) / name).write_text("")
                os.utime(Path(tmp) / name, (now - age_days * 86400,) * 2)
            ledger.prune_locks(now)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()),
                             ["notes.txt", "today.lock"])


class TestInstallPy(unittest.TestCase):
    """Every vault's hooks start `py -3`, so a system with no `py` gets one that runs python3."""

    def install(self, home, path_env, windows=False):
        return ledger.install_py(home, path_env, sys.executable, windows=windows)

    def test_a_system_with_no_py_gets_one_on_its_path_and_a_second_run_keeps_it(self):
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            bin_dir = Path(home) / ".local" / "bin"
            path_env = os.pathsep.join([str(Path(home) / "empty"), str(bin_dir)])
            self.assertEqual(self.install(home, path_env),
                             ({"py": str(bin_dir / "py"), "written": True, "on_path": True}, 0))
            shim = (bin_dir / "py").read_text(encoding="utf-8")
            self.assertTrue(shim.startswith("#!/bin/sh\n"))
            self.assertIn('[ "$1" = "-3" ] && shift', shim)
            if os.name != "nt":
                self.assertTrue(os.access(bin_dir / "py", os.X_OK))
            report, code = self.install(home, path_env)
            self.assertEqual((report["written"], code), (False, 0))
            self.assertEqual((bin_dir / "py").read_text(encoding="utf-8"), shim)

    def test_off_the_path_it_says_so_and_a_py_found_or_windows_writes_nothing(self):
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            report, code = self.install(home, str(Path(home) / "empty"))
            self.assertEqual((report["written"], report["on_path"], code), (True, False, 1))
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            self.assertEqual(self.install(home, "", windows=True),
                             ({"py": None, "written": False}, 1))
            self.assertFalse((Path(home) / ".local").exists())

    def test_a_py_that_cannot_start_or_a_home_it_cannot_write_reports_failure(self):
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            own = Path(home) / "own"
            own.mkdir()
            for name in ("py", "py.exe"):   # found on either system, and no program at all
                (own / name).write_bytes(b"")
                (own / name).chmod(0o755)
            report, code = self.install(home, str(own))
            self.assertEqual((report["works"], code), (False, 1))
            blocked = Path(home) / "a file"
            blocked.write_text("")
            report, code = self.install(blocked, str(Path(home) / "empty"))
            self.assertEqual((report["py"], report["written"], "error" in report, code),
                             (None, False, True, 1))

    def test_run_by_hand_it_prints_its_report(self):
        if os.name == "nt" and not shutil.which("py"):
            self.skipTest("no py launcher on this Windows machine")
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            path_env = os.pathsep.join([str(Path(home) / ".local" / "bin"),
                                        os.environ.get("PATH", "")])
            done = subprocess.run([sys.executable, str(SCRIPT), "--install-py"],
                                  capture_output=True, text=True, timeout=120,
                                  env=dict(os.environ, HOME=home, PATH=path_env))
            report = json.loads(done.stdout)
            self.assertEqual((done.returncode, bool(report["py"])), (0, True), report)

    @unittest.skipIf(os.name == "nt", "a stand-in py is a sh script")
    def test_a_py_found_is_kept_and_reported_as_not_working_when_it_refuses_the_3(self):
        for body, works in (('exec "{0}" "$@"', False), ('shift; exec "{0}" "$@"', True)):
            with self.subTest(works=works), tempfile.TemporaryDirectory(prefix="a home ") as home:
                own = Path(home) / "own"
                own.mkdir()
                (own / "py").write_text("#!/bin/sh\n" + body.format(sys.executable) + "\n")
                (own / "py").chmod(0o755)
                self.assertEqual(self.install(home, str(own)),
                                 ({"py": str(own / "py"), "written": False, "works": works},
                                  0 if works else 1))
                self.assertFalse((Path(home) / ".local").exists())

    @unittest.skipIf(os.name == "nt", "the shim is a sh script, for a system with no py")
    def test_the_shim_drops_the_3_and_runs_python(self):
        with tempfile.TemporaryDirectory(prefix="a home ") as home:
            report, _ = self.install(home, "")
            done = subprocess.run([report["py"], "-3", "-c", "import sys; print(sys.argv[1:])",
                                   "x"], capture_output=True, text=True, timeout=60)
            self.assertEqual((done.returncode, done.stdout.strip()), (0, "['x']"), done.stderr)


class TestShippedHooks(unittest.TestCase):
    """hooks.json is the one block every vault wires: `py -3` started with no shell, as Claude
    Code starts a hook with `args`, by the launcher on Windows and install_py's `py` elsewhere."""

    def test_every_event_runs_the_same_hook(self):
        block = json.loads((HERE / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        hooks = {json.dumps(h, sort_keys=True) for groups in block.values() for g in groups
                 for h in g["hooks"]}
        self.assertEqual((len(block), len(hooks)), (7, 1))

    def test_the_hook_started_directly_records_the_event_once(self):
        block = json.loads((HERE / "hooks.json").read_text(encoding="utf-8"))["hooks"]
        hook = block["UserPromptSubmit"][0]["hooks"][0]
        with tempfile.TemporaryDirectory(prefix="a home ") as home, \
                tempfile.TemporaryDirectory(prefix="a vault ") as tmp:
            path_env = os.pathsep.join([str(Path(home) / ".local" / "bin"),
                                        os.environ.get("PATH", "")])
            if not ledger.install_py(home, path_env, sys.executable)[0]["py"]:
                self.skipTest("no py launcher on this Windows machine")
            root, _ = scaffold_vault(tmp)
            done = subprocess.run(
                [a.replace("${CLAUDE_PROJECT_DIR}", str(root))
                 for a in [hook["command"], *hook["args"]]],
                input=json.dumps({"hook_event_name": "UserPromptSubmit",
                                  "session_id": "abcdef1234", "prompt": "hi"}),
                capture_output=True, text=True, timeout=120, env=dict(os.environ, PATH=path_env))
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual([r["event"] for r in session_lines(root)], ["UserPromptSubmit"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
