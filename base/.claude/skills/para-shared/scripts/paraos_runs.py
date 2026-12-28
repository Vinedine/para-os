#!/usr/bin/env python3
"""Scheduled runs: what each one is, how its last run went, and the lock that keeps runs apart.

    py -3 paraos_runs.py status [--task <id>] [--app-tasks <file>]
    py -3 paraos_runs.py check [--app-tasks <file>] [--tasks-dir <folder>]
    py -3 paraos_runs.py lock acquire --run <name> | release | status [--holder <id>]

The task registry, `$PARAOS_HOME/tasks.json`, is a JSON list with one entry per scheduled
task: `id` (its folder's name under the tasks folder), `title`, `cron` (the schedule as the app
runs it), `skill` (the skill it invokes, null for a prompt of its own), `vaults` (the vault
registry names it reads or writes, or `"*"` for every one), and `sources`, each outside source
it reads that no vault's `## Triage sources` or `## Agenda sources` declares, as
`{"name": <source>, "via": [<connection>, ...]}`. A connection is `mcp:<server>`, `browser`,
`script:<path>` or `cli:<tool>`. A missing registry is an empty one.

How a run went is the app's to say, never a log of our own. `--app-tasks` names the app's task
list saved as JSON: a list, or `{"tasks": [...]}`, of the scheduled-tasks tool's objects, each
holding `taskId`, `cronExpression`, `enabled` and, where the caller added it, `runs`, what
`list_task_runs` answered for it, newest first (`id` and `cron` also read).

`status` prints `tasks`, every registry entry (or the one `--task` names) with `enabled` and
`last`, its newest run in the app's list: `start`, `end` (its last activity), `summary` (its
error, else its summary, on one line) and `status`, `ok`, `failed` or `running` for the app's
`succeeded`, `failed` and `running`, `ok` too for a `stopped` run that is archived with a
summary and no error (one that archived its own session), and `partial` for any other word
the app uses. Both are
null where the app's list was not given or does not hold the task.

`check` compares the registry with the task folders on disk (each holding a `SKILL.md`, under
`--tasks-dir`, default `$CLAUDE_CONFIG_DIR/scheduled-tasks` or `~/.claude/scheduled-tasks`)
and, given `--app-tasks`, with the app's own list. It prints `registry` (the path), `exists`,
`app_compared` and `findings`, each with `task`, `kind`, `detail` and `fix`:

    invalid           an entry with no string `id`, a repeated id, `vaults` that is neither
                      a list nor "*", a vault the vault registry does not list, a source with
                      no `name`, or a connection of no known kind; or a registry that does not
                      parse (`task` null)
    unregistered      a task the app runs, or with no app list a task folder, that no entry names
    not_scheduled     an entry the app's list does not hold
    no_folder         with no app list, an entry with no task folder
    schedule_differs  an entry whose `cron` is not the app's
    stale_folder      a task folder that neither the app's list nor the registry holds

`lock` keeps one writer at a time across the vaults: a run takes `$PARAOS_HOME/run.lock` before
its first write and gives it back when it ends, so a hand-run triage, a scheduled ingest and a
catch-up burst never move the same note. The holder is `--holder`, else `$CLAUDE_CODE_SESSION_ID`,
which every shell call of one session shares. `acquire` prints `acquired` and the `lock`, with
`took_over` naming a stale lock it replaced; while another holder's lock is live it prints
`held_by` and exits 3. A lock untouched for an hour is stale; each `acquire` by its holder, and
each write a script makes under it, touches it. `release` removes the holder's own lock and
exits 3 on another's. `status` prints the lock and whether it is `live`. `held_for` is how a
script holds it for one call: `stage.py` and `auto_execute.py` write under it, refuse while
another holder's lock is live, and give back only a lock they took themselves.

Exit codes: 0 answered; 2 an argument is wrong, `--app-tasks` cannot be read, or no holder is
known; 3 the lock is another run's.
"""

