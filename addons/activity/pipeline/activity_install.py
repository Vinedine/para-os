#!/usr/bin/env python3
"""Install the activity module into a vault, or check an installed one, from a para-os clone
at a committed ref; or remove it.

para-os-integration: activity 2026.12.01

    py -3 activity_install.py --vault <path> [--clone <path>] [--commit <ref>]
                              [--platform windows|any] [--check]
    py -3 activity_install.py --vault <path> --remove

Every file comes from the clone at `--commit` (default `origin/stable`, the ref /para-upgrade
measures against), never from its working tree. Run again, an install changes nothing:

  CLAUDE.md       `activity` on the `**Modules:**` line, which goes under `**Flavor:**` or
                  `**Type:**` where there is none, and `@.claude/para-os/activity.md` after the
                  last `@.claude/para-os/` import from the core's on. Nothing else.
  files           `.claude/para-os/activity.md` and `resources/scripts/activity.py`, the ref's
                  bytes, compared with line endings and a byte-order mark normalised.
  settings        In `.claude/settings.json`, each event of `pipeline/hooks.json` holds the
                  shipped group once: any hook naming `resources/scripts/activity.py` is
                  dropped and the shipped group appended. Only the `hooks` value is rewritten,
                  at the file's own indent, and only where it changes; every other byte stays.
                  `--platform windows`, for a vault whose every writer is on Windows, puts
                  `WINDOWS` in each group instead: `py -3` started with no shell, so a PC
                  without Git Bash runs no hook in PowerShell. `--platform any` puts the shipped
                  command back; without either, the form wired stays (`platform` says which).
  scripts README  A row for `activity.py` in the table of `resources/scripts/README.md` whose
                  header opens on `File`, where the vault keeps one: `readme` says which.
  proof           The wired command, run through each of sh, pwsh and powershell found here
                  (the Windows hook started directly, once) against a temporary copy of the
                  script with one synthetic event, must write one ledger line in every one.
  elsewhere       The vault's `.claude/settings.local.json` and the person's own settings,
                  where either holds an activity hook, which records every event a second time.

`--check` writes nothing and lists `drift`: `declaration` (the module line or the import
missing), `file` (missing, or not the ref's bytes), `not-wired` (an event with no activity
hook), `other-command` (activity hooks other than the shipped group alone) and `elsewhere`.

`--remove` reads no clone and undoes the install in this order: every activity hook out of
`.claude/settings.json`, with each group and event that leaves empty; the module off the
`**Modules:**` line and its import out of `CLAUDE.md`; the scripts README's row; then the two
files and `resources/scripts/activity.config.json`, deleted. The ledger stays, and `elsewhere`
lists the settings files that still hold an activity hook.

One JSON document on stdout. Exit codes: 0 installed, removed, or no drift; 1 drift, or a
shell in which the proof recorded nothing; 2 the shared library is missing; 3 not a vault, or
a CLAUDE.md with no `**Type:**` line or no core import; 4 the clone or the ref cannot be read,
or the ref ships no activity module; 5 `.claude/settings.json` is not a JSON object.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CLONE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(CLONE / "base" / ".claude" / "skills" / "para-shared" / "scripts"))
try:
    from paraos_clone import clone_read, clone_ref  # noqa: E402
    from paraos_vault import (  # noqa: E402
        emit, is_separator_row, normalised, table_cells, utf8_stdout, vault_root,
    )
except ImportError as missing:
    print(f"activity_install: {missing}. Run it from a para-os clone", file=sys.stderr)
    sys.exit(2)

FILES = {".claude/para-os/activity.md": "addons/activity/para-os/activity.md",
         "resources/scripts/activity.py": "addons/activity/pipeline/activity.py"}
HOOKS = "addons/activity/pipeline/hooks.json"
SETTINGS = ".claude/settings.json"
README = "resources/scripts/README.md"
SCRIPT = "resources/scripts/activity.py"
CONFIG = "resources/scripts/activity.config.json"
WINDOWS = {"type": "command", "command": "py", "args": ["-3", "${CLAUDE_PROJECT_DIR}/" + SCRIPT]}
IMPORT, CORE = "@.claude/para-os/activity.md", "@.claude/para-os/core.md"
FIELD_RE = re.compile(r"^\*\*(Type|Flavor|Modules):\*\*[ \t]*(.*?)[ \t]*$")
SHELLS = (["sh", "-c"], ["pwsh", "-NoProfile", "-Command"],
          ["powershell", "-NoProfile", "-Command"])
CELLS = {"config": "None: an optional `activity.config.json` beside it changes what it records",
         "writes": "One line per event in `resources/logs/sessions/`"}
WHAT = ("para-os `activity` module: a Claude Code hook that writes one line per event to "
        "`resources/logs/sessions/`, installed and checked by `activity_install.py`")


def newline(text):
    return "\r\n" if "\r\n" in text else "\n"


def read(path):
    """A text file as written, line endings kept."""
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


# ---------------------------------------------------------------------------- CLAUDE.md

def declared(text):
    """CLAUDE.md with the module declared and imported, or None where it has no `**Type:**`
    line above its first `##` or no core import."""
    nl = newline(text)
    lines = text.split(nl)
    fields = {}
    for i, line in enumerate(lines):
        if line.startswith("## "):
            break
        m = FIELD_RE.match(line)
        if m:
            fields.setdefault(m.group(1), i)
    if "Type" not in fields:
        return None
    if "Modules" in fields:
        i = fields["Modules"]
        names = [n.strip() for n in FIELD_RE.match(lines[i]).group(2).split(",") if n.strip()]
        if "activity" not in names:
            lines[i] = "**Modules:** " + ", ".join(names + ["activity"])
    else:
        lines.insert(max(fields["Type"], fields.get("Flavor", -1)) + 1, "**Modules:** activity")
    if IMPORT not in (line.strip() for line in lines):
        at = next((i for i, line in enumerate(lines) if line.strip() == CORE), None)
        if at is None:
            return None
        at += 1
        while at < len(lines) and lines[at].strip().startswith("@.claude/para-os/"):
            at += 1
        lines.insert(at, IMPORT)
    return nl.join(lines)


def undeclared(text):
    """CLAUDE.md without the module on the `**Modules:**` line above its first `##`, a line
    that leaves empty going whole, and without the import."""
    nl, out, head = newline(text), [], True
    for line in text.split(nl):
        head = head and not line.startswith("## ")
        m = FIELD_RE.match(line) if head else None
        if m and m.group(1) == "Modules":
            names = [n.strip() for n in m.group(2).split(",") if n.strip()]
            if names == ["activity"]:
                continue
            if "activity" in names:
                line = "**Modules:** " + ", ".join(n for n in names if n != "activity")
        if line.strip() != IMPORT:
            out.append(line)
    return nl.join(out)


# ----------------------------------------------------------------------------- settings

def members(text):
    """The top-level object's members as (key, value start, value end), and the index of its
    closing brace. ValueError where the text is not one JSON object."""
    dec, ws = json.JSONDecoder(), re.compile(r"\s*")
    i = ws.match(text).end()
    if text[i:i + 1] != "{":
        raise ValueError("not an object")
    i, out = ws.match(text, i + 1).end(), []
    while text[i:i + 1] != "}":
        key, i = dec.raw_decode(text, i)
        i = ws.match(text, i).end()
        if not isinstance(key, str) or text[i:i + 1] != ":":
            raise ValueError("not an object")
        start = ws.match(text, i + 1).end()
        _, end = dec.raw_decode(text, start)
        out.append((key, start, end))
        i = ws.match(text, end).end()
        if text[i:i + 1] == ",":
            i = ws.match(text, i + 1).end()
        elif text[i:i + 1] != "}":
            raise ValueError("not an object")
    json.loads(text)
    return out, i


def is_activity(hook):
    return SCRIPT in json.dumps(hook).replace("\\\\", "/")


def groups_of(hooks, event):
    return [g for g in (hooks.get(event) or []) if isinstance(g, dict)]


def platform_of(hooks):
    """`windows` where every activity hook wired is the Windows hook, else `any`."""
    mine = [h for e in hooks for g in groups_of(hooks, e) for h in g.get("hooks") or []
            if is_activity(h)]
    return "windows" if mine and all(h == WINDOWS for h in mine) else "any"


def for_platform(shipped, platform):
    return {e: [dict(g, hooks=[WINDOWS]) for g in groups] for e, groups in shipped.items()
            } if platform == "windows" else shipped


def wired(hooks, event, group):
    """Whether the event holds the shipped group, and no other activity hook."""
    mine = [h for g in groups_of(hooks, event) for h in g.get("hooks") or [] if is_activity(h)]
    return group in groups_of(hooks, event) and len(mine) == len(group["hooks"])


def merged(hooks, shipped):
    out = dict(hooks)
    for event, groups in shipped.items():
        if not wired(hooks, event, groups[0]):
            kept = [dict(g, hooks=[h for h in g.get("hooks") or [] if not is_activity(h)])
                    for g in groups_of(hooks, event)]
            out[event] = [g for g in kept if g["hooks"]] + groups
    return out


def unwired(hooks):
    """The hooks without an activity hook, or a group or an event one leaves empty."""
    out = {}
    for event, groups in hooks.items():
        if any(is_activity(h) for g in groups_of(hooks, event) for h in g.get("hooks") or []):
            groups = [dict(g, hooks=[h for h in g.get("hooks") or [] if not is_activity(h)])
                      for g in groups_of(hooks, event)]
            groups = [g for g in groups if g["hooks"]]
            if not groups:
                continue
        out[event] = groups
    return out


def wire(text, change):
    """settings.json's text with its hooks changed, its other bytes kept."""
    if text is None:
        return json.dumps({"hooks": change({})}, indent=2, ensure_ascii=False) + "\n"
    found, close = members(text)
    data, nl = json.loads(text), newline(text)
    line = text[text.rfind("\n", 0, found[0][1]) + 1:] if found else ""
    unit = re.match(r"[ \t]*", line).group(0) or "  "
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    at = next((m for m in found if m[0] == "hooks"), None)
    if change(hooks) == hooks:
        return text
    value = json.dumps(change(hooks), indent=unit, ensure_ascii=False)
    value = value.replace("\n", nl + unit)
    if at:
        return text[:at[1]] + value + text[at[2]:]
    if found:
        end = found[-1][2]
        return text[:end] + f',{nl}{unit}"hooks": {value}' + text[end:]
    return text[:close] + f'{nl}{unit}"hooks": {value}{nl}' + text[close:]


