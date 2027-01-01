#!/usr/bin/env python3
"""Run the repo's eval suite against para-os's skills, without shipping a plugin.

    py -3 tools/eval.py                       # every case, as the vendor defaults run them
    py -3 tools/eval.py --case daily-brief-*  # one case
    py -3 tools/eval.py -- --runs 1 --ablation none   # anything after -- goes to the vendor
    python3 tools/eval.py --summary "$GITHUB_STEP_SUMMARY"   # also append Markdown
    py -3 tools/eval.py --compare origin/stable        # the cases a change moves, before and after

`claude plugin eval` only loads skills that belong to a plugin, and para-os deliberately
ships no manifest: it is a template repo, not a marketplace entry, and `claude plugin
validate` already reads base/.claude/skills/ as a plain skills folder. So this wrapper
assembles a plugin in a temporary directory instead: base's skills, every add-on's and the
multi-vault layer's skills beside them as an operator installs them, a generated manifest,
and a copy of evals/ with the example vaults beside its fixtures. The repo keeps exactly
what it had, and the harness gets the shape it needs.

Results land in ${PARAOS_HOME:-~/.paraos}/data/eval-runs/<timestamp>/, where the repo
already keeps what a run produced rather than what it ships. Nothing is written inside
the repo, so a report full of a model's prose never reaches a shipped-text check. Each run
also appends one line to history.jsonl beside those folders (history_line), which the next
summary reads; --dry-run and --compare append nothing. The regression set and the summary's
flags are in evals/README.md's "In CI", --compare in its "Checking a skill change"; under
--compare a --max-cost-usd ceiling caps each side's run in each sitting on its own.

Every case's fixture vault is built by its own setup.sh, so nothing here reads a real
vault. The scaffold flag is passed by default because the cases in this repo are ours.
"""

import argparse
import fnmatch
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Where a plugin's parts sit in the tree it is built from: this checkout, or a commit's export.
SKILLS = "base/.claude/skills"
ADDON_SKILLS = "addons/*/.claude/skills/*/SKILL.md"
MULTI_VAULT = "multi-vault/*/SKILL.md"
EXAMPLES = "examples"
EVALS = ROOT / "evals"   # the cases, always from this checkout

MANIFEST = {
    "name": "para-os",
    "version": "0.0.0",
    "description": "para-os skills under test. Assembled by tools/eval.py, never shipped.",
}


# Tools the harness withholds from a run unless the operator grants them. A case lists what it
# needs in its prompt's allowed_tools; without the grant the model never gets the tool, so a
# case that needs a shell fails, and a "never writes" grader passes for the wrong reason.
GATED = ("Bash", "PowerShell", "Write", "Edit", "WebFetch")

SHELLS = ("Bash", "PowerShell")
KEYS = ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY")   # what a run may be paid with

REGRESSION = "regression"   # the tag of a case that must pass every trial
TRIALS = 3                  # a comparison's trials per side, and how many it adds on a difference
HISTORY = "history.jsonl"   # beside the run folders
JUDGE = "claude-sonnet-5-6"  # a full id: an alias moves to the next model unnoticed
BROKEN = "0 three runs running, check it as a broken test: read its transcripts"
# What a fixture script names when it reads the kit (evals/_fixture/kit, links into this
# checkout) or the example vault tools/eval.py copies beside the fixtures.
KIT_READER = re.compile(r"/kit\b")
EXAMPLE_READER = re.compile(r"/examples?\b")


def _listed(path, key):
    """The items of a one-line `key: [a, b]` list in a case file, or none."""
    if not path.is_file():
        return []
    m = re.search(rf"^{key}:\s*\[(.*)\]\s*$", path.read_text(encoding="utf-8"), re.M)
    return [t.strip().strip("'\"") for t in m.group(1).split(",") if t.strip()] if m else []


def selected_cases(case_glob, tags):
    """{name: (tags, allowed tools)} for the cases the harness will run, selected the way it
    selects them: by name glob, then by any of the given tags."""
    cases = {}
    for d in sorted(p for p in EVALS.iterdir() if (p / "case.yaml").is_file()):
        if case_glob and not fnmatch.fnmatch(d.name, case_glob):
            continue
        case_tags = _listed(d / "case.yaml", "tags")
        if tags and not set(tags) & set(case_tags):
            continue
        cases[d.name] = (case_tags, _listed(d / "prompt.md", "allowed_tools"))
    return cases


def regression_of(cases):
    """The names among `cases` ({name: (tags, tools)}) tagged `regression`."""
    return {name for name, (tags, _) in cases.items() if REGRESSION in tags}