import argparse
import json
import os
import sys
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paraos_vault import emit, paraos_home_dir, registry, utf8_stdout  # noqa: E402

CONNECTION_KINDS = ("mcp:", "script:", "cli:")
APP_STATUS = {"succeeded": "ok", "failed": "failed", "running": "running"}


# ------------------------------------------------------------------ the registry

def tasks_file(paraos_home=None):
    return paraos_home_dir(paraos_home) / "tasks.json"


def load_tasks(paraos_home=None):
    """`(entries, error)`: the registry's list as written, `[]` where the file is missing, and
    the reason it cannot be used where it does not parse or is not a list."""
    path = tasks_file(paraos_home)
    if not path.is_file():
        return [], None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        return [], f"{path} does not parse: {err}"
    if not isinstance(data, list):
        return [], f"{path} is not a JSON list"
    return data, None


def task_ids(entries):
    return [e["id"] for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)]


def known_connection(via):
    return isinstance(via, str) and (via == "browser" or any(
        via.startswith(kind) and len(via) > len(kind) for kind in CONNECTION_KINDS))


def entry_problems(entry, vault_names):
    """Why one registry entry cannot be read as declared, one string per problem."""
    if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"]:
        return ["has no string `id`"]
    out = []
    vaults = entry.get("vaults", [])
    if vaults != "*":
        if not isinstance(vaults, list):
            out.append("`vaults` is neither a list nor \"*\"")
        else:
            out += [f"names vault {v!r}, which the vault registry does not list"
                    for v in vaults if v not in vault_names]
    sources = entry.get("sources", [])
    for source in sources if isinstance(sources, list) else [None]:
        if not isinstance(source, dict) or not source.get("name"):
            out.append("has a source with no `name`")
            continue
        via = source.get("via", [])
        out += [f"reaches {source['name']!r} through {v!r}, no known connection"
                for v in (via if isinstance(via, list) else [via]) if not known_connection(v)]
    return out


# ------------------------------------------------------------------ the app's runs

def parse_time(text):
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def app_tasks(path):
    """The app's task list from a file: every object naming its task. Raises ValueError where
    the file holds no list."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("tasks")
    if not isinstance(data, list):
        raise ValueError('not a list of tasks, nor {"tasks": [...]}')
    return [t for t in data if isinstance(t, dict) and isinstance(t.get("taskId") or t.get("id"), str)]


def app_list(path):
    """The app's task list from a file: `{id: cron}`."""
    return {t.get("taskId") or t.get("id"): t.get("cronExpression", t.get("cron"))
            for t in app_tasks(path)}


def last_run(task):
    """A task's newest run in the app's list, as `status` prints it, or None."""
    runs = task.get("runs")
    run = runs[0] if isinstance(runs, list) and runs and isinstance(runs[0], dict) else None
    if run is None:
        return None
    archived_itself = (run.get("status") == "stopped" and run.get("archived") is True
                       and run.get("summary") and not run.get("error"))
    return {"start": run.get("started_at"), "end": run.get("last_activity_at") or run.get("started_at"),
            "status": "ok" if archived_itself else APP_STATUS.get(run.get("status"), "partial"),
            "summary": " ".join(str(run.get("error") or run.get("summary") or "").split())}


def app_runs(tasks):
    """`{id: {"enabled", "last"}}` for each task of the app's list."""
    return {t.get("taskId") or t.get("id"): {"enabled": t.get("enabled"), "last": last_run(t)}
            for t in tasks}


def status(task=None, paraos_home=None, app=None):
    """Every registry entry, or the one `task` names, with how the app (`app_runs`) last ran it."""
    entries, error = load_tasks(paraos_home)
    rows = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if task and entry["id"] != task:
            continue
        seen = (app or {}).get(entry["id"]) or {}
        rows.append(dict(entry, enabled=seen.get("enabled"), last=seen.get("last")))
    return {"registry": str(tasks_file(paraos_home)), "error": error,
            "app_compared": app is not None, "tasks": rows}


