#!/usr/bin/env python3
"""Unit tests for mirror.py. Every vault and mirror is a temporary directory and git runs only
inside them; each mirror's global gitignore is a stand-in named in its own config, so the
machine's real one never applies.

Run from the repo root:
    py -3 integrations/vault-mirror/test_mirror.py
"""
import contextlib
import importlib.util
import io
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("mirror", HERE / "mirror.py")
mirror = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mirror)

# A filename outside the Windows code page, cp1252.
NON_CP1252 = "Notes \u0141 \u4e2d.md"

# What `git init` and a clone leave in .git/info/exclude: comments only.
GIT_DEFAULT_EXCLUDE = ("# git ls-files --others --exclude-from=.git/info/exclude\n"
                       "# Lines that start with '#' are comments.\n"
                       "# *.[oa]\n# *~\n\n   \n")


def git(repo, *args):
    return subprocess.run(["git", "-c", "core.longpaths=true", "-C", str(repo), *args],
                          capture_output=True, check=True, text=True, encoding="utf-8").stdout


TEMPLATE = None  # one empty mirror repository, copied for each test: git is slow to start


def setUpModule():
    global TEMPLATE
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    root = Path(tmp.name).resolve()
    # Stands in for the operator's global gitignore, which keeps Claude's files out.
    ignore = root / "global-gitignore"
    ignore.write_text("CLAUDE.md\nCLAUDE.local.md\n.claude/\n.mcp.json\n")
    TEMPLATE = root / "mirror"
    TEMPLATE.mkdir()
    git(TEMPLATE, "init", "-q")
    for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"),
                       ("core.autocrlf", "false"), ("core.excludesFile", str(ignore)),
                       # No background gc or maintenance: it writes into .git/objects after
                       # a commit returns, under a test that asserts nothing changed.
                       ("gc.auto", "0"), ("maintenance.auto", "false")):
        git(TEMPLATE, "config", key, value)
    write(TEMPLATE / ".git" / "info" / "exclude", "__pycache__/\n")


def make_mirror(path):
    shutil.copytree(TEMPLATE, path)


def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def tree(root):
    """{relative path: bytes} of every file under root, .git included."""
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def tracked(repo):
    return set(git(repo, "ls-files", "-z").split("\0")) - {""}


class MirrorCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.vault = self.root / "vault"
        self.vault.mkdir()
        self.mirror = self.root / "mirror"
        make_mirror(self.mirror)

    def run_mirror(self, *argv):
        out = io.StringIO()
        with mock.patch.object(mirror, "VAULT", self.vault), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            mirror.main(["--mirror", str(self.mirror), *argv])
        return out.getvalue()

    def refused(self, *argv):
        with self.assertRaises(SystemExit) as stop:
            self.run_mirror(*argv)
        return str(stop.exception.code)

    def exclude(self, *patterns):
        write(self.mirror / ".git" / "info" / "exclude", "\n".join(patterns) + "\n")

    def commit_in_mirror(self, files):
        for rel, text in files.items():
            write(self.mirror / rel, text)
        git(self.mirror, "add", "-A")
        git(self.mirror, "commit", "-q", "-m", "earlier")

    def head(self):
        return git(self.mirror, "rev-parse", "HEAD").strip()

    def message(self):
        return git(self.mirror, "log", "-1", "--format=%B")


