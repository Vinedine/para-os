#!/usr/bin/env python3
"""Tests for upgrade_scan.py, whose docstring is the specification: the revision, the file
table and its states, the vault's own file, the retired list, exit codes.

    python3 test_upgrade_scan.py
    py -3 test_upgrade_scan.py

Standard library only. Every vault and clone is synthetic: one throwaway git clone per class,
two revisions deep, `origin/stable` set by `update-ref`, a feature branch beside it.
"""

import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "base" / ".claude" / "skills" / "para-upgrade" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import upgrade_scan  # noqa: E402
from upgrade_scan import build_report, main  # noqa: E402

SCRIPT = SCRIPTS / "upgrade_scan.py"


def write(root, rel, text, newline="\n"):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace("\n", newline).encode("utf-8"))
    return path


def git_in(root, *args):
    # No global excludes (a maintainer ignoring .claude/ drops fixture files), no maintenance.
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "core.autocrlf=false", "-c", "core.excludesFile=",
                           "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args],
                          cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def template(rev, actions="One checkbox per line.", tail=""):
    return (f"# {{{{Vault Name}}}} Vault Conventions\n\n<!-- para-os-template: {rev} -->\n"
            f"**Type:** {{{{vault-type}}}}\n\n## Actions\n\n{actions}\n\n## Memory\n\nFacts.\n{tail}")


def logbook(rev, body):
    return f"#!/usr/bin/env python3\n# para-os-integration: logbook {rev}\nVALUE = {body!r}\n"


MIRROR_OLD = "WALK = 'past errors'\n"
MIRROR_NEW = "# para-os-integration: vault-mirror 2026.10.01\nWALK = 'stop'\n"
FRESH = "# para-os-integration: fresh 2026.11.01\nNEW = 1\n"
RULE = "---\npaths:\n  - \"**\"\n---\n# Filing {}\n"
PREFS = "# Preferences\n\nHow {}.\n\n## Preferences\n\n"
OLD_ENTRY = "## 2026.09.01\n\n- Start a notes log: `notes/`\n"
NEW_ENTRY = ("## 2026.10.01\n\n- Move each deal note to its deal folder: `notes/`\n"
             "- In a sales vault, add a `**Stage:**` line: each deal brief  \n"
             "Retired: `.claude/skills/para-notes/*.md`, `triage/README.md`\n\n")

REV_A = {
    "CHANGELOG.md": "# Changelog\n\n" + OLD_ENTRY,
    "base/CLAUDE.md.template": template("2026.09.01"),
    "base/bootstrap-prompt.md": "# Bootstrap\n",
    "base/README.md.template": "# {{Vault Name}}\n",
    "base/.gitignore": "*.pyc\n",
    "base/projects/README.md": "# projects\n\n<!-- Placeholder so the folder exists. -->\n",
    "base/triage/README.md": "# Triage\n",
    "base/.claude/settings.json": '{"autoMemoryEnabled": false}\n',
    "base/.claude/rules/filing.md": RULE.format("v1"),
    "base/.claude/rules/prefs.md": PREFS.format("v1"),
    "base/.claude/skills/para-notes/SKILL.md": "# Notes v1\n",
    "base/.claude/skills/para-notes/old.md": "Old.\n",
    "base/.claude/skills/para-shared/scripts/lib.py": "LIB = 1\n",
    "integrations/logbook/logbook.py": logbook("2026.09.01", "v1"),
    "integrations/vault-mirror/mirror.py": MIRROR_OLD,
    "integrations/vault-mirror/test_mirror.py": "TESTS = 1\n",
    "addons/sales/CLAUDE.md.sections": "<!-- sales -->\n\n## Deals\n\nDeals v1.\n",
    "addons/sales/.claude/rules/deal.md": "---\npaths:\n  - \"deals/**\"\n---\n# Deal\n",
    "addons/sales/.claude/skills/deal-skill/SKILL.md": "# Deal skill\n",
    "addons/sales/skeleton/resources/deals/README.md": "# Deals\n",
    "addons/sales/pipeline/tally.py": "# para-os-integration: sales 2026.09.01\n",
    "multi-vault/para-ingest/SKILL.md": "# Ingest\n",
    "multi-vault/vaults.json.template": "[]\n",
    "examples/shop/.claude/rules/filing.md": RULE.format("ours"),
}
REV_B = {
    "CHANGELOG.md": "# Changelog\n\n" + NEW_ENTRY + OLD_ENTRY,
    "base/CLAUDE.md.template": template("2026.10.01", "One checkbox per line.\n\nAreas too.",
                                        "\n## Language\n\nEnglish.\n"),
    "base/.claude/rules/filing.md": RULE.format("v2"),
    "base/.claude/rules/prefs.md": PREFS.format("v2"),
    "base/.claude/skills/para-notes/SKILL.md": "# Notes v2\n",
    "base/.claude/skills/para-notes/references/new.md": "New.\n",
    "base/.claude/skills/para-prep/SKILL.md": "# Prep\n",
    "integrations/logbook/logbook.py": logbook("2026.10.01", "v2"),
    "integrations/vault-mirror/mirror.py": MIRROR_NEW,
    "addons/sales/CLAUDE.md.sections": "<!-- sales -->\n\n## Deals\n\nDeals v2.\n",
}