# ------------------------------------------------------------------ drift

def default_tasks_dir():
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    return Path(config or (Path.home() / ".claude")) / "scheduled-tasks"


def task_folders(tasks_dir):
    folder = Path(tasks_dir)
    if not folder.is_dir():
        return set()
    return {p.name for p in folder.iterdir() if (p / "SKILL.md").is_file()}


def finding(task, kind, detail, fix):
    return {"task": task, "kind": kind, "detail": detail, "fix": fix}


def check(paraos_home=None, app=None, tasks_dir=None):
    """The registry against the task folders and, where `app` (`{id: cron}`) is given, the
    app's own list."""
    entries, error = load_tasks(paraos_home)
    path = tasks_file(paraos_home)
    folders = task_folders(tasks_dir or default_tasks_dir())
    vault_names = {v.get("name") for v in registry(paraos_home) if isinstance(v, dict)}
    out = []
    if error:
        out.append(finding(None, "invalid", error, "fix the file so it parses as a JSON list"))
    seen = set()
    for number, entry in enumerate(entries, start=1):
        problems = entry_problems(entry, vault_names)
        tid = entry.get("id") if isinstance(entry, dict) else None
        if isinstance(tid, str) and tid in seen:
            problems.append("repeats an id an earlier entry holds")
        seen.add(tid)
        for problem in problems:
            out.append(finding(tid if isinstance(tid, str) else None, "invalid",
                               f"entry {number} {problem}", f"correct entry {number} in {path}"))
    registered = {e["id"]: e for e in entries
                  if isinstance(e, dict) and isinstance(e.get("id"), str)}
    running = set(app) if app is not None else folders
    for tid in sorted(running - set(registered)):
        out.append(finding(tid, "unregistered",
                           f"{tid} is scheduled but {path.name} does not list it",
                           f"add an entry for {tid} to {path}"))
    for tid, entry in registered.items():
        if app is None:
            if tid not in folders:
                out.append(finding(tid, "no_folder", f"{tid} has no task folder",
                                   f"recreate the task, or delete its entry from {path}"))
        elif tid not in app:
            out.append(finding(tid, "not_scheduled", f"the app does not run {tid}",
                               f"recreate the task, or delete its entry from {path}"))
        elif (app[tid] or None) != (entry.get("cron") or None):
            out.append(finding(tid, "schedule_differs",
                               f"{tid} runs on {app[tid]!r}, {path.name} says "
                               f"{entry.get('cron')!r}",
                               f"copy the app's schedule into {path}"))
    if app is not None:
        for tid in sorted(folders - set(app) - set(registered)):
            out.append(finding(tid, "stale_folder",
                               f"the task folder {tid} is neither run nor registered",
                               "recreate the task, or remove its folder after reading it"))
    return {"registry": str(path), "exists": path.is_file(), "app_compared": app is not None,
            "findings": out}


# ------------------------------------------------------------------ the run lock

LOCK_FILE = "run.lock"
LOCK_STALE_SECONDS = 3600


def lock_path(paraos_home=None):
    return paraos_home_dir(paraos_home) / LOCK_FILE


def holder_id(explicit=None):
    return explicit or os.environ.get("CLAUDE_CODE_SESSION_ID") or None


