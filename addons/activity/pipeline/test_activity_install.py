#!/usr/bin/env python3
"""Tests for activity_install.py, against a throwaway clone holding the module's files.

    python3 test_activity_install.py
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
INSTALLER = HERE / "activity_install.py"

# A proof's hook reads PARAOS_HOME and takes its lock in the temp folder, so this module's tests
# get a folder of their own for both and put the real ones back after.
_VARS = ("PARAOS_HOME", "TMPDIR", "TEMP", "TMP")
_saved = {}


def setUpModule():
    _saved["dir"] = tempfile.TemporaryDirectory()
    _saved["env"] = {name: os.environ.get(name) for name in _VARS}
    for name in _VARS:
        os.environ[name] = _saved["dir"].name


def tearDownModule():
    for name, value in _saved["env"].items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    _saved["dir"].cleanup()

spec = importlib.util.spec_from_file_location("activity_install", INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

CLAUDE = ("# Fixture Vault\n\n**Type:** test-vault\n\nA fixture.\n\n"
          "@.claude/para-os/core.md\n@.claude/para-os/sales.md\n\n## Notes\n")
SETTINGS = '{\n  "permissions": {\n    "deny": ["Read(x)"]\n  }\n}\n'
README = ("# scripts\n\n| File | What it is | Config | Writes |\n|------|-----|-----|-----|\n"
          "| `sync.py` | A sync. | None | Notes |\n\nMore text.\n")


def git(cwd, *args):   # no auto maintenance: its detached run writes into .git during cleanup
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                   cwd=cwd, check=True, capture_output=True)


class InstallCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="activity-install-")
        cls.addClassCleanup(tmp.cleanup)
        cls.tmp = Path(tmp.name)
        cls.clone = cls.tmp / "para-os"
        for rel in ("para-os/activity.md", "pipeline/activity.py", "pipeline/hooks.json"):
            target = cls.clone / "addons" / "activity" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE.parent / rel, target)
        for args in ("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "fixture"):
            git(cls.clone, *args)
        cls.shipped = json.loads((HERE / "hooks.json").read_text(encoding="utf-8"))["hooks"]

    def vault(self, claude=CLAUDE, settings=SETTINGS, readme=README, newline="\n"):
        root = Path(tempfile.mkdtemp(prefix="vault ", dir=self.tmp))
        (root / "areas").mkdir()
        for rel, text in (("CLAUDE.md", claude), (".claude/settings.json", settings),
                          ("resources/scripts/README.md", readme)):
            if text is not None:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_bytes(text.replace("\n", newline).encode("utf-8"))
        return root

    def run_installer(self, root, *extra, commit="HEAD"):
        home = self.tmp / "home"   # the person's own settings and py, never the real ones
        path = os.pathsep.join([str(home / ".local" / "bin"), os.environ.get("PATH", "")])
        done = subprocess.run([sys.executable, str(INSTALLER), "--vault", str(root),
                               "--clone", str(self.clone), "--commit", commit, *extra],
                              capture_output=True, text=True, timeout=300,
                              env=dict(os.environ, HOME=str(home), USERPROFILE=str(home),
                                       PATH=path))
        return done.returncode, json.loads(done.stdout)

    def start(self, args, root, cwd=None):
        """A shipped hook, started as Claude Code starts it, with no shell."""
        path = os.pathsep.join([str(self.tmp / "home" / ".local" / "bin"), os.environ["PATH"]])
        return subprocess.run(["py", *(a.replace("${CLAUDE_PROJECT_DIR}", str(root)) for a in args)],
                              input='{"hook_event_name": "SessionStart"}', capture_output=True,
                              text=True, timeout=120, cwd=cwd, env=dict(os.environ, PATH=path))

    @staticmethod
    def text(root, rel):
        return (root / rel).read_bytes().decode("utf-8")

    def hooks_block(self, root):
        text = self.text(root, ".claude/settings.json")
        found, _ = installer.members(text)
        start, end = next((s, e) for k, s, e in found if k == "hooks")
        return text[start:end]

    def test_a_fresh_install_declares_copies_wires_lists_and_proves(self):
        root = self.vault()
        code, out = self.run_installer(root)
        self.assertEqual(code, 0, out)
        claude = self.text(root, "CLAUDE.md")
        self.assertIn("**Type:** test-vault\n**Modules:** activity\n", claude)
        self.assertIn("@.claude/para-os/sales.md\n@.claude/para-os/activity.md\n", claude)
        for rel, master in installer.FILES.items():
            self.assertEqual((root / rel).read_bytes(),
                             (self.clone / master).read_bytes(), rel)
        settings = self.text(root, ".claude/settings.json")
        self.assertTrue(settings.startswith(SETTINGS[:-3]), "the other keys keep their bytes")
        self.assertEqual(json.loads(settings)["hooks"], self.shipped)
        self.assertIn("| `activity.py` |", self.text(root, "resources/scripts/README.md"))
        self.assertEqual(out["readme"], "row added")
        self.assertEqual(out["proof"], [{"shell": "none", "recorded": True}], out)

        self.assertLess(out["changed"].index(installer.SCRIPT), out["changed"].index(
            installer.SETTINGS), "no hook is wired before the script it starts is there")

    def test_a_hook_whose_script_is_missing_or_not_synced_yet_says_nothing_and_exits_0(self):
        # Claude Code reads Python's own exit 2 for a missing file as a refusal of the prompt.
        root = self.vault()
        self.run_installer(root)   # brings the `py` where this system has none
        (root / installer.SCRIPT).unlink()
        for args in {tuple(h["args"]) for g in self.shipped.values() for h in g[0]["hooks"]}:
            done = self.start(args, root)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def test_a_hook_runs_no_module_of_the_folder_the_session_is_in(self):
        here = Path(tempfile.mkdtemp(prefix="cwd ", dir=self.tmp))
        for name in ("os", "runpy", "json", "tempfile"):
            (here / f"{name}.py").write_text("raise SystemExit(7)\n", encoding="utf-8")
        root = self.vault()
        self.run_installer(root)
        done = self.start(self.shipped["SessionStart"][0]["hooks"][0]["args"], root, cwd=here)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertEqual(len(list((root / "resources/logs/sessions").glob("*.jsonl"))), 1)

    def test_a_second_run_changes_nothing(self):
        root = self.vault()
        self.run_installer(root)
        before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
        code, out = self.run_installer(root)
        self.assertEqual((code, out["changed"], out["readme"]), (0, [], "row present"))
        self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)

    def test_check_names_each_kind_of_drift_and_none_after_an_install(self):
        root = self.vault()
        code, out = self.run_installer(root, "--check")
        self.assertEqual(code, 1)
        self.run_installer(root)
        self.assertEqual(self.run_installer(root, "--check"), (0, dict(out, drift=[])))
        settings = json.loads(self.text(root, ".claude/settings.json"))
        del settings["hooks"]["SessionEnd"]
        settings["hooks"]["PostToolUse"] = [{"hooks": [{"type": "command", "command":
            'py -3 "${CLAUDE_PROJECT_DIR}/resources/scripts/activity.py"; exit 0'}]}]
        (root / ".claude/settings.json").write_text(json.dumps(settings), encoding="utf-8")
        with open(root / installer.SCRIPT, "a", encoding="utf-8") as fh:
            fh.write("# edited\n")
        claude = self.text(root, "CLAUDE.md").replace("@.claude/para-os/activity.md\n", "")
        (root / "CLAUDE.md").write_text(claude, encoding="utf-8")
        local = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command":
                 'python3 "$CLAUDE_PROJECT_DIR/resources/scripts/activity.py"'}]}]}}
        (root / ".claude/settings.local.json").write_text(json.dumps(local), encoding="utf-8")
        code, out = self.run_installer(root, "--check")
        self.assertEqual(code, 1)
        self.assertEqual(sorted((d["kind"], d.get("event") or Path(d["path"]).name)
                                for d in out["drift"]),
                         [("declaration", "CLAUDE.md"), ("elsewhere", "settings.local.json"),
                          ("file", "activity.py"), ("not-wired", "SessionEnd"),
                          ("other-command", "PostToolUse")])

    def test_two_vaults_get_byte_identical_hooks_blocks(self):
        bare = self.vault(settings=None, readme=None)
        old = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command":
               'python3 "$CLAUDE_PROJECT_DIR/resources/scripts/activity.py"'}]}]}}
        older = self.vault(settings=json.dumps(old, indent=2) + "\n")
        for root in (bare, older):
            self.assertEqual(self.run_installer(root)[0], 0)
        self.assertEqual(self.hooks_block(bare), self.hooks_block(older))
        self.assertEqual(json.loads(self.text(older, ".claude/settings.json"))["hooks"],
                         self.shipped)

    def test_a_vault_on_the_shell_form_drifts_and_a_rerun_puts_the_one_form(self):
        root = self.vault()
        self.run_installer(root)
        old = 'py -3 "${CLAUDE_PROJECT_DIR}/resources/scripts/activity.py"; exit 0'
        settings = json.loads(self.text(root, ".claude/settings.json"))
        settings["hooks"] = {e: [{"hooks": [{"type": "command", "command": old}]}]
                             for e in self.shipped}
        (root / ".claude/settings.json").write_text(json.dumps(settings), encoding="utf-8")
        drift = self.run_installer(root, "--check")[1]["drift"]
        self.assertEqual({(d["kind"], d["event"]) for d in drift},
                         {("other-command", e) for e in self.shipped})
        self.assertEqual(self.run_installer(root)[0], 0)
        self.assertEqual(json.loads(self.text(root, ".claude/settings.json"))["hooks"],
                         self.shipped)

    def test_a_ref_still_shipping_the_shell_form_is_wired_and_proved_through_the_shells(self):
        script = '"${CLAUDE_PROJECT_DIR}/resources/scripts/activity.py"'
        old = {e: [{"hooks": [{"type": "command", "command":
               f"py -3 {script}; python3 {script}; exit 0"}]}] for e in self.shipped}
        hooks = self.clone / "addons" / "activity" / "pipeline" / "hooks.json"
        hooks.write_text(json.dumps({"hooks": old}, indent=2) + "\n", encoding="utf-8")
        git(self.clone, "commit", "-q", "-am", "the older form")
        try:
            root = self.vault()
            out = self.run_installer(root)[1]
        finally:
            git(self.clone, "reset", "-q", "--hard", "HEAD~1")
        self.assertEqual(json.loads(self.text(root, ".claude/settings.json"))["hooks"], old)
        self.assertTrue(out["proof"] and all(p["shell"] != "none" for p in out["proof"]), out)

    def test_a_script_with_no_install_py_report_is_named_not_trusted(self):
        root = self.vault()
        (root / installer.SCRIPT).parent.mkdir(parents=True, exist_ok=True)
        for body, want in (("", "no report: the script at this ref has no --install-py"),
                           ("print('not json')", None)):
            (root / installer.SCRIPT).write_text(body + "\n", encoding="utf-8")
            report = installer.install_py(root)
            self.assertEqual(set(report), {"error"})
            if want:
                self.assertEqual(report["error"], want)

    def test_a_system_with_no_py_gets_one_in_the_home_before_the_proof(self):
        code, out = self.run_installer(self.vault())
        self.assertEqual((code, out["proof"]), (0, [{"shell": "none", "recorded": True}]), out)
        if os.name != "nt" and not shutil.which("py"):
            self.assertEqual(Path(out["py"]["py"]), self.tmp / "home" / ".local" / "bin" / "py")

    def test_an_existing_modules_line_and_crlf_are_kept(self):
        claude = CLAUDE.replace("**Type:** test-vault\n", "**Type:** test-vault\n**Modules:** sales\n")
        root = self.vault(claude=claude, newline="\r\n")
        self.assertEqual(self.run_installer(root)[0], 0)
        text = self.text(root, "CLAUDE.md")
        self.assertIn("**Modules:** sales, activity\r\n", text)
        self.assertNotIn("\n", text.replace("\r\n", ""))

    def test_an_empty_settings_object_and_a_readme_with_no_file_table(self):
        root = self.vault(settings="{}\n", readme="# scripts\n\nNo table here.\n")
        code, out = self.run_installer(root)
        self.assertEqual((code, out["readme"]), (0, "no file table"))
        self.assertEqual(json.loads(self.text(root, ".claude/settings.json")),
                         {"hooks": self.shipped})

    def test_no_vault_or_no_readable_ref_exits_before_writing(self):
        self.assertEqual(self.run_installer(self.tmp / "para-os")[0], 3)
        self.assertEqual(self.run_installer(self.vault(), commit="no-such-ref")[0], 4)

    def test_settings_already_wired_keep_their_bytes(self):
        guard = '{\n  "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "g"}]}]}\n}\n'
        root = self.vault(settings=guard)
        self.run_installer(root)
        wired = self.text(root, ".claude/settings.json").replace("\r\n", "\n")
        compact = json.loads(wired)
        compact["hooks"]["PreToolUse"] = [{"hooks": [{"type": "command", "command": "g"}]}]
        (root / ".claude/settings.json").write_text(
            '{"hooks": ' + json.dumps(compact["hooks"]) + "}\n", encoding="utf-8")
        before = (root / ".claude/settings.json").read_bytes()
        code, out = self.run_installer(root)
        self.assertEqual((code, ".claude/settings.json" in out["changed"]), (0, False))
        self.assertEqual((root / ".claude/settings.json").read_bytes(), before)

    def test_a_vault_it_cannot_declare_in_or_whose_settings_do_not_parse_is_left_alone(self):
        for claude, settings, want in ((CLAUDE.replace("**Type:** test-vault\n", ""), SETTINGS, 3),
                                       (CLAUDE, "{not json", 5)):
            root = self.vault(claude=claude, settings=settings)
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(self.run_installer(root)[0], want)
            self.assertEqual({p: p.read_bytes() for p in root.rglob("*") if p.is_file()}, before)

    def test_remove_undoes_an_install_needs_no_ref_and_leaves_the_ledger(self):
        with_sales = CLAUDE.replace("**Type:** test-vault\n",
                                    "**Type:** test-vault\n**Modules:** sales\n")
        for claude, newline in ((CLAUDE, "\n"), (with_sales, "\r\n")):
            with self.subTest(claude=claude):
                root = self.vault(claude=claude, newline=newline)
                before = {rel: self.text(root, rel)
                          for rel in ("CLAUDE.md", "resources/scripts/README.md")}
                self.run_installer(root)
                config = root / "resources/scripts/activity.config.json"
                config.write_text('{"retention_days": 90}', encoding="utf-8")
                day = root / "resources/logs/sessions/20260105-ann-abcd1234.jsonl"
                day.parent.mkdir(parents=True, exist_ok=True)
                day.write_text("{}\n", encoding="utf-8")
                code, out = self.run_installer(root, "--remove", commit="no-such-ref")
                self.assertEqual(code, 0, out)
                self.assertEqual({rel: self.text(root, rel) for rel in before}, before)
                settings = self.text(root, ".claude/settings.json")
                self.assertTrue(settings.startswith(SETTINGS[:-3].replace("\n", newline)))
                self.assertEqual(json.loads(settings), dict(json.loads(SETTINGS), hooks={}))
                gone = [*installer.FILES, "resources/scripts/activity.config.json"]
                self.assertEqual([rel for rel in gone if (root / rel).exists()], [])
                self.assertTrue(day.is_file())
                self.assertEqual(out["changed"], [".claude/settings.json", "CLAUDE.md",
                                                  "resources/scripts/README.md", *gone])
                self.assertEqual(self.run_installer(root, "--remove")[1]["changed"], [])

    def test_remove_takes_every_activity_hook_and_no_other(self):
        guard = {"type": "command", "command": "g"}
        old = {"hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [guard]}],
            "SessionStart": [{"hooks": [guard, {"type": "command", "command":
                             'python3 "$CLAUDE_PROJECT_DIR/resources/scripts/activity.py"'}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "py", "args":
                     ["-3", "${CLAUDE_PROJECT_DIR}\\resources\\scripts\\activity.py"]}]}]}}
        root = self.vault(settings=json.dumps(old, indent=4) + "\n")
        self.run_installer(root)
        self.assertEqual(self.run_installer(root, "--remove")[0], 0)
        self.assertEqual(json.loads(self.text(root, ".claude/settings.json")), {"hooks": {
            "PreToolUse": [{"matcher": "Bash", "hooks": [guard]}],
            "SessionStart": [{"hooks": [guard]}]}})

    def test_remove_names_a_hook_left_elsewhere_and_stops_on_settings_it_cannot_read(self):
        root = self.vault(settings=None, readme=None)
        local = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command":
                 'python3 "$CLAUDE_PROJECT_DIR/resources/scripts/activity.py"'}]}]}}
        (root / ".claude").mkdir()
        (root / ".claude/settings.local.json").write_text(json.dumps(local), encoding="utf-8")
        code, out = self.run_installer(root, "--remove")
        self.assertEqual((code, out["changed"]), (0, []))
        self.assertEqual([Path(p).name for p in out["elsewhere"]], ["settings.local.json"])
        broken = self.vault(settings="{not json", claude=CLAUDE.replace(
            "## Notes", "@.claude/para-os/activity.md\n\n## Notes"))
        before = {p: p.read_bytes() for p in broken.rglob("*") if p.is_file()}
        self.assertEqual(self.run_installer(broken, "--remove")[0], 5)
        self.assertEqual({p: p.read_bytes() for p in broken.rglob("*") if p.is_file()}, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
