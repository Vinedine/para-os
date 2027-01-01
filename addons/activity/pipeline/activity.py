#!/usr/bin/env python3
"""Append-only record of how a vault actually gets used, kept for its retention.

para-os-integration: activity 2027.01.01

A Claude Code hook. Reads one event as JSON on stdin, writes one JSONL line into
`<vault>/resources/logs/sessions/`, exits 0 no matter what. Run as `python3 activity.py
--install-py`, it writes the `py` the hooks start on a system that has none, such as a Mac.

Three properties are load-bearing and none of them is an optimization:

  Fail open      Every exception is swallowed and the exit code is always 0. A hook
                 runs inside someone else's session, so a ledger that can fail is a
                 ledger that can stop a person working. Losing a line is nothing;
                 breaking a session is the whole product.

  One file per   Several people sync one folder. A single shared append target
  session        across several sync clients does not produce a log, it produces
                 conflict copies. The session id owns the filename.

  Record the     Prompts, tool names and skill names say what someone tried.
  ask, not the   `tool_response` carries file contents and is never written; a Bash
  contents       command keeps its first token and loses the rest, because a command
                 line is exactly where a password gets typed by accident.

Keeping only a command's first token leaves one gap: a script run through Bash writes
files this hook never learns about, so a run that wrote sixty files is recorded as `py`.
`touched_paths` closes it by asking the filesystem what moved while the tool was running,
which stays inside the privacy rule above - a path, never content, and only inside the
vault.

That answer is **inferred, not observed**. The window is the tool's own duration, so on a
synced library a file another person's sync client landed during that window is
indistinguishable from one this call wrote, and a long-running command widens the window.
The field is named `touched` rather than `wrote` for exactly that reason: treat it as
evidence of what changed, not proof of who changed it.

Install and configuration: see README.md in this folder.
"""

import datetime
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

DEFAULTS = {
    "record_prompts": True,
    "prompt_max_chars": 500,
    "record_touched": True,
    "touched_max_files": 40,
    "touched_slack_ms": 2000,
    "record_summary": True,
    "retention_days": 30,
}

# Tools whose input names a file the vault owns. Everything else records its name only:
# an MCP call's arguments can hold anything, and guessing which keys are safe is how a
# ledger quietly starts collecting mail bodies.
PATH_KEYS = ("file_path", "notebook_path", "path")
PATTERN_TOOLS = ("Grep", "Glob")

# Tools whose input names a CAPABILITY rather than content. A skill name is metadata of
# exactly the kind `tool` already is: "Skill" alone says a skill ran, never which, so the
# capabilities nobody reached for could not be found. The value is a name in both cases,
# never a prompt or an argument.
NAME_KEYS = {"Skill": "skill", "Task": "subagent_type", "Agent": "subagent_type"}

# Tools that already name the file they wrote. Scanning these would record the same path
# twice and make one edit look like two.
PATH_NAMING_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")

# Tools that cannot write. Scanning these is not merely wasted work: on a synced library
# something else lands a file every few seconds, so scanning a read is a machine for
# attributing other people's writes to whoever happened to be reading at the time.
READ_ONLY_TOOLS = ("Read", "NotebookRead", "Grep", "Glob", "WebFetch", "WebSearch",
                   "TodoWrite", "AskUserQuestion", "ToolSearch")

# Never walked: build noise, and the sync/VCS metadata that changes constantly for reasons
# nobody reviewing a vault cares about.
SKIP_DIRS = {".git", ".hg", ".svn", "__pycache__", "node_modules", ".obsidian", ".venv",
             "venv", ".pytest_cache", ".mypy_cache"}

# The ledger writes into this folder. Without excluding it the hook reports its own log
# file on every call, forever.
LEDGER_PREFIX = "resources/logs/"
LOCK_WAIT_S = 5          # past this a held lock is ignored, so a hung hook never stops the rest
LOCK_DIR = "paraos-activity"   # under the temp folder: the ledger locks, and nothing else

