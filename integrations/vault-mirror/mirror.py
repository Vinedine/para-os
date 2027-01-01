#!/usr/bin/env python3
"""mirror.py - copy a vault on a synced drive into a git repository outside it, and commit.
para-os-integration: vault-mirror 2027.01.01 - see CHANGELOG.md; /para-upgrade reports drift against this line.

A vault in a folder a cloud drive syncs keeps no `.git`: git does not run reliably on every
drive's filesystem, and a sync client uploading git's internal files one by one can corrupt
them. The mirror is a git repository on a local disk, written only by this script, that holds
the vault's history.
    py -3 mirror.py                  # copy, then commit with a generated message
    py -3 mirror.py -m "Archive X"   # copy, then commit with your own subject
    py -3 mirror.py --dry-run        # report what would be copied, write nothing
    py -3 mirror.py --force          # overwrite uncommitted edits in the mirror

One way, vault to mirror, never back: the mirror is always the older copy. Install this file
at <vault>/resources/scripts/vault-mirror/mirror.py; the vault is derived from that path, and
the mirror comes from $PARAOS_VAULT_MIRROR or --mirror. The mirror's own .git/info/exclude
decides which of the vault's files it holds.
See integrations/vault-mirror/README.md. Standard library only, Python 3.9+.
"""
import argparse
import hashlib
import os
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from pathlib import Path

# Windows looks for `git` in the current folder before PATH, and that folder may be the vault.
os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")

# This copy lives in <vault>/resources/scripts/vault-mirror/, so the vault is three levels up.
VAULT = Path(__file__).resolve().parents[3]

# Never copied, and never deleted from the mirror: git's own storage. The mirror's is its
# history, and a vault being moved onto a mirror still holds one of its own.
GIT_DIR = ".git"

# Files no script can read, skipped on both sides so the mirror keeps whatever copy its history
# holds. Anything else unwanted is kept out of the mirror by .git/info/exclude.
UNREADABLE = [
    # Google Drive's native-format pointers, which Drive for Desktop refuses to open
    # (OSError 22, WinError 1): the document itself lives on a server.
    re.compile(r"\.g(doc|sheet|slides|form|draw|map|site|jam)$", re.IGNORECASE),
    # The marker OneDrive keeps locked in every synced root, named for a GUID.
    re.compile(r"^\.[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", re.IGNORECASE),
    # An Office lock file, held open as long as its document is.
    re.compile(r"^~\$"),
]

# A file in the mirror's .git, from the start of a copy until its commit. Found by the next run,
# it says the uncommitted changes are that run's own, not an edit.
COPYING = "mirror-copying"

# A vault's own top-level .gitignore, never copied: in the mirror its rules would outrank
# .git/info/exclude.
GITIGNORE = Path(".gitignore")

# The template's rules for what can hold a secret. A run adds each one the exclude file leaves
# undecided, and stops instead while the history holds a file that rule matches.
SECRET_RULES = (".mcp.json", ".claude/settings.local.json", "**/config.json", "**/cookies.json",
                "**/cookies.txt", "**/.env", "resources/scripts/**/*cookie*")

MAX_BODY_LINES = 40


def is_git_dir(name):
    """Whether a file system may take this name for `.git`: in capitals, with a closing dot or
    space, with a character that shows as nothing, or as the short name Windows gives it."""
    plain = "".join(c for c in name if unicodedata.category(c) != "Cf").rstrip(". ").casefold()
    return plain == GIT_DIR or re.fullmatch(r"git~\d+", plain) is not None


def skipped(name):
    return is_git_dir(name) or any(p.search(name) for p in UNREADABLE)


def _stop(err):
    # A folder that cannot be listed must stop the run: skipped, its files would read as
    # deleted from the vault and be deleted from the mirror.
    raise err


def relative_files(root):
    """Every file under root as a path relative to it, minus the skipped ones."""
    found = set()
    for dirpath, dirnames, filenames in os.walk(root, onerror=_stop):
        dirnames[:] = [d for d in dirnames if not is_git_dir(d)]
        here = Path(dirpath)
        found.update((here / name).relative_to(root) for name in filenames if not skipped(name))
    return found


def digest(path):
    h = hashlib.blake2b(digest_size=16)
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.digest()


def differs(a, b):
    """Size first, then content when only the timestamp moved: a re-download or a sync client
    touching a file shifts its mtime without changing a byte, and is not a change."""
    sa, sb = a.stat(), b.stat()
    if sa.st_size != sb.st_size:
        return True
    if int(sa.st_mtime) == int(sb.st_mtime):
        return False
    return digest(a) != digest(b)


