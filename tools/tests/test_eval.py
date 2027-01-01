#!/usr/bin/env python3
"""Tests for tools/eval.py.

    python3 test_eval.py
    py -3 test_eval.py

The harness is a mock: no `claude` runs. Every fixture is a throwaway tree in a temporary
directory standing in for the repo's skills, evals and examples.
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import eval as eval_tool


def write_case(evals, name, tools, tags="[native]", setup=None):
    case = evals / name
    case.mkdir(parents=True)
    (case / "case.yaml").write_text(f"name: {name}\ntags: {tags}\n", encoding="utf-8")
    (case / "prompt.md").write_text(
        f"---\nallowed_tools: [{', '.join(tools)}]\n---\nGo.\n", encoding="utf-8")
    if setup is not None:
        (case / "setup.sh").write_text(setup, encoding="utf-8")


def write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def fixture_git(root, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "core.autocrlf=false", "-c", "core.excludesFile=",
                           "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout


def trial(passed, graders=None, error=None, cost=0.1):
    """One run as the harness records it; `graders` maps a name to (passed, scored)."""
    return {"passed": passed, "error": error, "costUsd": cost,
            "graders": [{"name": n, "passed": p, "scored": s}
                        for n, (p, s) in (graders or {}).items()]}


def stats(passed, trials=3, regression=False, errors=0, graders=None):
    return {"trials": trials, "passed": passed, "errors": errors, "regression": regression,
            "graders": graders or {}, "costUsd": 0, "ranUsd": 0}


def entry(run, cases, model="m", partial=False):
    return {"run": run, "model": model, "partial": partial, "cases": cases}


def temp(case):
    """A folder of the test's own, gone when it ends."""
    tmp = tempfile.TemporaryDirectory(prefix="test-eval-")
    case.addCleanup(tmp.cleanup)
    return Path(tmp.name)