class OneWayCopy(MirrorCase):
    def test_a_first_run_copies_and_commits_the_vault(self):
        write(self.vault / "notes" / "a.md", "alpha")
        write(self.vault / "b.txt", "beta")
        out = self.run_mirror()
        self.assertEqual((self.mirror / "notes" / "a.md").read_text(), "alpha")
        self.assertEqual(tracked(self.mirror), {"notes/a.md", "b.txt"})
        self.assertIn("committed", out)
        self.assertTrue(self.message().startswith("Mirror live vault: 2 added, 0 modified, 0 deleted"))

    def test_changed_and_removed_files_follow_the_vault(self):
        self.commit_in_mirror({"keep.md": "old", "gone.md": "bye", "same.md": "s"})
        write(self.vault / "keep.md", "new text")
        write(self.vault / "same.md", "s")
        self.run_mirror()
        self.assertEqual((self.mirror / "keep.md").read_text(), "new text")
        self.assertFalse((self.mirror / "gone.md").exists())
        self.assertEqual(tracked(self.mirror), {"keep.md", "same.md"})
        self.assertIn("0 added, 1 modified, 1 deleted", self.message())

    def test_the_vault_is_never_written(self):
        self.commit_in_mirror({"only-in-mirror.md": "m", "shared.md": "older"})
        write(self.vault / "shared.md", "newer")
        before = tree(self.vault)
        self.run_mirror()
        self.assertEqual(tree(self.vault), before)

    def test_a_folder_emptied_in_the_vault_is_pruned_from_the_mirror(self):
        self.commit_in_mirror({"projects/done/brief.md": "b"})
        (self.vault / "projects").mkdir()
        self.run_mirror()
        self.assertFalse((self.mirror / "projects").exists())

    def test_a_touched_file_with_the_same_bytes_is_not_a_change(self):
        write(self.vault / "a.md", "same")
        self.run_mirror()
        head = self.head()
        later = (self.vault / "a.md").stat().st_mtime + 3600
        os.utime(self.vault / "a.md", (later, later))
        out = self.run_mirror()
        self.assertIn("0 added, 0 modified, 0 deleted", out)
        self.assertIn("Nothing to commit", out)
        self.assertEqual(self.head(), head)

    def test_an_own_subject_replaces_the_generated_one(self):
        write(self.vault / "a.md")
        self.run_mirror("-m", "Archive the old project")
        msg = self.message()
        self.assertTrue(msg.startswith("Archive the old project\n\n1 added, 0 modified, 0 deleted."))
        self.assertIn("+ a.md", msg)

    def test_a_git_folder_in_the_vault_is_never_copied_and_the_mirrors_is_never_touched(self):
        write(self.vault / ".git" / "HEAD", "ref: refs/heads/vault-own\n")
        write(self.vault / "code" / ".git", "gitdir: elsewhere\n")
        write(self.vault / "a.md")
        before = (self.mirror / ".git" / "HEAD").read_bytes()
        self.run_mirror()
        self.assertEqual((self.mirror / ".git" / "HEAD").read_bytes(), before)
        self.assertFalse((self.mirror / "code" / ".git").exists())
        self.assertEqual(tracked(self.mirror), {"a.md"})

    def test_a_folder_git_could_take_for_its_own_is_never_copied(self):
        config = (self.mirror / ".git" / "config").read_bytes()
        for folder in (".GIT", "GIT~1", "projects/x/.Git", "projects/y/.g\u200cit"):
            write(self.vault / folder / "config", "[core]\n")
        write(self.vault / "a.md")
        self.run_mirror()
        self.assertEqual((self.mirror / ".git" / "config").read_bytes(), config)
        self.assertEqual(tracked(self.mirror), {"a.md"})
        self.assertEqual([n for n in (".git.", ".git ", "git~2", ".github", ".gitignore", "git~x", "digit")
                          if mirror.skipped(n)], [".git.", ".git ", "git~2"])