def sync(live, mirror, dry_run, leave_out):
    """Make mirror's files match live's, less the ones leave_out picks from them. Returns the
    (added, modified, deleted) paths."""
    live_files, mirror_files = relative_files(live), relative_files(mirror)
    # A .gitignore below the top folder is copied first, so the ignore check reads its rules,
    # and is never itself left out: one that ignores itself would come and go on every run.
    nested = {rel for rel in live_files if rel.name == ".gitignore" and rel != GITIGNORE}
    added, modified = [], []

    def bring(rels):
        for rel in sorted(rels):
            src, dst = live / rel, mirror / rel
            if rel not in mirror_files:
                added.append(rel)
            elif differs(src, dst):
                modified.append(rel)
            else:
                continue
            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                copy(src, dst)

    bring(nested)
    live_files -= leave_out(live_files) - nested
    bring(live_files - nested)
    added.sort()
    modified.sort()

    deleted = sorted(mirror_files - live_files)
    if not dry_run:
        for rel in deleted:
            remove(mirror / rel)
        prune_empty_dirs(mirror)
    return added, modified, deleted


def long_path(path):
    """The extended-length form of an absolute Windows path, which reaches past 260 characters
    without the machine-wide LongPathsEnabled setting. Unchanged on any other platform."""
    s = str(path)
    if os.name != "nt" or s.startswith("\\\\?\\"):
        return path
    if s.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + s[2:])
    return Path("\\\\?\\" + s)


def copy(src, dst):
    """copy2, deleting a copy that refuses the overwrite first. A sync client can mark a file
    read-only, hidden or system, copy2 carries the flags into the mirror, and Windows then
    refuses to overwrite it, even for the owner, while it still lets it be deleted."""
    try:
        shutil.copy2(src, dst)
    except PermissionError:
        if not dst.exists():
            raise
        remove(dst)
        shutil.copy2(src, dst)


def remove(path):
    """Delete a file or an empty folder, clearing a read-only flag the same way."""
    try:
        path.rmdir() if path.is_dir() else path.unlink()
    except PermissionError:
        os.chmod(path, stat.S_IWRITE)
        path.rmdir() if path.is_dir() else path.unlink()


def prune_empty_dirs(mirror):
    folders = []
    for dirpath, dirnames, _ in os.walk(mirror):
        dirnames[:] = [d for d in dirnames if not is_git_dir(d)]
        folders.append(Path(dirpath))
    for path in reversed(folders[1:]):  # deepest first, and never the mirror itself
        if not any(path.iterdir()):
            remove(path)