def split_cost(cmd, share):
    """`cmd` with any `--max-cost-usd` ceiling scaled to `share`, one invocation's fraction
    of the selected cases, so the whole run still stops at the ceiling the caller set."""
    out, i = list(cmd), 0
    while i < len(out):
        if out[i] == "--max-cost-usd" and i + 1 < len(out):
            out[i + 1] = f"{float(out[i + 1]) * share:g}"
        elif out[i].startswith("--max-cost-usd="):
            out[i] = f"--max-cost-usd={float(out[i].split('=', 1)[1]) * share:g}"
        i += 1
    return out


def grant_groups(cases):
    """[(grant, [case names])] with one entry per distinct grant: the gated tools that
    case's own prompt lists. A case is graded in a session built for it, never one granted
    another case's shell."""
    groups = {}
    for name, (_, tools) in cases.items():
        groups.setdefault(tuple(t for t in GATED if t in tools), []).append(name)
    return list(groups.items())


def needs_shell(cases):
    """The cases among `cases` whose prompt lists a shell."""
    return sorted(n for n, (_, tools) in cases.items() if {"Bash", "PowerShell"} & set(tools))


def tag_values(rest):
    """Every value given to --tag in the options passed through to the harness."""
    out = []
    for i, a in enumerate(rest):
        if a == "--tag" and i + 1 < len(rest):
            out.append(rest[i + 1])
        elif a.startswith("--tag="):
            out.append(a.split("=", 1)[1])
    return out


def given(rest, option):
    """Whether `option` is among the options passed through to the harness."""
    return any(a == option or a.startswith(option + "=") for a in rest)


def shell_blocker():
    """Why this machine cannot run a granted shell, or None. The harness refuses to run one
    unconfined, and says so only after the run has started."""
    if sys.platform == "win32":
        return ("a granted shell is refused on native Windows: run the shell cases under "
                "WSL2 or on Linux or macOS, or select only cases that need no shell")
    if sys.platform.startswith("linux"):
        missing = [t for t in ("bwrap", "socat") if not shutil.which(t)]
        if missing:
            return (f"the harness sandboxes a granted shell with bubblewrap and socat, and "
                    f"this machine lacks {', '.join(missing)}: install them "
                    f"(`sudo apt install bubblewrap socat`), or select only cases that need "
                    f"no shell")
    return None


def claim_run_dir(runs):
    """Create this run's results folder, named by the second it started so folders sort by
    time. A run starting in the same second as another (a before and an after launched
    together) takes the next free suffix, rather than sharing a folder whose report the
    later run would overwrite."""
    stamp = datetime.now().strftime("%Y%m%dT%H%M%S")
    runs.mkdir(parents=True, exist_ok=True)
    for n in itertools.count(1):
        out_dir = runs / (stamp if n == 1 else f"{stamp}-{n}")
        try:
            out_dir.mkdir()
            return out_dir
        except FileExistsError:
            pass


def trace_model(path):
    """The model a run's trace names on its init line, or None: the harness keeps a trace only
    under --keep-temp."""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                event = json.loads(line)
                if event.get("subtype") == "init":
                    return event.get("model")
    except (OSError, TypeError, ValueError):
        pass
    return None


def run_model(result):
    """The model the run's kept traces name, else the override it was given, else `?`."""
    models = {trace_model(r.get("tracePath"))
              for c in result.get("cases", []) for r in c.get("arms", {}).get("with", [])}
    return (", ".join(sorted(m for m in models if m))
            or result.get("suite", {}).get("modelOverride", "?"))


def trace_commands(path):
    """Every shell command a kept trace holds, in order; the plan's own keys never appear."""
    out = []
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").split("\n")
    except (OSError, TypeError):
        return out
    for line in lines:
        try:
            content = json.loads(line)["message"]["content"]
            out += [str(part["input"]["command"]) for part in content
                    if part["type"] == "tool_use" and part["name"] in SHELLS]
        except (KeyError, TypeError, ValueError):
            continue   # a line of another shape holds no command
    for key in filter(None, map(os.environ.get, KEYS)):
        out = [c.replace(key, "***") for c in out]
    return out


def write_commands(out_dir):
    """`commands.md` beside a run's result: each trial's shell commands, where --keep-temp kept
    its trace. A trace itself stays out of the results: it holds what every command printed."""
    text = []
    for c in (read_result(out_dir) or {}).get("cases", []):
        for arm, runs in c.get("arms", {}).items():
            for i, r in enumerate(runs, 1):
                commands = trace_commands(r.get("tracePath"))
                if commands:
                    text.append(f"## {c.get('name')}, {arm}, trial {i}, score {r.get('score')}\n")
                    text += [f"```bash\n{command}\n```\n" for command in commands]
    if text:
        (out_dir / "commands.md").write_text("\n".join(text), encoding="utf-8", errors="replace")


