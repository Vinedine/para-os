"""Tests for check.py's own rules, run against fixtures built in a temporary folder."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check  # noqa: E402  (importing it runs no check)

SKILL = """---
name: demo
description: A fixture skill.
allowed-tools: {tools}
argument-hint: '[--test]'
---

# Demo

`--test`: [para-shared/test-run.md](../para-shared/test-run.md).

## Strict rules

- None.
"""


class SkillContractAllowedTools(unittest.TestCase):
    def failures_for(self, tools, extra=""):
        """check_skills()'s failures over one fixture skill whose allowed-tools is `tools`,
        with `extra` appended to its body."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        skills = root / "base" / ".claude" / "skills"
        (skills / "demo").mkdir(parents=True)
        (skills / "demo" / "SKILL.md").write_text(SKILL.format(tools=tools) + extra, encoding="utf-8")
        (skills / "para-shared").mkdir()
        (skills / "para-shared" / "test-run.md").write_text("# Test runs\n", encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), \
                mock.patch.object(check, "SKILLS_DIR", skills), \
                mock.patch.object(check, "EXTRA_SKILL_DIRS", ()), \
                mock.patch.object(check, "failures", []):
            check.check_skills()
            return check.failures

    def test_bare_shell_entries_fail(self):
        failures = self.failures_for("Bash, PowerShell, Glob, Grep, Read")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("base/.claude/skills/demo/SKILL.md", failures[0])
        self.assertIn("(Bash, PowerShell)", failures[0])

    def test_command_patterns_pass(self):
        self.assertEqual(self.failures_for(
            "Bash(python3 *), Bash(py *), Bash(git mv *), "
            "Bash(osascript -e 'tell application \"Finder\" to delete POSIX file *), "
            "Glob, Read, mcp__google-workspace__get_events"), [])

    def test_a_spine_over_the_word_cap_fails(self):
        with mock.patch.object(check, "SPINE_MAX_WORDS", 50):
            self.assertEqual(self.failures_for("Read", "word " * 20), [])
            failures = self.failures_for("Read", "word " * 60)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("words (cap 50)", failures[0])

    def test_a_pattern_that_is_only_a_wildcard_is_the_whole_shell(self):
        self.assertEqual(check.whole_shell_grants("Bash(*), PowerShell(:*), Bash(ls *), Read"),
                         ["Bash(*)", "PowerShell(:*)"])