class Refusals(MirrorCase):
    def test_a_dirty_mirror_is_refused_and_left_as_it_was(self):
        self.commit_in_mirror({"a.md": "committed"})
        write(self.mirror / "a.md", "edited in the mirror")
        write(self.vault / "a.md", "vault")
        head = self.head()
        self.assertIn("--force", self.refused())
        self.assertEqual((self.mirror / "a.md").read_text(), "edited in the mirror")
        self.assertEqual(self.head(), head)

    def test_an_untracked_file_in_the_mirror_is_dirty_too(self):
        self.commit_in_mirror({"a.md": "committed"})
        write(self.mirror / "stray.md", "dropped here by hand")
        self.refused()
        self.assertTrue((self.mirror / "stray.md").exists())

    def test_force_overwrites_the_edits_and_commits(self):
        self.commit_in_mirror({"a.md": "committed"})
        write(self.mirror / "a.md", "edited in the mirror")
        write(self.vault / "a.md", "vault")
        out = self.run_mirror("--force")
        self.assertIn("about to be overwritten", out)
        self.assertEqual((self.mirror / "a.md").read_text(), "vault")
        self.assertEqual(git(self.mirror, "status", "--porcelain"), "")

    def test_a_mirror_overlapping_the_vault_is_refused(self):
        inside = self.vault / "history"
        make_mirror(inside)
        outer = self.root
        (outer / ".git").mkdir()
        write(self.vault / "a.md")
        for target in (self.vault, inside, outer):
            with self.subTest(mirror=target.name):
                with self.assertRaises(SystemExit) as stop, \
                        mock.patch.object(mirror, "VAULT", self.vault):
                    mirror.main(["--mirror", str(target)])
                self.assertIn("overlap", str(stop.exception.code))
        self.assertTrue((self.vault / "a.md").exists())

    def test_a_folder_that_is_not_a_repository_is_refused(self):
        plain = self.root / "plain"
        plain.mkdir()
        with self.assertRaises(SystemExit) as stop, mock.patch.object(mirror, "VAULT", self.vault):
            mirror.main(["--mirror", str(plain)])
        self.assertIn("Not a git repository", str(stop.exception.code))

    def test_an_exclude_file_with_no_rules_stops_the_run_until_the_template_is_copied(self):
        write(self.vault / "resources" / "scripts" / "__pycache__" / "m.pyc")
        write(self.vault / "notes.md")
        exclude = self.mirror / ".git" / "info" / "exclude"
        for content in (None, GIT_DEFAULT_EXCLUDE):
            with self.subTest(exclude="missing" if content is None else "comments only"):
                exclude.unlink(missing_ok=True)
                if content:
                    write(exclude, content)
                before = tree(self.mirror)
                self.assertIn("info-exclude.template", self.refused())
                self.assertEqual(tree(self.mirror), before)
        shutil.copyfile(HERE / "info-exclude.template", exclude)
        self.run_mirror()
        self.assertEqual(tracked(self.mirror), {"notes.md"})

    def test_no_mirror_named_anywhere_stops(self):
        with mock.patch.dict(os.environ, {"PARAOS_VAULT_MIRROR": ""}), \
                self.assertRaises(SystemExit) as stop:
            mirror.main([])
        self.assertIn("PARAOS_VAULT_MIRROR", str(stop.exception.code))

    def test_the_environment_names_the_mirror(self):
        write(self.vault / "a.md")
        with mock.patch.dict(os.environ, {"PARAOS_VAULT_MIRROR": str(self.mirror)}), \
                mock.patch.object(mirror, "VAULT", self.vault), \
                contextlib.redirect_stdout(io.StringIO()):
            mirror.main([])
        self.assertEqual(tracked(self.mirror), {"a.md"})


class DryRun(MirrorCase):
    def test_a_dry_run_writes_nothing(self):
        self.commit_in_mirror({"gone.md": "bye", "a.md": "old"})
        # A timestamp that moved under an unchanged file is what tempts git status to rewrite
        # its index on the way through.
        later = (self.mirror / "gone.md").stat().st_mtime + 60
        os.utime(self.mirror / "gone.md", (later, later))
        write(self.vault / "a.md", "changed")
        write(self.vault / "new" / "b.md", "b")
        before_mirror, before_vault = tree(self.mirror), tree(self.vault)
        out = self.run_mirror("--dry-run")
        self.assertEqual(tree(self.mirror), before_mirror)
        self.assertEqual(tree(self.vault), before_vault)
        self.assertIn("+ new/b.md", out)
        self.assertIn("~ a.md", out)
        self.assertIn("- gone.md", out)
        self.assertIn("dry run, nothing written: 1 added, 1 modified, 1 deleted", out)
        self.assertIn("Would add", out)

    def test_a_dry_run_on_a_dirty_mirror_reports_and_carries_on(self):
        self.commit_in_mirror({"a.md": "committed"})
        write(self.mirror / "a.md", "edited in the mirror")
        before = tree(self.mirror)
        out = self.run_mirror("--dry-run")
        self.assertIn("would refuse", out)
        self.assertEqual(tree(self.mirror), before)

    def test_a_dry_run_with_no_exclude_rules_warns_and_carries_on(self):
        self.exclude(GIT_DEFAULT_EXCLUDE)
        write(self.vault / "a.md")
        before = tree(self.mirror)
        out = self.run_mirror("--dry-run")
        self.assertIn("info-exclude.template", out)
        self.assertIn("+ a.md", out)
        self.assertEqual(tree(self.mirror), before)