def git(mirror, *args, stdin=None, ok=(0,)):
    """Run git in the mirror, stopping the run with git's own message when it fails. UTF-8 both
    ways whatever the console's code page, or a filename outside it raises UnicodeEncodeError.
    core.longpaths lets Git for Windows reach the same long paths the copy does."""
    r = subprocess.run(["git", "-c", "core.longpaths=true", "-c", "core.quotepath=false",
                        "-C", str(mirror), *args],
                       input=stdin, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode not in ok:
        sys.exit(f"git {' '.join(args)} failed in {mirror}:\n{r.stderr.strip()}")
    return r.stdout


def kept_out(mirror, files):
    """The files among these the mirror never holds: the vault's top-level .gitignore, and
    whatever git says the mirror's ignore rules keep out of its history, which is never a file
    that history already holds."""
    # check-ignore stops on a path under a nested repository the mirror's index holds, so it
    # is asked about none of them, and they are copied as before.
    links = [entry.split("\t", 1)[1] for entry in git(mirror, "ls-files", "-s", "-z").split("\0")
             if entry.startswith("160000 ")]
    asked = [rel for rel in files if not any(
        rel.as_posix() == link or rel.as_posix().startswith(link + "/") for link in links)]
    out = git(mirror, "check-ignore", "-v", "-z", "--stdin", ok=(0, 1),  # 1: none is ignored
              stdin="".join(f"{rel.as_posix()}\0" for rel in asked))
    # Four fields a path, the deciding pattern third: a negated one keeps its path in.
    fields = out.split("\0")
    ignored = {Path(path) for pattern, path in zip(fields[2::4], fields[3::4])
               if not pattern.startswith("!")}
    return ignored | {GITIGNORE}


def staged(mirror):
    """(added, modified, deleted) as `git add -A` staged them: what the commit will hold."""
    fields = git(mirror, "diff", "--cached", "--name-status", "--no-renames", "-z").split("\0")
    groups = {"A": [], "M": [], "D": []}
    for status, path in zip(fields[0::2], fields[1::2]):
        groups.get(status[:1], groups["M"]).append(path)
    return groups["A"], groups["M"], groups["D"]


def has_rules(exclude):
    if not exclude.is_file():
        return False
    lines = exclude.read_text(encoding="utf-8", errors="replace").splitlines()
    return any(line.strip() and not line.startswith("#") for line in lines)


def undecided_secrets(exclude):
    """The template's secret rules the exclude file holds neither as written nor negated."""
    text = exclude.read_text(encoding="utf-8", errors="replace") if exclude.is_file() else ""
    rules = {line.strip().lstrip("!") for line in text.splitlines()
             if line.strip() and not line.startswith("#")}
    return [rule for rule in SECRET_RULES if rule not in rules]


def counts(added, modified, deleted):
    return f"{len(added)} added, {len(modified)} modified, {len(deleted)} deleted"


def build_message(added, modified, deleted, custom=None):
    summary = counts(added, modified, deleted)
    lines = [f"+ {p}" for p in added] + [f"~ {p}" for p in modified] + [f"- {p}" for p in deleted]
    if len(lines) > MAX_BODY_LINES:
        lines = lines[:MAX_BODY_LINES] + [f"... and {len(lines) - MAX_BODY_LINES} more"]
    subject = custom or f"Mirror live vault: {summary}"
    return f"{subject}\n\n{summary}.\n\n" + "\n".join(lines) + "\n"


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except AttributeError:
            pass
    ap = argparse.ArgumentParser(description="Copy this vault into its mirror repository and commit.")
    ap.add_argument("-m", "--message", help="commit subject; a summary is generated if omitted")
    ap.add_argument("--mirror", help="the mirror repository (default: $PARAOS_VAULT_MIRROR)")
    ap.add_argument("--dry-run", action="store_true", help="report what would change, write nothing")
    ap.add_argument("--force", action="store_true", help="overwrite uncommitted edits in the mirror")
    args = ap.parse_args(argv)

    target = args.mirror or os.environ.get("PARAOS_VAULT_MIRROR")
    if not target:
        sys.exit("No mirror: set PARAOS_VAULT_MIRROR or pass --mirror <path to the mirror repository>.")
    mirror, vault = Path(target).expanduser().resolve(), VAULT
    if mirror == vault or vault in mirror.parents or mirror in vault.parents:
        sys.exit(f"The mirror {mirror} and the vault {vault} overlap. Refusing: the mirror "
                 f"lives outside the vault, and the vault outside the mirror.")
    if not (mirror / GIT_DIR).is_dir():
        sys.exit(f"Not a git repository: {mirror}. The integration's README covers the setup.")
    exclude = mirror / GIT_DIR / "info" / "exclude"
    if not has_rules(exclude):
        warning = (f"No ignore rules in {exclude}, so a run stops rather than commit every file "
                   f"it copies: copy integrations/vault-mirror/info-exclude.template there first.")
        if not args.dry_run:
            sys.exit(warning)
        print(warning + "\n", file=sys.stderr)
    missing = undecided_secrets(exclude)
    held = [path for rule in missing
            for path in git(mirror, "ls-files", "-c", "-i", "-z", "-x", rule).split("\0")[:-1]]
    if held:
        warning = (f"{exclude} decides nothing for {', '.join(missing)}, and the history holds "
                   f"{', '.join(held)}: take out of it any that holds a secret, and add each "
                   f"rule from info-exclude.template, or `!` and the rule to keep such files.")
        if not args.dry_run:
            sys.exit(warning)
        print(warning + "\n", file=sys.stderr)

    # A finished run leaves the mirror committed, so uncommitted changes with no COPYING mark
    # mean someone edited the mirror, and copying now would discard that work. A dry run writes
    # nothing, so it reports them and carries on: it is how to see what a --force would overwrite.
    copying = mirror / GIT_DIR / COPYING
    dirty = git(mirror, "--no-optional-locks", "status", "--porcelain").rstrip()
    if dirty:
        print(f"The mirror has uncommitted changes:\n{dirty}", file=sys.stderr)
        if copying.exists():
            print("The last run stopped before its commit, so they are its own copy, not an "
                  "edit, and a run finishes it without --force.\n", file=sys.stderr)
        elif args.force:
            print("--force: they are about to be overwritten.\n", file=sys.stderr)
        elif args.dry_run:
            print("A run without --force would refuse rather than overwrite them.\n", file=sys.stderr)
        else:
            sys.exit("\nThe mirror is a copy, not a place to edit, and this run would overwrite "
                     "them. Commit or discard them there, or re-run with --force.")

    if missing and not held and args.dry_run:
        print(f"Would add the template's secret rules {exclude} lacks: {', '.join(missing)}. "
              f"The list below does not apply them yet.")
    elif missing and not held:
        lead = "" if exclude.read_bytes().endswith(b"\n") else "\n"
        with open(exclude, "a", encoding="utf-8", newline="") as f:
            f.write(lead + "".join(rule + "\n" for rule in missing))
        print(f"Added the template's secret rules {exclude} lacked: {', '.join(missing)}.")
    if not args.dry_run:
        copying.touch()
    added, modified, deleted = sync(long_path(vault), long_path(mirror), args.dry_run,
                                    lambda files: kept_out(mirror, files))
    copied = counts(added, modified, deleted)
    if args.dry_run:
        for mark, group in (("+", added), ("~", modified), ("-", deleted)):
            for rel in group:
                print(f"  {mark} {rel.as_posix()}")
        print(f"\ndry run, nothing written: {copied}")
        return

    # After the copy the mirror's files match the vault's, so staging everything stages the vault.
    git(mirror, "add", "-A")
    changes = staged(mirror)
    print(f"copied: {copied}")
    if not any(changes):
        copying.unlink()
        print("Nothing to commit: the mirror's history is up to date.")
        return
    git(mirror, "commit", "-q", "-F", "-", stdin=build_message(*changes, custom=args.message))
    copying.unlink()
    head = git(mirror, "rev-parse", "--short", "HEAD").strip()
    print(f"committed {head}: {counts(*changes)} in {mirror}")


if __name__ == "__main__":
    main()
