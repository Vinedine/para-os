#!/usr/bin/env python3
"""Tests for paraos_install.py, the read-only check of an install. Each one pins a rule of the
script, which is the specification.

    python3 test_paraos_install.py
    py -3 test_paraos_install.py

Standard library only. Every vault, home and skills folder is a temporary directory, except
the example vault, which the script only reads.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "base" / ".claude" / "skills" / "para-shared" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import paraos_install  # noqa: E402
from paraos_install import (  # noqa: E402
    check_hooks, check_python, check_scripts, check_undo, check_vault, find_vault,
    hook_commands, main, report,
)

EXAMPLE = ROOT / "examples" / "belfoot-vault"


def failed(rows):
    return [r for r in rows if r["ok"] is False]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="test-install-")
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.vault = self.tmp / "vault"
        (self.vault / "areas").mkdir(parents=True)
        (self.vault / "CLAUDE.md").write_text("# Vault\n", encoding="utf-8")

    def settings(self, hooks, root=None, name="settings.json"):
        path = (root or self.vault) / ".claude" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"hooks": hooks}), encoding="utf-8")

    def skill_script(self, text):
        folder = self.tmp / "skills" / "para-x" / "scripts"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "x_scan.py").write_text(text, encoding="utf-8")
        return self.tmp / "skills"


class Python(Case):
    def test_an_old_python_fails_with_what_to_install(self):
        self.assertTrue(check_python((3, 9, 0))[0]["ok"])
        old = check_python((3, 8, 10))[0]
        self.assertIs(old["ok"], False)
        self.assertIn("3.9", old["fix"])


class Scripts(Case):
    def test_the_shipped_scripts_start_here(self):
        rows = check_scripts()
        self.assertEqual(failed(rows), [])
        self.assertIn("scripts start", rows[0]["detail"])

    def test_a_script_that_does_not_compile_is_named(self):
        rows = check_scripts(self.skill_script("def broken(:\n"))
        self.assertIn("para-x/scripts/x_scan.py does not start", rows[0]["detail"])

    def test_a_module_this_python_lacks_is_named(self):
        rows = check_scripts(self.skill_script("import json\nimport no_such_module_xyz\n"))
        self.assertEqual(len(rows), 1)
        self.assertIn("imports no_such_module_xyz", rows[0]["detail"])

    def test_a_sibling_module_counts_as_found(self):
        skills = self.skill_script("from helper import thing\n")
        (skills / "para-x" / "scripts" / "helper.py").write_text("thing = 1\n", encoding="utf-8")
        self.assertEqual(failed(check_scripts(skills)), [])

    def test_a_module_in_another_skills_scripts_counts_as_found(self):
        skills = self.skill_script("import other_scan\n")
        (skills / "para-y" / "scripts").mkdir(parents=True)
        (skills / "para-y" / "scripts" / "other_scan.py").write_text("", encoding="utf-8")
        self.assertEqual(failed(check_scripts(skills)), [])

    def test_the_search_path_is_left_as_it_was(self):
        before = list(sys.path)
        check_scripts(self.skill_script("import no_such_module_xyz\n"))
        self.assertEqual(sys.path, before)


class Hooks(Case):
    HOOK = {"SessionStart": [{"hooks": [{"type": "command", "command": "py",
                                         "args": ["-3", "${CLAUDE_PROJECT_DIR}/tool.py"]}]}]}

    def test_reads_a_command_with_args_and_a_shell_line(self):
        line = {"PreToolUse": [{"matcher": "Write", "hooks": [
            {"type": "command", "command": "python3 ~/hook.py --flag"}]}]}
        self.assertEqual(hook_commands({"hooks": self.HOOK}),
                         [("SessionStart", "py", ["-3", "${CLAUDE_PROJECT_DIR}/tool.py"])])
        self.assertEqual(hook_commands({"hooks": line}),
                         [("PreToolUse", "python3", ["~/hook.py", "--flag"])])
        self.assertEqual(hook_commands({"hooks": "nonsense"}), [])

    def test_a_program_this_computer_lacks_fails_once(self):
        self.settings({**self.HOOK, "SessionEnd": self.HOOK["SessionStart"]})
        (self.vault / "tool.py").write_text("", encoding="utf-8")
        rows = check_hooks(self.vault, self.home, which=lambda p: None)
        self.assertEqual(len(rows), 1)
        self.assertIn("starts `py`, which this computer does not have", rows[0]["detail"])

    def test_a_shell_lines_first_word_is_judged_only_when_it_is_an_interpreter(self):
        (self.vault / ".claude" / "hooks").mkdir(parents=True)
        (self.vault / ".claude" / "hooks" / "x.sh").write_text("", encoding="utf-8")
        lines = ["cd . && echo done", "FOO=1 node -v", "if true; then :; fi", "$HOME/bin/python x.py",
                 "uv run x.py", '"$CLAUDE_PROJECT_DIR/.claude/hooks/x.sh"']
        self.settings({"Stop": [{"hooks": [{"type": "command", "command": c} for c in lines]}]})
        self.assertEqual(failed(check_hooks(self.vault, self.home, which=lambda p: None)), [])
        for line in ("node x", "C:/old/python.exe x", '"C:/Program Files/Python311/python.exe" x',
                     "python3.12 x", "PY -3 x", "$CLAUDE_PROJECT_DIR/.venv/bin/python x"):
            self.settings({"Stop": [{"hooks": [{"type": "command", "command": line}]}]})
            self.assertEqual(len(failed(check_hooks(self.vault, self.home, which=lambda p: None))), 1, line)

    def test_a_hook_that_is_a_missing_script_fails(self):
        self.settings({"Stop": [{"hooks": [
            {"type": "command", "command": "$CLAUDE_PROJECT_DIR/.claude/hooks/gone.sh"}]}]})
        rows = failed(check_hooks(self.vault, self.home, which=lambda p: None))
        self.assertEqual(len(rows), 1)
        self.assertIn("gone.sh, which is not there", rows[0]["detail"])

    def test_the_store_placeholder_is_not_python(self):
        self.settings({"Stop": [{"hooks": [{"type": "command", "command": "python3 x"}]}]})
        stub = "C:/Users/x/AppData/Local/Microsoft/WindowsApps/python3.exe"
        rows = check_hooks(self.vault, self.home, which=lambda p: stub)
        self.assertIn("placeholder", rows[0]["detail"])

    def test_a_vault_hooks_missing_script_fails_and_a_users_does_not(self):
        self.settings(self.HOOK)
        self.settings(self.HOOK, root=self.home)
        rows = check_hooks(self.vault, self.home, which=lambda p: "/usr/bin/py")
        self.assertEqual(len(rows), 1)
        self.assertIn("tool.py, which is not there", rows[0]["detail"])
        self.assertIn(str(self.vault), rows[0]["detail"])

    def test_found_programs_and_scripts_pass_with_a_count(self):
        self.settings(self.HOOK)
        (self.vault / "tool.py").write_text("", encoding="utf-8")
        rows = check_hooks(self.vault, self.home, which=lambda p: "/usr/bin/py")
        self.assertEqual(rows, [{"check": "hooks", "ok": True, "fix": "",
                                 "detail": "1 hook commands, each program found"}])

    def test_settings_that_do_not_parse_are_said(self):
        path = self.vault / ".claude" / "settings.local.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        self.assertIn("not valid JSON", check_hooks(self.vault, self.home)[0]["detail"])


class VaultAndUndo(Case):
    def test_the_vault_is_found_from_a_folder_inside_it(self):
        deep = self.vault / "areas" / "it"
        deep.mkdir()
        self.assertEqual(find_vault(deep), self.vault)
        self.assertTrue(check_vault(deep, self.vault)[0]["ok"])

    def test_a_session_outside_a_vault_fails(self):
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        self.assertIsNone(find_vault(outside))
        row = check_vault(outside, None)[0]
        self.assertIs(row["ok"], False)
        self.assertIn("knowledge base", row["fix"])
        self.assertEqual(check_undo(None), [])

    def test_git_is_an_undo_and_without_it_the_answer_is_not_known(self):
        self.assertIsNone(check_undo(self.vault)[0]["ok"])
        (self.vault / ".git").mkdir()
        self.assertTrue(check_undo(self.vault)[0]["ok"])


class Report(Case):
    def test_the_example_vault_passes(self):
        result = report(EXAMPLE, self.home)
        self.assertTrue(result["ok"], result)
        self.assertEqual([c["check"] for c in result["checks"]],
                         ["python", "scripts", "hooks", "vault", "undo"])

    def test_one_failed_check_fails_the_report_and_not_known_does_not(self):
        self.assertTrue(report(self.vault, self.home)["ok"])
        self.assertFalse(report(self.tmp, self.home)["ok"])

    def test_main_prints_one_json_document_and_writes_nothing(self):
        before = sorted(p for p in self.tmp.rglob("*"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["--cwd", str(self.vault), "--home", str(self.home)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())["ok"])
        self.assertEqual(sorted(p for p in self.tmp.rglob("*")), before)
        self.assertIs(paraos_install.SKILLS.name == "skills", True)


if __name__ == "__main__":
    unittest.main()