class InstalledLinks(unittest.TestCase):
    def failures_for(self, staging):
        """check_installed_links()'s failures over a base skill, para-shared/ and a multi-vault
        skill whose references/staging.md holds `staging`."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        skills = root / "base" / ".claude" / "skills"
        (skills / "para-shared").mkdir(parents=True)
        (skills / "para-shared" / "connectors.md").write_text("# Connectors\n", encoding="utf-8")
        (skills / "demo").mkdir()
        (skills / "demo" / "SKILL.md").write_text(
            "See [connectors](../para-shared/connectors.md).\n", encoding="utf-8")
        ingest = root / "multi-vault" / "ingest"
        (ingest / "references").mkdir(parents=True)
        (ingest / "SKILL.md").write_text("[Staging](references/staging.md)\n", encoding="utf-8")
        (ingest / "references" / "staging.md").write_text(staging, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), \
                mock.patch.object(check, "SKILLS_DIR", skills), \
                mock.patch.object(check, "EXTRA_SKILL_DIRS", (root / "multi-vault",)), \
                mock.patch.object(check, "failures", []):
            check.check_installed_links()
            return check.failures

    def test_links_through_the_installed_layout_pass(self):
        self.assertEqual(self.failures_for(
            "[connectors](../../para-shared/connectors.md#sign-in), [skill](../SKILL.md), "
            "[web](https://example.com/x.md), [anchor](#below)\n"), [])

    def test_a_link_that_resolves_only_from_the_repo_fails(self):
        failures = self.failures_for(
            "[codes](../../../base/.claude/skills/para-shared/connectors.md#sign-in)\n")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("multi-vault/ingest/references/staging.md:1", failures[0])
        self.assertIn("leaves the skills folder", failures[0])

    def test_a_missing_target_fails(self):
        failures = self.failures_for("[gone](../../para-shared/missing.md)\n")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("names no file", failures[0])

    def test_examples_in_code_are_not_links(self):
        self.assertEqual(self.failures_for(
            "`[x](../../../nowhere.md)`\n\n```\n[y](../../../nowhere.md)\n```\n"), [])


class Fragments(unittest.TestCase):
    def failures_for(self, changelog, fragments):
        """check_fragments()'s failures over a CHANGELOG.md and changelog.d/ fragments."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "changelog.d").mkdir()
        (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
        for name, text in fragments.items():
            (root / "changelog.d" / name).write_text(text, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), mock.patch.object(check, "failures", []):
            check.check_fragments()
            return check.failures

    def test_entries_and_fragments_in_the_shape_pass(self):
        self.assertEqual(self.failures_for(
            "# Changelog\n\nProse.\n\n## 2026.02.01\n\n- Do: `a`\nRetired: `b`\n\n## 2026.01.01\n",
            {"1.md": "## Changelog\n\n- Do: `a`\n\n## Fixes\n\n- **X.** x.\n",
             "README.md": "# Not a fragment\n"}), [])

    def test_a_paragraph_fails_in_an_entry_and_in_a_fragment(self):
        self.assertEqual(self.failures_for(
            "# Changelog\n\n## 2026.01.01\n\n**A.** Reaction: none.\n",
            {"1.md": "## Changelog\n\n**A.** Reaction: none.\n\n## Fixes\n\n- **X.** x.\n"}),
            ["CHANGELOG.md: `## 2026.01.01` line 1 is neither a `- ` Reaction line nor a "
             "`Retired:` line naming a backticked path: `**A.** Reaction: none.`",
             "changelog.d/1.md: `## Changelog` line 1 is neither a `- ` Reaction line nor a "
             "`Retired:` line naming a backticked path: `**A.** Reaction: none.`"])


class BaseSkillsWordCap(unittest.TestCase):
    def failures_for(self, words_each, missing=None):
        """check_base_skills_size()'s failures over base skills of the given length each,
        under a total of 80 words."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        for name in check.BASE_SKILLS:
            if name == missing:
                continue
            d = root / "base" / ".claude" / "skills" / f"para-{name}"
            d.mkdir(parents=True)
            (d / "SKILL.md").write_text("w " * words_each, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), \
                mock.patch.object(check, "BASE_SKILLS_MAX_WORDS", 80), \
                mock.patch.object(check, "failures", []):
            check.check_base_skills_size()
            return check.failures

    def test_a_total_at_the_cap_passes(self):
        self.assertEqual(self.failures_for(10), [])

    def test_a_total_over_the_cap_fails_and_names_the_largest(self):
        failures = self.failures_for(11)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("hold 88 words, cap is 80", failures[0])
        self.assertIn("largest: para-upgrade 11", failures[0])

    def test_a_missing_base_skill_fails(self):
        failures = self.failures_for(10, missing="prep")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("para-prep/SKILL.md", failures[0])


class WordCaps(unittest.TestCase):
    def failures_for(self, template_words, finished_words, core_words=50):
        """check_template_size()'s failures over a base template and one example vault
        CLAUDE.md of the given lengths, under caps of 100 and 200 words, and a core under 50."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        core = root / "base" / ".claude" / "para-os" / "core.md"
        core.parent.mkdir(parents=True)
        core.write_text("w " * core_words, encoding="utf-8")
        (root / "base" / "CLAUDE.md.template").write_text("w " * template_words, encoding="utf-8")
        (root / "examples" / "demo").mkdir(parents=True)
        (root / "examples" / "demo" / "CLAUDE.md").write_text("w " * finished_words, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), \
                mock.patch.object(check, "CORE_MAX_WORDS", 50), \
                mock.patch.object(check, "TEMPLATE_MAX_WORDS", 100), \
                mock.patch.object(check, "FINISHED_MAX_WORDS", 200), \
                mock.patch.object(check, "failures", []):
            check.check_template_size()
            return check.failures

    def test_files_within_their_caps_pass(self):
        self.assertEqual(self.failures_for(100, 200), [])

    def test_a_template_over_its_cap_fails(self):
        failures = self.failures_for(101, 200)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("base/CLAUDE.md.template: 101 words, cap is 100", failures[0])

    def test_a_core_over_its_cap_fails(self):
        failures = self.failures_for(100, 200, core_words=51)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("base/.claude/para-os/core.md: 51 words, cap is 50", failures[0])

    def test_a_finished_vault_over_its_cap_fails(self):
        failures = self.failures_for(100, 201)
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("examples/demo/CLAUDE.md: 201 words, cap is 200", failures[0])


class TemplateRevisions(unittest.TestCase):
    def failures_for(self, changelog, stamp):
        """check_template_revisions()'s failures over a CHANGELOG.md and base's core."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "base" / ".claude" / "para-os").mkdir(parents=True)
        (root / "examples").mkdir()
        (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
        (root / "base" / ".claude" / "para-os" / "core.md").write_text(stamp, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), mock.patch.object(check, "failures", []):
            check.check_template_revisions()
            return check.failures

    def test_a_core_at_the_newest_revision_passes(self):
        self.assertEqual(self.failures_for(
            "## 2026.02.01\n\n## 2026.01.01\n", "<!-- para-os-template: 2026.02.01 -->"), [])

    def test_a_stale_stamp_a_missing_stamp_and_misordered_headings_fail(self):
        stale = self.failures_for("## 2026.02.01\n", "<!-- para-os-template: 2026.01.01 -->")
        self.assertIn("stamped 2026.01.01, newest changelog revision is 2026.02.01", stale[0])
        self.assertIn("no `<!-- para-os-template: -->` marker",
                      self.failures_for("## 2026.02.01\n", "")[0])
        self.assertIn("not unique and newest-first", self.failures_for(
            "## 2026.01.01\n\n## 2026.02.01\n", "<!-- para-os-template: 2026.01.01 -->")[0])


class RulesContract(unittest.TestCase):
    def failures_for(self, pointer, rule, name="a.md", core=None):
        """check_rules_contract()'s failures over a vault whose CLAUDE.md holds `pointer` and
        whose one rule file, `name`, holds `rule`; `core` is the text of a fixed kit file."""
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / ".claude" / "rules").mkdir(parents=True)
        if core is not None:
            (root / ".claude" / "para-os").mkdir()
            (root / ".claude" / "para-os" / "core.md").write_text(core, encoding="utf-8")
        (root / "CLAUDE.md").write_text(pointer, encoding="utf-8")
        (root / ".claude" / "rules" / name).write_text(rule, encoding="utf-8")
        with mock.patch.object(check, "ROOT", root), mock.patch.object(check, "failures", []):
            check.check_rules_contract()
            return check.failures

    def test_a_pointed_at_rule_and_an_unpointed_voice_profile_pass(self):
        rule = "---\npaths:\n  - x/**\n---\nBody.\n"
        self.assertEqual(self.failures_for("See .claude/rules/a.md.", rule), [])
        self.assertEqual(self.failures_for("", rule, "voice-ada-peeters.md"), [])

    def test_a_pointer_in_a_fixed_kit_file_counts_and_a_dangling_one_there_fails(self):
        rule = "---\npaths:\n  - x/**\n---\nBody.\n"
        self.assertEqual(self.failures_for("", rule, core="See .claude/rules/a.md."), [])
        failures = self.failures_for("See .claude/rules/a.md.", rule,
                                     core="See .claude/rules/b.md.")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("points at .claude/rules/b.md, which does not exist", failures[0])

    def test_an_orphan_a_dangling_pointer_and_a_pathless_rule_fail(self):
        failures = self.failures_for("See .claude/rules/b.md.", "---\ndescription: x\n---\n")
        self.assertEqual(len(failures), 3, failures)
        self.assertIn("a.md: on disk but not pointed at", failures[0])
        self.assertIn("points at .claude/rules/b.md, which does not exist", failures[1])
        self.assertIn("no non-empty `paths:` list", failures[2])


if __name__ == "__main__":
    unittest.main()
