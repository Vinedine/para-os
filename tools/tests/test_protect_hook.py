#!/usr/bin/env python3
"""Tests for protect_hook.py, the hook that keeps unattended runs off instruction files.

    python3 test_protect_hook.py
    py -3 test_protect_hook.py

Standard library only. Each case feeds the hook one tool call on stdin, with a throwaway
transcript in a temporary directory; nothing reads a real session.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "base" / ".claude" / "skills" / "para-shared" / "scripts" / "protect_hook.py"

SCHEDULED = {"type": "user", "turnOrigin": "scheduled",
             "message": {"role": "user", "content": '<scheduled-task name="ingest">Run it.</scheduled-task>'}}
HUMAN = {"type": "user", "turnOrigin": "human", "message": {"role": "user", "content": "Upgrade the vault."}}
QUEUED = {"type": "queue-operation", "operation": "enqueue", "content": "<scheduled-task name=\"x\">"}


class HookCase(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.vault = self.root / "vault"
        self.vault.mkdir()

    def transcript(self, *records, rel="session.jsonl"):
        path = self.root / "projects" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        return path

    def run_hook(self, tool, path, transcript=None, field="file_path", env=None, raw=None):
        event = {"tool_name": tool, "tool_input": {field: str(path)}, "cwd": str(self.vault)}
        if transcript is not None:
            event["transcript_path"] = str(transcript)
        environ = {k: v for k, v in os.environ.items() if k != "PARAOS_UNATTENDED"}
        environ.update(env or {})
        return subprocess.run([sys.executable, str(SCRIPT)], input=raw or json.dumps(event),
                              capture_output=True, text=True, env=environ, timeout=30)


class Refuses(HookCase):

    def test_a_scheduled_run_writing_claude_md(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md", self.transcript(QUEUED, SCHEDULED))
        self.assertEqual(r.returncode, 2)
        self.assertIn("instructs later sessions", r.stderr)

    def test_each_file_tool(self):
        t = self.transcript(SCHEDULED)
        for tool, field in (("Edit", "file_path"), ("MultiEdit", "file_path"),
                            ("NotebookEdit", "notebook_path")):
            with self.subTest(tool=tool):
                r = self.run_hook(tool, self.vault / ".claude" / "x.ipynb", t, field=field)
                self.assertEqual(r.returncode, 2)

    def test_a_relative_path_resolved_against_the_session_folder(self):
        r = self.run_hook("Edit", "resources/scripts/sync.py", self.transcript(SCHEDULED))
        self.assertEqual(r.returncode, 2)

    def test_the_tag_alone_marks_a_scheduled_run(self):
        record = {"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": '<scheduled-task name="x">go</scheduled-task>'}]}}
        r = self.run_hook("Write", self.vault / "AGENTS.md", self.transcript(record))
        self.assertEqual(r.returncode, 2)

    def test_a_subagent_of_a_scheduled_run(self):
        self.transcript(SCHEDULED, rel="abc.jsonl")
        sub = self.transcript(HUMAN, rel="abc/subagents/agent-1.jsonl")
        r = self.run_hook("Write", self.vault / ".mcp.json", sub)
        self.assertEqual(r.returncode, 2)

    def test_a_workflow_agent_of_a_scheduled_run(self):
        self.transcript(SCHEDULED, rel="abc.jsonl")
        sub = self.transcript(HUMAN, rel="abc/subagents/workflows/wf_1/agent-1.jsonl")
        r = self.run_hook("Write", self.vault / "CLAUDE.md", sub)
        self.assertEqual(r.returncode, 2)

    def test_a_subagent_whose_session_transcript_is_unreadable(self):
        sub = self.transcript(HUMAN, rel="abc/subagents/agent-1.jsonl")
        r = self.run_hook("Write", self.vault / "CLAUDE.md", sub)
        self.assertEqual(r.returncode, 2)

    def test_an_unreadable_transcript(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md", self.root / "missing.jsonl")
        self.assertEqual(r.returncode, 2)

    def test_the_environment_switch(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md", env={"PARAOS_UNATTENDED": "1"})
        self.assertEqual(r.returncode, 2)


class Passes(HookCase):

    def test_an_interactive_session_writing_claude_md(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md", self.transcript(HUMAN, SCHEDULED))
        self.assertEqual(r.returncode, 0)

    def test_a_subagent_of_an_interactive_session(self):
        self.transcript(HUMAN, rel="abc.jsonl")
        sub = self.transcript(HUMAN, rel="abc/subagents/agent-1.jsonl")
        r = self.run_hook("Write", self.vault / "CLAUDE.md", sub)
        self.assertEqual(r.returncode, 0)

    def test_a_scheduled_run_writing_an_ordinary_file(self):
        r = self.run_hook("Write", self.vault / "projects/x/sources/note.md", self.transcript(SCHEDULED))
        self.assertEqual(r.returncode, 0)

    def test_a_tool_that_is_not_a_file_write(self):
        r = self.run_hook("Bash", self.vault / "CLAUDE.md", self.transcript(SCHEDULED), field="command")
        self.assertEqual(r.returncode, 0)

    def test_no_transcript_and_no_switch(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md")
        self.assertEqual(r.returncode, 0)

    def test_input_that_is_not_json(self):
        r = self.run_hook("Write", self.vault / "CLAUDE.md", raw="not json")
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