# Every vault's hooks start `py -3`, the Windows launcher, with no shell. A system with no `py`
# gets this one: Python 3 itself refuses `-3`, so it goes, and python3 runs the rest.
PY_SHIM = """#!/bin/sh
# Written by the para-os activity module (activity.py --install-py): the hooks start py -3.
[ "$1" = "-3" ] && shift
[ -x {python} ] && exec {python} "$@"
exec python3 "$@"
"""


def vault_root(script_path):
    """The vault is derived from the script's own location, never configured.

    Installed at `<vault>/resources/scripts/activity.py`, so the vault is two levels up.
    Nothing machine-specific is baked into a file that syncs to someone else's tenant.
    """
    return Path(script_path).resolve().parents[2]


def read_object(path):
    """One config file's JSON object: empty where there is no file, None where the file
    holds anything else."""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    except Exception:
        return None
    return loaded if isinstance(loaded, dict) else None


def typed(loaded):
    """The settings that match their default's type.

    Type-checked rather than trusted, because a value reaches arithmetic before the line is
    written: `"touched_slack_ms": "2s"` would raise, the catch-all in __main__ would swallow
    it, and the whole ledger would stop being written with nothing to show why. A wrong type
    falls back to the default instead - this hook fails open, including on its own config.
    """
    return {k: v for k, v in loaded.items() if k in DEFAULTS and type(v) is type(DEFAULTS[k])}


def load_config(script_path):
    """The defaults, then the vault's config beside the script, then the person's own
    `activity.json` in PARAOS_HOME, which can only switch prompts off: the stricter wins.
    A `retention_days` that cannot be read keeps every day, so a typing error deletes none."""
    cfg = dict(DEFAULTS)
    vault = read_object(Path(script_path).resolve().with_name("activity.config.json"))
    cfg.update(typed(vault or {}))
    if vault is None or type(vault.get("retention_days", 0)) is not int:
        cfg["retention_days"] = 0
    home = Path(os.environ.get("PARAOS_HOME") or Path.home() / ".paraos")
    if typed(read_object(home / "activity.json") or {}).get("record_prompts") is False:
        cfg["record_prompts"] = False
    return cfg


def user_slug(env):
    """A filename-safe writer id. Identity here is 'which teammate', not an account."""
    raw = env.get("USERNAME") or env.get("USER") or "unknown"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-").lower()
    return slug or "unknown"


def on_another_computer(path, root):
    """Whether a path names a network share the vault is not on. Resolving one on Windows signs
    in to the computer it names, so it is recorded as it stands."""
    return re.match(r"[\\/]{2}", str(path)) is not None and re.match(r"[\\/]{2}", str(root)) is None


def relative_to_vault(value, root):
    """Absolute paths carry a machine's user folder and say nothing useful. Trim them."""
    if on_another_computer(value, root):
        return str(value)
    try:
        return Path(value).resolve().relative_to(root).as_posix()
    except Exception:
        return str(value)


def redact_tool_input(tool_name, tool_input, root):
    """What the tool was pointed at, or nothing. Never what it returned."""
    if not isinstance(tool_input, dict) or not tool_name:
        return None
    named = NAME_KEYS.get(tool_name)
    if named and isinstance(tool_input.get(named), str):
        return tool_input[named][:60]
    # Checked before PATH_KEYS: Grep/Glob take an optional `path` alongside their `pattern`
    # (scoping a search to a folder), and the pattern - what was searched for - is the signal
    # worth keeping, not the folder it was scoped to.
    if tool_name in PATTERN_TOOLS and isinstance(tool_input.get("pattern"), str):
        return _ADDRESS.sub("[redacted: address]", tool_input["pattern"])[:120]
    for key in PATH_KEYS:
        if isinstance(tool_input.get(key), str):
            return relative_to_vault(tool_input[key], root)
    if tool_name in ("Bash", "PowerShell") and isinstance(tool_input.get("command"), str):
        # First token only. The rest of a command line is where a secret gets pasted.
        return command_name(tool_input["command"])
    return None