class IgnoreRules(MirrorCase):
    def test_a_path_in_info_exclude_is_neither_copied_nor_committed(self):
        self.exclude("archive/", "*.log")
        for rel in ("archive/scans/big.pdf", "debug.log", NON_CP1252 + ".log", "notes.md"):
            write(self.vault / rel)
        self.assertNotIn("archive", self.run_mirror("--dry-run"))
        self.run_mirror()
        self.assertEqual(set(tree(self.vault)) & set(tree(self.mirror)), {"notes.md"})
        self.assertEqual(tracked(self.mirror), {"notes.md"})
        self.assertEqual(git(self.mirror, "status", "--porcelain", "--ignored"), "")

    def test_a_copy_of_an_excluded_path_left_by_an_earlier_run_is_deleted(self):
        self.exclude("resources/logs/")
        write(self.mirror / "resources" / "logs" / "s.jsonl", "an earlier run's copy")
        write(self.vault / "resources" / "logs" / "s.jsonl", "ledger")
        write(self.vault / "notes.md")
        self.run_mirror()
        self.assertFalse((self.mirror / "resources").exists())
        self.assertEqual(tracked(self.mirror), {"notes.md"})

    def test_a_file_the_history_holds_follows_the_vault_whatever_a_later_rule_says(self):
        self.commit_in_mirror({"archive/a.md": "old"})
        self.exclude("archive/")
        # Another size: a copy of the same size and the same second counts as no change.
        write(self.vault / "archive" / "a.md", "a newer copy")
        write(self.vault / "archive" / "b.md")
        self.run_mirror()
        self.assertEqual((self.mirror / "archive" / "a.md").read_text(), "a newer copy")
        self.assertFalse((self.mirror / "archive" / "b.md").exists())
        self.assertIn("~ archive/a.md", self.message())

    def test_the_vaults_top_level_gitignore_is_never_copied(self):
        # In the mirror its rules would outrank .git/info/exclude.
        shutil.copyfile(HERE / "info-exclude.template", self.mirror / ".git" / "info" / "exclude")
        write(self.vault / ".gitignore", "!.claude/**\nsecret.txt\n")
        for rel in (".claude/desktop.ini", "secret.txt", "code/.gitignore"):
            write(self.vault / rel)
        self.run_mirror()
        self.assertFalse((self.mirror / ".gitignore").exists())
        self.assertEqual(tracked(self.mirror), {"secret.txt", "code/.gitignore"})

    def test_a_gitignore_an_earlier_run_copied_is_deleted_and_the_exclude_file_decides(self):
        shutil.copyfile(HERE / "info-exclude.template", self.mirror / ".git" / "info" / "exclude")
        self.commit_in_mirror({".gitignore": "secret.txt\n", "notes.md": "n"})
        for rel, text in ((".gitignore", "secret.txt\n"), ("notes.md", "n"), ("secret.txt", "s")):
            write(self.vault / rel, text)
        self.run_mirror()
        self.assertFalse((self.mirror / ".gitignore").exists())
        self.assertIn("- .gitignore", self.message())
        self.run_mirror()  # the first run still read the .gitignore it deleted
        self.assertEqual(tracked(self.mirror), {"notes.md", "secret.txt"})

    def test_a_folder_whose_gitignore_ignores_itself_settles_on_the_first_run(self):
        write(self.vault / "tool" / "cache" / ".gitignore", "*\n")
        write(self.vault / "tool" / "cache" / "a.txt")
        write(self.vault / "notes.md")
        outputs = [self.run_mirror() for _ in range(3)]
        self.assertFalse((self.mirror / "tool" / "cache" / "a.txt").exists())
        self.assertEqual(tracked(self.mirror), {"notes.md"})
        for out in outputs[1:]:
            self.assertIn("copied: 0 added, 0 modified, 0 deleted", out)

    def test_the_secret_rules_the_exclude_file_lacks_are_added_and_keep_their_files_out(self):
        for rel in (".env", "tool/config.json", "notes.md"):
            write(self.vault / rel)
        for gitignore in (True, False):  # an upgraded mirror's vault, and one that never had one
            with self.subTest(gitignore=gitignore):
                if gitignore:
                    write(self.vault / ".gitignore", ".env\n")
                else:
                    (self.vault / ".gitignore").unlink()
                    self.mirror = self.root / "other-mirror"
                    make_mirror(self.mirror)
                    write(self.mirror / ".git" / "info" / "exclude", "__pycache__/")  # no newline
                self.assertIn("**/.env", self.run_mirror())
                self.assertEqual(tracked(self.mirror), {"notes.md"})
                rules = (self.mirror / ".git" / "info" / "exclude").read_text().splitlines()
                self.assertLessEqual({"__pycache__/", *mirror.SECRET_RULES}, set(rules))
                self.assertNotIn("**/.env", self.run_mirror())

    def test_a_secret_rule_matching_a_file_the_history_holds_stops_the_run(self):
        self.commit_in_mirror({"tool/config.json": "x"})
        write(self.vault / "tool" / "config.json")
        write(self.vault / "notes.md")
        before = tree(self.mirror)
        self.assertIn("tool/config.json", self.refused())
        self.assertEqual(tree(self.mirror), before)
        self.exclude("__pycache__/", "!**/config.json")
        self.run_mirror()
        self.assertEqual(tracked(self.mirror), {"notes.md", "tool/config.json"})

    def test_a_nested_repository_in_the_mirrors_index_does_not_stop_the_run(self):
        self.commit_in_mirror({"notes.md": "n"})
        sha = git(self.mirror, "rev-parse", "HEAD").strip()
        git(self.mirror, "update-index", "--add", "--cacheinfo", f"160000,{sha},code")
        git(self.mirror, "commit", "-q", "-m", "a nested repository")
        (self.mirror / "code").mkdir()
        write(self.vault / "notes.md", "n")
        write(self.vault / "code" / "a.py")
        self.assertIn("copied:", self.run_mirror())

    def test_a_global_gitignore_keeps_claude_files_out_without_the_reinclude(self):
        write(self.vault / "CLAUDE.md")
        write(self.vault / "notes.md")
        self.run_mirror()
        self.assertEqual(tracked(self.mirror), {"notes.md"})

    def test_the_shipped_exclude_commits_claude_md_past_a_global_gitignore(self):
        shutil.copyfile(HERE / "info-exclude.template", self.mirror / ".git" / "info" / "exclude")
        for rel in ("CLAUDE.md", "CLAUDE.local.md", ".claude/settings.json",
                    ".claude/skills/x/SKILL.md", ".mcp.json", "resources/logs/sessions/s.jsonl",
                    "resources/scripts/__pycache__/m.pyc", "desktop.ini", "archive/a.md",
                    ".env", "resources/scripts/x/.env", "resources/scripts/x/config.json",
                    "resources/scripts/x/session-cookie.txt", ".claude/settings.local.json",
                    ".claude/x.lock", "resources/scripts/x/m.pyc", ".pytest_cache/v/lastfailed"):
            write(self.vault / rel)
        self.run_mirror()
        self.assertEqual(tracked(self.mirror),
                         {"CLAUDE.md", "CLAUDE.local.md", ".claude/settings.json",
                          ".claude/skills/x/SKILL.md", "archive/a.md"})
        for rel in (".mcp.json", ".env", "resources/scripts/x/config.json"):
            self.assertFalse((self.mirror / rel).exists(), rel)


