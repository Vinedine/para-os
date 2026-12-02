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
os.environ["PARAOS_HOME"] = tempfile.mkdtemp()   # no hook a proof fires reads the real one

spec = importlib.util.spec_from_file_location("activity_install", INSTALLER)
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

CLAUDE = ("# Fixture Vault\n\n**Type:** test-vault\n\nA fixture.\n\n"
          "@.claude/para-os/core.md\n@.claude/para-os/sales.md\n\n## Notes\n")
SETTINGS = '{\n  "permissions": {\n    "deny": ["Read(x)"]\n  }\n}\n'
README = ("# scripts\n\n| File | What it is | Config | Writes |\n|------|-----|-----|-----|\n"
          "| `sync.py` | A sync. | None | Notes |\n\nMore text.\n")


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=cwd, check=True, capture_output=True)


class InstallCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="activity-install-"))
        cls.clone = cls.tmp / "para-os"
        for rel in ("para-os/activity.md", "pipeline/activity.py", "pipeline/hooks.json"):
            target = cls.clone / "addons" / "activity" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(HERE.parent / rel, target)
        git(cls.clone, "init", "-q")
        git(cls.clone, "add", "-A")
        git(cls.clone, "commit", "-q", "-m", "fixture")
        cls.shipped = json.loads((HERE / "hooks.json").read_text(encoding="utf-8"))["hooks"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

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
        home = self.tmp / "home"   # the person's own settings are read, never the real ones
        done = subprocess.run([sys.executable, str(INSTALLER), "--vault", str(root),
                               "--clone", str(self.clone), "--commit", commit, *extra],
                              capture_output=True, text=True, timeout=300,
                              env=dict(os.environ, HOME=str(home), USERPROFILE=str(home)))
        return done.returncode, json.loads(done.stdout)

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
        self.assertTrue(out["proof"] and all(p["recorded"] for p in out["proof"]), out["proof"])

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
        settings["hooks"]["PostToolUse"] = [{"hooks": [{"type": "command", "command": "py",
            "args": ["-3", "${CLAUDE_PROJECT_DIR}/resources/scripts/activity.py"]}]}]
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