# A leading `NAME=value` sets the command's environment: `OPENAI_API_KEY=sk-... python run.py`.
# The value may be quoted and hold spaces, so this matches it whole rather than splitting.
_ASSIGNMENT = re.compile(r"""\s*[A-Za-z_][A-Za-z0-9_]*=(?:'[^']*'|"(?:\\.|[^"\\])*"|[^\s'"])*(?=\s|$)""")
# A leading `cd <path> &&`, `pushd <path> ;` or `export NAME=value;` only sets the scene for the
# command that follows, and recorded as `cd` it hides which script a session ran.
_WORD = r"""(?:'[^']*'|"(?:\\.|[^"\\])*"|[^\s;&'"])+"""
_PREFIX = re.compile(rf"""\s*(?:(?:cd|pushd)\s+{_WORD}|export(?:\s+[A-Za-z_][A-Za-z0-9_]*={_WORD}?)+)\s*(?:&&|;)""")


def command_name(command):
    """The command a Bash line runs, past any leading environment assignments and `cd`,
    `pushd` or `export` prefixes, or None. A line that is only assignments - or one whose
    quoting defeats the match - records nothing: its first token would be `NAME=` plus a value."""
    pos = 0
    while True:
        m = _ASSIGNMENT.match(command, pos) or _PREFIX.match(command, pos)
        if not m:
            break
        pos = m.end()
    tokens = command[pos:].split()
    if not tokens or "=" in tokens[0]:
        return None
    return tokens[0]


def wants_touch_scan(event_name, tool_name):
    """Whether this event earns a filesystem scan.

    Only completed tool calls, and only tools that neither name their own path nor are
    incapable of writing. A prompt or a session boundary wrote nothing by itself. A failed
    call still counts: a script can write half its output and then exit non-zero, and those
    files are real.
    """
    if not isinstance(event_name, str) or not event_name.startswith("PostToolUse"):
        return False
    if not tool_name:
        return False
    return tool_name not in PATH_NAMING_TOOLS and tool_name not in READ_ONLY_TOOLS and tool_name not in NAME_KEYS


def touched_paths(root, since_epoch, limit):
    """Vault files whose mtime moved at or after `since_epoch`, and how many there were.

    Returns `(paths, total)` - the list capped at `limit`, the count uncapped. One script
    run can write dozens of files, so the cap keeps a single ledger line from becoming a
    page while the count keeps the fact that it happened.

    Fails open like everything else here: a locked file, a vanished directory or a sync
    client holding a handle yields fewer paths, never an exception.

    Walked with `os.scandir` rather than `os.walk` + `os.stat`. Both enumerate the same
    directories, but a `DirEntry` carries the mtime the enumeration already returned, while
    `os.stat(path)` opens the file again - one extra syscall per file, on every scanned tool
    call, on a tree the size of the whole vault. Everything in the loop is measured against
    that: the walk runs on a hot path, so no path here is turned into a `Path`.
    """
    found = []
    try:
        base = str(root)
        cut = len(base) + 1                      # strip "<root>/" without a Path round-trip
        ledger = os.path.join(base, *LEDGER_PREFIX.strip("/").split("/"))
        stack = [base]
        while stack:
            try:
                with os.scandir(stack.pop()) as it:
                    entries = list(it)
            except OSError:       # vanished or locked mid-walk: skip it, keep the rest
                continue
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        # The ledger is skipped at descent, not filtered after. It is the one
                        # folder in the vault this hook grows, so walking it would cost more
                        # with every session it keeps.
                        if entry.name not in SKIP_DIRS and entry.path != ledger:
                            stack.append(entry.path)
                        continue
                    if entry.name.startswith("~$"):   # Word/Excel lock file, not an edit
                        continue
                    if entry.stat().st_mtime < since_epoch:
                        continue
                except OSError:
                    continue
                found.append(entry.path[cut:].replace("\\", "/"))
    except Exception:
        return [], 0
    found.sort()
    return found[:limit], len(found)