# ------------------------------------------------------------------------ scripts README

def with_row(text):
    """(new text or None, what happened): a row added, already there, or no file table."""
    nl = newline(text)
    lines = text.split(nl)
    for i, line in enumerate(lines[:-1]):
        head = table_cells(line) if line.lstrip().startswith("|") else []
        if not head or head[0].lower() != "file" or not is_separator_row(
                table_cells(lines[i + 1])):
            continue
        end = i + 2
        while end < len(lines) and lines[end].lstrip().startswith("|"):
            end += 1
        if any("activity.py" in row for row in lines[i + 2:end]):
            return None, "row present"
        cells = ["`activity.py`", WHAT] + [
            next((v for k, v in CELLS.items() if h.lower().startswith(k)), "") for h in head[2:]]
        lines.insert(end, "| " + " | ".join(cells[:len(head)]) + " |")
        return nl.join(lines), "row added"
    return None, "no file table"


def without_row(text):
    nl = newline(text)
    return nl.join(line for line in text.split(nl) if not (
        line.lstrip().startswith("|") and table_cells(line)[0] == "`activity.py`"))


# ----------------------------------------------------------------------------- the proof

def prove(hook, script):
    """Each way the hook starts here, and whether it recorded one line: `none` for a hook with
    `args`, which starts its program directly, else each shell found."""
    runs = ([("none", [hook["command"], *hook["args"]])] if "args" in hook else
            [(s[0], s + [hook["command"]]) for s in SHELLS if shutil.which(s[0])])
    out = []
    for name, argv in runs:
        root = Path(tempfile.mkdtemp(prefix="activity proof "))
        (root / SCRIPT).parent.mkdir(parents=True)
        (root / SCRIPT).write_bytes(script)
        try:
            subprocess.run([a.replace("${CLAUDE_PROJECT_DIR}", str(root)) for a in argv],
                           input=json.dumps({"hook_event_name": "SessionStart",
                                             "session_id": "installer-proof"}),
                           capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.SubprocessError):
            pass
        logs = list((root / "resources" / "logs" / "sessions").glob("*.jsonl"))
        lines = logs[0].read_text(encoding="utf-8").splitlines() if len(logs) == 1 else []
        out.append({"shell": name, "recorded": len(lines) == 1})
        shutil.rmtree(root, ignore_errors=True)   # a timed-out child may still hold the ledger
    return out