class Unreadable(MirrorCase):
    POINTERS = ["Budget.gsheet", "plans/Plan.gdoc", "Deck.GSLIDES",
                ".849C9593-D756-4E56-8D6E-42412F2A707B", "~$Report.docx"]

    def test_pointer_lock_and_marker_files_are_skipped(self):
        for rel in self.POINTERS + ["Report.docx", "notes.gdoc.md"]:
            write(self.vault / rel)
        self.run_mirror()
        for rel in self.POINTERS:
            self.assertFalse((self.mirror / rel).exists(), rel)
        self.assertEqual(tracked(self.mirror), {"Report.docx", "notes.gdoc.md"})

    def test_a_pointer_the_history_holds_stays_as_it_was(self):
        self.commit_in_mirror({"Budget.gsheet": "{\"doc_id\": \"x\"}"})
        write(self.vault / "a.md")
        self.run_mirror()
        self.assertIn("Budget.gsheet", tracked(self.mirror))
        self.assertTrue((self.mirror / "Budget.gsheet").is_file())


class LongPaths(MirrorCase):
    def test_long_path_is_unchanged_off_windows(self):
        with mock.patch.object(mirror.os, "name", "posix"):
            self.assertIs(mirror.long_path(self.root), self.root)

    # Not by patching os.name: before Python 3.12, pathlib picks WindowsPath from it and
    # refuses to build one anywhere else.
    @unittest.skipUnless(os.name == "nt", "the extended-length prefix is Windows' own")
    def test_long_path_is_extended_on_windows(self):
        forms = [str(mirror.long_path(Path(p))) for p in
                 ("C:\\v\\a.md", "\\\\?\\C:\\v\\a.md", "\\\\server\\share\\v")]
        self.assertEqual(forms, ["\\\\?\\C:\\v\\a.md", "\\\\?\\C:\\v\\a.md",
                                 "\\\\?\\UNC\\server\\share\\v"])

    @unittest.skipUnless(os.name == "nt", "the 260-character limit is Windows' own")
    def test_a_path_over_260_characters_is_copied_and_committed(self):
        deep = Path(*["folder-with-a-long-name-%02d" % i for i in range(10)], "file.md")
        rel = deep.as_posix()
        self.assertGreater(len(str(self.vault / deep)), 260)
        self.assertGreater(len(str(self.mirror / deep)), 260)
        self.addCleanup(shutil.rmtree, mirror.long_path(self.vault / "folder-with-a-long-name-00"))
        self.addCleanup(shutil.rmtree, mirror.long_path(self.mirror / "folder-with-a-long-name-00"),
                        ignore_errors=True)
        write(mirror.long_path(self.vault / deep), "deep")
        self.run_mirror()
        self.assertEqual(mirror.long_path(self.mirror / deep).read_text(), "deep")
        self.assertEqual(tracked(self.mirror), {rel})


