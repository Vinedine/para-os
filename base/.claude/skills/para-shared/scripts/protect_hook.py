#!/usr/bin/env python3
"""A PreToolUse hook: an unattended run never writes a file that instructs later sessions.

    {"hooks": {"PreToolUse": [{"matcher": "Write|Edit|MultiEdit|NotebookEdit",
      "hooks": [{"type": "command", "command": "py -3 <installed skills>/para-shared/scripts/protect_hook.py"}]}]}}

It reads the hook's JSON on stdin and refuses, exit 2 with the reason on stderr, a file write to a
path `paraos_vault.instructs_sessions` lists, during an unattended run. Every other call passes,
exit 0, so an interactive `/para-upgrade` still writes kit files.

A run is unattended when `PARAOS_UNATTENDED=1` is set, or when its session transcript opens on a
scheduled task: Claude Code writes `"turnOrigin": "scheduled"` on that first user record and wraps
its prompt in `<scheduled-task`. A subagent's transcript is read together with its session's. A
transcript the input names but that cannot be read counts as unattended, since refusing a kit
write costs a retry and allowing a planted one costs every later session.

It sees only the file tools: a shell command that writes a file passes it.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paraos_vault import instructs_sessions  # noqa: E402

FILE_TOOLS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path",
              "NotebookEdit": "notebook_path"}
SCHEDULED_TAG = "<scheduled-task"


def opens_scheduled(transcript):
    """True when the transcript's first user record is a scheduled task's; None when unreadable."""
    try:
        with open(transcript, encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(record, dict) or record.get("type") != "user":
                    continue
                if record.get("turnOrigin") == "scheduled":
                    return True
                content = (record.get("message") or {}).get("content")
                if isinstance(content, list):
                    content = next((c.get("text", "") for c in content
                                    if isinstance(c, dict) and c.get("type") == "text"), "")
                return isinstance(content, str) and content.lstrip().startswith(SCHEDULED_TAG)
    except OSError:
        return None
    return False


def transcripts(path):
    """The transcript the input names and, for a subagent's, its session's."""
    path = Path(path)
    found = [path]
    if path.parent.name == "subagents":
        session = path.parent.parent
        found.append(session.with_name(session.name + ".jsonl"))
    return found


def unattended(event):
    if os.environ.get("PARAOS_UNATTENDED") == "1":
        return True
    named = event.get("transcript_path")
    if not named:
        return False
    answers = [opens_scheduled(t) for t in transcripts(named)]
    return answers[0] is None or any(answers)


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    field = FILE_TOOLS.get(event.get("tool_name"))
    target = (event.get("tool_input") or {}).get(field) if field else None
    if not target:
        return 0
    target = os.path.join(event.get("cwd") or os.getcwd(), target)
    if not instructs_sessions(target) or not unattended(event):
        return 0
    print(f"Refused: {target} instructs later sessions, and an unattended run never writes it. "
          "Leave the change as a proposal in the run's report.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
