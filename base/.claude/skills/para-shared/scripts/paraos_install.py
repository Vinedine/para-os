#!/usr/bin/env python3
"""Whether the kit works on this computer, read only: nothing is written and nothing repaired.

    python3 paraos_install.py [--cwd <folder>] [--home <folder>]
    py -3 paraos_install.py

Run after a setup or an upgrade, and when asked whether the knowledge base works here. Prints
one JSON document and exits 0 whenever it could look:

    {"ok": true|false, "checks": [{"check", "ok", "detail", "fix"}, ...]}

`ok` on a check is true, false, or null where this script cannot see the answer (an undo that
rests on a sync service's version history); the top `ok` is false when any check is false.
`fix` says what to do, in words for the person, and is empty on a check that passed.

The checks, one row each unless more than one thing fails:

  python    this interpreter is 3.9 or later
  scripts   every script of the installed skills compiles here and finds each module it imports
  hooks     the program of every hook command in the vault's and the user's settings exists on
            this machine, and a script a vault hook names is there
  vault     the session's folder is inside a vault
  undo      the vault has git; without it the answer is null, since version history is not
            visible from here
"""

import argparse
import ast
import importlib.util
import json
import os
import re
import shlex
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from paraos_vault import vault_root  # noqa: E402

SKILLS = HERE.parents[1]
SCRIPT_SUFFIXES = (".py", ".js", ".mjs", ".sh")
# In a shell line the first word may be shell grammar, so only these are judged as programs.
INTERPRETERS = {"py", "python", "node", "bash", "sh", "pwsh", "powershell"}


def row(check, ok, detail, fix=""):
    return {"check": check, "ok": ok, "detail": detail, "fix": fix}


def check_python(version=None):
    version = version or sys.version_info
    found = ".".join(str(n) for n in version[:3])
    if tuple(version[:2]) >= (3, 9):
        return [row("python", True, f"Python {found}")]
    return [row("python", False, f"Python {found}", "Install Python 3.9 or later.")]