PROMPT_EVENTS = ("UserPromptSubmit", "UserPromptExpansion")


def read_session_records(path):
    """Every parseable line of one session's own ledger file, oldest first.

    A truncated final line is normal, not an error: the hook fails open, so a session
    ending mid-write leaves half a line behind. Skip it and keep the rest.
    """
    records = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict):
                    records.append(record)
    except OSError:
        return []
    return records


def summarise_session(records, now_iso):
    """What the session actually did, counted from its own lines.

    This exists because `reason` cannot answer it. That field is the harness's - its
    documented values are clear, resume, logout, prompt_input_exit and other - and a
    client is free to report `other` for every ending, and one does. Nothing in this script
    makes that field vary, so the ledger states the facts it does own instead.

    `prompts` is counted per `prompt_id`, not per event: a slash command fires both a
    `UserPromptExpansion` and a `UserPromptSubmit` under one id, and counting the pair
    would double every skill invocation in the vault.
    """
    prompts = tools = writes = failures = denials = 0
    seen_prompts = set()
    last_prompt_at = len(records)

    for index, record in enumerate(records):
        event = record.get("event") or ""
        if event in PROMPT_EVENTS:
            last_prompt_at = index
            prompt_id = record.get("prompt_id")
            if prompt_id is None:
                prompts += 1
            elif prompt_id not in seen_prompts:
                seen_prompts.add(prompt_id)
                prompts += 1
        elif event.startswith("PostToolUse"):
            tools += 1
            if event == "PostToolUseFailure":
                failures += 1
            # `touched` counts as a write: work a script did is still work, and it is the
            # only trace of it. Without this the script blind spot reappears one level up.
            # A path-naming tool counts only when it SUCCEEDED - a failed Write changed no
            # file, and counting it hides the session where every write failed behind a
            # non-zero count, which is exactly the friction `writes: 0` exists to surface.
            # `touched` needs no such guard: a script can write half its output and then
            # exit non-zero, and those files are on disk either way.
            if record.get("touched") or (event == "PostToolUse"
                                         and record.get("tool") in PATH_NAMING_TOOLS):
                writes += 1
        elif event == "PermissionDenied":
            denials += 1

    summary = {
        "prompts": prompts,
        "tools": tools,
        "writes": writes,
        "failures": failures,
        "denials": denials,
        # Tool calls after the final prompt. Zero on a session whose last request produced
        # no tool call at all - which is a fact, not a verdict: a question answered in prose
        # looks the same here as one abandoned.
        "last_prompt_tools": sum(
            1 for r in records[last_prompt_at + 1:]
            if (r.get("event") or "").startswith("PostToolUse")),
    }
    try:
        started = datetime.datetime.fromisoformat(records[0]["at"])
        summary["duration_s"] = int(
            (datetime.datetime.fromisoformat(now_iso) - started).total_seconds())
    except (KeyError, IndexError, ValueError, TypeError):
        pass
    return summary


# An absolute path in a prompt: quoted whole, or unquoted until a space that no later word
# with a separator follows, so a user folder named `Sam Doe` stays inside the path. A POSIX
# root needs two segments, or `/para-new` would read as one.
_ROOTED = r"""(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|/[^\s/\\"']+/)"""
_RUN = r"""(?:\\ |[^\s"'])*"""
_PROMPT_PATH = re.compile(
    rf"""(["']){_ROOTED}.*?\1"""
    rf"""|(?<![\w.:/\\~-]){_ROOTED}{_RUN}(?:\s+(?!{_ROOTED})[^\s"'\\/]*[\\/]{_RUN})*""")