def build_clone(root):
    git_in(root, "init", "-q", "-b", "main")
    for rel, text in REV_A.items():
        write(root, rel, text)
    git_in(root, "add", "-A")
    git_in(root, "commit", "-q", "-m", "2026.09.01")
    for rel, text in REV_B.items():
        write(root, rel, text)
    git_in(root, "rm", "-q", "base/.claude/skills/para-notes/old.md", "base/triage/README.md")
    git_in(root, "add", "-A")
    git_in(root, "commit", "-q", "-m", "2026.10.01")
    git_in(root, "update-ref", "refs/remotes/origin/stable", "HEAD")
    git_in(root, "checkout", "-q", "-b", "feat/next")
    write(root, "base/.claude/skills/para-notes/SKILL.md", "# Notes v3\n")
    git_in(root, "commit", "-q", "-am", "next")
    git_in(root, "checkout", "-q", "main")


def vault_md(marker, header=""):
    head = f"<!-- para-os-template: {marker} -->\n" if marker else ""
    return f"# Shop Vault Conventions\n\n{head}**Type:** vault\n{header}\n## Actions\n\nOurs.\n"


class CloneCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="upgrade-scan-")).resolve()
        cls.clone = cls.tmp / "para-os"
        cls.clone.mkdir()
        build_clone(cls.clone)
        cls.rev_a = git_in(cls.clone, "rev-parse", "main~1")
        cls.rev_b = git_in(cls.clone, "rev-parse", "main")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def vault(cls, name, marker="2026.09.01", files=(), header=""):
        root = cls.tmp / name
        for d in ("projects", "areas"):
            (root / d).mkdir(parents=True, exist_ok=True)
        write(root, "CLAUDE.md", vault_md(marker, header))
        for rel, text in dict(files).items():
            write(root, rel, text)
        return root

    @classmethod
    def scan(cls, vault, ref=None, user=None, clone="default"):
        return build_report(vault, cls.clone if clone == "default" else clone, ref,
                            user or cls.tmp / "no-user", cls.tmp / "no-home" / "para-os")

    @staticmethod
    def states(report):
        return {r["path"]: r["state"] for r in report["files"]}