class Failures(MirrorCase):
    def test_a_folder_that_cannot_be_listed_stops_rather_than_reading_as_empty(self):
        with self.assertRaises(OSError):
            mirror.relative_files(self.vault / "missing")

    def test_a_read_only_file_is_still_removed(self):
        target = self.mirror / "locked.md"
        write(target)
        real_unlink = Path.unlink
        refusals = []

        def unlink(path, *args, **kwargs):
            # The first attempt fails the way Windows fails a read-only file.
            if not refusals:
                refusals.append(path)
                raise PermissionError(13, "Access is denied", str(path))
            return real_unlink(path, *args, **kwargs)

        with mock.patch.object(Path, "unlink", unlink):
            mirror.remove(target)
        self.assertEqual(refusals, [target])
        self.assertFalse(target.exists())

    def test_a_read_only_copy_in_the_mirror_is_still_overwritten(self):
        self.commit_in_mirror({"shared.md": "old"})
        write(self.vault / "shared.md", "edited by someone else")
        for path in (self.vault / "shared.md", self.mirror / "shared.md"):
            os.chmod(path, stat.S_IREAD)
        self.run_mirror()
        self.assertEqual((self.mirror / "shared.md").read_text(), "edited by someone else")
        self.assertIn("~ shared.md", self.message())

    @unittest.skipUnless(os.name == "nt", "hidden and system are Windows file attributes")
    def test_a_hidden_system_copy_in_the_mirror_is_still_overwritten(self):
        self.commit_in_mirror({"shared.md": "old"})
        write(self.vault / "shared.md", "edited by the drive")
        subprocess.run(["attrib", "+h", "+s", str(self.mirror / "shared.md")], check=True)
        self.run_mirror()
        self.assertEqual((self.mirror / "shared.md").read_text(), "edited by the drive")

    def test_a_file_the_vault_will_not_let_be_read_still_stops_the_run(self):
        with mock.patch.object(mirror.shutil, "copy2", side_effect=PermissionError(13, "denied")), \
                self.assertRaises(PermissionError):
            mirror.copy(self.vault / "a.md", self.mirror / "a.md")

    def stopped_copy(self):
        """A run that copies a.md and dies on b.md, as a file a sync client holds stops it."""
        self.commit_in_mirror({"a.md": "old", "b.md": "old"})
        write(self.vault / "a.md", "from the vault")
        write(self.vault / "b.md", "from the vault")
        real = mirror.copy

        def copy(src, dst):
            if src.name == "b.md":
                raise PermissionError(13, "denied", str(src))
            real(src, dst)

        with mock.patch.object(mirror, "copy", copy), self.assertRaises(PermissionError):
            self.run_mirror()
        self.assertEqual((self.mirror / "a.md").read_text(), "from the vault")
        self.assertEqual((self.mirror / "b.md").read_text(), "old")

    def assert_finished(self):
        self.assertEqual((self.mirror / "b.md").read_text(), "from the vault")
        self.assertEqual(git(self.mirror, "status", "--porcelain"), "")
        self.assertIn("~ b.md", self.message())

    def test_the_run_after_a_stopped_copy_says_so_and_finishes_it_without_force(self):
        self.stopped_copy()
        out = self.run_mirror()
        self.assertIn("The last run stopped", out)
        self.assert_finished()

    def test_a_dry_run_after_a_stopped_copy_leaves_it_to_the_next_run(self):
        self.stopped_copy()
        self.assertIn("The last run stopped", self.run_mirror("--dry-run"))
        self.assertEqual((self.mirror / "b.md").read_text(), "old")
        self.run_mirror()
        self.assert_finished()

    def test_the_run_after_a_failed_commit_finishes_it_without_force(self):
        write(self.vault / "b.md", "from the vault")
        real = mirror.git

        def git_that_cannot_commit(repo, *args, **kwargs):
            if args[0] == "commit":
                sys.exit("git commit failed")
            return real(repo, *args, **kwargs)

        with mock.patch.object(mirror, "git", git_that_cannot_commit):
            self.refused()
        self.run_mirror()
        self.assertEqual(git(self.mirror, "status", "--porcelain"), "")
        self.assertIn("+ b.md", self.message())

    def test_an_edit_after_a_finished_run_is_refused_again(self):
        self.stopped_copy()
        self.run_mirror()
        write(self.mirror / "a.md", "edited in the mirror")
        self.assertIn("--force", self.refused())

    def test_an_edit_after_a_finished_run_with_nothing_to_commit_is_refused_again(self):
        self.stopped_copy()
        write(self.vault / "a.md", "old")
        write(self.vault / "b.md", "old")
        self.assertIn("Nothing to commit", self.run_mirror())
        write(self.mirror / "a.md", "edited in the mirror")
        self.assertIn("--force", self.refused())

    def test_a_git_failure_stops_the_run_with_gits_message(self):
        with self.assertRaises(SystemExit) as stop:
            mirror.git(self.mirror, "rev-parse", "--verify", "no-such-ref")
        self.assertIn("git rev-parse --verify no-such-ref failed", str(stop.exception.code))