def imports(tree):
    """The top-level module names a script imports, relative imports left out."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
            names.add(node.module.split(".")[0])
    return names


def check_scripts(skills=SKILLS):
    """Each skill script compiled in memory, and each module it imports looked up, not run."""
    scripts = sorted(Path(skills).glob("*/scripts/*.py"))
    siblings = [str(p) for p in sorted(Path(skills).glob("*/scripts"))]  # skills import across
    saved, rows = list(sys.path), []
    try:
        for script in scripts:
            where = f"{script.parent.parent.name}/scripts/{script.name}"
            try:
                tree = ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
            except (OSError, SyntaxError, ValueError) as e:
                rows.append(row("scripts", False, f"{where} does not start: {e}",
                                "Run /para-upgrade to copy the script again."))
                continue
            sys.path[:0] = [str(script.parent), *siblings]
            for name in sorted(imports(tree)):
                try:
                    found = importlib.util.find_spec(name)
                except (ImportError, ValueError):
                    found = None
                if not found:
                    rows.append(row("scripts", False, f"{where} imports {name}, which this "
                                    f"Python ({sys.executable}) does not have",
                                    f"Install {name} for this Python, or run /para-upgrade."))
            sys.path[:] = saved
    finally:
        sys.path[:] = saved
    return rows or [row("scripts", True, f"{len(scripts)} scripts start with this Python")]


def is_interpreter(word):
    """Whether a shell line's first word starts an interpreter this check can look up: by name
    or by path, whatever its version. One behind another variable, or by a Git Bash path on
    Windows, cannot be."""
    rest = re.sub(r"\$(?:CLAUDE_PROJECT_DIR|\{CLAUDE_PROJECT_DIR\})", "", word)
    if "$" in rest or "%" in rest or (os.name == "nt" and word.startswith("/")):
        return False
    name = re.split(r"[\\/]", word)[-1].lower()
    return re.sub(r"[\d.]*(?:\.exe)?$", "", name) in INTERPRETERS


def hook_commands(settings):
    """[(event, program, arguments)] of every command hook in one settings document."""
    out = []
    hooks = settings.get("hooks") if isinstance(settings, dict) else None
    for event, groups in (hooks if isinstance(hooks, dict) else {}).items():
        for group in groups if isinstance(groups, list) else []:
            for hook in (group.get("hooks") or []) if isinstance(group, dict) else []:
                command = hook.get("command") if isinstance(hook, dict) else None
                if not command or hook.get("type", "command") != "command":
                    continue
                if isinstance(hook.get("args"), list):
                    out.append((event, command, [str(a) for a in hook["args"]]))
                    continue
                try:
                    words = shlex.split(command, posix=os.name != "nt")
                except ValueError:
                    words = command.split()
                if words:
                    words = [w.strip('"') for w in words]
                    judged = is_interpreter(words[0])   # else it may be a script, looked up as one
                    out.append((event, words[0] if judged else "", words[1:] if judged else words))
    return out


def check_hooks(vault, home, which=shutil.which):
    """The program of each hook exists here; a script a vault's own hook names is on disk."""
    files = [(Path(home) / ".claude" / "settings.json", False)]
    if vault:
        files += [(Path(vault) / ".claude" / name, True)
                  for name in ("settings.json", "settings.local.json")]
    rows, count = [], 0

    def expand(text):
        text = text.replace("${CLAUDE_PROJECT_DIR}", str(vault or "")).replace(
            "$CLAUDE_PROJECT_DIR", str(vault or ""))
        return os.path.expanduser(text)

    for path, own in files:
        try:
            settings = json.loads(path.read_text(encoding="utf-8-sig"))
        except OSError:
            continue
        except ValueError as e:
            rows.append(row("hooks", False, f"{path} is not valid JSON: {e}",
                            "Have Claude repair the file; no setting in it applies until then."))
            continue
        seen = set()
        for event, program, args in hook_commands(settings):
            count += 1
            resolved = not program or which(expand(program))
            stub = resolved and "WindowsApps" in str(resolved) and "python" in program.lower()
            if (not resolved or stub) and program not in seen:
                seen.add(program)
                rows.append(row("hooks", False, f"{path}: the {event} hook starts `{program}`, "
                                + ("which is the Store's placeholder, not Python"
                                   if stub else "which this computer does not have"),
                                f"Install {program} for this computer, or have Claude look at "
                                "that hook."))
            for arg in args if own else []:
                target = Path(expand(arg))
                if (arg.endswith(SCRIPT_SUFFIXES) and target.is_absolute()
                        and not target.is_file() and arg not in seen):
                    seen.add(arg)
                    rows.append(row("hooks", False, f"{path}: the {event} hook runs {arg}, "
                                    f"which is not there", "Run /para-upgrade to copy it again."))
    return rows or [row("hooks", True, f"{count} hook commands, each program found")]


def find_vault(cwd):
    """The vault root at or above `cwd`, or None."""
    here = Path(cwd).resolve()
    for folder in (here, *here.parents):
        if vault_root(folder)["root"]:
            return folder
    return None


def check_vault(cwd, vault):
    if vault:
        return [row("vault", True, f"inside the vault at {vault}")]
    return [row("vault", False, f"{cwd} is not inside a vault, so none of its rules load",
                "Open Claude in the knowledge base's own folder.")]


def check_undo(vault):
    if not vault:
        return []
    if (Path(vault) / ".git").exists():
        return [row("undo", True, "git keeps every earlier version")]
    return [row("undo", None, "no git here: an undo rests on the sync service's version "
                "history, which this check cannot see",
                "Open an earlier version of one file in the sync service once, to know it works.")]


def report(cwd, home, skills=SKILLS):
    vault = find_vault(cwd)
    checks = (check_python() + check_scripts(skills) + check_hooks(vault, home)
              + check_vault(cwd, vault) + check_undo(vault))
    return {"ok": not any(c["ok"] is False for c in checks), "checks": checks}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cwd", default=os.getcwd(), help="the session's folder (default: here)")
    ap.add_argument("--home", default=str(Path.home()), help="the user's home folder")
    args = ap.parse_args(argv)
    json.dump(report(args.cwd, args.home), sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