class BehindCase(CloneCase):
    """One vault on 2026.09.01 declaring sales, with a skill run from the user level."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.tmp / "user-skills"
        write(cls.user, "para-ingest/SKILL.md", "# Ingest, mine\n")
        write(cls.user, "para-notes/old.md", "Old.\n")
        cls.v = cls.vault("behind", header="**Modules:** sales\n", files={
            ".claude/skills/para-notes/SKILL.md": "# Notes v1\n",
            ".claude/skills/para-notes/old.md": "Old.\n",
            ".claude/skills/para-shared/scripts/lib.py": "LIB = 1\n",
            ".claude/rules/filing.md": RULE.format("v1"),
            ".claude/rules/deal.md": "---\npaths:\n  - \"deals/**\"\n---\n# Our deals\n",
            "projects/refit/brief.md": "# Refit\n",
            "resources/scripts/logbook.py": logbook("2026.09.01", "v1"),
            "resources/scripts/other.py": "# para-os-integration: nonesuch 2026.09.01\n",
            "resources/scripts/tally.py": "# para-os-integration: sales 2026.09.01, ours\n",
            "triage/README.md": "# Triage\n",
        })
        write(cls.v, ".claude/rules/filing.md", RULE.format("v1"), newline="\r\n")
        cls.report, cls.code = cls.scan(cls.v, user=cls.user)

    def test_answers(self):
        self.assertEqual(self.code, 0)
        self.assertEqual(self.report["clone"]["commit"], self.rev_b)
        self.assertEqual(self.report["clone"]["ref"], "origin/stable")

    def test_the_revision_collects_each_entry_after_the_vault_s_with_its_lines(self):
        rev = self.report["revision"]
        self.assertEqual((rev["vault"], rev["master"], rev["verdict"]),
                         ("2026.09.01", "2026.10.01", "behind"))
        self.assertEqual(rev["entries"], [{"revision": "2026.10.01", "reactions": [
            "Move each deal note to its deal folder: `notes/`",
            "In a sales vault, add a `**Stage:**` line: each deal brief"]}])

    def test_each_kit_file_is_classified_by_hash(self):
        user = str(self.user.resolve())
        self.assertEqual(self.states(self.report), {
            ".claude/rules/deal.md": "edited",
            ".claude/rules/filing.md": "untouched",
            ".claude/rules/prefs.md": "missing",
            ".claude/settings.json": "missing",
            ".claude/skills/deal-skill/SKILL.md": "missing",
            ".claude/skills/para-notes/SKILL.md": "untouched",
            ".claude/skills/para-notes/old.md": "retired",
            ".claude/skills/para-notes/references/new.md": "missing",
            ".claude/skills/para-prep/SKILL.md": "missing",
            "resources/scripts/logbook.py": "untouched",
            "resources/scripts/other.py": "no-master",
            "resources/scripts/tally.py": "edited",
            "triage/README.md": "retired",
            str(Path(user, "para-ingest", "SKILL.md")): "edited",
            str(Path(user, "para-notes", "old.md")): "retired",
            str(Path(user, "para-shared", "scripts", "lib.py")): "missing",
        })

    def test_rows_name_their_kind_and_master(self):
        rows = {r["path"]: r for r in self.report["files"]}
        self.assertEqual((rows["resources/scripts/logbook.py"]["kind"],
                          rows["resources/scripts/logbook.py"]["master"]),
                         ("integration", "integrations/logbook/logbook.py"))
        self.assertEqual(rows["resources/scripts/tally.py"]["master"], "addons/sales/pipeline/tally.py")
        self.assertEqual(rows[".claude/rules/deal.md"]["kind"], "rule")
        self.assertIsNone(rows["triage/README.md"]["kind"])
        self.assertIsNone(rows[".claude/skills/para-notes/old.md"]["master"])

    def test_an_edited_copy_carries_the_diff_from_its_master(self):
        row = next(r for r in self.report["files"] if r["path"] == ".claude/rules/deal.md")
        self.assertIn("+# Our deals", row["diff"])
        self.assertNotIn("diff", next(r for r in self.report["files"] if r["state"] != "edited"))

    def test_the_snapshot_covers_claude_md_and_every_listed_file(self):
        snap = self.report["snapshot"]
        self.assertIn(str(self.v / "CLAUDE.md"), snap)
        self.assertIn(str(self.v / ".claude" / "settings.json"), snap)
        self.assertIsNone(snap[str(self.v / ".claude" / "settings.json")])
        self.assertEqual(len(snap), len(self.report["files"]) + 1)

    def test_the_output_has_under_30_keys(self):
        keys = set()

        def walk(node, prefix):
            if isinstance(node, list):
                for item in node:
                    walk(item, prefix)
            elif isinstance(node, dict):
                for k, v in node.items():
                    keys.add(prefix + k)
                    if prefix + k != "snapshot":   # its keys are paths, not fields
                        walk(v, prefix + k + ".")
        walk(json.loads(json.dumps(self.report)), "")
        self.assertLess(len(keys), 30, sorted(keys))


class StatesCase(CloneCase):
    def test_a_copy_from_another_branch_is_edited_never_untouched(self):
        v = self.vault("branch", files={".claude/skills/para-notes/SKILL.md": "# Notes v3\n"})
        self.assertEqual(self.states(self.scan(v)[0])[".claude/skills/para-notes/SKILL.md"],
                         "edited")

    def test_a_copy_of_bytes_the_kit_held_only_at_another_path_is_edited(self):
        v = self.vault("elsewhere", files={".claude/rules/filing.md": RULE.format("ours")})
        self.assertEqual(self.states(self.scan(v)[0])[".claude/rules/filing.md"], "edited")

    def test_a_skill_the_vault_runs_from_the_user_level_is_compared_there(self):
        user = self.tmp / "user-level"
        write(user, "para-notes/SKILL.md", "# Notes v2\n")
        v = self.vault("user-only")
        files = self.scan(v, user=user)[0]["files"]
        self.assertIn(str((user / "para-notes" / "references" / "new.md").resolve()),
                      [r["path"] for r in files])
        self.assertFalse(any(r["path"].startswith(".claude/skills") for r in files))

    def test_a_user_level_skill_is_compared_with_the_user_level_shared_library_it_imports(self):
        user = self.tmp / "user-and-vault"
        write(user, "para-notes/SKILL.md", "# Notes v2\n")
        write(user, "para-shared/scripts/lib.py", "LIB = 0\n")
        v = self.vault("vault-shared", files={".claude/skills/para-shared/scripts/lib.py": "LIB = 0\n"})
        states = self.states(self.scan(v, user=user)[0])
        self.assertEqual(states[str((user / "para-shared" / "scripts" / "lib.py").resolve())],
                         "edited")
        self.assertEqual(states[".claude/skills/para-shared/scripts/lib.py"], "edited")

    def test_a_skill_both_homes_hold_is_compared_in_each(self):
        user = self.tmp / "user-stale"
        write(user, "para-notes/SKILL.md", "# Notes v1\n")
        v = self.vault("vault-current", files={".claude/skills/para-notes/SKILL.md": "# Notes v2\n",
                                              ".claude/skills/para-notes/references/new.md": "New.\n"})
        states = self.states(self.scan(v, user=user)[0])
        self.assertEqual(states[str((user / "para-notes" / "SKILL.md").resolve())], "untouched")
        self.assertNotIn(".claude/skills/para-notes/SKILL.md", states)

    def test_a_user_level_copy_never_hides_a_skill_missing_from_the_bundled_ones(self):
        user = self.tmp / "user-prep"
        write(user, "para-prep/SKILL.md", "# Prep, mine\n")
        v = self.vault("vault-no-prep", files={".claude/skills/para-notes/SKILL.md": "# Notes v2\n",
                                              ".claude/skills/para-notes/references/new.md": "New.\n"})
        states = self.states(self.scan(v, user=user)[0])
        self.assertEqual(states[".claude/skills/para-prep/SKILL.md"], "missing")
        self.assertEqual(states[str((user / "para-prep" / "SKILL.md").resolve())], "edited")

    def test_a_vault_bundling_no_kit_skill_takes_none_beside_the_user_level_ones(self):
        user = self.tmp / "user-runs-all"
        write(user, "para-notes/SKILL.md", "# Notes v2\n")
        write(user, "para-ingest/SKILL.md", "# Ingest\n")
        v = self.vault("vault-no-skill", files={".claude/skills/para-shared/scripts/lib.py": "LIB = 1\n",
                                               ".claude/skills/para-ingest/SKILL.md": "# Ingest\n"})
        paths = [r["path"] for r in self.scan(v, user=user)[0]["files"]]
        self.assertIn(str((user / "para-prep" / "SKILL.md").resolve()), paths)
        self.assertFalse(any(p.startswith(".claude/skills/para-") and "para-shared" not in p
                             for p in paths), paths)

    def test_a_copy_that_only_adds_lines_to_its_master_has_nothing_to_take(self):
        v = self.vault("adds", files={".claude/rules/filing.md": RULE.format("v2") + "Ours.\n"})
        self.assertNotIn(".claude/rules/filing.md", self.states(self.scan(v)[0]))

    def test_an_older_kit_text_with_lines_of_the_vault_s_own_is_offered_as_untouched(self):
        v = self.vault("older-adds", files={".claude/rules/prefs.md": PREFS.format("v1") + "- Short.\n"})
        row = next(r for r in self.scan(v)[0]["files"] if r["path"] == ".claude/rules/prefs.md")
        self.assertEqual((row["state"], row["own"]), ("untouched", ["- Short."]))
        self.assertNotIn("diff", row)

    def test_a_vault_line_whose_neighbour_the_kit_changed_stays_edited_and_is_named(self):
        text = PREFS.format("v1").replace("How v1.\n", "How v1.\nAnd ours.\n")
        v = self.vault("older-moved", files={".claude/rules/prefs.md": text + "- Short.\n"})
        row = next(r for r in self.scan(v)[0]["files"] if r["path"] == ".claude/rules/prefs.md")
        self.assertEqual((row["state"], row["own"]), ("edited", ["And ours.", "- Short."]))
        self.assertIn("+And ours.", row["diff"])

    def test_an_edited_copy_that_is_no_kit_text_plus_lines_names_none(self):
        v = self.vault("not-added", files={".claude/rules/prefs.md": "Ours.\n"})
        row = next(r for r in self.scan(v)[0]["files"] if r["path"] == ".claude/rules/prefs.md")
        self.assertEqual(row["state"], "edited")
        self.assertNotIn("own", row)

    def test_settings_that_only_add_keys_and_entries_have_nothing_to_take(self):
        ours = {"autoMemoryEnabled": False, "permissions": {"deny": ["mcp__*__send_message"]}}
        v = self.vault("settings-adds", files={".claude/settings.json": json.dumps(ours, indent=2)})
        self.assertNotIn(".claude/settings.json", self.states(self.scan(v)[0]))

    def test_settings_that_change_a_kit_value_or_do_not_parse_are_edited(self):
        for name, text in (("settings-changes", '{"autoMemoryEnabled": true}\n'),
                           ("settings-broken", '{"autoMemoryEnabled": false,\n')):
            v = self.vault(name, files={".claude/settings.json": text})
            self.assertEqual(self.states(self.scan(v)[0])[".claude/settings.json"], "edited")

    def test_an_unmarked_copy_at_an_install_path_is_compared_with_its_master(self):
        v = self.vault("unmarked", files={
            "resources/scripts/vault-mirror/mirror.py": MIRROR_OLD,
            "resources/scripts/logbook.py": "VALUE = 'ours'\n",
            "resources/scripts/test_mirror.py": "TESTS = 1\n",
            "resources/scripts/notes/mirror.py": MIRROR_OLD,
        })
        rows = {r["path"]: (r["kind"], r["master"], r["state"]) for r in self.scan(v)[0]["files"]}
        self.assertEqual(rows["resources/scripts/vault-mirror/mirror.py"],
                         ("integration", "integrations/vault-mirror/mirror.py", "untouched"))
        self.assertEqual(rows["resources/scripts/logbook.py"],
                         ("integration", "integrations/logbook/logbook.py", "edited"))
        self.assertNotIn("resources/scripts/test_mirror.py", rows)
        self.assertNotIn("resources/scripts/notes/mirror.py", rows)

    def test_a_vault_with_no_skill_home_gets_no_skill_rows(self):
        v = self.vault("no-skills")
        self.assertFalse(any(r["kind"] == "skill" for r in self.scan(v)[0]["files"]))

    def test_a_long_diff_is_capped(self):
        v = self.vault("long", files={".claude/rules/filing.md": "x\n" * 300})
        row = next(r for r in self.scan(v)[0]["files"] if r["path"] == ".claude/rules/filing.md")
        self.assertTrue(row["diff"].endswith("more lines\n"))
        self.assertEqual(row["diff"].count("\n"), upgrade_scan.DIFF_CAP + 1)

    def retire(self, name, line, shipped):
        """A copy of the clone that shipped `shipped` {path: text}, then retired it on `line`."""
        clone = self.tmp / name
        shutil.copytree(self.clone, clone)
        for rel, text in shipped.items():
            write(clone, rel, text)
        git_in(clone, "add", "-A")
        git_in(clone, "commit", "-q", "-m", "ship")
        git_in(clone, "rm", "-q", *shipped)
        write(clone, "CHANGELOG.md", REV_B["CHANGELOG.md"].replace("`triage/README.md`", line))
        git_in(clone, "commit", "-q", "-am", "retire")
        return clone

    def test_a_retired_file_holding_bytes_the_kit_shipped_stays_retired(self):
        v = self.vault("retired-shipped")
        write(v, ".claude/skills/para-notes/old.md", "Old.\n", newline="\r\n")
        self.assertEqual(self.states(self.scan(v)[0])[".claude/skills/para-notes/old.md"], "retired")

    def test_a_retired_file_the_vault_rewrote_is_its_own(self):
        v = self.vault("retired-own", files={".claude/skills/para-notes/old.md": "Ours now.\n"})
        row = next(r for r in self.scan(v)[0]["files"]
                   if r["path"] == ".claude/skills/para-notes/old.md")
        self.assertEqual((row["kind"], row["master"], row["state"]), ("skill", None, "own"))

    def test_a_no_master_file_a_retired_line_names_is_retired(self):
        text = "# para-os-integration: nonesuch 2026.09.01\n"
        clone = self.retire("retire-integration-clone", "`resources/scripts/other.py`",
                            {"integrations/nonesuch/other.py": text})
        v = self.vault("retire-int", files={"resources/scripts/other.py": text})
        states = self.states(self.scan(v, ref="main", clone=clone)[0])
        self.assertEqual(states["resources/scripts/other.py"], "retired")

    def test_a_folder_named_by_a_retired_line_retires_every_file_under_it(self):
        clone = self.retire("retire-clone", "`resources/old/`, `../escape.md`",
                            {"base/resources/old/a/b.md": "B\n", "base/resources/old/c.md": "C\n"})
        write(self.tmp, "escape.md", "Outside the vault.\n")
        v = self.vault("retire", files={"resources/old/a/b.md": "B\n", "resources/old/c.md": "C\n"})
        states = self.states(self.scan(v, ref="main", clone=clone)[0])
        self.assertEqual(states["resources/old/a/b.md"], "retired")
        self.assertEqual(states["resources/old/c.md"], "retired")
        self.assertFalse(any("escape" in path for path in states))


class AheadCase(CloneCase):
    """origin/main past stable: two commits rewriting a skill file, one adding an integration."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.main = cls.tmp / "with-main"
        shutil.copytree(cls.clone, cls.main)
        for text in ("# Notes v2.1\n", "# Notes v2.2\n"):
            write(cls.main, "base/.claude/skills/para-notes/SKILL.md", text)
            git_in(cls.main, "commit", "-q", "-am", text)
        write(cls.main, "integrations/fresh/fresh.py", FRESH)
        git_in(cls.main, "add", "-A")
        git_in(cls.main, "commit", "-q", "-m", "fresh")
        git_in(cls.main, "update-ref", "refs/remotes/origin/main", "HEAD")

    def row(self, name, text, clone=None, newline="\n"):
        v = self.vault(name)
        write(v, ".claude/skills/para-notes/SKILL.md", text, newline)
        return next(r for r in self.scan(v, clone=clone or self.main)[0]["files"]
                    if r["path"] == ".claude/skills/para-notes/SKILL.md")

    def test_bytes_main_holds_or_held_beyond_the_ref_are_ahead_with_no_diff(self):
        for name, text, newline in (("main-now", "# Notes v2.2\n", "\n"),
                                    ("main-then", "# Notes v2.1\n", "\r\n")):
            row = self.row(name, text, newline=newline)
            self.assertEqual(row["state"], "ahead", name)
            self.assertNotIn("diff", row)

    def test_bytes_main_never_held_stay_edited(self):
        self.assertEqual(self.row("main-never", "# Notes v3\n")["state"], "edited")

    def test_without_origin_main_a_copy_from_main_is_edited(self):
        self.assertEqual(self.row("no-main", "# Notes v2.2\n", clone=self.clone)["state"], "edited")

    def test_an_integration_only_main_ships_is_ahead(self):
        files = {"resources/scripts/fresh.py": FRESH}
        for clone, state in ((self.main, "ahead"), (self.clone, "no-master")):
            report, _ = self.scan(self.vault(f"fresh-{state}", files=files), clone=clone)
            self.assertEqual(self.states(report)["resources/scripts/fresh.py"], state)