def inside_vault(path, root):
    """Whether a path typed in a prompt is in the vault. One this machine does not read as
    absolute, such as a Windows path typed on a Mac, is not."""
    p = Path(os.path.expanduser(path))
    if on_another_computer(p, root):
        return False
    try:
        return p.is_absolute() and p.resolve().is_relative_to(root)
    except Exception:
        return False


def redact_paths(prompt, root, limit):
    """The prompt with a path outside the vault made `<outside the vault>`, then cut to `limit`
    characters, so long attached paths never crowd out the words: that a file was attached is
    the signal, and its path can carry a person's name. A path starting past the cut is never
    resolved."""
    out, kept, at = [], 0, 0
    for m in _PROMPT_PATH.finditer(prompt):
        kept += m.start() - at
        if kept >= limit:
            break
        piece = m.group(0) if inside_vault(m.group(0).strip("\"'"), root) else "<outside the vault>"
        out += [prompt[at:m.start()], piece]
        kept += len(piece)
        at = m.end()
    return ("".join(out) + prompt[at:])[:limit]


_QUERY = re.compile(r"""(\b[A-Za-z][A-Za-z0-9+.-]*://[^\s?"'<>]*)\?[^\s"'<>]+""")
_PREFIXED_KEY = re.compile(r"\b(?:sk-|shpat_|xox[a-z]-|ghp_|github_pat_|AKIA)[A-Za-z0-9_-]{16,}")
_KEY_RUN = re.compile(r"[A-Za-z0-9+/=_-]{32,}")
_LETTER_BESIDE_DIGIT = re.compile(r"[A-Za-z]\d|\d[A-Za-z]")
# A dot may be escaped, as in a Grep pattern.
_ADDRESS = re.compile(
    r"(?<![\w.%+\\-])[\w.%+\\-]+@[A-Za-z0-9-]+(?:\\?\.[A-Za-z0-9-]+)*\\?\.[A-Za-z]{2,}")
# The desktop app opens a voice request with a notice of several hundred characters.
_LEADING_REMINDER = re.compile(r"\A(?:\s*<system-reminder>.*?</system-reminder>)+\s*", re.S)


def mask_tokens(text):
    text = _ADDRESS.sub("[redacted: address]", text)
    text = _PREFIXED_KEY.sub("[redacted: token]", text)
    return _KEY_RUN.sub(lambda m: "[redacted: token]" if _LETTER_BESIDE_DIGIT.search(m.group(0))
                        else m.group(0), text)


def mask_secrets(prompt):
    """The prompt with a URL's query string made `[redacted: query]`, a mail address
    `[redacted: address]`, and a key with a known prefix or a run of 32 or more key characters
    with a letter beside a digit `[redacted: token]`, so a dated slug stays. A path is left
    whole for `redact_paths`. A password typed as plain words is not caught."""
    prompt = _QUERY.sub(r"\1[redacted: query]", prompt)
    out, at = [], 0
    for m in _PROMPT_PATH.finditer(prompt):
        out += [mask_tokens(prompt[at:m.start()]), m.group(0)]
        at = m.end()
    return "".join(out) + mask_tokens(prompt[at:])


def keep_prompt(prompt, cfg, root):
    """The prompt truncated, or - when prompts are off - only the slash command in it.

    A leading `/para-triage` is a capability invocation, not something someone said. It is
    also the only place that invocation appears: a slash command is expanded, never issued
    as a tool call, so dropping it with the prose would leave `record_prompts: false`
    unable to answer the question the ledger exists for.
    """
    if not isinstance(prompt, str):
        return None
    prompt = _LEADING_REMINDER.sub("", prompt)
    if cfg["record_prompts"]:
        return redact_paths(mask_secrets(prompt), root, cfg["prompt_max_chars"])
    m = re.match(r"\s*(/[A-Za-z0-9:._-]+)", prompt)
    return m.group(1) if m else None