def elsewhere(vault):
    """The settings files besides the vault's own that hold an activity hook, which would
    record every event a second time: its `settings.local.json` and the person's own."""
    out = []
    for path in (vault / ".claude" / "settings.local.json", Path.home() / ".claude" / "settings.json"):
        try:
            data = json.loads(read(path).lstrip("﻿"))
        except (OSError, ValueError):
            continue
        hooks = data.get("hooks") if isinstance(data, dict) else None
        if isinstance(hooks, dict) and any(is_activity(h) for e in hooks for g in groups_of(
                hooks, e) for h in g.get("hooks") or []):
            out.append(str(path))
    return out


# ------------------------------------------------------------------------------- drift

def drift(vault, claude, masters, hooks, shipped):
    out = []
    if declared(claude) != claude:
        out.append({"kind": "declaration", "path": "CLAUDE.md"})
    for rel, data in masters.items():
        path = vault / rel
        if not path.is_file() or normalised(path.read_bytes()) != normalised(data):
            out.append({"kind": "file", "path": rel,
                        "state": "differs" if path.is_file() else "missing"})
    for event, groups in shipped.items():
        if not wired(hooks, event, groups[0]):
            mine = [" ".join([str(h.get("command", ""))] + [str(a) for a in h.get("args") or []])
                    for g in groups_of(hooks, event) for h in g.get("hooks") or []
                    if is_activity(h)]
            out.append({"kind": "other-command", "event": event, "commands": mine}
                       if mine else {"kind": "not-wired", "event": event})
    return out + [{"kind": "elsewhere", "path": p} for p in elsewhere(vault)]