class RevisionCase(CloneCase):
    def test_equal_has_no_entries(self):
        report, _ = self.scan(self.vault("equal", marker="2026.10.01",
                                         header="**Modules:** nonesuch\n"))
        self.assertEqual(report["revision"]["verdict"], "equal")
        self.assertEqual(report["revision"]["entries"], [])

    def test_ahead_is_named(self):
        report, _ = self.scan(self.vault("ahead", marker="2026.11.01"))
        self.assertEqual(report["revision"]["verdict"], "ahead")

    def test_no_marker_collects_every_entry(self):
        report, _ = self.scan(self.vault("unstamped", marker=None))
        self.assertEqual(report["revision"]["verdict"], "no-marker")
        self.assertEqual([e["revision"] for e in report["revision"]["entries"]],
                         ["2026.10.01", "2026.09.01"])

    def test_a_named_ref_is_read(self):
        report, code = self.scan(self.vault("named"), ref="main~1")
        self.assertEqual((code, report["revision"]["verdict"]), (0, "equal"))


CORE_OLD = "# Core\n\n<!-- para-os-template: 2026.10.01 -->\nFixed rules.\n"
CORE = ("# Core\n\n<!-- para-os-template: 2026.11.01 -->\nFixed rules.\n\nOne checkbox per line.\n\n"
        "| Bucket | State |\n|---|---|\n| `projects/` | open |\n| `archive/` | closed |\n")