class Repo(unittest.TestCase):
    """A throwaway repo standing in for this one, every path eval.py reads patched to it."""

    def setUp(self):
        self.tmp = temp(self)
        self.repo = repo = self.tmp / "repo"
        write(repo, "base/.claude/skills/para-x/SKILL.md", "after\n")
        (repo / "addons").mkdir()
        (repo / "multi-vault").mkdir()
        (repo / "examples").mkdir()
        self.evals = repo / "evals"
        (self.evals / "_fixture").mkdir(parents=True)
        self.patches = [
            mock.patch.object(eval_tool, "ROOT", repo),
            mock.patch.object(eval_tool, "EVALS", self.evals),
            mock.patch.object(eval_tool, "shell_blocker", lambda: None),
            mock.patch.object(eval_tool, "repo_commit", lambda: "abc1234"),
            mock.patch.object(eval_tool.shutil, "which", lambda name: "claude"),
            mock.patch.dict(os.environ, {"PARAOS_HOME": str(self.tmp / "home")}),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    @property
    def runs(self):
        return self.tmp / "home" / "data" / "eval-runs"

    def run_eval(self, *argv, harness=None):
        harness = harness or FakeHarness()
        out = io.StringIO()
        with mock.patch.object(eval_tool.subprocess, "run", harness), \
                contextlib.redirect_stdout(out):
            rc = eval_tool.main(list(argv))
        return rc, harness, out.getvalue()


class FakeHarness:
    """Stands in for subprocess.run: records, per invocation, the cases the plugin it was
    started in holds, the tools it was granted and the skill text it loaded, and writes the
    result file a real run would. `outcome(folder, case)` gives each case's trials, as passed
    flags; the folder is the one run_harness built the plugin in (`before-1`, `after-2`)."""

    def __init__(self, outcome=None):
        self.calls = []
        self.outcome = outcome or (lambda folder, case: [True])

    def __call__(self, cmd, cwd=None, **kwargs):
        plugin = Path(cwd)
        evals = plugin / "evals"
        names = sorted(p.name for p in evals.iterdir() if (p / "case.yaml").is_file())
        grant = []
        if "--allow-tools" in cmd:
            for item in cmd[cmd.index("--allow-tools") + 1:]:
                if item.startswith("--"):
                    break
                grant.append(item)
        out_dir = Path(cmd[cmd.index("--output-dir") + 1])
        out_dir.mkdir(parents=True, exist_ok=True)
        folder = plugin.parent.parent.name
        cases = []
        for n in names:
            flags = self.outcome(folder, n)
            cases.append({"name": n, "aggregates": {"score": 1.0},
                          "arms": {"with": [trial(p, {"g": (p, True)}) for p in flags]}})
        (out_dir / "aggregate-result.json").write_text(json.dumps({
            "suite": {}, "costUsd": 1.5, "durationSeconds": 60, "cases": cases}),
            encoding="utf-8")
        cost = cmd[cmd.index("--max-cost-usd") + 1] if "--max-cost-usd" in cmd else None
        skill = (plugin / "skills" / "para-x" / "SKILL.md").read_text(encoding="utf-8")
        self.calls.append({"cases": names, "grant": grant, "out_dir": out_dir, "cost": cost,
                           "cmd": cmd, "folder": folder, "skill": skill})
        return mock.Mock(returncode=0)


class GrantPerCase(Repo):
    def setUp(self):
        super().setUp()
        self.tools = {
            "reads-only": ["Read", "Glob", "Grep", "Skill"],
            "reads-too": ["Read", "Skill"],
            "needs-shell": ["Read", "Bash"],
            "needs-shell-and-write": ["Bash", "Write", "Skill"],
            "writes": ["Write", "Edit"],
        }
        for name, tools in self.tools.items():
            write_case(self.evals, name, tools, "[shell]" if "Bash" in tools else "[native]")

    def test_a_mocked_server_is_declared_so_its_mock_stands_in(self):
        mocks = eval_tool.EVALS / "reads-only" / "mocks" / "mailserver"
        mocks.mkdir(parents=True)
        (mocks / "search_messages.md").write_text("[]\n", encoding="utf-8")
        plugin = eval_tool.build_plugin(self.tmp / "work")
        declared = json.loads((plugin / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(list(declared["mcpServers"]), ["mailserver"])

    def gated(self, name):
        return [t for t in eval_tool.GATED if t in self.tools[name]]

    def test_each_case_runs_once_with_exactly_its_own_grant(self):
        rc, harness, _ = self.run_eval("--shell")
        self.assertEqual(rc, 0)
        seen = {}
        for call in harness.calls:
            for name in call["cases"]:
                self.assertNotIn(name, seen, f"{name} ran twice")
                seen[name] = call["grant"]
        self.assertEqual(sorted(seen), sorted(self.tools))
        for name, grant in seen.items():
            self.assertEqual(grant, self.gated(name), name)

    def test_one_invocation_per_distinct_grant(self):
        _, harness, _ = self.run_eval("--shell")
        self.assertEqual(sorted(tuple(c["grant"]) for c in harness.calls),
                         sorted({tuple(self.gated(n)) for n in self.tools}))

    def test_results_merge_into_one_run_folder(self):
        _, harness, _ = self.run_eval("--shell")
        out_dir = harness.calls[0]["out_dir"].parent
        merged = json.loads((out_dir / "aggregate-result.json").read_text(encoding="utf-8"))
        self.assertEqual([c["name"] for c in merged["cases"]], sorted(self.tools))
        self.assertEqual(merged["costUsd"], 1.5 * len(harness.calls))
        self.assertEqual(merged["durationSeconds"], 60 * len(harness.calls))

    def test_each_invocation_gets_the_ceiling_share_of_its_cases(self):
        _, harness, _ = self.run_eval("--shell", "--", "--max-cost-usd", "50")
        self.assertEqual({tuple(c["cases"]): c["cost"] for c in harness.calls}, {
            ("reads-only", "reads-too"): "20", ("needs-shell",): "10",
            ("needs-shell-and-write",): "10", ("writes",): "10"})

    def test_one_grant_runs_once_in_the_run_folder_itself(self):
        rc, harness, _ = self.run_eval("--case", "reads-*")
        self.assertEqual(len(harness.calls), 1)
        self.assertEqual(harness.calls[0]["grant"], [])
        self.assertTrue((harness.calls[0]["out_dir"] / "aggregate-result.json").is_file())

    def test_an_operator_grant_applies_to_every_case(self):
        _, harness, _ = self.run_eval("--shell", "--", "--allow-tools", "Write")
        self.assertEqual(len(harness.calls), 1)
        self.assertEqual(sorted(harness.calls[0]["cases"]), sorted(self.tools))

    def test_a_tag_given_before_the_separator_reaches_the_harness(self):
        _, harness, _ = self.run_eval("--tag", "shell", "--shell")
        cmd = harness.calls[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--tag") + 1], "shell")
        self.assertNotIn("native", cmd)

    def test_the_default_judge_is_a_full_model_id(self):
        _, harness, _ = self.run_eval("--shell")
        cmd = harness.calls[0]["cmd"]
        self.assertEqual(cmd[cmd.index("--judge-model") + 1], eval_tool.JUDGE)
        self.assertRegex(eval_tool.JUDGE, r"^claude-[a-z]+-\d")

    def test_each_real_run_appends_one_history_line(self):
        self.run_eval("--shell")
        self.run_eval("--shell")
        lines = eval_tool.read_history(self.runs / eval_tool.HISTORY)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["commit"], "abc1234")
        self.assertEqual(sorted(lines[0]["cases"]), sorted(self.tools))
        self.assertEqual(lines[0]["cases"]["writes"]["passed"], 1)

    def test_a_dry_run_appends_nothing(self):
        self.run_eval("--shell", "--dry-run")
        self.assertFalse((self.runs / eval_tool.HISTORY).exists())

    def test_the_summary_reads_the_runs_before_it(self):
        summary = self.tmp / "summary.md"
        self.run_eval("--shell")
        self.run_eval("--shell", "--summary", str(summary))
        text = summary.read_text(encoding="utf-8")
        self.assertIn("| writes | 1/1 | 1/1 |", text)
        self.assertIn("None, against 1 earlier complete runs on this model.", text)


class History(unittest.TestCase):
    RESULT = {
        "claudeVersion": "2.1.0", "startedAt": "start", "costUsd": 0.61234, "partial": False,
        "cases": [{"name": "a", "arms": {
            "with": [trial(True, {"g1": (True, True), "g2": (True, True), "fired": (False, False)}),
                     trial(False, {"g1": (True, True), "g2": (False, True)}, error="usage limit"),
                     trial(True, {"g1": (True, True), "g2": (False, True)})],
            "without": [trial(False), trial(True), trial(False)]}},
            {"name": "b", "arms": {"with": [trial(True)]}}]}

    def test_a_line_counts_each_case(self):
        line = eval_tool.history_line(self.RESULT, "20990101T000000", "abc1234", "m", {"a"})
        self.assertEqual({k: v for k, v in line.items() if k != "cases"}, {
            "run": "20990101T000000", "startedAt": "start", "commit": "abc1234",
            "claudeVersion": "2.1.0", "model": "m", "judge": None, "partial": False,
            "costUsd": 0.6123})
        self.assertEqual(line["cases"]["a"], {
            "trials": 3, "passed": 2, "graders": {"g1": 2, "g2": 1}, "errors": 1,
            "costUsd": 0.6, "ranUsd": 0.2, "regression": True,
            "without": {"trials": 3, "passed": 1}})
        self.assertEqual(line["cases"]["b"]["regression"], False)
        self.assertNotIn("without", line["cases"]["b"])

    def test_an_unreadable_line_is_skipped(self):
        path = temp(self) / "history.jsonl"
        path.write_text('{"run": "1"}\nnot json\n[1]\n{"run": "2"}\n', encoding="utf-8")
        self.assertEqual([h["run"] for h in eval_tool.read_history(path)], ["1", "2"])
        self.assertEqual(eval_tool.read_history(path.parent / "none.jsonl"), [])

    def test_a_run_without_a_result_has_no_line(self):
        self.assertEqual(eval_tool.run_record(temp(self), set()), (None, None))


class Flags(unittest.TestCase):
    def flag(self, now, earlier, model="m"):
        return dict(eval_tool.flags(entry("now", {"a": now}, model), earlier))

    def test_a_regression_case_short_twice_running(self):
        earlier = [entry("1", {"a": stats(2, regression=True)})]
        self.assertEqual(self.flag(stats(2, regression=True), earlier),
                         {"a": "failing two runs running"})

    def test_an_errored_trial_is_no_miss(self):
        earlier = [entry("1", {"a": stats(2, regression=True, errors=1)})]
        self.assertEqual(self.flag(stats(2, regression=True, errors=1), earlier), {})

    def test_a_capability_case_short_twice_is_only_a_fall_or_nothing(self):
        self.assertEqual(self.flag(stats(2), [entry("1", {"a": stats(2)})]), {})

    def test_no_pass_three_runs_running_is_checked_as_a_broken_test(self):
        earlier = [entry("1", {"a": stats(0)}), entry("2", {"a": stats(0)})]
        self.assertEqual(self.flag(stats(0, regression=True), earlier), {"a": eval_tool.BROKEN})
        self.assertNotEqual(self.flag(stats(0), earlier[1:]).get("a"), eval_tool.BROKEN)

    def test_a_fall_is_information(self):
        self.assertEqual(self.flag(stats(1), [entry("1", {"a": stats(3)})]),
                         {"a": "fell from 3/3 to 1/3, not a finding on its own"})

    def test_a_rate_is_compared_across_different_trial_counts(self):
        self.assertEqual(self.flag(stats(4, trials=6), [entry("1", {"a": stats(2)})]), {})

    def test_partial_other_model_and_errored_runs_are_left_out(self):
        earlier = [entry("1", {"a": stats(3)}), entry("2", {"a": stats(3)}, partial=True),
                   entry("3", {"a": stats(3)}, model="other"),
                   entry("4", {"a": stats(0, errors=3)}), entry("now", {"a": stats(3)})]
        self.assertEqual(eval_tool.past(eval_tool.comparable(entry("now", {}), earlier), "a"),
                         [stats(3)])
        self.assertEqual(self.flag(stats(0, errors=3), earlier), {})

    def test_a_case_first_seen_has_no_flag(self):
        self.assertEqual(self.flag(stats(0), [entry("1", {"b": stats(0)})]), {})


class Summary(unittest.TestCase):
    def summary(self, runs, suite=None, cases=None, regression=None, history=(), **top):
        out_dir = temp(self)
        cases = cases or [{"name": "a", "aggregates": {"score": 1.0}, "arms": {"with": runs}}]
        (out_dir / "aggregate-result.json").write_text(json.dumps({
            "claudeVersion": "2.1.0", "suite": {"judgeModel": "sonnet", **(suite or {})},
            "cases": cases, **top}), encoding="utf-8")
        return eval_tool.summary_markdown(*eval_tool.run_record(out_dir, regression or set()),
                                          history)

    def test_names_the_model_a_kept_trace_ran_on(self):
        trace = temp(self) / "trace.jsonl"
        trace.write_text(json.dumps({"type": "system", "subtype": "hook_started"}) + "\n" +
                         json.dumps({"type": "system", "subtype": "init",
                                     "model": "claude-test-1"}) + "\n", encoding="utf-8")
        self.assertIn("Claude Code 2.1.0, model claude-test-1, judge sonnet",
                      self.summary([{"tracePath": str(trace)}]))

    def test_without_a_trace_names_the_override_or_nothing(self):
        gone = [{"tracePath": "/no/such/trace.jsonl"}]
        self.assertIn("model opus, judge", self.summary(gone, {"modelOverride": "opus"}))
        self.assertIn("model ?, judge", self.summary(gone))

    def test_says_when_the_previous_run_had_another_judge(self):
        gone = [{"tracePath": "/no/such/trace.jsonl"}]
        earlier = dict(entry("1", {"a": stats(3)}, model="?"), judge="haiku")
        self.assertIn("another judge (haiku)", self.summary(gone, history=[earlier]))
        self.assertNotIn("another judge",
                         self.summary(gone, history=[dict(earlier, judge="sonnet")]))

    def test_no_result_says_so(self):
        self.assertIn("No result", eval_tool.summary_markdown(None, None))

    def two_sets(self, history=(), **top):
        ok, g = {"g1": (True, True), "g2": (True, True)}, {"g1": (True, True), "g2": (False, True)}
        return self.summary(None, cases=[
            {"name": "steady", "aggregates": {"delta": 0.5},
             "arms": {"with": [trial(True, ok), trial(False, g), trial(True, ok)]}},
            {"name": "wide", "arms": {"with": [trial(True, g, error="usage limit hit")]}},
        ], regression={"steady"}, history=history, **top)

    def test_the_regression_set_comes_first_in_its_own_table(self):
        text = self.two_sets()
        regression, capability = text.split("### Capability set")
        self.assertIn("### Regression set (must pass every trial)", regression)
        self.assertIn("| steady | 2/3 |", regression)
        self.assertIn("| wide | 0/1 |", capability)
        self.assertNotIn("steady", capability)

    def test_the_header_counts_cases_that_passed_every_trial(self):
        self.assertIn("0 of 2 cases passed every trial that ran. Claude Code 2.1.0",
                      self.two_sets())
        self.assertIn("1 of 1 cases passed every trial that ran.",
                      self.summary([trial(True), trial(False, error="timeout")]))

    def test_each_row_names_its_delta_missed_checks_and_errors(self):
        text = self.two_sets()
        self.assertIn("| steady | 2/3 |  | +0.50 | g2 2/3 |  |", text)
        self.assertIn("| wide | 0/1 |  |  |  | 1: usage limit hit |", text)

    def test_last_run_reads_the_previous_comparable_run(self):
        history = [entry("1", {"steady": stats(1), "wide": stats(0)}, model="?"),
                   entry("2", {"steady": stats(3)}, model="?", partial=True)]
        text = self.two_sets(history)
        self.assertIn("| steady | 2/3 | 1/3 |", text)
        self.assertIn("| wide | 0/1 | 0/3 |", text)

    def test_flags_are_listed(self):
        history = [entry("1", {"steady": stats(1, regression=True)}, model="?")]
        self.assertIn("### Flags\n\n- steady: failing two runs running", self.two_sets(history))

    def test_a_partial_run_carries_no_flags(self):
        text = self.two_sets(partial=True, partialReason="cost ceiling")
        self.assertIn("**Partial run** (cost ceiling)", text)
        self.assertNotIn("### Flags", text)

    def test_an_empty_set_says_so(self):
        text = self.summary([trial(True)], regression=set())
        self.assertIn("No case carries the `regression` tag.", text)
        self.assertIn("Every case is in the regression set.",
                      self.summary([trial(True)], regression={"a"}))


class Touched(Repo):
    def setUp(self):
        super().setUp()
        write(self.evals, "_fixture/kit.sh", 'KIT="$(pwd)/kit"\n')
        write(self.evals, "_fixture/example.sh", 'cp -R "$HERE/examples/vault/." .\n')
        write(self.evals, "_fixture/vault.sh", "mkdir projects\n")
        # A checkout with symlinks off: each link is a one-line file naming its target.
        write(self.evals, "_fixture/kit/base", "../../../base")
        write(self.evals, "_fixture/kit/INSTALL.md", "../../../INSTALL.md")
        source = '. "$(dirname "$0")/../_fixture/{}"\n'.format
        write_case(self.evals, "triage-one", [], "[triage, shell]", source("vault.sh"))
        write_case(self.evals, "triage-two", [], "[triage]", source("vault.sh"))
        write_case(self.evals, "dealsheet-one", [], "[dealsheet]", source("vault.sh"))
        write_case(self.evals, "ingest-one", [], "[ingest]", source("vault.sh"))
        write_case(self.evals, "install-one", [], "[install]", source("kit.sh"))
        write_case(self.evals, "memory-one", [], "[memory]", source("example.sh"))
        self.cases = {n: t for n, (t, _) in eval_tool.selected_cases(None, []).items()}

    def touched(self, *paths):
        names, rules, unmoved = eval_tool.touched_cases(list(paths), self.cases)
        return names, dict(rules), unmoved

    def test_a_skill_selects_its_tag_and_the_kit_readers(self):
        names, rules, _ = self.touched("base/.claude/skills/para-triage/SKILL.md")
        self.assertEqual(rules["para-triage: the cases tagged triage"],
                         ["triage-one", "triage-two"])
        self.assertEqual(rules["the kit: the cases whose setup reads it"], ["install-one"])
        self.assertEqual(names, ["install-one", "triage-one", "triage-two"])

    def test_an_add_on_skill_drops_its_prefix(self):
        names, _, _ = self.touched("addons/real-estate/.claude/skills/property-dealsheet/x.md")
        self.assertEqual(names, ["dealsheet-one"])

    def test_a_multi_vault_skill_maps_and_its_loose_files_do_not(self):
        names, _, unmoved = self.touched("multi-vault/para-ingest/SKILL.md",
                                         "multi-vault/README.md")
        self.assertEqual(names, ["ingest-one"])
        self.assertEqual(unmoved, ["multi-vault/README.md"])

    def test_para_shared_an_untagged_skill_and_a_loose_file_select_every_case(self):
        for path in ("base/.claude/skills/para-shared/drafting.md",
                     "addons/real-estate/.claude/skills/property-reconcile/SKILL.md",
                     "base/.claude/skills/README.md"):
            self.assertEqual(self.touched(path)[0], sorted(self.cases), path)

    def test_the_example_vault_selects_its_readers(self):
        self.assertEqual(self.touched("examples/vault/CLAUDE.md")[0], ["memory-one"])

    def test_the_kit_outside_the_skills_selects_its_readers(self):
        self.assertEqual(self.touched("INSTALL.md")[0], ["install-one"])
        self.assertEqual(self.touched("base/bootstrap-prompt.md")[0], ["install-one"])

    def test_what_neither_plugin_holds_moves_nothing(self):
        paths = ["CHANGELOG.md", "docs/guide.md", "evals/triage-one/prompt.md", "tools/eval.py"]
        self.assertEqual(self.touched(*paths), ([], {}, paths))


class Compare(Repo):
    """--compare against a fake git: REF's tree holds a para-x skill reading `before`."""

    def setUp(self):
        super().setUp()
        for name in ("same", "drops", "wobbles"):
            write_case(self.evals, name, ["Read"], "[x, native]")
        write_case(self.evals, "shelly", ["Bash"], "[x, shell]")
        write_case(self.evals, "other", ["Read"], "[other, native]")
        self.diff = ["base/.claude/skills/para-x/SKILL.md", "CHANGELOG.md"]

        def git(*args):
            if args[0] == "rev-parse":
                return "f" * 40
            if args[:2] == ("diff", "--name-only"):
                return "\n".join(self.diff)
            return ""

        def export(sha, dest):
            write(dest, "base/.claude/skills/para-x/SKILL.md", "before\n")
            (dest / "examples").mkdir()

        for p in (mock.patch.object(eval_tool, "git", git),
                  mock.patch.object(eval_tool, "export_tree", export)):
            p.start()
            self.addCleanup(p.stop)

    # Trials per sitting: drops passes 3/3 before and 1/3 then 2/3 after; wobbles 2/3 then
    # 3/3 before and 3/3 then 2/3 after; same passes everything.
    OUTCOMES = {("before-1", "wobbles"): [True, True, False],
                ("after-1", "drops"): [True, False, False],
                ("after-2", "drops"): [True, True, False],
                ("after-2", "wobbles"): [True, True, False]}

    def outcome(self, folder, case):
        return self.OUTCOMES.get((folder, case), [True, True, True])

    def test_both_sides_run_the_same_cases_on_their_own_skills(self):
        rc, harness, out = self.run_eval("--compare", "stable", harness=FakeHarness(self.outcome))
        self.assertEqual(rc, 0)
        first = [c for c in harness.calls if c["folder"].endswith("-1")]
        self.assertEqual([(c["folder"], c["skill"]) for c in first],
                         [("before-1", "before\n"), ("after-1", "after\n")])
        self.assertEqual(first[0]["cases"], first[1]["cases"])
        self.assertEqual(first[0]["cases"], ["drops", "same", "wobbles"])
        self.assertIn("--threshold 0 --ablation none --runs 3", " ".join(first[0]["cmd"]))
        self.assertIn("leaving out the cases that need a shell, which --shell runs: shelly", out)
        self.assertIn("selected by para-x: the cases tagged x", out)

    def test_cases_that_differ_run_three_more_trials_and_the_counts_add_up(self):
        summary = self.tmp / "summary.md"
        _, harness, out = self.run_eval("--compare", "stable", "--summary", str(summary),
                                        harness=FakeHarness(self.outcome))
        second = [c for c in harness.calls if c["folder"].endswith("-2")]
        self.assertEqual([c["cases"] for c in second], [["drops", "wobbles"]] * 2)
        text = summary.read_text(encoding="utf-8")
        self.assertIn("| drops | 6/6 | 3/6 | g 6/6 to 3/6 | lower |", text)
        self.assertIn("| wobbles | 5/6 | 5/6 |  | same |", text)
        self.assertIn("| same | 3/3 | 3/3 |  | same |", text)
        self.assertEqual(text, (harness.calls[0]["out_dir"].parent / "compare.md")
                         .read_text(encoding="utf-8"))
        self.assertFalse((self.runs / eval_tool.HISTORY).exists())

    def test_the_table_names_the_effort_and_the_cost(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_EFFORT_LEVEL": "low"}):
            _, _, out = self.run_eval("--compare", "stable",
                                      harness=FakeHarness(lambda folder, case: [True] * 3))
        self.assertIn("| same | 3/3 | 3/3 |  | same | 0.10 | 0.10 |", out)
        self.assertIn("0.90 before, 0.90 after. Effort setting on both sides: low.", out)

    def test_a_case_or_tag_overrides_the_touched_selection(self):
        _, harness, out = self.run_eval("--compare", "stable", "--tag", "other")
        self.assertEqual(harness.calls[0]["cases"], ["other"])
        self.assertIn("selected by --tag other: other", out)

    def test_shell_runs_the_shell_cases(self):
        _, harness, _ = self.run_eval("--compare", "stable", "--shell")
        self.assertIn("shelly", {n for c in harness.calls for n in c["cases"]})

    def test_a_dry_run_assembles_both_sides_and_runs_nothing(self):
        harness = FakeHarness()
        out = io.StringIO()
        with mock.patch.object(eval_tool.subprocess, "run", harness), \
                contextlib.redirect_stdout(out):
            self.assertEqual(eval_tool.main(["--compare", "stable", "--dry-run"]), 0)
        self.assertEqual(harness.calls, [])
        self.assertEqual(out.getvalue().count(" plugin eval "), 2)
        self.assertFalse(any(self.runs.iterdir()))

    def test_a_change_that_moves_no_case_compares_nothing(self):
        self.diff = ["docs/guide.md"]
        rc, harness, out = self.run_eval("--compare", "stable")
        self.assertEqual((rc, harness.calls), (0, []))
        self.assertIn("moves no case", out)

    def test_an_unknown_ref_stops(self):
        def missing(*args):
            raise subprocess.CalledProcessError(1, "git")
        with mock.patch.object(eval_tool, "git", missing), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            eval_tool.main(["--compare", "nowhere"])


class Verdicts(unittest.TestCase):
    def test_a_verdict_reads_the_rates(self):
        self.assertEqual(eval_tool.verdict(stats(3), stats(3)), "same")
        self.assertEqual(eval_tool.verdict(stats(3), stats(2)), "lower")
        self.assertEqual(eval_tool.verdict(stats(6, trials=6), stats(5, trials=6)), "within noise")
        self.assertEqual(eval_tool.verdict(stats(6, trials=6), stats(4, trials=6)), "lower")
        self.assertEqual(eval_tool.verdict(stats(2, trials=6), stats(1)), "same")
        self.assertEqual(eval_tool.verdict(stats(1), stats(2)), "higher")
        self.assertEqual(eval_tool.verdict(None, stats(2)), "no result")
        self.assertEqual(eval_tool.verdict(stats(3), stats(0, errors=3)), "no result")
        self.assertEqual(eval_tool.verdict(stats(3), stats(2, errors=1)), "same")

    def test_a_table_marks_regression_cases_errors_and_a_missing_side(self):
        text = eval_tool.compare_markdown("stable", "f" * 40, {
            "a": stats(2, errors=1), "b": stats(3), "d": stats(3)},
            {"a": stats(3), "c": stats(1), "d": stats(2)}, {"a", "d"}, "")
        self.assertIn("Before: the skills at stable (fffffff).", text)
        self.assertIn("| a (regression) | 2/3 | 3/3 |  | same (1 trial errored) |", text)
        self.assertIn("| d (regression) | 3/3 | 2/3 |  | lower, missed a trial |", text)
        self.assertIn("| b | 3/3 |  | | no result |", text)
        self.assertIn("| c |  | 1/3 | | no result |", text)

    def test_a_table_shows_the_cost_per_trial_and_the_totals(self):
        def paid(passed, ran_usd, errored_usd=0, errors=0):
            return dict(stats(passed, errors=errors), costUsd=ran_usd + errored_usd,
                        ranUsd=ran_usd)
        text = eval_tool.compare_markdown(
            "stable", "f" * 40,
            {"a": paid(3, 0.9), "b": paid(2, 0.4, errored_usd=0.5, errors=1), "c": paid(3, 0.6)},
            {"a": paid(3, 1.5), "b": paid(3, 0.9)}, set(), "")
        self.assertIn("| a | 3/3 | 3/3 |  | same | 0.30 | 0.50 |", text)
        # what the errored trial cost is not in the mean of the two that ran
        self.assertIn("| b | 2/3 | 3/3 |  | same (1 trial errored) | 0.20 | 0.30 |", text)
        self.assertIn("| c | 3/3 |  | | no result | 0.20 |  |", text)
        # it is in the total; c has no result after, so its cost is in neither total
        self.assertTrue(text.endswith(
            "Total of the cases with a result on both sides, errored trials included: "
            "1.80 before, 2.40 after. Effort setting on both sides: none, so the model default.\n"),
            text)

    def test_the_cost_of_the_trials_that_ran_is_counted_apart(self):
        case = {"arms": {"with": [trial(True, cost=0.2),
                                  trial(False, error="timed out", cost=0.7)]}}
        found = eval_tool.case_stats(case)
        self.assertEqual((found["costUsd"], found["ranUsd"]), (0.9, 0.2))

    def test_counts_add_grader_by_grader(self):
        first = dict(stats(1, graders={"g": 1}), costUsd=0.3, ranUsd=0.2)
        second = dict(stats(2, graders={"h": 2}), costUsd=0.6, ranUsd=0.6)
        self.assertEqual(eval_tool.add_stats(first, second),
                         {"trials": 6, "passed": 3, "errors": 0, "costUsd": 0.9, "ranUsd": 0.8,
                          "graders": {"g": 1, "h": 2}})


class Git(unittest.TestCase):
    """The functions that read this checkout, on a real throwaway repository."""

    def setUp(self):
        self.tmp = temp(self)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        p = mock.patch.object(eval_tool, "ROOT", self.repo)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(eval_tool, "EVALS", self.repo / "evals")
        p.start()
        self.addCleanup(p.stop)
        fixture_git(self.repo, "init", "-q", "-b", "main")
        write(self.repo, "base/.claude/skills/para-x/SKILL.md", "before\n")
        write(self.repo, "examples/vault/CLAUDE.md", "x\n")
        write(self.repo, "docs/guide.md", "x\n")
        write(self.repo, "evals/_fixture/kit/INSTALL.md", "../../../INSTALL.md")
        write(self.repo, "INSTALL.md", "install\n")
        fixture_git(self.repo, "add", "-A")
        fixture_git(self.repo, "commit", "-q", "-m", "one")
        self.sha = fixture_git(self.repo, "rev-parse", "HEAD").strip()

    def test_a_tree_exports_what_a_plugin_is_built_from(self):
        write(self.repo, "base/.claude/skills/para-x/SKILL.md", "after\n")
        dest = self.tmp / "tree"
        eval_tool.export_tree(self.sha, dest)
        self.assertEqual((dest / "base/.claude/skills/para-x/SKILL.md").read_text(), "before\n")
        self.assertTrue((dest / "examples/vault/CLAUDE.md").is_file())
        self.assertTrue((dest / "INSTALL.md").is_file())
        self.assertFalse((dest / "docs").exists())

    def test_changed_paths_hold_commits_edits_and_new_files(self):
        fixture_git(self.repo, "checkout", "-q", "-b", "change")
        write(self.repo, "docs/guide.md", "y\n")
        fixture_git(self.repo, "commit", "-q", "-am", "two")
        write(self.repo, "INSTALL.md", "edited\n")
        write(self.repo, "base/new.md", "new\n")
        self.assertEqual(eval_tool.changed_paths("main"),
                         ["INSTALL.md", "base/new.md", "docs/guide.md"])

    def test_the_commit_is_the_short_sha(self):
        self.assertTrue(self.sha.startswith(eval_tool.repo_commit()))


class Kit(Repo):
    def test_the_before_plugin_reads_the_kit_from_its_own_tree(self):
        write(self.repo, "INSTALL.md", "after\n")
        kit = self.evals / "_fixture" / "kit"
        kit.mkdir()
        try:
            # In the platform's separator, as git writes a link: Windows cannot follow a link
            # whose target has forward slashes.
            up = os.path.join("..", "..", "..")
            os.symlink(os.path.join(up, "INSTALL.md"), kit / "INSTALL.md")
            os.symlink(os.path.join(up, "base"), kit / "base", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this machine cannot make symlinks")
        source = self.tmp / "tree"
        write(source, "INSTALL.md", "before\n")
        write(source, "base/.claude/skills/para-x/SKILL.md", "before\n")
        plugin = eval_tool.build_plugin(self.tmp / "work", source=source)
        copy = plugin / "evals" / "_fixture" / "kit"
        self.assertEqual((copy / "INSTALL.md").read_text(), "before\n")
        self.assertEqual((copy / "base/.claude/skills/para-x/SKILL.md").read_text(), "before\n")
        self.assertEqual((plugin / "skills/para-x/SKILL.md").read_text(), "before\n")
        self.assertEqual(sorted(t for _, t in eval_tool.kit_links()), ["INSTALL.md", "base"])
        after = eval_tool.build_plugin(self.tmp / "work-after")
        self.assertEqual((after / "evals/_fixture/kit/INSTALL.md").read_text(), "after\n")


class Commands(unittest.TestCase):
    def test_each_trials_shell_commands_are_kept_without_the_plans_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, trace = Path(tmp), Path(tmp) / "trace.jsonl"
            uses = [{"type": "tool_use", "name": "Bash", "input": {"command": "echo k-123 one"}},
                    {"type": "tool_use", "name": "Read", "input": {"file_path": "x"}},
                    {"type": "text", "text": "done"}]
            events = [{"type": "system", "subtype": "init", "model": "m"},
                      {"type": "assistant", "message": {"content": uses}},
                      {"type": "user", "message": {"content": "a printed secret"}}]
            odd = ['"text"', "{broken", '{"message": "x"}', json.dumps({"message": {"content": [
                {"type": "tool_use", "name": "Bash", "input": None}]}}),
                json.dumps({"message": {"content": [
                    {"type": "tool_use", "name": "Bash", "input": {"command": "last \ud800"}}]}})]
            trace.write_text("\n".join([*map(json.dumps, events), *odd]), encoding="utf-8")
            result = {"cases": [{"name": "a", "arms": {"with": [
                {"score": 1, "tracePath": str(trace)}, {"score": 0, "tracePath": None}]}}]}
            write(out, "aggregate-result.json", json.dumps(result))
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "k-123"}):
                eval_tool.write_commands(out)
            text = (out / "commands.md").read_text(encoding="utf-8")
        self.assertIn("## a, with, trial 1, score 1", text)
        self.assertIn("echo *** one", text)
        self.assertIn("last ?", text)   # a line of another shape hides no later command
        self.assertNotIn("trial 2", text)
        self.assertNotIn("secret", text)

    def test_a_run_without_traces_writes_no_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            eval_tool.write_commands(Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])


class SplitCost(unittest.TestCase):
    def test_each_invocation_gets_its_share_of_the_ceiling(self):
        self.assertEqual(eval_tool.split_cost(["--runs", "1", "--max-cost-usd", "40"], 0.5),
                         ["--runs", "1", "--max-cost-usd", "20"])
        self.assertEqual(eval_tool.split_cost(["--max-cost-usd=30"], 1 / 3), ["--max-cost-usd=10"])

    def test_one_invocation_keeps_the_ceiling(self):
        self.assertEqual(eval_tool.split_cost(["--max-cost-usd", "40"], 1), ["--max-cost-usd", "40"])


if __name__ == "__main__":
    unittest.main()