def written(vault, writes):
    """Each (path, old text, new text) that differs, written in order: the paths."""
    changed = []
    for rel, old, new in writes:
        if new != old:
            (vault / rel).parent.mkdir(parents=True, exist_ok=True)
            with open(vault / rel, "w", encoding="utf-8", newline="") as fh:
                fh.write(new)
            changed.append(rel)
    return changed


def remove(vault):
    """The install undone, the hooks first. The exit code."""
    writes = []
    for rel, change in ((SETTINGS, lambda text: wire(text, unwired)), ("CLAUDE.md", undeclared),
                        (README, without_row)):
        if (vault / rel).is_file():
            old = read(vault / rel)
            bom = "﻿" if old.startswith("﻿") else ""
            try:
                writes.append((rel, old, bom + change(old[len(bom):])))
            except ValueError:
                emit({"error": f"{rel} is not a JSON object"})
                return 5
    changed = written(vault, writes)
    for rel in [*FILES, CONFIG]:
        if (vault / rel).is_file():
            (vault / rel).unlink()
            changed.append(rel)
    emit({"vault": str(vault), "changed": changed, "elsewhere": elsewhere(vault)}, indent=2)
    return 0


def main(argv=None):
    utf8_stdout()
    ap = argparse.ArgumentParser(description="Install or check the activity module in a vault.")
    ap.add_argument("--vault", required=True)
    ap.add_argument("--clone", default=str(CLONE))
    ap.add_argument("--commit", default="origin/stable")
    ap.add_argument("--platform", choices=("windows", "any"),
                    help="windows: every writer is on Windows, so the hooks start py with no "
                         "shell; any: the shipped command. Default: the form wired. "
                         "Ignored with --remove")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="report drift and write nothing")
    mode.add_argument("--remove", action="store_true", help="take the module out of the vault")
    args = ap.parse_args(argv)
    vault = Path(args.vault).resolve()
    if not vault_root(vault)["root"]:
        emit({"error": f"{vault} is not a vault root"})
        return 3
    if args.remove:
        return remove(vault)
    ref = clone_ref(args.clone, args.commit)
    commit = ref and ref["commit"]
    masters = {rel: clone_read(args.clone, commit, m) for rel, m in FILES.items()} if commit else {}
    raw = clone_read(args.clone, commit, HOOKS) if commit else None
    if not commit or raw is None or None in masters.values():
        emit({"error": f"{args.commit} in {args.clone} cannot be read, or ships no activity module"})
        return 4
    shipped = json.loads(raw.decode("utf-8"))["hooks"]
    claude = read(vault / "CLAUDE.md")
    settings = vault / SETTINGS
    raw_settings = read(settings) if settings.is_file() else None
    bom = "﻿" if raw_settings and raw_settings.startswith("﻿") else ""
    text = raw_settings[len(bom):] if raw_settings is not None else None
    try:
        hooks = json.loads(text).get("hooks", {}) if text is not None else {}
        hooks = hooks if isinstance(hooks, dict) else {}
        members(text) if text is not None else None
    except (ValueError, AttributeError):
        emit({"error": f"{SETTINGS} is not a JSON object"})
        return 5
    platform = args.platform or platform_of(hooks)
    shipped = for_platform(shipped, platform)
    report = {"vault": str(vault), "commit": commit, "platform": platform}
    new_claude = declared(claude)
    if new_claude is None:
        emit(dict(report, error="CLAUDE.md has no **Type:** line or no core import"))
        return 3
    if args.check:
        report["drift"] = drift(vault, claude, masters, hooks, shipped)
        emit(report, indent=2)
        return 1 if report["drift"] else 0

    writes = [("CLAUDE.md", claude, new_claude),
              (SETTINGS, raw_settings, bom + wire(text, lambda hooks: merged(hooks, shipped)))]
    readme = vault / README
    if readme.is_file():
        row, report["readme"] = with_row(read(readme))
        if row is not None:
            writes.append((README, None, row))
    else:
        report["readme"] = "no scripts README"
    changed = written(vault, writes)
    for rel, data in masters.items():
        path = vault / rel
        if not path.is_file() or normalised(path.read_bytes()) != normalised(data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            changed.append(rel)
    report.update(changed=changed, proof=prove(shipped["SessionStart"][0]["hooks"][0],
                                               masters[SCRIPT]),
                  elsewhere=elsewhere(vault))
    emit(report, indent=2)
    return 0 if report["proof"] and all(p["recorded"] for p in report["proof"]) else 1


if __name__ == "__main__":
    sys.exit(main())