SALES = "# Sales\n\nA deal is won on money.\n"
OWN = """# Shop Vault Conventions

**Type:** vault
**Modules:** sales

@.claude/para-os/core.md
@.claude/para-os/sales.md

## Actions

One checkbox per line.
Ours alone.
A deal is won on money.
Facts.
{{One checkbox per line.}}

```
One checkbox per line.
```

| Bucket | State |
|---|---|
| `projects/` | open |
| `archive/` | closed |

| Bucket | State |
|---|---|
| `projects/` | open |
| `archive/` | ours |
"""


class CoreCase(CloneCase):
    """The kit two commits on: a core stamped 2026.10.01, then the one stamped 2026.11.01
    with the sales module's fixed file beside it, the earlier revision tagged."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kit = cls.tmp / "with-core"
        shutil.copytree(cls.clone, cls.kit)
        git_in(cls.kit, "tag", "2026.10.01", "main")
        write(cls.kit, "base/.claude/para-os/core.md", CORE_OLD)
        git_in(cls.kit, "add", "-A")
        git_in(cls.kit, "commit", "-q", "-m", "core")
        write(cls.kit, "base/.claude/para-os/core.md", CORE)
        write(cls.kit, "addons/sales/para-os/sales.md", SALES)
        write(cls.kit, "CHANGELOG.md", "# Changelog\n\n## 2026.11.01\n\n- Convert: `CLAUDE.md`\n\n"
              + NEW_ENTRY + OLD_ENTRY)
        git_in(cls.kit, "add", "-A")
        git_in(cls.kit, "commit", "-q", "-m", "2026.11.01")
        git_in(cls.kit, "update-ref", "refs/remotes/origin/stable", "HEAD")

    def on_two_files(self, name, core=CORE, own=OWN):
        root = self.vault(name, marker=None, files={
            ".claude/para-os/core.md": core, ".claude/para-os/sales.md": SALES})
        write(root, "CLAUDE.md", own)
        return root

    def report(self, vault):
        return self.scan(vault, clone=self.kit)[0]

    def test_the_master_s_revision_is_the_core_s_stamp_and_a_vault_without_one_takes_it(self):
        report = self.report(self.vault("not-yet", marker="2026.10.01", header="**Modules:** sales\n"))
        rev = report["revision"]
        self.assertEqual((rev["vault"], rev["master"], rev["verdict"]),
                         ("2026.10.01", "2026.11.01", "behind"))
        rows = {r["path"]: (r["kind"], r["master"], r["state"]) for r in report["files"]}
        self.assertEqual(rows[".claude/para-os/core.md"],
                         ("core", "base/.claude/para-os/core.md", "missing"))
        self.assertEqual(rows[".claude/para-os/sales.md"],
                         ("core", "addons/sales/para-os/sales.md", "missing"))

    def test_a_vault_on_two_files_reads_its_revision_from_its_core(self):
        report = self.report(self.on_two_files("current"))
        self.assertEqual(report["revision"]["verdict"], "equal")
        self.assertFalse([r for r in report["files"] if r["kind"] == "core"])
        behind = self.report(self.on_two_files("older", core=CORE_OLD))
        self.assertEqual((behind["revision"]["vault"], behind["revision"]["verdict"]),
                         ("2026.10.01", "behind"))
        self.assertEqual(self.states(behind)[".claude/para-os/core.md"], "untouched")

    def test_a_core_holding_a_line_of_the_vault_s_own_is_edited_and_copied_whole(self):
        vault = self.on_two_files("written-in", core=CORE + "\nOur own rule.\n")
        row = next(r for r in self.report(vault)["files"] if r["kind"] == "core")
        self.assertEqual(row["state"], "edited")
        self.assertNotIn("own", row)
        commit = git_in(self.kit, "rev-parse", "main")
        self.assertIsNone(upgrade_scan.copy(self.kit, commit, row["master"], vault / row["path"]))
        self.assertEqual((vault / row["path"]).read_text(encoding="utf-8"), CORE)

    def test_a_line_a_kit_file_holds_word_for_word_is_a_repeat(self):
        own = self.report(self.on_two_files("repeats"))["own"]
        self.assertEqual([(r["text"], r["in"]) for r in own["repeats"]], [
            ("One checkbox per line.", "base/.claude/para-os/core.md"),
            ("A deal is won on money.", "addons/sales/para-os/sales.md"),
            ("| `projects/` | open |", "base/.claude/para-os/core.md"),
            ("| `archive/` | closed |", "base/.claude/para-os/core.md")])
        self.assertEqual([r["line"] for r in own["repeats"]][:2], [11, 13])

    def test_a_file_still_carrying_its_stamp_is_also_read_against_that_revision_s_template(self):
        vault = self.vault("stamped", marker="2026.10.01", header="**Modules:** sales\n")
        write(vault, "CLAUDE.md", vault_md("2026.10.01", "**Modules:** sales\n")
              + "Facts.\nDeals v2.\nOne checkbox per line.\n")
        rows = self.report(vault)["own"]["repeats"]
        self.assertEqual({r["text"] for r in rows if r.get("retired")}, {"Facts.", "Deals v2."})
        found = {r["text"]: r["in"] for r in rows}
        self.assertEqual(found, {
            "Facts.": "base/CLAUDE.md.template at 2026.10.01",
            "Deals v2.": "addons/sales/CLAUDE.md.sections at 2026.10.01",
            "One checkbox per line.": "base/.claude/para-os/core.md"})

    def test_wording_older_than_the_stamp_is_read_against_every_earlier_tag(self):
        git_in(self.kit, "tag", "2026.09.01", "main~3")
        self.addCleanup(git_in, self.kit, "tag", "-d", "2026.09.01")
        vault = self.vault("old-wording", marker="2026.10.01")
        write(vault, "CLAUDE.md", vault_md("2026.10.01") + "Deals v1." + chr(10))
        own = self.scan(vault, clone=self.kit)[0]["own"]
        self.assertEqual(own["repeats"], [])
        write(vault, "CLAUDE.md", vault_md("2026.10.01", "**Modules:** sales" + chr(10)) + "Deals v1." + chr(10))
        found = {r["text"]: (r["in"], r.get("retired")) for r in self.scan(vault, clone=self.kit)[0]["own"]["repeats"]}
        self.assertEqual(found["Deals v1."], ("addons/sales/CLAUDE.md.sections at 2026.09.01", True))

    def test_the_own_file_is_counted_with_the_fixed_files_it_imports(self):
        vault = self.on_two_files("counted")
        own = self.report(vault)["own"]
        words = len(OWN.split())
        self.assertEqual((own["lines"], own["words"]), (len(OWN.splitlines()), words))
        self.assertEqual(own["kit_words"], len(CORE.split()) + len(SALES.split()))
        self.assertEqual(own["start_words"], words + own["kit_words"])


class AdoptCase(CloneCase):
    """A module the vault declares: its pages come in while it is being adopted, and only
    then; one the ref does not ship is named."""

    IT = "# para-os it module\n\nRead the IT page.\n"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kit = cls.tmp / "with-it"
        shutil.copytree(cls.clone, cls.kit)
        write(cls.kit, "addons/it/para-os/it.md", cls.IT)
        write(cls.kit, "addons/it/.claude/rules/it-pages.md",
              "---\npaths:\n  - \"areas/it/**\"\n---\n# IT pages\n")
        write(cls.kit, "addons/it/skeleton/areas/it/brief.md", "# IT\n")
        write(cls.kit, "addons/it/skeleton/areas/it/connections.md", "# Connections\n")
        git_in(cls.kit, "add", "-A")
        git_in(cls.kit, "commit", "-q", "-m", "it")
        git_in(cls.kit, "update-ref", "refs/remotes/origin/stable", "HEAD")

    def rows(self, vault):
        report, _ = self.scan(vault, clone=self.kit)
        return {r["path"]: (r["kind"], r["master"], r["state"]) for r in report["files"]}

    def test_a_declared_add_on_the_ref_does_not_ship_is_named(self):
        vault = self.vault("absent", header="**Modules:** sales, it, nonesuch\n")
        self.assertEqual(self.scan(vault)[0]["absent"], ["it", "nonesuch"])
        self.assertEqual(self.scan(vault, clone=self.kit)[0]["absent"], ["nonesuch"])

    def test_a_module_being_adopted_brings_its_fixed_file_rules_and_pages(self):
        rows = self.rows(self.vault("adopting", header="**Modules:** it\n"))
        self.assertEqual(rows[".claude/para-os/it.md"], ("core", "addons/it/para-os/it.md", "missing"))
        self.assertEqual(rows[".claude/rules/it-pages.md"][2], "missing")
        self.assertEqual(rows["areas/it/brief.md"],
                         ("skeleton", "addons/it/skeleton/areas/it/brief.md", "missing"))
        self.assertEqual(rows["areas/it/connections.md"][2], "missing")

    def test_a_page_the_vault_already_has_is_never_a_row(self):
        rows = self.rows(self.vault("has-a-page", header="**Modules:** it\n",
                                    files={"areas/it/brief.md": "# IT\n\nOur systems.\n"}))
        self.assertNotIn("areas/it/brief.md", rows)
        self.assertIn("areas/it/connections.md", rows)

    def test_once_its_fixed_file_is_in_the_pages_are_the_vault_s(self):
        rows = self.rows(self.vault("adopted", header="**Modules:** it\n",
                                    files={".claude/para-os/it.md": self.IT}))
        self.assertNotIn("areas/it/brief.md", rows)
        self.assertNotIn("areas/it/connections.md", rows)

    def test_an_add_on_shipping_no_fixed_file_brings_no_pages(self):
        rows = self.rows(self.vault("sales-only", header="**Modules:** sales\n"))
        self.assertNotIn("resources/deals/README.md", rows)


class ExitCase(CloneCase):
    def test_not_a_vault_root_is_exit_3_naming_what_it_lacks(self):
        (self.tmp / "loose" / "projects").mkdir(parents=True)
        (self.tmp / "loose" / "areas").mkdir()
        report, code = self.scan(self.tmp / "loose")
        self.assertEqual((code, report["vault"]), (3, {"root": False, "missing": ["CLAUDE.md"]}))

    def test_no_clone_is_exit_6(self):
        report, code = self.scan(self.vault("v6"), clone=None)
        self.assertEqual(code, 6)
        self.assertIn("no para-os clone", report["clone"]["error"])

    def test_a_ref_that_does_not_resolve_is_exit_4(self):
        self.assertEqual(self.scan(self.vault("v4"), ref="no-such-ref")[1], 4)

    def test_a_folder_that_is_no_repository_is_exit_4(self):
        report, code = self.scan(self.vault("v4b"), clone=self.tmp / "projects-only")
        self.assertEqual(code, 4)
        self.assertIn("not a git repository", report["clone"]["error"])

    def test_no_origin_stable_is_exit_5(self):
        bare = self.tmp / "no-stable"
        bare.mkdir()
        git_in(bare, "init", "-q", "-b", "main")
        write(bare, "README.md", "x\n")
        git_in(bare, "add", "-A")
        git_in(bare, "commit", "-q", "-m", "one")
        self.assertEqual(self.scan(self.vault("v5"), clone=bare)[1], 5)
        report, code = self.scan(self.vault("v5"), ref="main", clone=bare)
        self.assertEqual(code, 4)
        self.assertIn("not a para-os clone", report["clone"]["error"])

    def test_a_template_with_no_marker_is_exit_4(self):
        plain = self.tmp / "unmarked"
        plain.mkdir()
        git_in(plain, "init", "-q", "-b", "main")
        write(plain, "CHANGELOG.md", "# Changelog\n")
        write(plain, "base/CLAUDE.md.template", "# Template\n")
        git_in(plain, "add", "-A")
        git_in(plain, "commit", "-q", "-m", "one")
        report, code = self.scan(self.vault("v4c"), ref="main", clone=plain)
        self.assertEqual(code, 4)
        self.assertIn("marker", report["clone"]["error"])


class CopyCase(CloneCase):
    def copy(self, master, target, commit=None, vault=None):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = main(["copy", "--vault", str(vault or self.tmp), "--clone", str(self.clone),
                         "--commit", commit or self.rev_b, master, str(target)])
        return code, err.getvalue()

    def test_copy_writes_the_master_s_bytes_creating_its_folder(self):
        v = self.vault("copy-new")
        self.assertEqual(self.copy("base/.claude/rules/filing.md", ".claude/rules/filing.md",
                                   vault=v)[0], 0)
        self.assertEqual((v / ".claude" / "rules" / "filing.md").read_bytes(),
                         RULE.format("v2").encode())

    def test_copy_replaces_a_copy_on_disk(self):
        target = write(self.tmp / "copy-old", "filing.md", RULE.format("v1"), newline="\r\n")
        self.assertEqual(self.copy("base/.claude/rules/filing.md", target)[0], 0)
        self.assertEqual(target.read_bytes(), RULE.format("v2").encode())

    def test_copy_keeps_the_vault_s_own_lines_where_they_stood(self):
        v = self.vault("copy-adds", files={
            ".claude/rules/prefs.md": "# Preferences\nMine.\n" + PREFS.format("v1")[14:]
            + "- Short.\n"})
        self.assertEqual(self.copy("base/.claude/rules/prefs.md", ".claude/rules/prefs.md",
                                   vault=v)[0], 0)
        self.assertEqual((v / ".claude" / "rules" / "prefs.md").read_text(),
                         "# Preferences\nMine.\n" + PREFS.format("v2")[14:] + "- Short.\n")

    def test_a_master_that_cannot_be_read_leaves_the_target_as_it_was(self):
        folder = self.tmp / "copy-kept"
        target = write(folder, "filing.md", "Ours.\n")
        for master, commit in (("base/.claude/rules/nope.md", None),
                               ("base/.claude/rules/filing.md", "no-such-ref"),
                               ("base/.claude/rules", None)):
            code, err = self.copy(master, target, commit)
            self.assertEqual(code, 4)
            self.assertIn(master, err)
            self.assertEqual(target.read_bytes(), b"Ours.\n")
            self.assertEqual([p.name for p in folder.iterdir()], ["filing.md"])

    def test_a_target_that_cannot_be_written_leaves_nothing_behind(self):
        folder = self.tmp / "copy-blocked"
        (folder / "a-folder").mkdir(parents=True)
        write(folder, "a-file", "Ours.\n")
        for target in (folder / "a-folder", folder / "a-file" / "filing.md"):
            self.assertEqual(self.copy("base/.claude/rules/filing.md", target)[0], 4)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["a-file", "a-folder"])
        self.assertEqual(list((folder / "a-folder").iterdir()), [])


class CliCase(CloneCase):
    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_main_prints_the_report_and_drops_current_rows(self):
        v = self.vault("cli", files={".claude/rules/filing.md": RULE.format("v2")})
        code, out, _ = self.run_main("--vault", str(v), "--clone", str(self.clone),
                                     "--user-skills", str(self.tmp / "no-user"))
        self.assertEqual(code, 0)
        self.assertNotIn(".claude/rules/filing.md", [r["path"] for r in json.loads(out)["files"]])

    def test_main_finds_the_default_clone_and_names_a_failure_on_stderr(self):
        home = self.tmp / "home"
        home.mkdir()
        shutil.copytree(self.clone, home / "para-os")
        code, out, _ = self.run_main("--vault", str(self.vault("cli2")), "--paraos-home", str(home))
        self.assertEqual((code, json.loads(out)["clone"]["path"]), (0, str((home / "para-os").resolve())))
        code, _, err = self.run_main("--vault", str(self.tmp), "--clone", str(self.clone))
        self.assertEqual(code, 3)
        self.assertIn("not a vault root", err)
        code, _, err = self.run_main("--vault", str(self.vault("cli3")), "--clone", str(self.clone),
                                     "--ref", "nope")
        self.assertEqual(code, 4)
        self.assertIn("nope", err)

    def test_run_as_a_command_it_exits_3_or_2_without_the_shared_library(self):
        done = subprocess.run([sys.executable, str(SCRIPT), "--vault", str(self.tmp),
                               "--clone", str(self.clone)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 3)
        alone = self.tmp / "skills" / "para-upgrade" / "scripts"
        alone.mkdir(parents=True)
        shutil.copy(SCRIPT, alone / SCRIPT.name)
        done = subprocess.run([sys.executable, str(alone / SCRIPT.name), "--vault", "."],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("para-shared", done.stderr)


if __name__ == "__main__":
    unittest.main()