def build_record(event, root, cfg, now_iso):
    tool_name = event.get("tool_name")
    prompt = keep_prompt(event.get("prompt"), cfg, root)

    record = {
        "at": now_iso,
        "event": event.get("hook_event_name"),
        "session": event.get("session_id"),
        "prompt_id": event.get("prompt_id"),
        "prompt": prompt,
        "tool": tool_name,
        "target": redact_tool_input(tool_name, event.get("tool_input"), root),
        "duration_ms": event.get("duration_ms"),
        "mode": event.get("permission_mode"),
        "source": event.get("source"),
        "reason": event.get("reason"),
        "model": event.get("model"),
    }
    return {k: v for k, v in record.items() if v is not None}


def log_path(root, user, session, today):
    session_tag = (session or "nosession")[:8]
    name = "{}-{}-{}.jsonl".format(today, user, session_tag)
    return root / "resources" / "logs" / "sessions" / name


_DAY_FILE = re.compile(r"(\d{8})-.+\.jsonl")


def prune(folder, now, days):
    """Delete the ledger's day files older than `days` days; 0 keeps them all.

    Only a file directly in `folder` whose name opens on a real date, as `log_path` writes
    it, is deleted. One that cannot be deleted stays for the next session start.
    """
    if days <= 0:
        return
    try:
        cutoff = (now - datetime.timedelta(days=days)).date()
        with os.scandir(folder) as it:
            entries = list(it)
    except (OSError, OverflowError):   # a retention longer than the calendar keeps them all
        return
    for entry in entries:
        m = _DAY_FILE.fullmatch(entry.name)
        try:
            if (m and datetime.datetime.strptime(m.group(1), "%Y%m%d").date() < cutoff
                    and entry.is_file(follow_symlinks=False)):
                os.unlink(entry.path)
        except (OSError, ValueError):
            continue


def append_line(path, line):
    """Append one whole line. The hooks of parallel tool calls append to one file at once, and
    neither Windows' append nor a synced drive's filesystem keeps that whole: lines land on
    each other and others vanish. A ledger file is written from one machine only, its name
    holding the person and the session, so a lock in this machine's temp folder lets one hook
    append at a time. One held past LOCK_WAIT_S is ignored and the line appended anyway, and so
    is one that cannot be made at all: an unlocked line beats a lost one."""
    try:
        lock = os.open(lock_path(path), os.O_RDWR | os.O_CREAT, 0o666)
    except OSError:
        lock = None
    try:
        held = lock is not None and take_lock(lock)
        try:
            with open(path, "ab") as fh:
                fh.write(line.encode("utf-8", "replace"))   # half an emoji costs only itself
        finally:
            if held:
                release_lock(lock)
    finally:
        if lock is not None:
            os.close(lock)


def lock_dir():
    """This machine's folder of ledger locks, in its temp folder."""
    return os.path.join(tempfile.gettempdir(), LOCK_DIR)


def lock_path(path):
    """This machine's lock file for one ledger file, its folder made if need be."""
    key = hashlib.sha1(os.path.normcase(os.path.abspath(path)).encode("utf-8")).hexdigest()[:16]
    os.makedirs(lock_dir(), exist_ok=True)
    return os.path.join(lock_dir(), f"{key}.lock")


def take_lock(fd):
    """Whether the lock on `fd` was taken within LOCK_WAIT_S."""
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            if os.name == "nt":
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.005)


def release_lock(fd):
    if os.name == "nt":
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


def prune_locks(now_s):
    """Delete this machine's lock files untouched for two days: one is made per ledger file."""
    try:
        entries = list(os.scandir(lock_dir()))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.name.endswith(".lock") and now_s - entry.stat().st_mtime > 2 * 86400:
                os.unlink(entry.path)
        except OSError:   # held by a running hook, or already gone
            continue