def read_result(out_dir):
    """The run's aggregate-result.json, or None where the harness wrote none."""
    try:
        return json.loads((out_dir / "aggregate-result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ran(stats):
    """A case's trials that measured something: an errored trial measured nothing."""
    return stats.get("trials", 0) - stats.get("errors", 0)


def case_stats(case):
    """One case's trials as counts: the with-skill arm's trials, passes, passes per scored
    grader and errors, the cost of every arm (the harness's own costUsd, judges excluded, as
    its total is) and of the with-skill trials that ran (ranUsd), and the no-skill arm's trials
    and passes where it ran. A trial that errored counts in trials, errors and costUsd only."""
    arms = case.get("arms", {})
    runs = arms.get("with", [])
    ok = [r for r in runs if not r.get("error")]
    graders = {}
    for r in ok:
        for g in r.get("graders", []):
            if g.get("scored", True):
                name = g.get("name", "?")
                graders[name] = graders.get(name, 0) + bool(g.get("passed"))
    stats = {"trials": len(runs), "passed": sum(bool(r.get("passed")) for r in ok),
             "graders": graders, "errors": len(runs) - len(ok),
             "costUsd": round(sum(r.get("costUsd", 0) for arm in arms.values() for r in arm), 4),
             "ranUsd": round(sum(r.get("costUsd", 0) for r in ok), 4)}
    without = arms.get("without", [])
    if without:
        stats["without"] = {"trials": len(without),
                            "passed": sum(bool(r.get("passed")) for r in without)}
    return stats


def stats_by_case(result):
    """{case: counts} of a harness result, or {} for none."""
    return {c.get("name", "?"): case_stats(c) for c in (result or {}).get("cases", [])}


def history_line(result, run, commit, model, regression):
    """The history entry of one run: its folder name, start, commit, Claude Code version,
    model and judge, whether it was partial, its cost, and each case's counts with whether it
    is in the regression set."""
    return {"run": run, "startedAt": result.get("startedAt"), "commit": commit,
            "claudeVersion": result.get("claudeVersion"), "model": model,
            "judge": result.get("suite", {}).get("judgeModel"),
            "partial": bool(result.get("partial")),
            "costUsd": round(result.get("costUsd", 0), 4),
            "cases": {name: dict(s, regression=name in regression)
                      for name, s in stats_by_case(result).items()}}


def read_history(path):
    """Every entry of a history file, oldest first; an unreadable line is skipped."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    out.append(entry)
    except OSError:
        pass
    return out


def measured(stats):
    """Whether a case's trials measured anything: one whose every trial errored did not."""
    return bool(stats) and ran(stats) > 0


def comparable(line, history):
    """The earlier runs a trend may read against `line`: complete, and on the same model."""
    return [h for h in history if not h.get("partial") and h.get("model") == line.get("model")
            and h.get("run") != line.get("run")]


def past(runs, name):
    """The case's counts in each of `runs` that measured it, oldest first."""
    return [h["cases"][name] for h in runs if measured(h.get("cases", {}).get(name))]


def ratio(stats):
    return f"{stats.get('passed', 0)}/{stats.get('trials', 0)}"


def _order(before, after):
    """Below zero when `after` passes a smaller share of the trials it ran than `before`."""
    return after["passed"] * ran(before) - before["passed"] * ran(after)


def flags(line, history):
    """[(case, flag)], at most one flag a case, read against the comparable earlier runs that
    measured it. In order: no pass in this run and its two previous ones (a broken test until
    its transcripts say otherwise); a regression case short of every trial in this run and the
    previous one; a case whose pass rate fell since the previous one, which is information,
    since one week's drop is not a finding. A case whose every trial errored is skipped."""
    runs = comparable(line, history)
    out = []
    for name, now in line["cases"].items():
        prior = past(runs, name)
        if not measured(now) or not prior:
            continue
        prev = prior[-1]
        if len(prior) >= 2 and not any(s["passed"] for s in (now, *prior[-2:])):
            out.append((name, BROKEN))
        elif now.get("regression") and all(s["passed"] < ran(s) for s in (now, prev)):
            out.append((name, "failing two runs running"))
        elif _order(prev, now) < 0:
            out.append((name, f"fell from {ratio(prev)} to {ratio(now)}, not a finding on its own"))
    return out


def cell(text, width=120):
    text = " ".join(str(text).split()).replace("|", "/")
    return text if len(text) <= width else text[:width - 3] + "..."


def summary_markdown(result, line, history=()):
    """The run (its result and its history line, run_record) as Markdown: the regression set's
    table, then the capability set's, one row per case in case order with its passes over its
    trials beside the previous comparable run's, then the flags (flags) where the run is
    complete. The delta is the harness's, over the no-skill arm. A run that hit a usage limit
    is still graded and passes nothing without the suite being partial, so each case shows its
    errors beside its passes."""
    if result is None:
        return "## Evals\n\nNo result: the harness wrote no aggregate-result.json.\n"
    suite = result.get("suite", {})
    runs = comparable(line, history)
    lines = ["## Evals", ""]
    if result.get("partial"):
        lines += [f"**Partial run** ({result.get('partialReason', 'no reason given')}): "
                  f"leave it out of any trend.", ""]
    stats = line["cases"]
    full = sum(measured(s) and s["passed"] == ran(s) for s in stats.values())
    lines += [f"{full} of {len(stats)} cases passed every trial that ran. "
              f"Claude Code {result.get('claudeVersion', '?')}, model {line['model']}, judge "
              f"{suite.get('judgeModel', '?')}, ablation {suite.get('ablation', '?')}, "
              f"{result.get('costUsd', 0):.2f} USD at list price, "
              f"{round(result.get('durationSeconds', 0) / 60)} min.", ""]
    if runs and runs[-1].get("judge") != line.get("judge"):
        lines += [f"The previous comparable run was graded by another judge "
                  f"({runs[-1].get('judge') or 'not recorded'}): a change in an `llm` grader's "
                  f"passes may be the judge's.", ""]
    rows = {True: [], False: []}
    for case in result.get("cases", []):
        name = case.get("name", "?")
        s, prior = stats[name], past(runs, name)
        errors = [r["error"] for r in case.get("arms", {}).get("with", []) if r.get("error")]
        delta = case.get("aggregates", {}).get("delta")
        missed = ", ".join(f"{g} {k}/{ran(s)}" for g, k in s["graders"].items()
                           if k < ran(s))
        rows[s["regression"]].append(
            f"| {name} | {ratio(s)} | {ratio(prior[-1]) if prior else ''} | "
            f"{'' if delta is None else f'{delta:+.2f}'} | {cell(missed, 200)} | "
            f"{cell(f'{len(errors)}: {errors[0]}') if errors else ''} |")
    for regress, title, empty in (
            (True, "Regression set (must pass every trial)",
             "No case carries the `regression` tag."),
            (False, "Capability set", "Every case is in the regression set.")):
        lines += [f"### {title}", ""]
        lines += (["| Case | Passed | Last run | Delta | Missed checks | Errors |",
                   "|---|---:|---:|---:|---|---|", *rows[regress]] if rows[regress] else [empty])
        lines.append("")
    if not result.get("partial"):
        found = flags(line, history)
        lines += ["### Flags", ""]
        lines += ([f"- {name}: {flag}" for name, flag in found] if found else
                  [f"None, against {len(runs)} earlier complete runs on this model."])
        lines.append("")
    return "\n".join(lines)


def run_record(out_dir, regression):
    """(result, history line) of the run in `out_dir`, or (None, None) where the harness wrote
    no result."""
    result = read_result(out_dir)
    if result is None:
        return None, None
    return result, history_line(result, out_dir.name, repo_commit(), run_model(result),
                                regression)


def no_skill_copy(directory, names):
    """What copying an example vault leaves out: the untracked `.claude/skills/` copy it may
    hold, so a case loads the skills under test rather than a stale copy of them, and the
    caches a test run leaves behind."""
    skip = {"__pycache__", ".pytest_cache"} & set(names)
    return skip | ({"skills"} if Path(directory).name == ".claude" else set())


def merge_results(out_dir, parts):
    """Write the one aggregate-result.json of a run the harness was invoked for in several
    folders, so the report and the summary read it as a single run. The cases keep name
    order; cost and time add up."""
    results = [r for r in (read_result(part) for part in parts) if r is not None]
    if not results:
        return
    merged = dict(results[0])
    merged["cases"] = sorted((c for r in results for c in r.get("cases", [])),
                             key=lambda c: c.get("name", ""))
    for key in ("costUsd", "durationSeconds"):
        merged[key] = sum(r.get(key, 0) for r in results)
    reasons = [r.get("partialReason", "no reason given") for r in results if r.get("partial")]
    merged["partial"] = bool(reasons)
    if reasons:
        merged["partialReason"] = "; ".join(reasons)
    (out_dir / "aggregate-result.json").write_text(json.dumps(merged, indent=2) + "\n",
                                                   encoding="utf-8")


def git(*args):
    """git's output in this checkout, stripped. Raises CalledProcessError when git fails."""
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True,
                          encoding="utf-8", errors="replace").stdout.strip()


def repo_commit():
    """The short sha of the checked-out commit, or None outside a git checkout."""
    try:
        return git("rev-parse", "--short", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        return None


def kit_links():
    """[(entry, repo path)] for each entry of evals/_fixture/kit, the links into this checkout
    the install and real-estate fixtures read. A checkout with symlinks off holds each link's
    target as a one-line file, which reads the same."""
    kit = EVALS / "_fixture" / "kit"
    out = []
    for entry in sorted(kit.iterdir()) if kit.is_dir() else ():
        if entry.is_symlink():
            target = os.readlink(entry)
        elif entry.is_file() and entry.stat().st_size < 256:
            target = entry.read_text(encoding="utf-8").strip()
        else:
            continue
        try:
            out.append((entry, Path(os.path.normpath(kit / target)).relative_to(ROOT).as_posix()))
        except ValueError:
            pass
    return out


def relink(evals_copy, source):
    """Point a copy of evals/ at `source`: each real link in evals/_fixture/kit, which the copy
    followed into this checkout, is replaced by its target as `source` holds it. A checkout
    with symlinks off has one-line files on both sides, whose cases fail alike."""
    for entry, target in kit_links():
        if not entry.is_symlink():
            continue
        copy = evals_copy / "_fixture" / "kit" / entry.name
        if copy.is_dir():
            shutil.rmtree(copy)
        elif copy.exists():
            copy.unlink()
        if (source / target).is_dir():
            shutil.copytree(source / target, copy)
        elif (source / target).is_file():
            shutil.copy2(source / target, copy)


def export_tree(sha, dest):
    """What a plugin is built from, as commit `sha` holds it, into `dest`: base, the add-ons,
    the multi-vault layer, the example vaults and what the kit links to. A top-level path the
    commit lacks is left out."""
    wanted = {"base", "addons", "multi-vault", "examples"}
    wanted |= {t.split("/")[0] for _, t in kit_links()}
    paths = sorted(wanted & set(git("ls-tree", "--name-only", sha).splitlines()))
    dest.mkdir(parents=True, exist_ok=True)
    if not paths:
        return
    data = subprocess.run(["git", "-C", str(ROOT), "archive", "--format=tar", sha, *paths],
                          capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:  # a Python before the extraction filters
            tar.extractall(dest)


def build_plugin(workdir, only=None, source=None):
    """Assemble the plugin the harness wants: skills, a manifest, and the cases (only the
    named ones, where `only` is given). Where `source` names a tree export_tree wrote, the
    skills, the example vaults and the kit come from it; the cases always come from this
    checkout, so two plugins built from different sources run identical cases."""
    root = source or ROOT
    plugin = workdir / "para-os"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(
        json.dumps(MANIFEST, indent=2) + "\n", encoding="utf-8")
    shutil.copytree(root / SKILLS, plugin / "skills")
    for skill in sorted([*root.glob(ADDON_SKILLS), *root.glob(MULTI_VAULT)]):
        target = plugin / "skills" / skill.parent.name
        if target.exists():
            raise SystemExit(f"{skill.parent} has the name of a skill already loaded")
        shutil.copytree(skill.parent, target)
    def skip_cases(directory, names):
        out = {"results"} & set(names)
        if only is not None and Path(directory) == EVALS:
            out |= {n for n in names if (EVALS / n / "case.yaml").is_file() and n not in only}
        return out

    shutil.copytree(EVALS, plugin / "evals", ignore=skip_cases)
    if source is not None:
        relink(plugin / "evals", source)
    if (root / EXAMPLES).is_dir():
        shutil.copytree(root / EXAMPLES, plugin / "evals" / "_fixture" / "examples",
                        ignore=no_skill_copy)
    # A mock stands in only for a server the plugin declares; the declared command never runs.
    servers = sorted({d.name for d in (plugin / "evals").glob("*/mocks/*") if d.is_dir()})
    if servers:
        (plugin / ".mcp.json").write_text(json.dumps(
            {"mcpServers": {s: {"command": "false"} for s in servers}}, indent=2) + "\n",
            encoding="utf-8")
    return plugin


def run_harness(claude, cmd, cases, out_dir, workdir, only=None, source=None, dry_run=False,
                operator_grant=False):
    """Run the harness on `cases` ({name: (tags, tools)}) once per distinct grant, each in a
    plugin holding that grant's cases (or `only`, or every case where there is one grant),
    and merge the results into `out_dir`. Returns the highest exit code."""
    groups = [((), None)] if operator_grant or not cases else grant_groups(cases)
    if len(groups) == 1:
        groups = [(groups[0][0], None)]
    code, parts = 0, []
    for i, (grant, names) in enumerate(groups):
        part = out_dir / f"group-{i}" if len(groups) > 1 else out_dir
        parts.append(part)
        plugin = build_plugin(workdir / str(i), names if names is not None else only, source)
        share = len(names) / len(cases) if names else 1
        run = [claude, "plugin", "eval", str(plugin), *split_cost(cmd, share),
               "--output-dir", str(part)]
        if grant:
            run += ["--allow-tools", *grant]
            print(f"granting {' '.join(grant)}: listed by "
                  f"{'the selected cases' if names is None else ' '.join(names)}")
        print(f"plugin assembled at {plugin}")
        print(" ".join(run))
        if not dry_run:
            code = max(code, subprocess.run(run, cwd=str(plugin)).returncode)
            write_commands(part)
    if len(groups) > 1 and not dry_run:
        merge_results(out_dir, parts)
    return code


def skill_of(path):
    """The skill folder a repo path is in, "" for a file loose in a skills folder, or None."""
    parts = path.split("/")
    if parts[:3] == ["base", ".claude", "skills"] and len(parts) > 3:
        return parts[3] if len(parts) > 4 else ""
    if parts[0] == "addons" and parts[2:4] == [".claude", "skills"] and len(parts) > 4:
        return parts[4] if len(parts) > 5 else ""
    if parts[0] == "multi-vault" and len(parts) > 2:
        return parts[1]
    return None


def fixture_readers(pattern):
    """The cases whose setup.sh names what `pattern` matches, itself or through a script of
    evals/_fixture/ that does."""
    fixture = EVALS / "_fixture"
    scripts = [p.name for p in sorted(fixture.glob("*.sh"))
               if pattern.search(p.read_text(encoding="utf-8"))]
    out = set()
    for d in EVALS.iterdir():
        setup = d / "setup.sh"
        if (d / "case.yaml").is_file() and setup.is_file():
            text = setup.read_text(encoding="utf-8")
            if pattern.search(text) or any(f"_fixture/{s}" in text for s in scripts):
                out.add(d.name)
    return out


def touched_cases(paths, cases):
    """(names, [(rule, names)], unmoved paths): the cases among `cases` ({name: tags}) that a
    change to `paths` can move, each rule with what it selected. A skill's folder selects the
    cases tagged with its name less its prefix (para-daily-brief gives daily-brief,
    property-dealsheet dealsheet), or every case where none is; para-shared, or a file loose in
    a skills folder, selects every case. A description edit can also change which skill
    another case's prompt reaches: only --case or --tag adds such a case. A path evals/_fixture/kit links to also selects the cases whose setup reads the kit,
    and examples/ the cases whose setup reads an example vault. Any other path, evals/
    included, is the same in both plugins and moves nothing."""
    every = set(cases)
    kit = [t for _, t in kit_links()]
    readers = {"the kit: the cases whose setup reads it": KIT_READER,
               "examples/: the cases whose setup reads an example vault": EXAMPLE_READER}
    rules, unmoved = {}, []
    for path in paths:
        hit = False
        skill = skill_of(path)
        if skill is not None:
            tag = skill.split("-", 1)[-1] if skill not in ("", "para-shared") else None
            names = {n for n, t in cases.items() if tag in t}
            rule = f"{skill}: the cases tagged {tag}" if names else f"{skill or path}: every case"
            rules.setdefault(rule, set()).update(names or every)
            hit = True
        for rule, read in zip(readers, (any(path == t or path.startswith(t + "/")
                                            for t in kit), path.startswith("examples/"))):
            if read:
                rules.setdefault(rule, set())
                hit = True
        if not hit:
            unmoved.append(path)
    for rule, pattern in readers.items():
        if rule in rules:
            rules[rule] = fixture_readers(pattern) & every
    selected = sorted(set().union(*rules.values()))
    return selected, [(rule, sorted(names)) for rule, names in rules.items()], unmoved


def changed_paths(ref):
    """The paths that differ between `ref` and the working tree, the two sides compared, new
    files git does not ignore among them."""
    out = set(git("diff", "--name-only", ref).splitlines())
    out |= set(git("ls-files", "--others", "--exclude-standard").splitlines())
    return sorted(p for p in out if p)


def add_stats(a, b):
    """One case's counts over two sittings, added."""
    out = {k: a.get(k, 0) + b.get(k, 0) for k in ("trials", "passed", "errors")}
    for key in ("costUsd", "ranUsd"):
        out[key] = round(a.get(key, 0) + b.get(key, 0), 4)
    graders = set(a.get("graders", {})) | set(b.get("graders", {}))
    out["graders"] = {g: a.get("graders", {}).get(g, 0) + b.get("graders", {}).get(g, 0)
                      for g in sorted(graders)}
    return out


def verdict(before, after):
    """Lower or higher only where the pass rates over the trials that ran differ by a third or
    more (2 of 6 trials): a smaller gap on so few trials is noise."""
    if not (measured(before) and measured(after)):
        return "no result"
    order = _order(before, after)
    if 3 * abs(order) < ran(before) * ran(after):
        return "same" if not order else "within noise"
    return "lower" if order < 0 else "higher"


def checks_that_differ(before, after):
    """Each scored grader whose pass rate differs, as `name k/n to k/n`."""
    out = []
    for g in sorted(set(before["graders"]) | set(after["graders"])):
        kb, ka = before["graders"].get(g, 0), after["graders"].get(g, 0)
        if kb * ran(after) != ka * ran(before):
            out.append(f"{g} {kb}/{before['trials']} to {ka}/{after['trials']}")
    return ", ".join(out)


def cost_per_trial(stats):
    return f"{stats['ranUsd'] / ran(stats):.2f}" if measured(stats) else ""


def compare_markdown(ref, sha, before, after, regression, effort):
    """The comparison as Markdown, one row per case: passes over trials on each side, the
    graders that differ, the verdict, with a regression case that missed a trial after the
    change and the trials that errored, and each side's cost per trial that ran. Under it, what
    each side spent on the cases with a result on both, and the `effort` both were set to run
    at, empty for the model's own. The verdict reads passes only."""
    lines = ["## Evals compared", "",
             f"Before: the skills at {ref} ({sha[:7]}). After: the working tree. The same cases "
             f"on both sides, {TRIALS} trials each; a case whose pass counts differed ran "
             f"{TRIALS} more on both, added in.", "",
             "| Case | Before | After | Checks that differ | Verdict | Cost before | Cost after |",
             "|---|---:|---:|---|---|---:|---:|"]
    totals = [0, 0]
    for name in sorted(set(before) | set(after)):
        b, a = before.get(name), after.get(name)
        label = f"{name} (regression)" if name in regression else name
        result = verdict(b, a)
        costs = f"{cost_per_trial(b)} | {cost_per_trial(a)} |"
        if result == "no result":
            lines.append(f"| {label} | {ratio(b) if b else ''} | {ratio(a) if a else ''} | | "
                         f"{result} | {costs}")
            continue
        totals = [totals[0] + b["costUsd"], totals[1] + a["costUsd"]]
        if name in regression and a["passed"] < ran(a):
            result += ", missed a trial"
        errors = b["errors"] + a["errors"]
        if errors:
            result += f" ({errors} {'trial' if errors == 1 else 'trials'} errored)"
        lines.append(f"| {label} | {ratio(b)} | {ratio(a)} | {cell(checks_that_differ(b, a), 200)} "
                     f"| {result} | {costs}")
    lines += ["", f"Cost is in USD at list price, judges excluded, per trial that ran. Total of "
                  f"the cases with a result on both sides, errored trials included: "
                  f"{totals[0]:.2f} before, {totals[1]:.2f} after. Effort setting on both sides: "
                  f"{effort or 'none, so the model default'}."]
    return "\n".join(lines) + "\n"


def operator_grant_or_stop(ap, args, cases):
    """Whether the operator granted tools themselves; stops where a selected case needs a
    shell this machine cannot run."""
    operator_grant = given(args.rest, "--allow-tools")
    blocker = needs_shell(cases) and not operator_grant and not args.dry_run and shell_blocker()
    if blocker:
        ap.error(blocker)
    return operator_grant


def compare(ap, args, claude, cmd, out_dir, workdir, tags):
    """--compare: select, run both sides, add trials where they differ, and report."""
    try:
        sha = git("rev-parse", "--verify", "--quiet", f"{args.compare}^{{commit}}")
    except subprocess.CalledProcessError:
        ap.error(f"--compare {args.compare}: no such commit")
    if args.case or tags:
        cases = selected_cases(args.case, tags)
        how = ([f"--case {args.case}"] if args.case else []) + [f"--tag {t}" for t in tags]
        print(f"selected by {' and '.join(how)}: {' '.join(cases)}")
    else:
        every = selected_cases(None, [])
        names, rules, unmoved = touched_cases(changed_paths(args.compare),
                                              {n: t for n, (t, _) in every.items()})
        for rule, hit in rules:
            print(f"selected by {rule}" + (f": {' '.join(hit)}" if len(hit) < len(every) else ""))
        if unmoved:
            print(f"{len(unmoved)} changed paths are the same in both plugins and select nothing")
        if not names:
            print(f"the change since {args.compare} moves no case: nothing to compare")
            return 0
        cases = {n: every[n] for n in names}
    left_out = [] if args.shell else needs_shell(cases)
    if left_out:
        cases = {n: v for n, v in cases.items() if n not in left_out}
        print(f"leaving out the cases that need a shell, which --shell runs: {' '.join(left_out)}")
    if not cases:
        ap.error("no case left to compare" + (": pass --shell" if left_out else ""))
    operator_grant = operator_grant_or_stop(ap, args, cases)
    cmd = [*cmd, "--threshold", "0", "--ablation", "none", "--runs", str(TRIALS)]
    tree = workdir / "before-tree"
    export_tree(sha, tree)
    before, after = {}, {}
    sides = (("before", tree, before), ("after", None, after))
    code = 0

    def sitting(selected, n):
        nonlocal code
        for side, source, counts in sides:
            print(f"{side}: {f'{args.compare} ({sha[:7]})' if source else 'the working tree'}")
            folder = out_dir / f"{side}-{n}"
            code = max(code, run_harness(claude, cmd, selected, folder, workdir / folder.name,
                                         sorted(selected), source, args.dry_run, operator_grant))
            found = stats_by_case(read_result(folder))
            if not found and not args.dry_run:
                raise SystemExit(f"{side}: the harness wrote no result in {folder}, so the "
                                 f"comparison stops before paying for more")
            for name, stats in found.items():
                counts[name] = add_stats(counts[name], stats) if name in counts else stats

    sitting(cases, 1)
    if args.dry_run:
        return 0
    # A pass rate that differs over the trials that ran: a trial that errored buys no more.
    more = [n for n in sorted(before) if verdict(before[n], after.get(n)) not in
            ("same", "no result")]
    if more:
        print(f"{TRIALS} more trials on both sides for the cases that differ: {' '.join(more)}")
        sitting({n: cases[n] for n in more}, 2)
    text = compare_markdown(args.compare, sha, before, after, regression_of(cases),
                            os.environ.get("CLAUDE_CODE_EFFORT_LEVEL"))
    print(text)
    (out_dir / "compare.md").write_text(text, encoding="utf-8")
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as f:
            f.write(text)
    print(f"results: {out_dir}")
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--case", help="case name glob, passed through to the harness")
    ap.add_argument("--tag", action="append", default=[],
                    help="case tag, passed through to the harness; repeat for any of several")
    ap.add_argument("--shell", action="store_true",
                    help="also run cases that need a shell grant, which are refused on a "
                         "machine with no sandbox backend after paying for the run")
    ap.add_argument("--compare", metavar="REF",
                    help="run the selected cases, by default those the change since REF "
                         "touches, on REF's skills and on the working tree's, side by side")
    ap.add_argument("--keep", action="store_true",
                    help="keep the assembled plugin directory and print its path")
    ap.add_argument("--dry-run", action="store_true",
                    help="assemble and print the command, run nothing")
    ap.add_argument("--summary", metavar="FILE",
                    help="append the run's tables as Markdown to FILE "
                         "(CI: $GITHUB_STEP_SUMMARY)")
    ap.add_argument("rest", nargs="*",
                    help="further options for claude plugin eval, after --")
    args = ap.parse_args(argv)

    if not (ROOT / SKILLS).is_dir():
        ap.error(f"no skills at {ROOT / SKILLS}")
    if not EVALS.is_dir():
        ap.error(f"no eval cases at {EVALS}; write one before running this")

    home = Path(os.environ.get("PARAOS_HOME") or (Path.home() / ".paraos"))
    runs = home / "data" / "eval-runs"
    out_dir = claim_run_dir(runs)
    workdir = Path(tempfile.mkdtemp(prefix="para-os-eval-"))
    try:
        # On Windows the command is a .CMD shim, which CreateProcess will not find by
        # its bare name, so resolve it the way the shell would.
        claude = shutil.which("claude")
        if not claude:
            ap.error("claude is not on PATH")
        # Why not the harness's own default judge: evals/README.md has the evidence.
        judge = [] if given(args.rest, "--judge-model") else ["--judge-model", JUDGE]
        cmd = ["--trust-plugin", "--scaffold", "--no-publish"]
        tags = args.tag + tag_values(args.rest)
        if args.compare:
            return compare(ap, args, claude, [*cmd, *args.rest, *judge], out_dir, workdir, tags)
        if args.case:
            cmd += ["--case", args.case]
        for tag in args.tag:
            cmd += ["--tag", tag]
        matched = selected_cases(args.case, tags)
        shell_cases = needs_shell(matched)
        if not args.shell and not tags and (not args.case or shell_cases):
            # A case needing a shell is not free to skip late: without the grant the run
            # still happens, the model just never gets the tool, and the bill arrives with
            # a failure that says nothing. Select the ones that can pass here instead. The
            # harness intersects --case with --tag, so a glob catching no shell case (the
            # install cases carry no native tag) is passed through as given.
            cmd += ["--tag", "native"]
            tags = ["native"]
            if args.case:
                left_out = sorted(set(matched) - set(selected_cases(args.case, tags)))
                if len(left_out) == len(matched):
                    ap.error(f"--case {args.case} matches only cases that need a shell; "
                             f"pass --shell to run them")
                print(f"selecting --tag native, which leaves out {' '.join(left_out)}; "
                      f"--shell runs them")

        cmd += [*args.rest, *judge]
        # Grant each case what its own prompt lists, in one harness run per distinct grant,
        # unless the operator granted tools themselves, which then apply to every case.
        cases = selected_cases(args.case, tags)
        operator_grant = operator_grant_or_stop(ap, args, cases)
        code = run_harness(claude, cmd, cases, out_dir, workdir, dry_run=args.dry_run,
                           operator_grant=operator_grant)
        if args.dry_run:
            return 0
        print(f"results: {out_dir}")
        history = runs / HISTORY
        result, record = run_record(out_dir, regression_of(cases))
        if args.summary:
            with open(args.summary, "a", encoding="utf-8") as f:
                f.write(summary_markdown(result, record, read_history(history)))
        if record is not None:
            with open(history, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
        return code
    finally:
        if args.keep:
            print(f"kept {workdir}")
        else:
            shutil.rmtree(workdir, ignore_errors=True)
        # A dry run, or one stopped before the harness wrote anything, leaves no empty folder.
        try:
            out_dir.rmdir()
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