class Encoding(MirrorCase):
    """Run as installed, in a child process with the console's own encoding: the failure this
    guards against is a UnicodeEncodeError at the console and at git's stdin."""

    def run_installed(self, *args, python=()):
        script = self.vault / "resources" / "scripts" / "vault-mirror" / "mirror.py"
        if not script.exists():
            script.parent.mkdir(parents=True)
            shutil.copyfile(HERE / "mirror.py", script)
        env = {k: v for k, v in os.environ.items() if k != "PYTHONUTF8"}
        env.update(PYTHONIOENCODING="cp1252", PARAOS_VAULT_MIRROR=str(self.mirror))
        r = subprocess.run([sys.executable, *python, str(script), *args], env=env,
                           capture_output=True)
        out = (r.stdout + r.stderr).decode("utf-8")
        self.assertEqual(r.returncode, 0, out)
        return out

    def test_a_non_cp1252_filename_reaches_the_output_and_the_commit_message(self):
        write(self.vault / NON_CP1252, "text")
        self.assertIn(f"+ {NON_CP1252}", self.run_installed("--dry-run"))
        self.run_installed()
        self.assertIn(f"+ {NON_CP1252}", self.message())
        self.assertIn(NON_CP1252, tracked(self.mirror))

    def test_it_runs_under_utf8_mode_too(self):
        write(self.vault / NON_CP1252, "text")
        self.run_installed(python=("-X", "utf8"))
        self.assertIn(f"+ {NON_CP1252}", self.message())


class PureFunctions(unittest.TestCase):
    def test_the_body_is_capped(self):
        added = [f"f{i}.md" for i in range(45)]
        msg = mirror.build_message(added, [], ["old.md"])
        self.assertTrue(msg.startswith("Mirror live vault: 45 added, 0 modified, 1 deleted\n\n"))
        self.assertIn("+ f39.md\n... and 6 more\n", msg)
        self.assertNotIn("+ f40.md", msg)

    def test_skipped_names(self):
        for name in ("a.gdoc", "B.GSHEET", "c.gjam", "~$d.xlsx", ".git",
                     ".849c9593-d756-4e56-8d6e-42412f2a707b"):
            self.assertTrue(mirror.skipped(name), name)
        for name in ("a.gdoc.md", "gdoc", ".gitignore", ".github", "x~$.md", ".claude"):
            self.assertFalse(mirror.skipped(name), name)


if __name__ == "__main__":
    unittest.main()