def install_py(home, path_env, python, windows=os.name == "nt"):
    """`<home>/.local/bin/py` where `path_env` finds no `py`, so the hooks start here too.
    Windows, where `py` is the launcher, and a file already at that path are left alone; a
    `py` found must take the hooks' `-3`. Returns the report and the exit code: 1 where no
    `py` can start a hook."""
    found = shutil.which("py", path=path_env)
    if found:
        try:
            works = subprocess.run([found, "-3", "-c", "pass"], stdin=subprocess.DEVNULL,
                                   capture_output=True, timeout=60).returncode == 0
        except (OSError, subprocess.SubprocessError):
            works = False
        return {"py": found, "written": False, "works": works}, 0 if works else 1
    if windows:
        return {"py": None, "written": False}, 1
    target = Path(home) / ".local" / "bin" / "py"
    report = {"py": str(target), "written": not target.exists()}
    try:
        if report["written"]:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(PY_SHIM.format(python=shlex.quote(python)).encode("utf-8"))
            target.chmod(0o755)
    except OSError as err:
        return {"py": None, "written": False, "error": str(err)}, 1
    dirs = {os.path.normpath(os.path.expanduser(d))
            for d in (path_env or "").split(os.pathsep) if d}
    report["on_path"] = os.path.normpath(str(target.parent)) in dirs
    return report, 0 if report["on_path"] else 1


_HOME_FOLDER = re.compile(r"^(?:[A-Za-z]:)?/(?:Users|home)/[^/]+(?=/)", re.I)


def interpreter(executable, version):
    """The Python running the hooks on this machine, a home folder written `~`: the one line
    that shows a writer whose hooks start a different Python from everyone else's."""
    exe = _HOME_FOLDER.sub("~", Path(executable).as_posix()) if executable else "?"
    return f"{version} {exe}"


def main():
    if sys.stdin.isatty():   # no piped event, e.g. someone running this by hand - nothing to log
        return
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")   # never the system's code page
    event = json.loads(raw) if raw.strip() else {}
    if not isinstance(event, dict):
        return

    root = vault_root(__file__)
    cfg = load_config(__file__)
    now = datetime.datetime.now()
    record = build_record(event, root, cfg, now.isoformat(timespec="seconds"))
    if not record.get("event"):
        return

    if cfg["record_touched"] and wants_touch_scan(
            record.get("event"), record.get("tool")):
        # The window is the tool's own run, widened by a slack that covers this hook's
        # own start-up: the file was written before the hook was even launched.
        duration_s = (event.get("duration_ms") or 0) / 1000.0
        slack_s = cfg["touched_slack_ms"] / 1000.0
        paths, total = touched_paths(
            root, time.time() - duration_s - slack_s, cfg["touched_max_files"])
        if paths:
            record["touched"] = paths
            if total > len(paths):
                record["touched_total"] = total

    path = log_path(root, user_slug(os.environ), event.get("session_id"), now.strftime("%Y%m%d"))
    path.parent.mkdir(parents=True, exist_ok=True)

    # Read before appending, so the summary describes the session rather than including
    # the line announcing its end. A session running past midnight writes to two files and
    # this summarises today's; that is a rounding error next to having no answer at all.
    if record["event"] == "SessionEnd" and cfg["record_summary"]:
        record["summary"] = summarise_session(read_session_records(path), record["at"])
    if record["event"] == "SessionStart":
        record["python"] = interpreter(sys.executable, platform.python_version())
    append_line(path, json.dumps(record, ensure_ascii=False) + "\n")
    if record["event"] == "SessionStart":
        prune(path.parent, now, cfg["retention_days"])
        prune_locks(time.time())


if __name__ == "__main__":
    if sys.argv[1:] == ["--install-py"]:
        report, code = install_py(Path.home(), os.environ.get("PATH"),
                                  shutil.which("python3") or sys.executable)
        print(json.dumps(report))
        sys.exit(code)
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