def read_lock(paraos_home=None):
    try:
        lock = json.loads(lock_path(paraos_home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return lock if isinstance(lock, dict) else None


def lock_live(lock, now=None):
    now = now if now is not None else datetime.now(timezone.utc).timestamp()
    return bool(lock) and now - float(lock.get("touched") or 0) < LOCK_STALE_SECONDS


def _write_lock(paraos_home, lock, create):
    path = lock_path(paraos_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(lock, indent=1).encode("utf-8")
    if create:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        return
    tmp = path.with_name(f"{LOCK_FILE}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def acquire(run, holder, paraos_home=None, now=None):
    """Take the lock for `holder`, or say who holds it."""
    now = now if now is not None else datetime.now(timezone.utc).timestamp()
    stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
    for _ in range(2):
        held = read_lock(paraos_home)
        if held and held.get("holder") != holder and lock_live(held, now):
            return {"acquired": False, "held_by": held}
        lock = {"holder": holder, "run": run, "since": stamp, "touched": now}
        if held and held.get("holder") == holder:
            lock.update(run=held.get("run") or run, since=held.get("since") or stamp)
        try:
            _write_lock(paraos_home, lock, create=held is None)
        except FileExistsError:
            continue
        took_over = held if held and held.get("holder") != holder else None
        return {"acquired": True, "lock": lock, "took_over": took_over}
    return {"acquired": False, "held_by": read_lock(paraos_home)}


def release(holder, paraos_home=None):
    held = read_lock(paraos_home)
    if not held:
        return {"released": False, "lock": None}
    if held.get("holder") != holder:
        return {"released": False, "held_by": held}
    lock_path(paraos_home).unlink()
    return {"released": True, "lock": held}


class LockHeld(Exception):
    """Another holder's live lock: the message names its run and since when."""


def held_message(held):
    return (f"another run holds the run lock ({held.get('run')}, since {held.get('since')}): "
            "nothing written. Try again when it ends")


@contextmanager
def held_for(run, paraos_home=None, holder=None):
    """Hold the lock for one script call: LockHeld under another holder's live lock, else take
    or touch it, and give it back afterwards only if this call took it."""
    holder = holder_id(holder) or f"process-{os.getpid()}"
    before = read_lock(paraos_home)
    got = acquire(run, holder, paraos_home)
    if not got["acquired"]:
        raise LockHeld(held_message(got["held_by"] or {}))
    try:
        yield got["lock"]
    finally:
        if not (before and before.get("holder") == holder):
            release(holder, paraos_home)


# ------------------------------------------------------------------ command line

def main(argv=None):
    ap = argparse.ArgumentParser(description="Scheduled runs: the registry and the app's runs.")
    ap.add_argument("--paraos-home", help="override for $PARAOS_HOME (default: ~/.paraos)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("status")
    st.add_argument("--task")
    st.add_argument("--app-tasks")
    ck = sub.add_parser("check")
    ck.add_argument("--app-tasks")
    ck.add_argument("--tasks-dir")
    lk = sub.add_parser("lock")
    lk.add_argument("action", choices=("acquire", "release", "status"))
    lk.add_argument("--run", help="what the run is, for whoever finds the lock held")
    lk.add_argument("--holder", help="who holds it (default: $CLAUDE_CODE_SESSION_ID)")
    args = ap.parse_args(argv)
    utf8_stdout()

    if args.cmd == "lock":
        if args.action == "status":
            held = read_lock(args.paraos_home)
            emit({"lock": held, "live": lock_live(held)})
            return 0
        holder = holder_id(args.holder)
        if not holder:
            print("paraos_runs: no holder: pass --holder, or run inside one Claude Code session",
                  file=sys.stderr)
            return 2
        if args.action == "acquire":
            if not args.run:
                ap.error("lock acquire needs --run")
            result = acquire(args.run, holder, args.paraos_home)
            emit(result)
            return 0 if result["acquired"] else 3
        result = release(holder, args.paraos_home)
        emit(result)
        return 3 if result.get("held_by") else 0

    app = None
    if args.app_tasks:
        try:
            app = app_runs(app_tasks(args.app_tasks)) if args.cmd == "status" else app_list(args.app_tasks)
        except (OSError, ValueError) as err:
            print(f"paraos_runs: --app-tasks {args.app_tasks}: {err}", file=sys.stderr)
            return 2
    if args.cmd == "status":
        result = status(args.task, args.paraos_home, app)
    else:
        result = check(args.paraos_home, app, args.tasks_dir)
    emit(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
