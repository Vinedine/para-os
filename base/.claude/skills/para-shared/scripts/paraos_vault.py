#!/usr/bin/env python3
"""Reading a PARA vault, for any skill that needs to.

Imported, and run from the command line for a few one-off questions: a skill ships its own
entry point in `<skill>/scripts/` and calls into this. The first caller is
`para-daily-brief/scripts/brief_scan.py`.

    py -3 paraos_vault.py links dangling [--vault .]
    py -3 paraos_vault.py move <src> <dst> [--apply] [--vault .]
    py -3 paraos_vault.py changed <file> [--done <path>...]
    py -3 paraos_vault.py trash <path>...
    py -3 paraos_vault.py notice-date <renewal> "<n> months" [--term "1 year"] [--today D]
    py -3 paraos_vault.py weekday-after <day> <weekday>
    py -3 paraos_vault.py scripts [--approve <sha256>...] [--vault .]
    py -3 paraos_vault.py run-script [--vault .] <script> [<its arguments>...]

    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "para-shared" / "scripts"))
    from paraos_vault import live_lines, open_tasks, resolve_entity

What lives here is what two skills would otherwise each answer their own way about a vault.
A second implementation of any of it is a vault answering one question twice, the failure
this repo exists to prevent. Three siblings hold what is not
about the vault itself: `paraos_clone.py` reads the para-os clone a vault is measured against,
`paraos_mail.py` reads mail threads, the notes they become and the ledgers that track them, and
`paraos_pages.py` says where a skill's page goes.

What does NOT live here: anything a single skill decides. Bucketing against a date,
ranking, thresholds a skill invents for its own report, and every word an operator reads
stay with the skill that owns them.
"""

import argparse
import calendar
import hashlib
import json
import os
import re
import subprocess
import sys
import unicodedata
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from fnmatch import fnmatch
from functools import lru_cache
from pathlib import Path, PurePosixPath, PureWindowsPath
from urllib.parse import quote, unquote

# --- what a vault's own rules state -------------------------------------------------------
# One home for numbers that several skills quote. A skill that disagrees with one of these
# tells an operator their file is fine while another says it needs grooming.

OPEN_ITEM_CAP = 8           # open items one action file holds: past it, close or demote first
FALSELY_OVERDUE_DAYS = 30   # overdue by more than this reads as a date that was never real
DORMANT_ENTITY_DAYS = 180   # untouched this long: a retirement candidate
BRIEF_LINE_CAP = 500        # a brief past this is over-grown
STALE_FILE_DAYS = 60        # an action file with open items, untouched this long
STALE_UNDATED_DAYS = 30     # an open, undated item untouched this long: offered for demotion
WAITING_FLAG_DAYS = 14      # a wait on someone else this old asks: chase or drop?
DEEP_CLEAN_DUE_DAYS = 30    # a vault not groomed this long: the brief names /para-deep-clean
CLUSTER_SECONDS = 60        # mtimes this close mean a bulk write, not an edit

# A vault's health card: past the first number a signal reads watch, past the second care.
QUIET_DAYS = (7, 21)            # since any action file changed
TRIAGE_AGE_DAYS = (7, 14)       # the oldest loose item in triage/
TRIAGE_PILE = 20                # loose items in triage/ that read watch whatever their age
TEMPLATE_BEHIND = (1, 3)        # template revisions the vault has not had
WAITS_PAST_FLAG = (1, 3)        # waits older than WAITING_FLAG_DAYS

# --- what a task looks like ---------------------------------------------------------------

TASK_RE = re.compile(r"^- \[ \] (.*)$")
CLOSED_TASK_RE = re.compile(r"^- \[[xX]\] (.*)$")
DROPPED_TASK_RE = re.compile(r"^- \[-\] (.*)$")
H1_RE = re.compile(r"^# (.*)$")
H2_RE = re.compile(r"^## (.*)$")
FENCE_TOKEN_RE = re.compile(r"^\s*(`{3,}|~{3,})")

DUE_RE = re.compile(r"📅️?\s*(\d{4}-\d{2}-\d{2})")
START_RE = re.compile(r"🛫️?\s*(\d{4}-\d{2}-\d{2})")
SCHEDULED_RE = re.compile(r"⏳️?\s*(\d{4}-\d{2}-\d{2})")
RECUR_RE = re.compile(r"🔁️?\s*(every [^📅🛫⏳🔺🔼🔽⏬✅➕❌\n]+)")
PRIORITY_RE = re.compile(r"[🔺🔼🔽⏬]")
ANY_DATE_RE = re.compile(r"[📅🛫⏳]️?\s*(\S+)")
MARKERS_RE = re.compile(r"\s*[📅🛫⏳🔁🔺🔼🔽⏬✅][^|]*$")
LEADING_MARKERS_RE = re.compile(r"^(?:\s*(?:[🔺🔼🔽⏬]|[📅🛫⏳✅]️?\s*\d\S*))+")
LINK_TITLE_RE = re.compile(r"""\s+(?:"[^"]*"|'[^']*')$""")
DONE_RE = re.compile(r"✅️?\s*(\d{4}-\d{2}-\d{2})")
DROPPED_RE = re.compile(r"❌️?\s*(\d{4}-\d{2}-\d{2})(.*)$")

# --- what a table and a header line look like ---------------------------------------------

HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
CELL_MARKS_RE = re.compile(r"[`*]")
SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
STAGE_RE = re.compile(r"^[*_]{0,2}stage[*_]{0,2}\s*:\s*(.+)$", re.IGNORECASE)
HEADER_FIELD_RE = re.compile(r"^\*\*\s*([^*]+?)\s*:?\s*\*\*\s*:?\s*(.*)$")
COMMENT_LINE_RE = re.compile(r"^<!--.*-->$")
SINCE_RE = re.compile(r"since\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")

PRIORITY_RANK = {"🔺": 2, "🔼": 1, "": 0, "🔽": -1, "⏬": -2}

CADENCE_DAYS = {
    "day": 1, "daily": 1, "week": 7, "weekly": 7, "fortnight": 14,
    "month": 30, "monthly": 30, "quarter": 91, "quarterly": 91,
    "year": 365, "yearly": 365, "annum": 365,
}


# --- names --------------------------------------------------------------------------------

def norm(name):
    """Fold a name to its folder form: lowercase, and every separator a hyphen.

    Spaces, dots and underscores all separate, so "Para OS 2026.09.04",
    "para os 2026 09 04" and "para-os-2026-09-04" are one name.
    """
    folded = re.sub(r"[\s._]+", "-", str(name).strip().lower())
    return re.sub(r"-{2,}", "-", folded).strip("-")


# --- the vault itself, and the machine's registry of vaults ------------------------------

def vault_root(path):
    """Whether a folder is a PARA vault root, by the rule `operating-discipline.md` states: a
    `CLAUDE.md` and at least one of `projects/`, `areas/` or `archive/`. Git keeps no empty
    folder, so a vault with no live project may have no `projects/`. Returns what was
    actually checked, so a caller can say why a folder failed rather than just that it did.
    """
    path = Path(path)
    missing = []
    if not any((path / d).is_dir() for d in ("projects", "areas", "archive")):
        missing.append("projects/, areas/ or archive/")
    if not (path / "CLAUDE.md").is_file():
        missing.append("CLAUDE.md")
    return {"root": not missing, "missing": missing}


def paraos_home_dir(paraos_home=None):
    """`paraos_home` where given, else `$PARAOS_HOME`, else `~/.paraos`."""
    return Path(paraos_home or os.environ.get("PARAOS_HOME") or (Path.home() / ".paraos"))


def find_clone(explicit=None, paraos_home=None):
    """The para-os clone a scan reads masters from, by para-shared/scripts.md's rule: an
    explicit `--clone` as given, else `<paraos home>/para-os` where that folder exists.
    `(path, "explicit" | "default")`, or `(None, None)`: no clone found, which a caller
    reports as its own state, never as a master it could not read.
    """
    if explicit:
        return Path(explicit), "explicit"
    default = paraos_home_dir(paraos_home) / "para-os"
    return (default, "default") if default.is_dir() else (None, None)


def registry(paraos_home=None):
    """The machine's vault registry, `<paraos_home>/vaults.json`: every vault this machine
    knows about, as written (`name`, `path`, `purpose`, `active`, `machine`).
    `paraos_home` defaults to `$PARAOS_HOME`, else `~/.paraos`. `[]` where the file is missing
    or unparseable, never an exception: a registry read is background context for a stop
    line, not something a run needs to fail on.
    """
    data = read_json(paraos_home_dir(paraos_home) / "vaults.json")
    return data if isinstance(data, list) else []


def ingested_here(entry):
    """Whether this machine's /para-ingest reads and stages for a registry entry: `active:
    true`, and no `machine` naming another machine that pulls it."""
    return isinstance(entry, dict) and entry.get("active") is True and not entry.get("machine")


def registered_vault(entries, path):
    """The registry entry whose path is `path` itself or a parent folder of it, else None.
    Compared as `same_place`, since one folder can be spelled differently between a registry
    entry and a session's own `pwd`: either slash or case on Windows, a short `RUNNER~1`
    name, or a symlink the caller has already resolved (macOS's `/var` is one). For the "not
    a vault root, but the registry lists it at ..." stop line.
    """
    target = same_place(path)
    for entry in entries:
        entry_path = entry.get("path")
        if not entry_path:
            continue
        root = same_place(entry_path)
        # A drive or filesystem root already ends in its separator: "/" + os.sep is "//".
        if target == root or target.startswith(root if root.endswith(os.sep) else root + os.sep):
            return entry
    return None


MOUNT_DEPTH = {("Volumes",): 3, ("mnt",): 3, ("media",): 4, ("run", "media"): 5}


def drive_of(path):
    """The drive a registered path lives on: a Windows drive letter or share, else a POSIX
    removable mount (`/Volumes/<x>`, `/mnt/<x>`, `/media/<user>/<x>`,
    `/run/media/<user>/<x>`), else `/`."""
    drive = PureWindowsPath(str(path)).drive
    if drive:
        return drive.upper() if len(drive) == 2 else drive
    parts = PurePosixPath(str(path).replace("\\", "/")).parts
    for lead, depth in MOUNT_DEPTH.items():
        if tuple(parts[1:1 + len(lead)]) == lead and len(parts) >= depth:
            return "/" + "/".join(parts[1:depth])
    return "/"


def _drive_root(drive):
    return Path(drive + "\\") if PureWindowsPath(drive).drive else Path(drive)


def down_drives(placed):
    """Each drive whose every registered vault is unreachable: two or more of them, or one
    whose drive root is not there. `placed` is [(name, path, unreachable)] in registry
    order."""
    groups = {}
    for name, path, unreachable in placed:
        groups.setdefault(drive_of(path), []).append((name, unreachable))
    return [{"drive": d, "vaults": [n for n, _ in members]} for d, members in groups.items()
            if all(u for _, u in members)
            and (len(members) > 1 or not _drive_root(d).exists())]


def vault_name(vault, paraos_home=None):
    """The vault's registry name, else its folder's: what its files under the para-os home
    are named by."""
    place = same_place(vault)
    return next((e["name"] for e in registry(paraos_home) if isinstance(e, dict)
                 and e.get("name") and e.get("path") and same_place(e["path"]) == place),
                Path(vault).name)


DEEP_CLEAN_LOG = "resources/logs/deep-clean.txt"


def deep_clean_stamp(vault, paraos_home=None):
    """This machine's deep-clean file under the para-os home: `last_deep_clean` reads its date
    beside the vault's, and the `--record` audit sits beside it."""
    return (paraos_home_dir(paraos_home) / "data" / "deep-clean"
            / f"{vault_name(vault, paraos_home)}.txt")


def last_deep_clean(vault, paraos_home=None):
    """The newer date of the vault's deep-clean stamp and this machine's, else None."""
    dates = (parse_date(read_text(path).strip())
             for path in (Path(vault) / DEEP_CLEAN_LOG, deep_clean_stamp(vault, paraos_home)))
    return max((d for d in dates if d), default=None)


def registry_holding(entries, name, exclude=None):
    """Every registered vault holding an entity folder named `name` (folded the way
    `resolve_entity` folds one), under `projects/`, `resources/ideas/`, `areas/` or anywhere
    under `archive/`. `exclude` is a vault root to skip, the current one, so a caller does
    not report its own vault back to itself.

    A registered path that does not exist or cannot be listed comes back as
    `{"vault": ..., "root": ..., "unreadable": True}` rather than being silently dropped: a
    scan that passed over a vault in silence would report it as clean when it was never
    read at all. Directory names only - nothing inside another vault's files is opened.
    """
    key = norm(name)
    exclude_place = same_place(exclude) if exclude else None
    out = []
    for entry in entries:
        entry_path = entry.get("path")
        if not entry_path:
            continue
        root = abspath(entry_path)
        if exclude_place and same_place(root) == exclude_place:
            continue
        try:
            hits = _entity_folders(root, key)
        except OSError:
            out.append({"vault": entry.get("name"), "root": str(root), "unreadable": True})
            continue
        for rel, kind in hits:
            out.append({"vault": entry.get("name"), "root": str(root), "path": rel,
                        "kind": kind})
    return out


def _entity_folders(root, key):
    """(vault-relative posix path, kind) for every folder under `root` whose name folds to
    `key`, in projects/, resources/ideas/, areas/ and anywhere under archive/. Raises
    OSError where `root` itself is not a readable directory, for `registry_holding` to catch
    and report as unreadable rather than silently empty."""
    if not root.is_dir():
        raise OSError(f"not a directory: {root}")
    found = []
    for bucket, kind in (("projects", "project"), ("resources/ideas", "idea"),
                        ("areas", "area")):
        base = root / bucket
        if base.is_dir():
            for d in sorted(base.iterdir()):
                if d.is_dir() and norm(d.name) == key:
                    found.append((rel_posix(root, d), kind))
    archive = root / "archive"
    if archive.is_dir():
        for d in sorted(archive.rglob("*")):
            if d.is_dir() and norm(d.name) == key:
                found.append((rel_posix(root, d), "archived"))
    return found


# --- reading ------------------------------------------------------------------------------

def read_text(path):
    try:
        return Path(path).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return ""


def split_lines(text):
    """A text's lines, broken on `\n` alone with a trailing `\r` dropped - the lines git and
    an editor number. `str.splitlines()` also breaks on `\x0c`, `\x85`, `\u2028` and the
    like, so a note quoting one would report every later line number off by one."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return [line.rstrip("\r") for line in lines]


def read_lines(path):
    return split_lines(read_text(path))


def read_json(path, default=None):
    """A JSON file's data, `default` where it is missing or does not parse."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def fence_step(fence, line):
    """The fence state after one line, and whether the line itself is a fence marker
    (an opening or a closing line).

    Shared by every fenced-block reader, so the rule is stated once: a fence closes only
    on a run of the character that opened it, at least as long as that opening run, with
    nothing but whitespace after it. A four-backtick block keeps a three-backtick line
    inside it, never closed by the shorter run, and a ```` ```python ```` line inside a
    block opens nothing and closes nothing - the same rule strip_code() needs to keep an
    inner sample's syntax from leaking.
    """
    m = FENCE_TOKEN_RE.match(line)
    token = m.group(1) if m else None
    if token and token[0] == "`" and "`" in line[m.end():]:
        token = None  # a backtick run closed on its own line is inline code, not a fence
    if fence is None:
        return (token, True) if token else (None, False)
    if (token and token[0] == fence[0] and len(token) >= len(fence)
            and not line[m.end():].strip()):
        return None, True
    return fence, False


def live_lines(lines):
    """(line number, text) for each line outside a fenced block, 1-indexed.

    A checkbox quoted as a sample inside a fence is documentation, not work, and a plain
    grep counts it. Every reader here goes through this.
    """
    fence = None
    for i, raw in enumerate(lines, start=1):
        fence, marker = fence_step(fence, raw)
        if marker:
            continue
        if fence is None:
            yield i, raw


CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)")


def blank_spans(line):
    """One line with its inline code spans blanked to spaces, a span closing on a backtick
    run of its own length. Backticks nothing closes are prose and stay."""
    return CODE_SPAN_RE.sub(lambda m: " " * len(m.group()), line) if "`" in line else line


def strip_code(text):
    """The text with every fenced block and inline code span blanked to spaces.

    Same length and same line breaks, so a line number or an offset taken from the result
    still points at the original. A fence closes only on a run of its own character at least
    as long as the one that opened it, so a four-backtick block keeps the shorter fences
    inside it. Every link and reference reader below reads this rather than the raw text,
    because a quoted syntax is not a used syntax.
    """
    out, fence = [], None
    parts = text.split("\n")
    for i, part in enumerate(parts):
        body = part.rstrip("\r")
        end = part[len(body):] + ("\n" if i < len(parts) - 1 else "")
        before = fence
        fence, _ = fence_step(fence, body)
        if before is None and fence is None:
            out.append(blank_spans(body) + end)
        else:
            out.append(" " * len(body) + end)
    return "".join(out)


def parse_date(text):
    try:
        return datetime.strptime(str(text), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def iso(day):
    return day.isoformat() if day else None


def cadence_days(cadence):
    """Days in "every week", "every 2 weeks", "every 10 days". None when unreadable."""
    if not cadence:
        return None
    body = cadence[len("every"):].strip().lower() if cadence.lower().startswith("every") else cadence
    m = re.match(r"(\d+)\s+(\w+)", body)
    count, word = (int(m.group(1)), m.group(2)) if m else (1, body.split()[0] if body.split() else "")
    word = word.rstrip("s")
    return CADENCE_DAYS[word] * count if word in CADENCE_DAYS else None


PERIOD_RE = re.compile(r"^\s*(\d+)\s*(day|week|month|year)s?\s*$", re.IGNORECASE)


def add_months(day, months):
    """`day` moved by whole calendar months, back where `months` is negative, clamped to the
    last day of a shorter month: `2027-05-31` less three months is `2027-02-28`."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def shift(day, period, times=1):
    """`day` moved by `times` of a period written `<n> days|weeks|months|years`, back where
    `times` is negative. ValueError on any other wording."""
    m = PERIOD_RE.match(str(period))
    if not m:
        raise ValueError(f"not a period: {period!r}; write <n> days, weeks, months or years")
    count, unit = int(m.group(1)) * times, m.group(2).lower()
    if unit in ("day", "week"):
        return day + timedelta(days=count * (7 if unit == "week" else 1))
    return add_months(day, count * (12 if unit == "year" else 1))


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def weekday_index(name):
    """0 for Monday to 6 for Sunday, from an English day name, its first three letters or
    more, or an ISO number 1 to 7. ValueError on anything else: a day written in another
    language is the caller's to translate, never guessed here."""
    text = str(name).strip().lower()
    if text.isdigit() and 1 <= int(text) <= 7:
        return int(text) - 1
    for index, day in enumerate(WEEKDAYS):
        if len(text) >= 3 and day.startswith(text):
            return index
    raise ValueError(f"not a weekday: {name!r}; write an English day name or 1 to 7")


def date_arg(text):
    """An argparse `type` for `--today`."""
    day = parse_date(text)
    if not day:
        raise argparse.ArgumentTypeError("--today wants YYYY-MM-DD")
    return day


def weekday_after(day, weekday):
    """The first `weekday` (0 for Monday) strictly after `day`: the date a promise naming a
    weekday points at, so a Wednesday promised on a Wednesday is the one a week on."""
    return day + timedelta(days=(weekday - day.weekday() - 1) % 7 + 1)


def working_days(since, until):
    """Working days after `since`, up to and including `until`, counting Monday to Friday.
    Public holidays are not known here and count as working days. 0 where `until` is not
    later than `since`."""
    if until <= since:
        return 0
    weeks, rest = divmod((until - since).days, 7)
    return weeks * 5 + sum(1 for i in range(1, rest + 1)
                           if (since + timedelta(days=i)).weekday() < 5)


def notice_date(renewal, notice, term=None, today=None):
    """The last day to give notice on an agreement renewing on `renewal`: the renewal less
    the notice period. With `term`, how often it renews, a renewal whose notice day is
    behind today rolls forward whole terms, counted from `renewal` so a clamped month never
    drifts, to the first whose notice day is still ahead."""
    today = today or date.today()
    if term and shift(renewal, term) <= renewal:
        raise ValueError(f"a term moves the renewal forward: {term!r}")
    current, rolled = renewal, 0
    deadline = shift(current, notice, -1)
    while term and deadline < today:
        rolled += 1
        current = shift(renewal, term, rolled)
        deadline = shift(current, notice, -1)
    return {"renewal": iso(current), "notice": notice, "term": term,
            "notice_date": iso(deadline), "passed": deadline < today}


def parse_markers(body):
    """Every task marker on one task line, plus the text without them.

    A date-shaped marker still has to be a real date: `2026-13-45` matches the shape and
    names no day, so it comes back as no date with `malformed_date` set, never silently.
    Every date marker on the line is checked, so `⏳ tomorrow` is flagged even where a
    valid `📅` sits beside it. The text drops the markers trailing it and any written
    before it, so `🔺 Call Jan` reads as `Call Jan`.
    """
    dates = {}
    for field, pattern in (("due", DUE_RE), ("scheduled", SCHEDULED_RE), ("start", START_RE)):
        found = pattern.search(body)
        dates[field] = found.group(1) if found and parse_date(found.group(1)) else None
    malformed = any(not DATE_RE.match(token) or not parse_date(token[:10])
                    for token in ANY_DATE_RE.findall(body))
    recur = RECUR_RE.search(body)
    prio = PRIORITY_RE.search(body)
    return {
        "text": MARKERS_RE.sub("", LEADING_MARKERS_RE.sub("", body)).strip(),
        "due": dates["due"],
        "scheduled": dates["scheduled"],
        "start": dates["start"],
        "recurring": recur.group(1).strip() if recur else None,
        "priority": prio.group(0) if prio else "",
        "malformed_date": malformed,
    }


def first_link(text):
    """The target of the first `[label](target)` in a string, or None. Read through
    `link_spans`, so a target carrying parentheses is kept whole."""
    text = str(text)
    for start, end, bracket in link_spans(text):
        target = text[start:end].strip()
        if bracket is not None and target:
            return target
    return None


def table_cells(text):
    """The cells of one table row, outer pipes dropped. An escaped `\\|` is part of its cell,
    as in Obsidian's `[[note\\|alias]]`, and is kept as written."""
    row = re.sub(r"(?<!\\)\|+$", "", text.strip().lstrip("|"))
    return [c.strip() for c in re.split(r"(?<!\\)\|", row)]


def is_separator_row(cells):
    return bool(cells) and all(SEPARATOR_CELL_RE.match(c.replace(" ", "")) for c in cells)


def _tasks(path, pattern, extra=None, keep=None):
    """Every checkbox `pattern` matches in one file, with the heading it sits under and its
    markers. Shared by the four readers below, so what counts as
    a checkbox and which heading owns it is one rule stated once rather than kept in step by
    hand.

    The section is the nearest `##`, except under `## Next actions`, where the document's
    `#` says more than the heading does. `extra`, given the raw text after the checkbox
    marker, returns fields to add beyond what every checkbox already carries; `keep`, given
    the same text, drops the checkbox where it returns false.
    """
    h1 = h2 = None
    out = []
    for lineno, text in live_lines(read_lines(path)):
        m = H1_RE.match(text)
        if m:
            h1, h2 = m.group(1).strip(), None
            continue
        m = H2_RE.match(text)
        if m:
            h2 = m.group(1).strip()
            continue
        m = pattern.match(text)
        if not m or (keep and not keep(m.group(1))):
            continue
        task = {"line": lineno,
                "section": h1 if (h2 or "").lower() == "next actions" else (h2 or h1)}
        task.update(parse_markers(m.group(1)))
        task["first_link"] = first_link(m.group(1))
        if extra:
            task.update(extra(m.group(1)))
        out.append(task)
    return out


def _done_date(raw):
    found = DONE_RE.search(raw)
    return {"done": found.group(1) if found and parse_date(found.group(1)) else None}


def open_tasks(path):
    """Every open checkbox in one file, with the heading it sits under and its markers,
    less the ones `unticked_tasks` lists.

    The section is the nearest `##`, except under `## Next actions`, where the document's
    `#` says more than the heading does.
    """
    return _tasks(path, TASK_RE, keep=lambda raw: not _done_date(raw)["done"])


def unticked_tasks(path):
    """Every open checkbox carrying a `✅ YYYY-MM-DD`: done, with the box never ticked. The
    shape `closed_tasks` returns."""
    return _tasks(path, TASK_RE, extra=_done_date, keep=lambda raw: _done_date(raw)["done"])


def closed_tasks(path):
    """Every closed checkbox (`- [x]` or `- [X]`) in one file, the same shape `open_tasks`
    returns, plus `done`: the completion date from a `✅ YYYY-MM-DD` marker on the line,
    None where it carries none. What counts as a checkbox is this library's rule, so this
    reads `open_tasks`'s own section and marker logic rather than a second copy of it.
    """
    return _tasks(path, CLOSED_TASK_RE, extra=_done_date)


def _drop(raw):
    found = DROPPED_RE.search(raw)
    text = parse_markers(raw[:found.start()] if found else raw)["text"]
    why = re.sub(r"^\((.*)\)$", r"\1", found.group(2).strip()) if found else ""
    return {"text": text, "reason": re.sub(r"^dropped:\s*", "", why, flags=re.IGNORECASE) or None,
            "dropped": found.group(1) if found and parse_date(found.group(1)) else None}


def dropped_tasks(path):
    """Every dropped checkbox (`- [-]`) in one file, the shape `open_tasks` returns, plus
    `dropped` and `reason`, from the `❌ YYYY-MM-DD (dropped: <why>)` the line ends on, each
    None where it carries none."""
    return _tasks(path, DROPPED_TASK_RE, extra=_drop)


# --- where things live --------------------------------------------------------------------

def is_live(rel):
    """A path a checkbox may live in: not archive/, not resources/."""
    posix = Path(rel).as_posix()
    return not (posix.startswith("archive/") or posix.startswith("resources/"))


def is_record(rel):
    """A path whose checkboxes are the record's, never the vault's work: anything under a
    `sources/` folder, which keeps originals as they came, or under `archive/meetings/`."""
    rel = Path(rel)
    return "sources" in rel.parts[:-1] or rel.as_posix().startswith("archive/meetings/")


# Text in these steers every later session, so an unattended run never writes them
# (protect_hook.py). Names compare case-folded, folders as consecutive path parts.
INSTRUCTION_FILES = ("claude.md", "claude.local.md", "agents.md", ".mcp.json")
INSTRUCTION_FOLDERS = ((".claude",), ("resources", "scripts"))


def instructs_sessions(path):
    """True where a write to `path` would instruct later sessions: a listed file name, or
    anything under a listed folder. Checked on the path with `..` collapsed and again with
    symlinks resolved, so neither spelling slips past."""
    absolute = os.path.abspath(path)
    for spelling in (os.path.normpath(absolute), os.path.realpath(absolute)):
        parts = [p.casefold() for p in Path(spelling).parts]
        if parts and parts[-1] in INSTRUCTION_FILES:
            return True
        folders = parts[:-1]
        for listed in INSTRUCTION_FOLDERS:
            n = len(listed)
            if any(tuple(folders[i:i + n]) == listed for i in range(len(folders) - n + 1)):
                return True
    return False


def action_files(vault):
    """Every file a checkbox may live in, per the vault's own rule: action files and
    contact files, never archive/, resources/ or a record."""
    vault = Path(vault)
    found = vault_paths(vault, "actions.md")
    for pattern in ("areas/network/*.md", "contacts/*.md", "people/*.md"):
        found += [p for p in sorted(vault.glob(pattern)) if p.name != "actions.md"]
    return [p for p in found if is_live(p.relative_to(vault))
            and not is_record(p.relative_to(vault))]


def scope_of(vault, path):
    """(bucket letter, entity label) for a file. Contact files aggregate to network,
    because one row per person floods any report."""
    parts = Path(path).relative_to(vault).parts
    if parts[0] == "projects":
        return "P", "/".join(parts[1:-1]) or parts[0]
    if parts[0] == "areas":
        if len(parts) >= 3 and parts[1] == "network":
            return "A", "network"
        return "A", "/".join(parts[1:-1]) or parts[0]
    if parts[0] in ("contacts", "people"):
        return "A", "network"
    return "?", "/".join(parts[:-1]) or parts[0]


BUCKET_LETTERS = {"projects": "P", "areas": "A", "resources/ideas": "I"}


def entity_candidates(vault, buckets=("projects", "areas")):
    """Every folder that could be `resolve_entity`'s answer, one per project, area or idea.
    `buckets` picks which of `projects/`, `areas/` and `resources/ideas/` (see
    `BUCKET_LETTERS`) to scan; the default is today's two, so an existing caller sees no
    change."""
    out = []
    for bucket in buckets:
        letter = BUCKET_LETTERS[bucket]
        base = Path(vault) / bucket
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir()):
            if d.is_dir():
                out.append({"bucket": letter, "label": d.name,
                            "path": f"{bucket}/{d.name}", "key": norm(d.name)})
    return out


def closeness(a, b):
    """How alike two folded names are, from 0 to 1: the better of the names compared whole
    and word by word, each word against its closest in the other name, from either side. The
    whole name carries a typo, the words another word order or a name given with more or
    fewer words than its folder."""
    def words(xs, ys):
        return sum(max(SequenceMatcher(None, x, y).ratio() for y in ys) for x in xs) / len(xs)

    xs, ys = a.split("-"), b.split("-")
    return max(SequenceMatcher(None, a, b).ratio(), words(xs, ys), words(ys, xs))


def resolve_entity(vault, query, buckets=("projects", "areas")):
    """Exactly one project, area (or idea, once `buckets` includes `resources/ideas`), or an
    answer about where the thing actually is.

    Exact match first, so `acme-website` still reaches its own folder in a vault that also
    holds `acme-website-v2`. Two partial matches are never chosen between, and a name that
    matches nothing is looked for in resources/ideas/ and archive/ before it is called
    missing: where the thing lives is a better answer than that it does not exist. Where
    `resources/ideas` is already one of `buckets`, an idea is resolved as a candidate like
    any other and is not reported a second time under `elsewhere`. `nearest` is the three
    closest candidates at 0.6 or more (difflib's own default cutoff), closest first.
    """
    vault = Path(vault)
    key = norm(query)
    candidates = entity_candidates(vault, buckets)

    def folded(path):
        return "/".join(norm(part) for part in str(path).strip().strip("/").split("/"))

    exact = [c for c in candidates if folded(c["path"]) == folded(query)] or \
        [c for c in candidates if c["key"] == key]
    if len(exact) == 1:
        return {"status": "resolved", "match": exact[0]}
    partial = [c for c in candidates if key and key in c["key"]]
    if len(partial) == 1:
        return {"status": "resolved", "match": partial[0]}
    if len(partial) > 1:
        return {"status": "ambiguous", "match": None,
                "candidates": [c["path"] for c in partial]}

    elsewhere = []
    if "resources/ideas" not in buckets:
        ideas = vault / "resources" / "ideas"
        if ideas.is_dir():
            elsewhere += [{"kind": "idea", "path": f"resources/ideas/{d.name}"}
                          for d in sorted(ideas.iterdir())
                          if d.is_dir() and norm(d.name) == key]
    archive = vault / "archive"
    if archive.is_dir():
        elsewhere += [{"kind": "archived", "path": d.relative_to(vault).as_posix()}
                      for d in sorted(archive.rglob("*")) if d.is_dir() and norm(d.name) == key]
    scored = [(closeness(key, c["key"]), c["path"]) for c in candidates] if key else []
    near = [path for score, path in sorted(scored, key=lambda s: (-s[0], s[1]))
            if score >= 0.6][:3]
    return {"status": "elsewhere" if elsewhere else "unresolved",
            "match": None, "elsewhere": elsewhere, "nearest": near}


# --- when a file was really last touched --------------------------------------------------

# Windows looks for `git` in the current folder before PATH, and that folder is often a vault.
os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")

# Settings that name a program git starts on a read or a commit, or make a read fetch.
STARTS_PROGRAM_RE = re.compile(
    r"filter\..*\.(clean|smudge|process)|diff\.external|diff\..*\.(command|textconv)|"
    r"gpg\.(.*\.)?program|gpg\.ssh\.defaultkeycommand|"
    r"extensions\.partialclone|remote\..*\.(promisor|partialclonefilter)",
    re.IGNORECASE | re.DOTALL)


@lru_cache(maxsize=None)
def starts_programs(directory):
    """Whether the repository at `directory` names, in settings of its own, a program git would
    start, or cannot list them. A folder several people sync can bring one in. One that the
    operator's own settings hold as well (`git lfs install --local`) is theirs."""
    done = subprocess.run(["git", "-C", directory, "config", "--list", "--show-scope", "-z"],
                          capture_output=True, timeout=30)
    fields = done.stdout.decode("utf-8", errors="replace").split("\0")
    rows = list(zip(fields[0::2], fields[1::2]))
    own = {row for scope, row in rows if scope not in ("local", "worktree")}
    return done.returncode != 0 or any(
        row not in own and STARTS_PROGRAM_RE.fullmatch(row.split("\n", 1)[0])
        for _, row in rows)


def git_bytes(directory, args):
    """git's own stdout as the bytes it wrote, run in `directory`. None where git cannot
    answer: a non-zero exit (not a repository, a ref or a path that names nothing), no git
    on PATH, a run past 30 seconds, or a repository that `starts_programs`.

    For a file's content taken from a commit, which is compared byte for byte against a
    copy on disk and need not be text at all: decoding it first would turn every byte
    outside UTF-8 into the same replacement character, and two different files into one.
    `git()` is this decoded.
    """
    try:
        if starts_programs(str(abspath(directory))):
            return None
        # No file monitor the repository names, and no index refresh, which runs a hook.
        done = subprocess.run(["git", "-C", str(directory), "-c", "core.fsmonitor=false"] +
                              list(args), capture_output=True, timeout=30,
                              env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout


def git(vault, args):
    """git's own stdout, decoded as UTF-8 regardless of the console's codepage.

    Not `subprocess.run(..., text=True)`: with no explicit encoding that decodes with the
    console's own locale codec, and on a Windows console outside UTF-8, git output naming
    anything non-ASCII (a vault's own prose, in a commit message or a diff) raises inside
    the reader thread. The call then comes back as None, which a caller cannot tell apart
    from "git said no" - the raise never reaches here to be caught. So git's raw bytes are
    taken from `git_bytes` and decoded here, the one place that decides how.
    """
    out = git_bytes(vault, args)
    return None if out is None else out.decode("utf-8", errors="replace")


# git quotes a path holding anything outside ASCII as an octal-escaped C string unless told
# not to, and a vault names its files in the operator's own language.
# A repository inside this one has settings of its own, so status does not look into it.
UNQUOTED_STATUS = ["-c", "core.quotePath=false", "status", "--porcelain", "--ignore-submodules=all"]


def git_status_lines(vault, args=()):
    """`git status --porcelain` for the vault alone, each path made vault-relative.

    Porcelain output names paths from the repo root whatever `-C` says, so a vault sitting
    below its repo's root (a vault inside a larger repo) would otherwise read every path
    with the prefix doubled, and see changes outside the vault as its own. None where git
    cannot answer. Each item is (status code, vault-relative posix path).
    """
    prefix = git(vault, ["rev-parse", "--show-prefix"])
    if prefix is None:
        return None
    prefix = prefix.strip()
    out = git(vault, UNQUOTED_STATUS + list(args or ["--", "."]))
    if out is None:
        return None
    lines = []
    for line in out.splitlines():
        name = line[3:].strip().strip('"')
        if " -> " in name:
            name = name.split(" -> ")[-1].strip('"')
        if not name.startswith(prefix):
            continue
        lines.append((line[:2], name[len(prefix):]))
    return lines


def git_modified(vault):
    lines = git_status_lines(vault)
    return {(Path(vault) / name).resolve() for _, name in lines or ()}


def git_untracked(vault, under):
    """The files `git status` reports untracked (`??`) under `under`, a folder or path
    relative to `vault`, as vault-relative posix paths. None, not `[]`, where git cannot
    answer at all (no repo, no git on PATH), so a caller can tell "nothing untracked" from
    "could not check": a report that reads the first as the second tells an operator a move
    was clean when it was never verified.
    """
    lines = git_status_lines(vault, ["--untracked-files=all", "--", Path(under).as_posix()])
    if lines is None:
        return None
    return [Path(name).as_posix() for code, name in lines if code == "??"]


def git_last_commit_date(vault, path):
    try:
        rel = Path(path).resolve().relative_to(Path(vault).resolve()).as_posix()
    except ValueError:
        return None
    out = git(vault, ["log", "-1", "--format=%as", "--", rel])
    return out.strip() if out and out.strip() else None


ALL_ZERO_HASH = "0" * 40


def git_blame_line_date(vault, path, line):
    """The date one line was really last touched, from `git blame` against the working
    tree, not `git log -L` against the file's current line numbers.

    `git log -L <n>,<n>:<file>` asks for the history of whatever sits on line `n` today,
    which a later, unrelated edit elsewhere in the file can shift without the line's own
    content ever changing - the query then walks the wrong history. `git blame -L <n>,<n>
    --porcelain -w` follows the line's content through history instead, the same way it
    tracks any line for `git blame`'s normal output, and it reads the working tree, so an
    edit not yet committed shows up rather than being silently skipped.

    Returns the ISO date of the commit that introduced the line, the literal string
    "uncommitted" where `git blame`'s all-zero commit hash says the working tree holds an
    edit git has not committed yet, or None where git could not answer at all (no git, no
    history, an unreadable path).
    """
    try:
        rel = Path(path).resolve().relative_to(Path(vault).resolve()).as_posix()
    except ValueError:
        return None
    out = git(vault, ["blame", "-L", f"{line},{line}", "--porcelain", "-w", "--", rel])
    if not out:
        return None
    first = out.splitlines()[0].split()
    if not first:
        return None
    commit_hash = first[0]
    if commit_hash == ALL_ZERO_HASH:
        return "uncommitted"
    log_out = git(vault, ["log", "-1", "--format=%as", commit_hash])
    return log_out.strip() if log_out and log_out.strip() else None


def file_dates(vault, paths):
    """{path: YYYY-MM-DD} for each file, by mtime, with one correction.

    A checkout or a sync writes many files in the same second, which leaves
    every mtime saying today and hides what is actually stale. Where three or more files
    share a moment, git's own last-commit date is the honest answer for the ones git says
    are unmodified.
    """
    paths = [Path(p) for p in paths]
    stamps = {}
    for p in paths:
        try:
            stamps[p] = p.stat().st_mtime
        except OSError:
            stamps[p] = None

    clustered = set()
    run = []
    for t, p in sorted((t, p) for p, t in stamps.items() if t is not None):
        if run and t - run[0][0] <= CLUSTER_SECONDS:
            run.append((t, p))
        else:
            if len(run) >= 3:
                clustered.update(p for _, p in run)
            run = [(t, p)]
    if len(run) >= 3:
        clustered.update(p for _, p in run)

    status = git_status_lines(vault) if clustered else None
    modified = {(Path(vault) / name).resolve() for _, name in status or ()}
    out = {}
    for p, t in stamps.items():
        stamp = date.fromtimestamp(t).isoformat() if t else None
        # `modified` names each path resolved, so a relative or symlinked one is compared
        # in that form too, or an uncommitted edit would read as its last commit's date.
        if status is not None and p in clustered and p.resolve() not in modified:
            stamp = git_last_commit_date(vault, p) or stamp
        out[p] = stamp
    return out


# --- entity state -------------------------------------------------------------------------

def stage_line(path):
    """An entity's stage, by three rules in order: a line opening on a stage label; the
    Stage row of a `## Status` table, never its header row; else the first prose line."""
    lines = [text for _, text in live_lines(read_lines(path))]
    for text in lines:
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^>?\s*[*_]{0,2}(stage|status)[*_]{0,2}\s*:\s*(.+)$", stripped, re.IGNORECASE)
        if m:
            return re.sub(r"[*_]", "", m.group(2)).strip()
    in_status = False
    for text in lines:
        if re.match(r"^##\s+status\b", text.strip(), re.IGNORECASE):
            in_status = True
            continue
        if in_status:
            if not text.strip():
                continue
            if text.strip().startswith("|"):
                cells = table_cells(text)
                if cells and cells[0].lower() == "stage" and len(cells) > 1:
                    return cells[1]
                continue
            if text.strip().startswith("#"):
                break
            return text.strip()
    for text in lines:
        if text.strip() and not text.strip().startswith("#"):
            return text.strip()[:200]
    return None


def stage_of(path):
    """An entity's Stage line in its parts: the declared name, the qualifier behind it, the
    `since` date and every other dated clause. None where the document carries no such line."""
    for _, text in live_lines(read_lines(path)):
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = STAGE_RE.match(stripped)
        if m:
            return stage_parts(re.sub(r"[*_]", "", m.group(1)).strip(), stripped)
    return None


def stage_parts(body, raw):
    name = re.split(r"\s+-\s+", body.split("(", 1)[0])[0].strip()
    rest = body[len(name):].strip().lstrip("-").strip()
    name = name.rstrip(".,;:!?").strip()
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1].strip()
    since = SINCE_RE.search(rest)
    since = since.group(1) if since and parse_date(since.group(1)) else None
    facts = []
    for clause in rest.split(";"):
        facts += [(clause.strip(), d) for d in DATE_RE.findall(clause) if parse_date(d)
                  and not (d == since and SINCE_RE.search(clause))]
    return {"name": name, "qualifier": rest, "since": since,
            "dated_facts": facts, "raw": raw}


def entity_doc(folder):
    """README.md over brief.md where a folder holds both."""
    return next((folder / n for n in ("README.md", "brief.md") if (folder / n).is_file()), None)


def header_fields(path):
    """The bold-led lines under an entity's title, field name to text, in the order written.
    A link is left as written, so `first_link` can take its target out of one.

    A one-line HTML comment (`<!-- ... -->`) is skipped rather than treated as the end of
    the block: a `CLAUDE.md` not yet on two files has the revision marker between its title
    and its first bold field.
    """
    fields, titled = {}, False
    for _, text in live_lines(read_lines(path)):
        stripped = text.strip()
        if not titled:
            titled = stripped.startswith("#")
            continue
        if COMMENT_LINE_RE.match(stripped):
            continue
        if not stripped:
            if fields:
                break
            continue
        m = HEADER_FIELD_RE.match(stripped)
        if not m:
            break
        fields[m.group(1).strip()] = m.group(2).strip()
    return fields


def field_ci(fields, name):
    """A header field or register column by name, ignoring case: a lifecycle's rule file
    names its fields in prose, and a vault's own table header may not match it letter for
    letter."""
    name = name.strip().lower()
    for k, v in fields.items():
        if k.strip().lower() == name:
            return v
    return None


ALIASES_RE = re.compile(r"^\*\*Aliases:\*\*\s*(.+)$", re.IGNORECASE)
NOT_CARDS = {"readme.md", "actions.md"}   # files beside the contact cards that are no one's
ALSO_RE = re.compile(r"^Also:\s*(.+)$", re.IGNORECASE)


def first_h1(path):
    for _, text in live_lines(read_lines(path)):
        m = H1_RE.match(text.strip())
        if m:
            return m.group(1).strip()
    return None


def contact_names(card):
    """A contact card's names: its H1, plus every alias a `**Aliases:**` or `Also:` line
    lists, split on commas and semicolons. One reading for every skill that looks a person
    up, so a card answers to the same names wherever it is asked."""
    title = first_h1(card)
    names = [title] if title else []
    for _, t in live_lines(read_lines(card)):
        m = ALIASES_RE.match(t.strip()) or ALSO_RE.match(t.strip())
        if m:
            names += [a.strip() for a in re.split(r"[,;]", m.group(1)) if a.strip()]
    return names


def register_rows(path):
    """Every row of every table in a register, one dict per row: each header cell as a key,
    the first column again as `name`, plus the `##` section it sits under, its line, and
    `cells`, the number of cells its own line actually held before padding to the header's
    width."""
    section, header, rows = None, None, []
    for lineno, text in live_lines(read_lines(path)):
        m = H2_RE.match(text)
        if m:
            section, header = m.group(1).strip(), None
            continue
        stripped = text.strip()
        if not stripped.startswith("|"):
            header = None
            continue
        cells = table_cells(stripped)
        if header is None:
            header = [CELL_MARKS_RE.sub("", c).strip() for c in cells]
            continue
        if is_separator_row(cells):
            continue
        row = dict(zip(header, cells + [""] * (len(header) - len(cells))))
        row.update({"name": cells[0] if cells else "", "section": section, "line": lineno,
                    "cells": len(cells)})
        rows.append(row)
    return rows


# --- who writes the vault ------------------------------------------------------------------

ROSTER_HEADING = "Who writes this vault"
ROLES = ("keeper", "member", "steward")
ROLE_WORD_RE = re.compile(r"[a-z]+")


def roster(vault):
    """The `## Who writes this vault` table, one dict per person: `person`, the first cell's
    text; `card`, the file name without `.md` of the contact card that cell links, else the
    person folded by `norm`; `role`, the first word of the `Role` cell where it is one of
    ROLES, any case, else None; and `line`. None where the vault has no roster: it then has
    one writer, the operator, who keeps it."""
    path = Path(vault) / "CLAUDE.md"
    headings = (H2_RE.match(t) for _, t in live_lines(read_lines(path)))
    if not any(m and m.group(1).strip() == ROSTER_HEADING for m in headings):
        return None
    out = []
    for row in register_rows(path):
        if row["section"] != ROSTER_HEADING:
            continue
        cell = row["name"]
        person = CELL_MARKS_RE.sub("", re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", cell)).strip()
        href = first_link(cell)
        card = norm(Path(unquote(href)).stem if href and href.endswith(".md") else person)
        role_cell = next((v for k, v in row.items() if str(k).strip().lower() == "role"), "")
        word = ROLE_WORD_RE.match(CELL_MARKS_RE.sub("", role_cell).strip().lower())
        out.append({"person": person, "card": card,
                    "role": word.group(0) if word and word.group(0) in ROLES else None,
                    "line": row["line"]})
    return out


def operator_card(paraos_home=None):
    """Who "I" am, which a vault's shared files cannot say: the file name without `.md` of the
    operator's own contact card, from `<paraos home>/operator.json`, `{"card": "jane-doe"}`.
    None where the file is missing, does not parse, or names no card."""
    data = read_json(paraos_home_dir(paraos_home) / "operator.json")
    card = data.get("card") if isinstance(data, dict) else None
    if not isinstance(card, str) or not card.strip():
        return None
    return norm(re.sub(r"\.md$", "", card.strip(), flags=re.IGNORECASE))


def writer(vault, card):
    """The operator's place in a vault: their roster row, matched on `card`. A vault with no
    roster has one writer, the operator, so it answers `{"person": None, "card": card,
    "role": "keeper", "line": None}`. None where the roster has no row for `card`, or `card`
    is None."""
    rows = roster(vault)
    if rows is None:
        return {"person": None, "card": card, "role": "keeper", "line": None}
    return next((r for r in rows if card and r["card"] == card), None)


def reserved_for(row, writers, me):
    """Whose runs pull a source row, as (verdict, detail): ("pull", None) with no marker, or
    one naming the running writer `me`; ("skip", person) where `pulled_by` names another
    roster writer, matched on their name or card; ("held", why) where the row names or
    implies a puller this run cannot confirm: no roster (`writers` None), a name it does not
    hold, no running writer known, or `mentions_puller` with no `pulled_by`."""
    name = row.get("pulled_by")
    if not name:
        if row.get("mentions_puller"):
            return "held", "says who pulls it, but not as `pulled by <name>`"
        return "pull", None
    if writers is None:
        return "held", f"pulled by {name}, in a vault with no `## {ROSTER_HEADING}` roster"
    key = norm(name)
    named = next((w for w in writers if key in (norm(w["person"]), w["card"])), None)
    if named is None:
        return "held", f"pulled by {name}, who is not on the roster"
    if me is None:
        return "held", (f"pulled by {named['person']}, and operator.json does not say whether "
                        "that is you")
    return ("pull", None) if named["card"] == me["card"] else ("skip", named["person"])


# --- what the vault declares ---------------------------------------------------------------

def _declared(value):
    """One declaration line's value as a name: markdown marks dropped, whitespace
    collapsed, None where nothing is left."""
    text = re.sub(r"\s+", " ", CELL_MARKS_RE.sub("", value or "")).strip()
    return text or None


def declarations(vault):
    """What a vault says it is built from, read from the lines under its `CLAUDE.md` title
    (`header_fields`): {type, flavor, modules}. `modules` is the `**Modules:**` line split
    on its commas in the order written, `[]` where the vault declares none.

    One reading for every skill, because the declaration picks the addons a vault is
    measured against: two skills reading it two ways give one vault two verdicts.
    """
    fields = header_fields(Path(vault) / "CLAUDE.md")
    modules = [m.strip() for m in (_declared(field_ci(fields, "Modules")) or "").split(",")]
    return {"type": _declared(field_ci(fields, "Type")),
            "flavor": _declared(field_ci(fields, "Flavor")),
            "modules": [m for m in modules if m]}


LOCALE_LINE_RE = re.compile(r"^\*\*Locale:?\*\*:?\s*(.*)$", re.IGNORECASE)
LOCALE_FIELD_RE = re.compile(
    r"^(country|currency|financial year ends|numbers|dates|time zone)\b\s*:?\s*(.*)$",
    re.IGNORECASE)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december")


def locale(vault):
    """The `**Locale:**` line a vault's `CLAUDE.md` declares (the template puts it under
    `## Language`): {country, currency, year_end, numbers, dates, time_zone}, each the text
    written after its label, `·`-separated. A field the line leaves out, or that still holds
    a `{{placeholder}}`, is None; a vault with no such line answers {}. The prose after the
    line's last field is not part of it.

    Text only: `year_end_of` reads the year end, `amount_of` the currency and the numbers, and
    the rest is read by the model.
    """
    keys = {"country": "country", "currency": "currency", "financial year ends": "year_end",
            "numbers": "numbers", "dates": "dates", "time zone": "time_zone"}
    for _, text in live_lines(read_lines(Path(vault) / "CLAUDE.md")):
        m = LOCALE_LINE_RE.match(text.strip())
        if not m:
            continue
        out = dict.fromkeys(keys.values())
        for segment in m.group(1).split("·"):
            f = LOCALE_FIELD_RE.match(segment.strip())
            if not f:
                continue
            value = re.split(r"\.\s", f.group(2), maxsplit=1)[0].strip().rstrip(".").strip()
            if value and "{{" not in value:
                out[keys[f.group(1).lower()]] = value
        return out
    return {}


def _month(word):
    word = word.lower().rstrip(".")
    hits = [n for n, name in enumerate(MONTHS, 1) if len(word) >= 3 and name.startswith(word)]
    return hits[0] if len(hits) == 1 else None


def year_end_of(text):
    """A financial year's last day as (month, day), from `30 June`, `June 30`, `30th of Jun`
    or `06-30` (`--06-30`), month names in English as structural files are. None where the
    text is none of those or names no day of any year; 29 February is accepted."""
    t = " ".join((text or "").split()).rstrip(".")
    numeric = re.fullmatch(r"-{0,2}(\d{1,2})-(\d{1,2})", t)
    day_first = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([A-Za-z]+\.?)", t)
    month_first = re.fullmatch(r"([A-Za-z]+\.?)\s+(\d{1,2})(?:st|nd|rd|th)?", t)
    if numeric:
        month, day = int(numeric.group(1)), int(numeric.group(2))
    elif day_first:
        month, day = _month(day_first.group(2)), int(day_first.group(1))
    elif month_first:
        month, day = _month(month_first.group(1)), int(month_first.group(2))
    else:
        return None
    if not month or not 1 <= month <= 12 or not 1 <= day <= calendar.monthrange(2000, month)[1]:
        return None
    return month, day


CURRENCY_CODE_RE = re.compile(r"([A-Z]{3})(?![A-Za-z])")
GROUP_SPACES = "   "


def _currency_mark(text):
    """(mark, rest): the ISO 4217 code or currency symbol `text` opens on, else (None, text)."""
    m = CURRENCY_CODE_RE.match(text)
    if m:
        return m.group(1), text[m.end():]
    if text[:1] and unicodedata.category(text[0]) == "Sc":
        return text[0], text[1:]
    return None, text


def vault_currency(loc):
    """The `**Locale:**` currency as one mark: its code (`EUR (€)` is EUR), else its symbol,
    else None. `loc` is what `locale()` answers."""
    text = (loc or {}).get("currency") or ""
    code = re.search(r"\b[A-Z]{3}\b", text)
    symbol = next((c for c in text if unicodedata.category(c) == "Sc"), None)
    return code.group(0) if code else symbol


def amount_of(text, loc):
    """The amount `text` opens on, read by the `**Locale:**` line `loc` (what `locale()`
    answers) as figures.md has amounts written: {amount, currency}, else None.

    The currency may stand before or after the number, as a code or a symbol. The vault's own
    symbol or code, or no mark at all, is the vault's currency; any other mark is kept as
    written, so a caller never adds it to the vault's. The number is read by the declared
    `numbers` convention (`1,234.56`, `1.234,56`, `1 234,56`, any space grouping the last);
    with none declared, only plain digits are, since `4.500` could be either. Words before
    the amount (`at most €18,000`, `unknown (2 sites)`) read None.
    """
    loc = loc or {}
    seps = [c for c in (loc.get("numbers") or "") if not c.isdigit()]
    group, decimal = (seps[0], seps[-1]) if len(seps) > 1 else (None, (seps or [None])[0])
    num = rf"\d+(?:{re.escape(decimal)}\d+)?" if decimal else r"\d+"
    if group:
        g = f"[{GROUP_SPACES}]" if group.isspace() else re.escape(group)
        num = rf"\d{{1,3}}(?:{g}\d{{3}})+(?:{re.escape(decimal)}\d+)?|{num}"

    pre, rest = _currency_mark((text or "").strip())
    m = re.match(rf"(?:{num})(?![.,]?\d)", rest.lstrip(GROUP_SPACES) if pre else rest)
    if not m:
        return None
    post = None if pre else _currency_mark(m.string[m.end():].lstrip(GROUP_SPACES))[0]
    digits = re.sub(f"[{GROUP_SPACES}]" if group and group.isspace() else re.escape(group or " "),
                    "", m.group(0))
    figure = Decimal(digits.replace(decimal, ".") if decimal else digits)
    mark, own = pre or post, vault_currency(loc)
    own_marks = {own, *(c for c in loc.get("currency") or "" if unicodedata.category(c) == "Sc")}
    return {"amount": int(figure) if figure == figure.to_integral_value() else float(figure),
            "currency": own if mark is None or mark in own_marks else mark}


KIT_IMPORT_RE = re.compile(r"^@(\.claude/para-os/[\w.-]+\.md)\s*$")


def kit_files(vault):
    """The kit's fixed files a vault's CLAUDE.md imports (`@.claude/para-os/<name>.md`), in
    its order. They hold the defaults; the vault's own file wins over them."""
    vault = Path(vault)
    found = (KIT_IMPORT_RE.match(text.strip())
             for _, text in live_lines(read_lines(vault / "CLAUDE.md")))
    return [vault / m.group(1) for m in found if m and (vault / m.group(1)).is_file()]


def lifecycles(vault):
    """Every lifecycle a vault declares: the heading, the entity noun, and the stages in
    table order with the PARA home each one lives in. A kit file the vault imports gives a
    module's default table, which the vault's own table under the same heading replaces."""
    own = declared_lifecycles(Path(vault) / "CLAUDE.md")
    named = {lc["heading"].lower() for lc in own}
    return [lc for path in kit_files(vault) for lc in declared_lifecycles(path)
            if lc["heading"].lower() not in named] + own


def declared_lifecycles(path):
    """The lifecycles one file declares."""
    lines = list(live_lines(read_lines(path)))
    out = []
    for i, (_, text) in enumerate(lines):
        m = HEADING_RE.match(text)
        if not m or not m.group(2).lower().endswith("lifecycle"):
            continue
        stages = lifecycle_stages(lines[i + 1:], len(m.group(1)))
        if stages:
            out.append({"heading": m.group(2), "noun": lifecycle_noun(m.group(2)),
                        "stages": stages})
    return out


def lifecycle_noun(heading):
    """The heading's first word, where it has one before the word lifecycle."""
    words = heading.split()
    return words[0].lower() if len(words) > 1 else None


def lifecycle_stages(rest, level):
    """The stages of the first table under a lifecycle heading that declares a Stage column
    and a PARA home column. Another table above it is somebody else's."""
    header, stages = None, []
    for _, text in rest:
        m = HEADING_RE.match(text)
        if m and len(m.group(1)) <= level:
            break
        stripped = text.strip()
        if not stripped.startswith("|"):
            if header:
                break
            continue
        cells = table_cells(stripped)
        if header is None:
            keys = [CELL_MARKS_RE.sub("", c).strip() for c in cells]
            if keys[0].lower() == "stage" and any(k.lower() == "para home" for k in keys):
                header = keys
            continue
        if not is_separator_row(cells):
            stages += stage_entries(header, cells)
    return stages


def stage_entries(header, cells):
    """One entry per name a Stage cell declares, all of them sharing the row's home."""
    row = dict(zip(header, cells + [""] * (len(header) - len(cells))))
    home_key = next(k for k in header if k.lower() == "para home")
    home, is_row = parse_home(row[home_key])
    columns = {k: v for k, v in row.items() if k.lower() not in ("stage", "para home")}
    names = re.sub(r"[*_]", "", row[header[0]]).split(":", 1)[0]
    return [{"name": name.strip(), "home": home, "terminal": home.startswith("archive/"),
             "row": is_row, "columns": dict(columns)}
            for name in names.split(",") if name.strip()]


def names_other_computer(path):
    """Whether a path starts as a network share does. On Windows, opening one signs in to the
    computer it names, so such a path is never opened, not even to see whether it exists."""
    return re.match(r"\s*[\\/]{2}", str(path)) is not None


def leaves_vault(path):
    """Whether a path a vault's own text declares is anything but a path down from its root.
    Asked before the path is opened: anyone writing the vault can change that text."""
    p = PureWindowsPath(str(path).strip())
    return bool(p.drive or p.root or ".." in p.parts)


def parse_home(cell):
    """A PARA home cell as (path, is a row home). The `(row)` suffix is the declaration. A
    home outside the vault is no home."""
    text = CELL_MARKS_RE.sub("", cell).strip()
    is_row = text.lower().endswith("(row)")
    home = text[:-len("(row)")].strip() if is_row else text
    return ("", False) if leaves_vault(home) else (home, is_row)


# --- what a vault pulls from --------------------------------------------------------------

TRIAGE_HEADING_RE = re.compile(r"triage sources", re.IGNORECASE)
SCRIPT_SUFFIXES = (".py", ".js", ".mjs", ".ps1", ".sh")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
BACKTICK_SPAN_RE = re.compile(r"`([^`]+)`")
CADENCE_HINT_RE = re.compile(r"🔁️?\s*(every(?:\s+\d+)?\s+[A-Za-z]+)")
SENT_HINT_RE = re.compile(r"📤️?\s*sent\b", re.IGNORECASE)
PULLED_BY_RE = re.compile(r"\bpulled by\s+([^,;:()|]+)", re.IGNORECASE)
PULLER_RE = re.compile(r"\bpull(?:s|ed)\b", re.IGNORECASE)


def _pulled_by(cells):
    """The name after `pulled by` in the first cell carrying one, a link read as its text,
    running to a comma, semicolon, colon, parenthesis or sentence end, trailing punctuation
    trimmed. None where no cell does."""
    for raw in cells:
        m = PULLED_BY_RE.search(_md_cell(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", raw)))
        name = re.split(r"[.!?]\s", m.group(1))[0].strip().rstrip(".!?").strip() if m else ""
        if name:
            return name
    return None


def _md_cell(text):
    """A table cell with its backticks and `**` stripped and whitespace collapsed: the
    plain text a caller reads a field as, not what a rewriter would have to find on disk."""
    return re.sub(r"\s+", " ", CELL_MARKS_RE.sub("", text)).strip()


def _first_email(text):
    m = EMAIL_RE.search(text)
    return m.group(0) if m else None


def _triage_columns(header):
    """Source/type/endpoint/relevant column index in a Triage sources header row, by name
    where the row names a column (case-insensitive substring), else by the position the
    convention itself declares. A vault that translates only one column heading (a
    "Pertinent quand" in place of "Relevant when") still gets the other three by name."""
    hints = ("source", "type", "endpoint", "relevant")
    found = {}
    for hint in hints:
        for i, cell in enumerate(header):
            if hint in cell.lower():
                found[hint] = i
                break
    for i, hint in enumerate(hints):
        found.setdefault(hint, i)
    return found


def _normalize_connector(text):
    """A connector name folded to the one spelling every dispatcher reads: two vaults spell
    the Gmail connector two different ways, and a literal dispatch on the raw text misses
    one of them."""
    text = text.strip()
    lowered = text.lower()
    if "gmail" in lowered and "claude" in lowered:
        return "claude_ai_Gmail"
    return text


def _triage_kind(type_text):
    """(kind, connector name) from a Triage sources Type cell, already markdown-stripped."""
    lowered = type_text.lower()
    for kind in ("sync-script", "fetch-script", "drive"):
        if lowered.startswith(kind):
            return kind, None
    if lowered.startswith("connector"):
        after = type_text.split(":", 1)[1] if ":" in type_text else ""
        after = SENT_HINT_RE.sub("", CADENCE_HINT_RE.sub("", after)).strip()
        name, recording = re.subn(r"\s+recording$", "", after, flags=re.IGNORECASE)
        return "recording" if recording else "connector", _normalize_connector(name)
    return "unknown", None


def _triage_path(endpoint_raw):
    """A sync/fetch-script row's script path: the first backticked span whose first
    whitespace-separated token names a script file, taking that token only, else the first
    bare token in the cell that does. None where nothing qualifies."""
    for span in BACKTICK_SPAN_RE.findall(endpoint_raw):
        token = span.split()[0] if span.split() else ""
        if token.lower().endswith(SCRIPT_SUFFIXES):
            return token
    bare = BACKTICK_SPAN_RE.sub(" ", endpoint_raw).replace("*", " ")
    for token in bare.split():
        if token.lower().endswith(SCRIPT_SUFFIXES):
            return token
    return None


def _triage_drive_id(endpoint_raw):
    """A drive row's id: the first backticked span in the endpoint, else its first word."""
    m = BACKTICK_SPAN_RE.search(endpoint_raw)
    if m:
        return m.group(1).strip()
    words = _md_cell(endpoint_raw).split()
    return words[0] if words else None


def _triage_row(header, cells, lineno):
    cols = _triage_columns(header)

    def cell(name):
        idx = cols.get(name)
        return cells[idx] if idx is not None and idx < len(cells) else ""

    type_raw, endpoint_raw = cell("type"), cell("endpoint")
    type_text, endpoint_text = _md_cell(type_raw), _md_cell(endpoint_raw)
    kind, connector = _triage_kind(type_text)
    path = _triage_path(endpoint_raw) if kind in ("sync-script", "fetch-script") else None
    cadence = next((m.group(1) for m in map(CADENCE_HINT_RE.search, cells) if m), None)
    return {
        "line": lineno, "source": cell("source").strip(), "type": type_text, "kind": kind,
        "connector": connector, "endpoint": endpoint_text, "path": path,
        "mailbox": _first_email(endpoint_text),
        "drive_id": _triage_drive_id(endpoint_raw) if kind == "drive" else None,
        "relevant_when": cell("relevant").strip(), "cadence": cadence,
        "sent": bool(SENT_HINT_RE.search(type_text)), "pulled_by": _pulled_by(cells),
        "mentions_puller": any(PULLER_RE.search(c) for c in cells),
    }


def triage_sources(vault):
    """The `## Triage sources` block of a vault's CLAUDE.md, machine-read: one row per
    mailbox, recording source, script or drive lookup the vault declares, so `/para-triage` and `/para-ingest`
    answer the same question about it from one reading rather than two. `declared` says
    whether the section exists at all, so a vault with none is not reported the same as a
    vault whose table merely holds no rows. A table inside a fenced block is a sample, not a
    declaration, and is skipped the way `live_lines` skips it everywhere else. `cadence` is
    a row's `🔁 every <period>` hint, in any cell: how often the source should deliver.
    `sent` is whether its Type cell carries `📤 sent`, asking for the sent-mail pass of
    connectors.md; neither hint changes the row's `kind` or `connector`. `pulled_by` is the
    writer a `pulled by <name>` in any cell reserves the row for, else None, and
    `mentions_puller` whether any cell says `pulls` or `pulled`, in whatever form.
    """
    path = Path(vault) / "CLAUDE.md"
    if not path.is_file():
        return {"declared": False, "rows": []}
    lines = list(live_lines(read_lines(path)))
    start = None
    for i, (_, text) in enumerate(lines):
        m = HEADING_RE.match(text)
        if m and len(m.group(1)) == 2 and TRIAGE_HEADING_RE.fullmatch(m.group(2)):
            start = i + 1
            break
    if start is None:
        return {"declared": False, "rows": []}
    header, rows = None, []
    for lineno, text in lines[start:]:
        m = HEADING_RE.match(text)
        if m and len(m.group(1)) == 2:
            break
        stripped = text.strip()
        if not stripped.startswith("|"):
            header = None
            continue
        cells = table_cells(stripped)
        if header is None:
            header = [CELL_MARKS_RE.sub("", c).strip() for c in cells]
            continue
        if is_separator_row(cells):
            continue
        rows.append(_triage_row(header, cells, lineno))
    return {"declared": True, "rows": rows}


# --- a vault's scripts, approved and gated -------------------------------------------------

GATE = 20
SCRIPT_TIMEOUT = 300
WOULD_WRITE_RE = re.compile(r"would write:\s*(\d+)")
WROTE_RE = re.compile(r"(?<!would )wrote:\s*(\d+)")


def resolve_script(root, declared):
    """The declared script, never one outside the vault: a row is text anyone writing the
    vault can change."""
    if leaves_vault(declared):
        return None
    for path in (root / declared, root / "resources" / "scripts" / Path(declared).name):
        if path.is_file() and Path(root).resolve() in path.resolve().parents:
            return path
    return None


# Runs a Python script without the folders a file beside it, or in the vault, would load from.
ISOLATED = ("import sys; sys.path = [p for p in sys.path if p]; sys.argv.pop(0); import runpy; "
            "runpy.run_path(sys.argv[0], run_name='__main__')")


def launcher(script):
    if script.suffix == ".py":
        return [sys.executable, "-c", ISOLATED]
    if script.suffix in (".js", ".mjs"):
        return ["node"]
    return None


def run_script(cmd, cwd):
    """(stdout, error): the error a short line, None where the command exited 0."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        done = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=SCRIPT_TIMEOUT, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        return "", str(err)
    if done.returncode != 0:
        last = (done.stderr or done.stdout or "").strip().splitlines()
        return done.stdout, f"exit {done.returncode}: {last[-1] if last else 'no output'}"
    return done.stdout, None


def approved_scripts(paraos_home=None):
    """`<paraos home>/approved-scripts.json`: what the operator let run on this computer, by the
    sha256 of the script. It lives outside every vault, so nobody writing one can add to it."""
    data = read_json(paraos_home_dir(paraos_home) / "approved-scripts.json")
    return data if isinstance(data, dict) else {}


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def script_refusal(script, paraos_home=None):
    """Why a script a vault holds may not start, else None: only one the operator approved as it
    stands now runs, and each start asks again."""
    if launcher(script) is None:
        return f"cannot run a {script.suffix} script"
    try:
        approved = sha256_of(script) in approved_scripts(paraos_home)
    except OSError as err:
        return str(err)
    return None if approved else (f"{script.name} is new on this computer or has changed: not run, "
                                  "it waits for your yes (paraos_vault.py scripts)")


def run_approved(script, args, root, paraos_home=None):
    """`run_script` for a script a vault holds, where nothing refuses it."""
    refusal = script_refusal(script, paraos_home)
    return ("", refusal) if refusal else run_script(launcher(script) + [str(script), *args], root)


def vault_scripts(vault, paraos_home=None):
    """Each script the vault's `## Triage sources` names, once: `script`, `sha256` (None where it is
    not there), `approved`, and `kit`, whether it is the para-os clone's own copy byte for byte,
    None without a clone."""
    vault, clone = Path(vault), find_clone(None, paraos_home)[0]
    approved, out = approved_scripts(paraos_home), {}
    for row in triage_sources(vault)["rows"]:
        script = resolve_script(vault, row["path"]) if row["path"] else None
        name = rel_posix(vault, script) if script else row["path"]
        if not name or name in out:
            continue
        sha = sha256_of(script) if script else None
        masters = [sha256_of(p) for p in clone.glob(f"integrations/*/{script.name}")] \
            if clone and script else []
        out[name] = {"script": name, "sha256": sha, "approved": sha in approved,
                     "kit": sha in masters if clone else None}
    return list(out.values())


def approve_scripts(vault, shas, paraos_home=None):
    """Record the operator's yes for scripts `vault_scripts` lists, and list them again. A
    ValueError names a sha256 no script of this vault has now."""
    named = {r["sha256"]: r["script"] for r in vault_scripts(vault, paraos_home) if r["sha256"]}
    for sha in shas:
        if sha not in named:
            raise ValueError(f"no script this vault names has the sha256 {sha}")
    path = paraos_home_dir(paraos_home) / "approved-scripts.json"
    if path.is_file() and not isinstance(read_json(path), dict):
        raise ValueError(f"{path} does not parse")
    data = approved_scripts(paraos_home)
    for sha in shas:
        data.setdefault(sha, {"script": named[sha], "vault": str(vault), "date": iso(date.today())})
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return vault_scripts(vault, paraos_home)


def sync_run(vault, root, declared, write, paraos_home=None):
    """Run one sync script, gated: dry first, then with `--write` only where the dry run's last
    `would write: N` is GATE or fewer. /para-ingest's prepare and /para-triage's scan both run
    their sync scripts here, so the gate holds whoever starts one."""
    record = {"vault": vault, "script": declared, "would_write": None, "written": 0,
              "error": None}
    script = resolve_script(root, declared) if declared else None
    if script is None:
        record["error"] = f"{declared} not found in {vault}" if declared else "names no script"
        return record
    out, error = run_approved(script, [], root, paraos_home)
    counts = WOULD_WRITE_RE.findall(out)
    if error or not counts:
        record["error"] = error or "its dry run printed no `would write: N` line: not written"
        return record
    record["would_write"] = n = int(counts[-1])
    if n > GATE:
        record["error"] = f"would write {n}, over the {GATE}-item gate: not written"
    elif write and n:
        out, error = run_approved(script, ["--write"], root, paraos_home)
        wrote = WROTE_RE.findall(out)
        record["written"] = int(wrote[-1]) if wrote else 0 if error else n
        record["error"] = error
    return record


# --- vault hygiene ------------------------------------------------------------------------

FROZEN_MARKER_RE = re.compile(r"frozen record|third-party verbatim|kept as generated", re.IGNORECASE)


def checkbox_rows(text):
    """{bucket: cells} from the `Where a checkbox may live` table, the bucket cell stripped of
    backticks and bold (`areas/network/`), the rest lowercased and stripped the same way."""
    rows, inside = {}, False
    for _, line in live_lines(split_lines(text)):
        heading = HEADING_RE.match(line)
        if heading:
            inside = heading.group(2).strip().lower() == "where a checkbox may live"
            continue
        if not inside or not line.lstrip().startswith("|"):
            continue
        cells = [CELL_MARKS_RE.sub("", c).strip() for c in table_cells(line)]
        if len(cells) > 1 and not is_separator_row(cells) and cells[0].lower() != "bucket":
            rows[cells[0]] = [c.lower() for c in cells[1:]]
    return rows


def vault_checkbox_rows(vault):
    """The vault's checkbox table over the default one of a kit file it imports: a row the
    vault writes replaces the default row of the same bucket."""
    rows = {}
    for path in kit_files(vault) + [Path(vault) / "CLAUDE.md"]:
        rows.update(checkbox_rows(read_text(path)))
    return rows


def contact_card_level(vault):
    """What a contact card may hold: `yes`, `relationship only` or `never`, from the
    `actions.md` cell of the `areas/network/` row, else its State cell. With no row of the
    vault's own, a `## Who writes this vault` roster implies `never` and anything else takes
    the kit's row."""
    text = read_text(Path(vault) / "CLAUDE.md")
    rows = checkbox_rows(text)
    if not (rows.get("areas/network/") or rows.get("areas/network")):
        if re.search(r"^## Who writes this vault\s*$", text, re.MULTILINE):
            return "never"
        rows = vault_checkbox_rows(vault)
    cells = rows.get("areas/network/") or rows.get("areas/network") or []
    return next((lv for cell in cells[:2] for lv in ("never", "relationship only")
                 if cell.startswith(lv)), "yes")


def _frozen(lines, first):
    header = [text for n, text in live_lines(lines[:15]) if n < first]
    return any(text.lstrip().startswith(">") for text in header) or \
        any(FROZEN_MARKER_RE.search(text) for text in header)


def never_folders(vault):
    """Every folder in the vault its checkbox table declares at `never`, without its slash."""
    return [k.strip("/") for k, cells in vault_checkbox_rows(vault).items()
            if cells[0].startswith("never") and "," not in k and k.endswith("/")
            and not leaves_vault(k.strip("/"))]


def misplaced_checkboxes(vault, with_closed=False):
    """Open checkboxes where the vault forbids them, per bucket, worst file first: `archive`,
    `resources`, `areas/network` where the vault's contact-card level is `never`, and any
    other folder its checkbox table declares at `never` (work tracked somewhere else).
    `with_closed` adds `closed`, the ticked checkboxes on those cards, which `never` forbids
    too. A record (`is_record`) is never read.

    A file is a frozen record - and left alone - by either of two independent triggers in
    its first fifteen live lines before the first checkbox: a blockquote (unchanged from
    before), or plain prose naming itself one of "frozen record", "third-party verbatim" or
    "kept as generated", case-insensitively, with no blockquote required. Either is enough
    on its own; a file with an unrelated blockquote and no marker text is still exempt, and
    a file with the marker text and no blockquote is exempt too.
    """
    vault = Path(vault)
    out, closed = {}, {}
    cards = contact_card_level(vault) == "never"
    declared = [k for k in never_folders(vault)
                if k not in ("archive", "resources", "areas/network")]
    for parent in ("archive", "resources") + (("areas/network",) if cards else ()) + \
            tuple(declared):
        base = vault / parent
        rows, ticked = [], []
        if base.is_dir():
            paths = sorted(base.glob("*.md")) if parent == "areas/network" else \
                vault_paths(vault, "*.md", (), parent)
            for path in paths:
                if (parent == "areas/network" and path.name.lower() == "readme.md") or \
                        is_record(path.relative_to(vault)):
                    continue
                lines = read_lines(path)
                open_lines = [n for n, text in live_lines(lines) if TASK_RE.match(text)]
                done = [n for n, text in live_lines(lines) if CLOSED_TASK_RE.match(text)] \
                    if parent == "areas/network" else []
                if not (open_lines or done) or _frozen(lines, min(open_lines + done)):
                    continue
                rel = path.relative_to(vault).as_posix()
                if open_lines:
                    rows.append({"file": rel, "open": len(open_lines)})
                if done:
                    ticked.append({"file": rel, "closed": len(done)})
        out[parent] = sorted(rows, key=lambda r: -r["open"])
        if parent == "areas/network":
            closed[parent] = sorted(ticked, key=lambda r: -r["closed"])
    if with_closed:
        out["closed"] = closed
    return out


def other_checkbox_paths(vault):
    """Every `.md` under `projects/` and `areas/` that is not an action file, a contact file
    (action_files() already covers both) or a record, and carries at least one open
    checkbox: the boxes no brief counts, in a log, a plan or a meeting note. Never in a folder
    the vault declares `never`, whose boxes `misplaced_checkboxes` reports, but for
    `areas/network/`, where it reads the cards alone."""
    vault = Path(vault)
    action_set = set(action_files(vault))
    never = [f for f in never_folders(vault) if f != "areas/network"]
    out = []
    for bucket in ("projects", "areas"):
        for path in vault_paths(vault, "*.md", (), bucket):
            if path in action_set or path.name == "actions.md" or \
                    is_record(path.relative_to(vault)) or under_any(rel_posix(vault, path), never):
                continue
            if open_tasks(path):
                out.append(path)
    return out


def stray_checkboxes(vault):
    """`other_checkbox_paths()` less the frozen records, as `{file, open}`, worst first."""
    vault = Path(vault)
    rows = []
    for path in other_checkbox_paths(vault):
        lines = read_lines(path)
        opens = [n for n, text in live_lines(lines) if TASK_RE.match(text)]
        if opens and not _frozen(lines, opens[0]):
            rows.append({"file": path.relative_to(vault).as_posix(), "open": len(opens)})
    return sorted(rows, key=lambda r: -r["open"])


BOLD_LEAD_RE = re.compile(r"^\*\*(.+?)\*\*")


WAITING_ON_RE = re.compile(r"^\**\s*waiting on\b\**\s*(.+)$", re.IGNORECASE)


def waiting_on(text):
    """`{person, what, since}` for an item owed by someone else, written `Waiting on
    <person>: <what> (since YYYY-MM-DD)`, else None. The person is a link's label where the
    line links a card, and every other link reads as its label too; `since` is None where the
    line names no date."""
    m = WAITING_ON_RE.match(text.strip())
    if not m:
        return None
    rest = m.group(1)
    label = re.match(r"^\s*\[([^\]]+)\]", rest)
    who, _, what = link_labels(rest).partition(":")
    since = SINCE_RE.search(rest)
    what = re.sub(r"\(\s*since\s+\d{4}-\d{2}-\d{2}\s*\)", "", what).strip(" .")
    return {"person": (label.group(1) if label else who).strip(" *"), "what": what or None,
            "since": since.group(1) if since else None}


def cap_count(tasks):
    """The open items a file's cap counts: every one but a wait on someone else."""
    return sum(1 for t in tasks if not waiting_on(t["text"]))


def headline(text):
    """An action's headline: its bold lead where it opens on one, else the whole text."""
    m = BOLD_LEAD_RE.match(text.strip())
    return m.group(1).strip() if m else text.strip()


def entity_of(vault, path):
    """The vault-relative entity a file belongs to: `projects/<x>`, `areas/<x>`, or the
    contact file itself under `areas/network/`. None for anything else."""
    parts = Path(path).resolve().relative_to(Path(vault).resolve()).parts
    if len(parts) >= 3 and parts[:2] == ("areas", "network"):
        return "/".join(parts[:3])
    if len(parts) >= 3 and parts[0] in ("projects", "areas"):
        return "/".join(parts[:2])
    return None


def section_bullets(path, name):
    """The top-level plain bullets under a `## <name>` heading, `{line, text}` each."""
    out, inside = [], False
    for n, line in live_lines(read_lines(path)):
        heading = HEADING_RE.match(line)
        if heading:
            inside = heading.group(2).strip().lower() == name
            continue
        if inside and re.match(r"^[-*] (?!\[[ xX-]\])", line):
            out.append({"line": n, "text": line[2:].strip()})
    return out


def open_items(vault, files):
    """What an end-of-work reconcile asks about: for each entity the `files` belong to, its
    open checkboxes and its `## Backlog` bullets, in its action file or its contact file."""
    vault = Path(vault)
    out = {}
    for f in files:
        try:
            entity = entity_of(vault, f)
        except ValueError:
            continue
        if not entity or entity in out:
            continue
        home = vault / entity
        doc = home if home.is_file() else home / "actions.md"
        if not doc.is_file():
            continue
        rel = doc.relative_to(vault).as_posix()
        out[entity] = {"file": rel,
                       "open": [{"line": t["line"], "text": t["text"], "due": t["due"],
                                 "recurring": t["recurring"]} for t in open_tasks(doc)],
                       "backlog": section_bullets(doc, "backlog")}
    return [dict(entity=k, **v) for k, v in sorted(out.items())]


CADENCE_RE = re.compile(r"every\s+(?:(\d+)\s+)?(day|week|month|year)s?\b(.*)", re.IGNORECASE)


def next_occurrence(line, today):
    """A recurring task ticked today: `{closed, next}`, the line closed with `✅ <today>` and
    its successor reopened on the next due date. The next date is one cadence on from the
    line's `📅` (from today for `when done`, or a line with no `📅`). ValueError where the
    line carries no cadence this can count: every <n> days, weeks, months or years."""
    m = TASK_RE.match(line.strip()) or CLOSED_TASK_RE.match(line.strip())
    if not m:
        raise ValueError("not a task line")
    body = m.group(1)
    markers = parse_markers(body)
    found = CADENCE_RE.match(markers["recurring"] or "")
    if not found:
        raise ValueError(f"no countable cadence: {markers['recurring']!r}")
    period = f"{found.group(1) or 1} {found.group(2).lower()}s"
    due = parse_date(markers["due"])
    base = today if "when done" in found.group(3).lower() or not due else due
    following = shift(base, period)
    body = DONE_RE.sub("", body).rstrip()
    successor = DUE_RE.sub(f"📅 {iso(following)}", body) if due else f"{body} 📅 {iso(following)}"
    return {"closed": f"- [x] {body} ✅ {iso(today)}", "next": f"- [ ] {successor}",
            "due": iso(following)}


# A development log's heading or file name, separators read as spaces and a trailing
# parenthetical dropped: `## Development log (newest first)`, `decision-log.md`, `## Log`.
LOG_NAME_RE = re.compile(r"^(?:(?:development|dev|decisions?) )?log$|^decisions$", re.IGNORECASE)
LOG_ENTRY_RE = re.compile(r"^(?:[-*+]\s+|#{2,6}\s+)?[*_]{0,2}(\d{4}-\d{2}-\d{2})[*_]{0,2}"
                          r"(?![\d-])[\s:,.)\u2013\u2014-]*(.*)$")


def log_name(text):
    name = re.sub(r"\s*\([^)]*\)$", "", re.sub(r"[*_`]", "", text))
    return bool(LOG_NAME_RE.match(re.sub(r"[-_\s]+", " ", name).strip()))


def log_entries(path):
    """(line, date, text) for each dated entry in a development log: the section under a
    heading `LOG_NAME_RE` reads as one, down to the next heading of its level or above, or
    the whole of a file named as one. An entry is a line, list item or heading opening on
    its date, or a table row whose first cell is one; a date alone on its line takes the
    next line as its text."""
    whole = log_name(path.stem)
    level, pending, out = None, None, []
    for lineno, text in live_lines(read_lines(path)):
        line = text.strip()
        if not line:
            continue
        entry = LOG_ENTRY_RE.match(line)
        heading = HEADING_RE.match(line)
        if heading and not entry:
            pending = None
            if not whole:
                depth = len(heading.group(1))
                if level is not None and depth <= level:
                    level = None
                if level is None and depth > 1 and log_name(heading.group(2)):
                    level = depth
            continue
        if level is None and not whole:
            continue
        if line.startswith("|"):
            cells = table_cells(line)
            day = re.sub(r"[*_]", "", cells[0]) if cells else ""
            if parse_date(day):
                out.append((lineno, day, " - ".join(c for c in cells[1:] if c)))
        elif entry and parse_date(entry.group(1)):
            body = entry.group(2).strip()
            pending = None if body else (lineno, entry.group(1))
            if body:
                out.append((lineno, entry.group(1), body))
        elif pending:
            out.append((pending[0], pending[1], line))
            pending = None
    return out


def over_grown_briefs(vault):
    """Briefs past the line cap, longest first."""
    vault = Path(vault)
    rows = []
    for pattern in ("projects/*/brief.md", "areas/*/brief.md",
                    "projects/*/README.md", "areas/*/README.md"):
        for path in sorted(vault.glob(pattern)):
            count = len(read_lines(path))
            if count > BRIEF_LINE_CAP:
                rows.append({"file": path.relative_to(vault).as_posix(), "lines": count})
    return sorted(rows, key=lambda r: -r["lines"])


def _hidden(name):
    """A dotfile, or a file the system leaves in a folder: never an item."""
    return name.startswith(".") or name.lower() in ("desktop.ini", "thumbs.db")


def triage_items(vault):
    """The direct file children of triage/. A hidden or system file is not an item, and a PDF
    and its extracted markdown twin are one."""
    base = Path(vault) / "triage"
    if not base.is_dir():
        return []
    files = [p for p in sorted(base.iterdir()) if p.is_file() and not _hidden(p.name)]
    pdfs = {p.stem for p in files if p.suffix.lower() == ".pdf"}
    return [p.name for p in files if not (p.suffix.lower() == ".md" and p.stem in pdfs)]


def triage_folders(vault):
    """`{name, files}` for each folder in triage/ that holds a file, hidden and system ones and
    what lies in a hidden folder aside: what `triage_items` leaves out. `files` are paths."""
    base = Path(vault) / "triage"
    out = [{"name": d.name, "files": [p for p in sorted(d.rglob("*")) if p.is_file()
                                      and not any(map(_hidden, p.relative_to(d).parts))]}
           for d in sorted(base.iterdir()) if d.is_dir() and not _hidden(d.name)] \
        if base.is_dir() else []
    return [r for r in out if r["files"]]


def triage_proposals(proposals_dir, vault):
    """A vault's unattended triage proposals in `proposals_dir`, oldest first, as `{"path",
    "items"}`, each item `{"item", "state"}` against the triage/ folder its JSON manifest names:
    `unchanged` (same md5), `changed` or `missing`. Only the newest can be waiting, and only
    while an item is `unchanged`: a newer run re-proposed whatever an older one still held."""
    out = []
    for path in sorted(Path(proposals_dir).glob(f"{vault}-{'[0-9]' * 8}-{'[0-9]' * 4}.md")):
        block = re.search(r"```json\n(.*?)\n```", read_text(path), re.DOTALL)
        try:
            manifest = json.loads(block.group(1)) if block else {}
        except ValueError:
            manifest = {}
        items = []
        for i in manifest.get("items", []):
            p = Path(manifest.get("root", "")) / "triage" / i["item"]
            state = "missing" if not p.is_file() else \
                "unchanged" if hashlib.md5(p.read_bytes()).hexdigest() == i.get("md5") else "changed"
            items.append({"item": i["item"], "state": state})
        out.append({"path": str(path), "items": items})
    return out


# --- links ---------------------------------------------------------------------------------

LINK_OPEN_RE = re.compile(r"\]\(")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
LINK_ROOTS = ("projects", "areas", "resources", "triage")
NOT_VAULT_CONTENT = (".git", ".claude/skills", ".claude/worktrees")
# Links only: a skill's prose names example paths (`areas/network/`) no move may rewrite.
LINKS_TO_MOVE = (".git", ".claude/worktrees")


def abspath(path):
    """One absolute, normalised form for a path, without asking the filesystem. Two names
    for one file compare equal only once both are written this way."""
    return Path(os.path.normpath(Path(path).absolute()))


def same_place(path):
    """A form two spellings of one folder share, for comparing places: absolute, with
    symlinks and Windows short names resolved as far as the path exists, then case-folded
    where the platform ignores case. It asks the filesystem, unlike `abspath`, so it is for
    matching only; what gets reported stays the path as written."""
    return os.path.normcase(os.path.realpath(abspath(path)))


def rel_posix(vault, path):
    """A path as the vault names it: relative to the root, forward slashes. A path outside
    the vault keeps its absolute form, since no vault-relative name would be honest."""
    try:
        return abspath(path).relative_to(abspath(vault)).as_posix()
    except ValueError:
        return abspath(path).as_posix()


def under_any(rel, folders):
    return any(rel == f or rel.startswith(f + "/") for f in (d.strip("/") for d in folders))


_LISTED = None


@contextmanager
def listed_once():
    """Inside it, `vault_paths` lists each vault once and filters that one listing: for a
    read-only pass, since a file written meanwhile is not seen."""
    global _LISTED
    outer = _LISTED
    _LISTED = {} if outer is None else outer
    try:
        yield
    finally:
        _LISTED = outer


def vault_paths(vault, pattern="*", skip=NOT_VAULT_CONTENT, under=""):
    """`rglob(pattern)` over the vault or its folder `under`, sorted, less `skip`: copies of
    something else."""
    root = Path(vault)
    cut = len(root.parts)
    if _LISTED is None or "/" in pattern:
        base = root / under
        paths = sorted(base.rglob(pattern)) if base.is_dir() else []
    else:
        if root not in _LISTED:
            _LISTED[root] = sorted(root.rglob("*"))
        prefix = os.path.normcase(under.strip("/") + "/" if under else "")
        paths = [p for p in _LISTED[root] if fnmatch(p.name, pattern)
                 and os.path.normcase("/".join(p.parts[cut:])).startswith(prefix)]
    return [p for p in paths if not under_any("/".join(p.parts[cut:]), skip)]


def is_under(path, base):
    """Whether a path is the folder itself or something inside it."""
    path, base = abspath(path), abspath(base)
    return path == base or base in path.parents


def link_spans(text):
    """(target start, target end, opening bracket) for each `[label](target)`.

    The target ends at the `)` balancing its opening `(`, never at the first one, so a
    filename carrying parentheses survives.
    """
    out = []
    for m in LINK_OPEN_RE.finditer(text):
        start = m.end()
        depth, j = 1, start
        while j < len(text) and depth:
            depth += (text[j] == "(") - (text[j] == ")")
            j += 1
        if not depth:
            out.append((start, j - 1, opening_bracket(text, m.start())))
    return out


def link_labels(text):
    """`text` with each `[label](target)` reduced to its label."""
    drop = set()
    for start, end, bracket in link_spans(text):
        if bracket is not None:
            drop.update((bracket, *range(start - 2, end + 1)))
    return "".join(ch for i, ch in enumerate(text) if i not in drop)


def opening_bracket(text, close_at):
    """The `[` opening the label that closes at `close_at`, or None where there is none."""
    depth = 0
    for i in range(close_at, -1, -1):
        if text[i] == "]":
            depth += 1
        elif text[i] == "[":
            depth -= 1
            if not depth:
                return i
    return None


TEMPLATE_HREF_RE = re.compile(r"<|\{\{|YYYY-?MM-?DD")


def extract_links(text):
    """(line number, target, target as written) for every link into the vault.

    The `?query` and `#fragment` are dropped and the rest percent-decoded, so a target linked
    with `%20` resolves and a query-only link (`?tab=t.0`) names no file. What is not a path
    into the vault never comes back: a target carrying a scheme (`http:`, `mailto:`, `file:`,
    a drive letter), one that names another computer (`//server/share`) and one holding a `<placeholder>`, `{{...}}` or `YYYYMMDD`, a template quoted in prose.
    The target as written comes back too, because it is what a rewriter has to find in the
    file and what says how the path was encoded: a `<...>` target keeps its brackets there,
    and a trailing `"title"` is not part of it.
    """
    out = []
    for start, end, _ in link_spans(text):
        raw = LINK_TITLE_RE.sub("", text[start:end].strip())
        href = link_path(raw)
        if not href or SCHEME_RE.match(href) or names_other_computer(href) or TEMPLATE_HREF_RE.search(href):
            continue
        out.append((text.count("\n", 0, start) + 1, href, raw))
    return out


def link_path(raw):
    """A target as written, less its `<...>`, `?query` and `#fragment`, percent-decoded."""
    if raw.startswith("<") and raw.endswith(">") and ("/" in raw or "." in raw):
        raw = raw[1:-1]
    return unquote(re.split(r"[?#]", raw, maxsplit=1)[0]).strip()


def resolve_link(from_file, href):
    """The absolute path a relative href names, read from the linking file's own folder.

    Never from the vault root: `../brief.md` names a different file in every folder it could
    sit in, which is what a link rewritten by depth difference gets wrong.
    """
    return abspath(Path(from_file).parent / href)


def link_target_exists(target):
    """Whether a link's target exists. A path the OS cannot even stat (an unreachable UNC
    share on Windows raises OSError) names nothing, so it reads as absent."""
    try:
        return Path(target).exists()
    except OSError:
        return False


def link_files(vault, roots):
    """Every markdown file a link scan covers: the named roots, plus the root-level files,
    which sit in no bucket and link out as much as any of them."""
    vault = Path(vault)
    found = sorted(vault.glob("*.md"))
    for root in roots:
        base = vault / root
        if base.is_dir():
            found += sorted(base.rglob("*.md"))
    return found


SHARED_NAMES = ("README.md", "brief.md", "actions.md", "CLAUDE.md", "index.md")
ANCHOR_DROP_RE = re.compile(r"[^\w\- ]")


def anchor_of(heading):
    """A heading as a link names it: lower case, punctuation dropped, spaces as hyphens."""
    return ANCHOR_DROP_RE.sub("", heading.strip().lower()).replace(" ", "-")


def dangling_links(vault, roots=LINK_ROOTS, anchors=False):
    """Every link in the vault's live buckets whose target does not exist, and with `anchors`
    every link to a section its Markdown target does not hold, marked `anchor`.

    archive/ is out of the default scan: a historical mention inside a closed record points
    at what was true then, and a caller that wants it passes its own roots.
    """
    vault = Path(vault)
    out, held = [], {}
    for path in link_files(vault, roots):
        for line, href, raw in extract_links(strip_code(read_text(path))):
            target = resolve_link(path, href)
            row = {"file": rel_posix(vault, path), "line": line, "href": href,
                   "resolved": rel_posix(vault, target)}
            if not link_target_exists(target):
                out.append(row)
            elif anchors and "#" in raw and target.suffix.lower() == ".md" and target.is_file():
                if target not in held:
                    held[target] = {anchor_of(m.group(2)) for m in
                                    (HEADING_RE.match(t) for _, t in live_lines(read_lines(target))) if m}
                wanted = unquote(raw.rstrip(">").split("#", 1)[1]).strip().lower()
                if wanted and wanted not in held[target]:
                    out.append(dict(row, anchor=wanted))
    return out


def reference_shape(text, start, end):
    """Which of the four ways a path can be written this mention is: the target of a link,
    the display text of one, a path quoted in backticks, or plain prose."""
    for open_at, close_at, label_at in link_spans(text):
        if open_at <= start and end <= close_at:
            return "link_target"
        if label_at is not None and label_at < start and end <= open_at - 2:
            return "link_text"
    if blank_spans(text)[start:end] != text[start:end]:
        return "backtick"
    return "prose"


def first_mention(text, name, parent=None):
    """Where the first mention of `name` starts in `text`, or -1. Any substring without
    `parent`; with it, only the whole name, sitting under `parent` where written as a path."""
    if parent is None:
        return text.find(name)

    def continues(c, also=""):
        return bool(c) and (c.isalnum() or c in "-_" + also)

    at = text.find(name)
    while at >= 0:
        before = text[at - 1] if at else ""
        whole = not continues(before, ".") and not continues(text[at + len(name):][:1])
        if whole and before in ("/", "\\"):
            folder = re.split(r"[/\\]", text[:at - 1])[-1]
            whole = folder.endswith(parent) and \
                not continues(folder[:len(folder) - len(parent)][-1:], ".")
        if whole:
            return at
        at = text.find(name, at + 1)
    return -1


def inbound_references(vault, name, parent=None, skip=NOT_VAULT_CONTENT):
    """Every live line in the vault naming `name`, with the shape it is written in.

    A reference is anywhere the path is written, not only a `](...)` target: a link's display
    text and a path quoted in backticks assert it too, and only the target fails on a click,
    so the rest go on naming a path that no longer exists. The line is percent-decoded before
    the match, so `%20` does not hide a name with a space in it, and the shape is the shape of
    its first mention. `in_sources` marks a file under a sources/ folder, where a third-party
    document is quoted verbatim.

    Given `parent`, the folder `name` sits directly in, a mention is the whole name, never the
    tail of a longer one (`notes.md` is not named by `meeting-notes.md`), and one written as a
    path must sit under that folder, so `triage/README.md` is not named by
    `projects/p/README.md`. Without it any substring counts, for a caller that sorts the
    loose hits itself.
    """
    return inbound_references_by_name(vault, [name], parent, skip)[name]


def inbound_references_by_name(vault, names, parent=None, skip=NOT_VAULT_CONTENT):
    """{name: its `inbound_references`} from one walk of the vault: a walk per name reads every
    file once per name, which a vault's contact cards turn into minutes."""
    vault = Path(vault)
    out = {name: [] for name in names}
    for path in vault_paths(vault, "*.md", skip):
        rel = rel_posix(vault, path)
        in_sources = "sources" in Path(rel).parts[:-1]
        lines = read_lines(path)
        body = unquote("\n".join(lines))
        named = [name for name in out if name in body]
        for lineno, text in live_lines(lines) if named else ():
            decoded = unquote(text)
            for name in named:
                at = first_mention(decoded, name, parent)
                if at >= 0:
                    out[name].append({"file": rel, "line": lineno, "text": text,
                                      "shape": reference_shape(decoded, at, at + len(name)),
                                      "in_sources": in_sources})
    return out


# --- moving a folder -------------------------------------------------------------------------

def match_encoding(raw, new):
    """The new href written the way the old one was: its `?query#fragment` kept, and its spaces
    percent-encoded where the original encoded them, or where the original had no space to
    say and a bare space would end the target (never inside `<...>`, where one is legal)."""
    bracketed = raw.startswith("<") and raw.endswith(">")
    if bracketed:
        raw = raw[1:-1]
    suffix = raw[len(re.split(r"[?#]", raw, maxsplit=1)[0]):]
    encode = "%20" in raw or (not bracketed and " " not in raw)
    out = (new.replace(" ", "%20") if encode else new) + suffix
    return f"<{out}>" if bracketed else out


def link_rewrite(vault, path, line, href, raw, target, moved_target, from_dir):
    """One link's row in a move plan: where it is written, what it resolves to today, and the
    href naming the file it must then name, from `from_dir`, the folder it will be read in.

    Both halves move in a move plan, never together: the linking file travels and its target
    stands, or the target travels and the linking file stands.
    """
    new = Path(os.path.relpath(moved_target, from_dir)).as_posix()
    if href.endswith("/"):
        new += "/"  # a folder link stays one
    return {"file": rel_posix(vault, path), "line": line, "href": href, "raw": raw,
            "resolved": rel_posix(vault, target), "new_href": match_encoding(raw, new)}


def move_plan(vault, src, dst):
    """What moving a folder or a file has to rewrite, in two lists, before anything moves.

    `inside`: a link in what moves whose target lies outside it, resolved from the old
    location and rewritten relative to the new one, never shifted by the difference in depth.
    A link to something that travels with the folder keeps its href and is not listed.
    `inbound`: a link from the rest of the vault, its own skills included, into what moves,
    with the href it must become. A mention that is not a link has no href to rewrite and
    stays with `inbound_references`. `move` applies both.
    """
    vault = Path(vault)
    src_path, dst_path = vault_path(vault, src), vault_path(vault, dst)
    if not vault_root(vault)["root"] or not is_under(src_path, vault):
        raise ValueError(f"{src} is not in a vault at {abspath(vault)}: pass its root as --vault")
    files = sorted(src_path.rglob("*.md")) if src_path.is_dir() else \
        [src_path] if src_path.suffix.lower() == ".md" else []
    inside = []
    for path in files:
        moved = dst_path / path.relative_to(src_path)
        for line, href, raw in extract_links(strip_code(read_text(path))):
            target = resolve_link(path, href)
            if not is_under(target, src_path):
                inside.append(link_rewrite(vault, path, line, href, raw, target, target,
                                           moved.parent))
    inbound = []
    for hit in inbound_references(vault, src_path.name, skip=LINKS_TO_MOVE):
        path = vault / hit["file"]
        if is_under(path, src_path):
            continue
        for _, href, raw in extract_links(strip_code(hit["text"])):
            target = resolve_link(path, href)
            if is_under(target, src_path):
                inbound.append(link_rewrite(vault, path, hit["line"], href, raw, target,
                                            dst_path / target.relative_to(src_path),
                                            path.parent))
    return {"inside": inside, "inbound": inbound}


def rewrite_links(path, rows):
    """Write each row's `new_href` over its `raw` target on its `line`, and over a label that
    spells the old target or its file name, every other byte of the file kept; the rows whose
    link is not there, or could not be written, come back."""
    try:
        data = Path(path).read_bytes()
        bom = UTF8_BOM if data.startswith(UTF8_BOM) else b""
        text = data[len(bom):].decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return list(rows)
    code = strip_code(text)
    spans = link_spans(code)
    edits, missed = [], []
    for row in rows:
        for s, e, b in spans:
            written = LINK_TITLE_RE.sub("", text[s:e].strip())
            if written == row["raw"] and code.count("\n", 0, s) + 1 == row["line"]:
                at = text.index(written, s)
                edits.append((at, at + len(written), row["new_href"]))
                old, new = link_path(row["raw"]), link_path(row["new_href"])
                labels = {old: new, row["raw"]: row["new_href"],
                          PurePosixPath(old).name: PurePosixPath(new).name}
                label = text[b + 1:s - 2].strip() if b is not None else ""
                if label and label in labels:
                    at = text.index(label, b + 1)
                    edits.append((at, at + len(label), labels[label]))
                spans.remove((s, e, b))
                break
        else:
            missed.append(row)
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    try:
        if edits:
            Path(path).write_bytes(bom + text.encode("utf-8"))
    except OSError:
        return list(rows)
    return missed


def move(vault, src, dst):
    """Move a folder or a file in one rename and apply its `move_plan`, returned with each
    `inside` row at its new path, plus `missed`: rows it could not rewrite, and `mentions`:
    each line that still names a renamed file, as a link's text or in plain words, for a
    person to bring in line. Refuses (ValueError)
    a source that is not there and a destination that is, before anything moves.
    """
    vault = Path(vault)
    src_path, dst_path = vault_path(vault, src), vault_path(vault, dst)
    if not src_path.exists():
        raise ValueError(f"nothing to move at {src}")
    if dst_path.exists():
        raise ValueError(f"{dst} exists: settle it with the operator, never merge or overwrite")
    plan = move_plan(vault, src, dst)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    src_path.rename(dst_path)
    old = Path(rel_posix(vault, src_path))
    for row in plan["inside"]:
        row["file"] = rel_posix(vault, dst_path / Path(row["file"]).relative_to(old))
    by_file = {}
    for row in plan["inside"] + plan["inbound"]:
        by_file.setdefault(row["file"], []).append(row)
    plan["missed"] = [r for f, rows in by_file.items() for r in rewrite_links(vault / f, rows)]
    plan["mentions"] = []
    if dst_path.is_file() and src_path.name != dst_path.name:
        # A name many files share says nothing alone: it is matched with its folder.
        name = src_path.name if src_path.name not in SHARED_NAMES \
            else f"{src_path.parent.name}/{src_path.name}"
        names = (name, quote(name))
        for path in link_files(vault, LINK_ROOTS + ("archive",)):
            plan["mentions"] += [{"file": rel_posix(vault, path), "line": n}
                                 for n, line in enumerate(read_lines(path), start=1)
                                 if any(name in line for name in names)]
    return plan


def vault_path(vault, path):
    """A folder named either way: absolute, or relative to the vault root."""
    path = Path(path)
    return abspath(path if path.is_absolute() else Path(vault) / path)


# --- deleting a file -------------------------------------------------------------------------

def trash(path, wait=None):
    """Send a file or a folder to the system trash, per operating-discipline.md; False where
    none is reachable, or none answers within `wait` seconds. The path goes in the environment:
    no escape covers PowerShell's quotes."""
    path = abspath(path)
    if sys.platform == "win32":
        method = "DeleteDirectory" if path.is_dir() else "DeleteFile"
        cmd = ["powershell", "-NoProfile", "-Command",
               "Add-Type -AssemblyName Microsoft.VisualBasic; "
               f"[Microsoft.VisualBasic.FileIO.FileSystem]::{method}("
               "$env:PARAOS_TRASH_PATH, 'OnlyErrorDialogs', 'SendToRecycleBin')"]
    elif sys.platform == "darwin":
        quoted = str(path).replace("\\", "\\\\").replace('"', '\\"')
        cmd = ["osascript", "-e", f'tell application "Finder" to delete POSIX file "{quoted}"']
    else:
        cmd = ["gio", "trash", str(path)]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=wait,
                              env=dict(os.environ, PARAOS_TRASH_PATH=str(path))).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


# --- file contents ---------------------------------------------------------------------------

MIN_HASH_BYTES = 200        # below this, a stub matches every other stub and says nothing
SKIP_HASH_FOLDERS = ("photos", "plans", "styles", "public")  # media, and a build's own assets
TEXT_SUFFIXES = (".md", ".txt")


def hashes(vault, skip=SKIP_HASH_FOLDERS, sizes=None, within=None, eol=False, shared=False):
    """Every file in the vault at or above MIN_HASH_BYTES by content digest, as {path: md5},
    with what a skipped folder holds named under `skipped` rather than dropped: a scan that
    passed over a folder in silence reports a vault it never read as clean. A dot-folder is
    not vault content and is never walked.

    `sizes` (a set of byte counts) and `within` (a tuple of folder names) each narrow which
    files are even opened, for a vault synced by a streaming cloud client where reading a
    file's bytes downloads it: a file `stat` alone rules out is not listed at all, not even
    under `skipped`.
    `shared` opens only a byte size two of the remaining files share, since a size no other
    file has holds no copy; `skipped` is unchanged. It compares raw sizes, so not with `eol`.
    `eol` digests a text file (`TEXT_SUFFIXES`) with its CRLF line endings read as LF.
    """
    vault = Path(vault)
    cut = len(vault.parts)
    lowered = {s.lower() for s in skip}
    found, digests, skipped = {}, {}, []
    for path in sorted(vault.rglob("*")):
        parts = path.parts[cut:]
        if any(p.startswith(".") for p in parts[:-1]):
            continue
        if within is not None and not any(p in within for p in parts[:-1]):
            continue
        if not path.is_file():
            continue
        rel = "/".join(parts)
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size < MIN_HASH_BYTES or (sizes is not None and size not in sizes):
            continue
        if any(p.lower() in lowered for p in parts[:-1]):
            skipped.append(rel)
            continue
        found[rel] = (path, size)
    counts = Counter(size for _, size in found.values())
    for rel, (path, size) in found.items():
        if shared and counts[size] < 2:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if eol and path.suffix.lower() in TEXT_SUFFIXES:
            data = data.replace(b"\r\n", b"\n")
        digests[rel] = hashlib.md5(data).hexdigest()
    return {"files": digests, "skipped": skipped}


def duplicates(digests):
    """Every group of two or more paths holding the same bytes, each group sorted. Content,
    never a matching name or size, which are not evidence of anything."""
    groups = {}
    for path, digest in digests["files"].items():
        groups.setdefault(digest, []).append(path)
    return sorted((sorted(g) for g in groups.values() if len(g) > 1), key=lambda g: g[0])


UTF8_BOM = b"\xef\xbb\xbf"


def normalised(data):
    """A file's bytes in the form two copies of it are compared by: a leading UTF-8
    byte-order mark dropped, and CRLF and a lone CR each read as LF.

    A copy that passed through a Windows editor or a sync client comes back with CRLF or a
    BOM and nothing else changed, and a raw compare reports that as drift from its master:
    every "is this copy identical to its master" question is asked of this form, never of
    the bytes on disk. `snapshot()` stays on the raw bytes, since a write-time check has to
    see every byte a writer changed.
    """
    if data.startswith(UTF8_BOM):
        data = data[len(UTF8_BOM):]
    return data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")


def snapshot(paths):
    """{path: digest} for each path as it stands, None where there is no file. A caller takes
    one before proposing an edit and checks it before writing, so a file that changed while
    the operator was reading the proposal is caught rather than overwritten."""
    out = {}
    for p in paths:
        try:
            out[str(Path(p))] = hashlib.sha1(Path(p).read_bytes()).hexdigest()
        except OSError:
            out[str(Path(p))] = None
    return out


def changed(before, done=()):
    """The paths of a snapshot whose contents no longer match it, one since deleted included,
    less `done`: the paths the run itself has moved, deleted or written."""
    now, mine = snapshot(before), {os.path.normcase(abspath(p)) for p in done}
    return sorted(p for p, digest in before.items() if now.get(str(Path(p))) != digest
                  and os.path.normcase(abspath(p)) not in mine)


def arrived(before, folders, done=()):
    """The files directly in each folder that neither the snapshot nor `done` holds: arrivals
    since it was taken, which no approval covered. A `.gitkeep` is not a file here, as in
    triage/."""
    known = {os.path.normcase(abspath(p)) for p in [*before, *done]}
    out = []
    for folder in folders:
        try:
            children = sorted(Path(folder).iterdir())
        except OSError:
            continue
        out += [str(abspath(c)) for c in children if c.is_file() and c.name != ".gitkeep"
                and os.path.normcase(abspath(c)) not in known]
    return out


def scan_snapshot(data):
    """The snapshot a scan's output carries: its top-level `snapshot`, or the snapshots under
    its phase keys merged (`clean_scan.py` nests one per phase), or the document itself where
    it is a bare {path: digest} map. None where there is none, so a document without one is
    never read as a snapshot and reported as all changed."""
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("snapshot"), dict):
        return data["snapshot"]
    nested = [v["snapshot"] for v in data.values()
              if isinstance(v, dict) and isinstance(v.get("snapshot"), dict)]
    if nested:
        return {p: d for snap in nested for p, d in snap.items()}
    if data and all(isinstance(v, (str, type(None))) for v in data.values()):
        return data
    return None


def scan_snapshot_folders(data):
    """The folders a scan's snapshot holds every file of, from its `snapshot_folders`
    (top-level or under a phase key); empty where it names none."""
    if not isinstance(data, dict):
        return []
    found = [data] + [v for v in data.values() if isinstance(v, dict)]
    return [f for d in found if isinstance(d.get("snapshot_folders"), list)
            for f in d["snapshot_folders"]]

# --- what a vault was built from -------------------------------------------------------------

REVISION_PATTERN = r"\d{4}\.\d{2}(?:\.\d{2})?"
TEMPLATE_MARKER_RE = re.compile(r"<!--\s*para-os-template:\s*(" + REVISION_PATTERN + r")\s*-->")
INTEGRATION_MARKER_RE = re.compile(r"para-os-integration:\s*([A-Za-z0-9._-]+)\s+("
                                   + REVISION_PATTERN + r")")
LEGACY_REVISIONS = {"2026.08": "2026.08.01"}
MARKED_SUFFIXES = SCRIPT_SUFFIXES
MARKER_HEADER_LINES = 80


def template_marker(text, raw=False):
    """The template revision a document is stamped with, from its first marker comment.

    The one label that shipped before revisions carried a sequence reads as the revision it
    was renumbered to, so a vault carrying it is not migrated onto itself. `raw` returns the
    label as the comment writes it instead (`2026.08`, not `2026.08.01`): what a search of
    a template's history has to look for, since the renumbered form was never written into
    any file that carried the old one.
    """
    m = TEMPLATE_MARKER_RE.search(text)
    if not m:
        return None
    return m.group(1) if raw else LEGACY_REVISIONS.get(m.group(1), m.group(1))


KIT_FOLDER = ".claude/para-os"


def vault_marker(vault, raw=False):
    """The revision a vault stands at: the stamp its core file carries, else, in a vault not
    yet on two files, the one in its `CLAUDE.md`."""
    for name in (KIT_FOLDER + "/core.md", "CLAUDE.md"):
        mark = template_marker(read_text(Path(vault) / name), raw)
        if mark:
            return mark
    return None


def integration_markers(vault):
    """Every installed integration script in the vault, as {file, name, revision}.

    The whole vault, never one folder: a script installed outside `resources/scripts/`
    would otherwise read as absent rather than as stale. But not the inbox or a `sources/`
    folder: what arrived there was sent or saved, not installed.
    """
    vault = Path(vault)
    out = []
    for path in vault_paths(vault):
        if path.suffix.lower() not in MARKED_SUFFIXES or not path.is_file():
            continue
        rel = rel_posix(vault, path)
        folders = rel.lower().split("/")[:-1]
        if folders[:1] == ["triage"] or "sources" in folders:
            continue
        header = "\n".join(read_lines(path)[:MARKER_HEADER_LINES])
        m = INTEGRATION_MARKER_RE.search(header)
        if m:
            out.append({"file": rel, "name": m.group(1), "revision": m.group(2)})
    return out


REVIEW_MARKER_RE = re.compile(r"<!--\s*reviewed with:\s*([A-Za-z0-9._:-]+)(?:\[\w+\])?\s*-->")
SHIPPED_SKILLS = ("para-", "property-dealsheet", "property-reconcile", "property-underwrite")


def skill_reviews(vault):
    """Every skill of the vault's own in its `.claude/skills/`, none that para-os ships, as
    {skill, model}: the model its SKILL.md was last reviewed against, from a `<!-- reviewed
    with: <model id> -->` line in its first MARKER_HEADER_LINES lines, else None. A stronger
    model needs fewer instructions, so an older review may leave text that can go."""
    folder = Path(vault) / ".claude" / "skills"
    out = []
    for path in sorted(folder.glob("*/SKILL.md")) if folder.is_dir() else []:
        if path.parent.name.startswith(SHIPPED_SKILLS):
            continue
        m = REVIEW_MARKER_RE.search("\n".join(read_lines(path)[:MARKER_HEADER_LINES]))
        out.append({"skill": path.parent.name, "model": m.group(1) if m else None})
    return out

# --- from the command line ------------------------------------------------------------------

def utf8_stdout():
    """A Windows console or pipe defaults to a codepage that cannot encode a task marker, and
    the traceback lands where the JSON was meant to be."""
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass


def emit(data, indent=None):
    json.dump(data, sys.stdout, ensure_ascii=False, indent=indent)
    sys.stdout.write("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Answer one question about a vault, as JSON.")
    sub = ap.add_subparsers(dest="command", required=True)
    links = sub.add_parser("links", help="what points at what")
    kinds = links.add_subparsers(dest="kind", required=True)
    dangling = kinds.add_parser("dangling", help="links whose target does not exist")
    dangling.add_argument("--archive", action="store_true", help="scan archive/ too")
    dangling.add_argument("--anchors", action="store_true",
                          help="also report a link to a section its target does not hold")
    plan = sub.add_parser("move", aliases=["move-plan"],
                          help="the links moving a folder or file has to rewrite")
    plan.add_argument("src", help="the folder or file as it stands")
    plan.add_argument("dst", help="where it is going")
    plan.add_argument("--apply", action="store_true",
                      help="move it and rewrite those links, refused where dst exists")
    changed_cmd = sub.add_parser(
        "changed", help="which paths in a snapshot no longer match it, and which files "
                        "arrived in its snapshot_folders since (exit 1 if any)")
    changed_cmd.add_argument(
        "file", help="a JSON snapshot ({path: digest}), or scan output carrying a "
                     "'snapshot' key, top-level or under a phase key")
    changed_cmd.add_argument("--done", nargs="*", action="extend", default=[], metavar="PATH",
                             help="paths this run moved (source and destination), deleted "
                                  "or wrote: never reported")
    notice = sub.add_parser("notice-date", help="the last day to give notice on a renewing "
                                                "agreement")
    notice.add_argument("renewal", help="the renewal date, YYYY-MM-DD")
    notice.add_argument("notice", help="the notice period: <n> days, weeks, months or years")
    notice.add_argument("--term", help="how often it renews, written the same way: a renewal "
                                       "whose notice day has passed rolls forward to the next")
    notice.add_argument("--today", help="YYYY-MM-DD (default: the system clock)")
    items = sub.add_parser("open-items", help="the open items of the entities some files "
                                              "belong to, for an end-of-work reconcile")
    items.add_argument("files", nargs="*", help="vault-relative files (default: every file "
                                                "git reports changed)")
    recur = sub.add_parser("next-occurrence", help="a recurring task ticked: the closed line "
                                                   "and its successor")
    recur.add_argument("line", nargs="?", help="the task line as written; --in and --number "
                                               "instead keep its text off the command line")
    recur.add_argument("--in", dest="file", help="the file that holds the line")
    recur.add_argument("--number", type=int, help="its number in that file, from 1")
    recur.add_argument("--today", help="YYYY-MM-DD (default: the system clock)")
    promised = sub.add_parser("weekday-after", help="the date a promise naming a weekday "
                                                    "points at: the first one after a day")
    promised.add_argument("day", help="the day the promise was made, YYYY-MM-DD")
    promised.add_argument("weekday", help="an English day name, or 1 (Monday) to 7")
    gone = sub.add_parser("trash", help="send files or folders to the system trash (exit 1 "
                                        "if one could not be)")
    gone.add_argument("paths", nargs="+")
    listed = sub.add_parser("scripts", help="the scripts this vault's triage sources name, and "
                                            "which the operator approved on this computer")
    listed.add_argument("--approve", nargs="+", default=[], metavar="SHA256",
                        help="on the operator's yes only, never in an unattended run")
    one = sub.add_parser("run-script", help="run one script of the vault, where it is approved")
    one.add_argument("script")
    one.add_argument("args", nargs=argparse.REMAINDER)
    for parser in (dangling, plan, items, listed, one):
        parser.add_argument("--vault", default=".", help="vault root (default: .)")
    args = ap.parse_args(argv)

    utf8_stdout()

    if args.command == "scripts":
        try:
            emit(approve_scripts(args.vault, args.approve) if args.approve
                 else vault_scripts(args.vault), 2)
        except ValueError as err:
            ap.error(str(err))
        return 0

    if args.command == "run-script":
        root = Path(args.vault).resolve()
        script = resolve_script(root, args.script)
        refusal = script_refusal(script) if script else f"{args.script} not found in the vault"
        if refusal:
            print(refusal, file=sys.stderr)
            return 1
        # Its output goes straight through: a fetch says on stderr what it could not read.
        return subprocess.run(launcher(script) + [str(script), *args.args], cwd=root,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8")).returncode

    if args.command == "trash":
        missing = [p for p in args.paths if not Path(p).exists()]
        if missing:
            ap.error(f"nothing at {', '.join(missing)}")
        answer = {"trashed": [], "not_trashed": []}
        for p in args.paths:
            answer["trashed" if trash(p) else "not_trashed"].append(p)
        emit(answer, 2)
        return 1 if answer["not_trashed"] else 0

    if args.command == "changed":
        try:
            data = json.loads(Path(args.file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            ap.error(f"cannot read {args.file}: {err}")
        snap = scan_snapshot(data)
        if snap is None:
            ap.error(f"{args.file} holds no snapshot")
        diffs = {"changed": changed(snap, args.done),
                 "arrived": arrived(snap, scan_snapshot_folders(data), args.done)}
        emit(diffs, 2)
        return 1 if diffs["changed"] or diffs["arrived"] else 0

    if args.command == "notice-date":
        renewal, today = parse_date(args.renewal), parse_date(args.today or iso(date.today()))
        if not renewal or not today:
            ap.error(f"dates are YYYY-MM-DD: {args.renewal!r}, {args.today!r}")
        try:
            answer = notice_date(renewal, args.notice, args.term, today)
        except ValueError as err:
            ap.error(str(err))
        emit(answer, 2)
        return 0

    if args.command == "weekday-after":
        day = parse_date(args.day)
        if not day:
            ap.error(f"dates are YYYY-MM-DD: {args.day!r}")
        try:
            weekday = weekday_index(args.weekday)
        except ValueError as err:
            ap.error(str(err))
        answer = {"after": iso(day), "weekday": WEEKDAYS[weekday].capitalize(),
                  "date": iso(weekday_after(day, weekday))}
        emit(answer, 2)
        return 0

    if args.command == "next-occurrence":
        today = parse_date(args.today or iso(date.today()))
        if not today:
            ap.error(f"dates are YYYY-MM-DD: {args.today!r}")
        line = args.line
        if args.file:
            lines = read_lines(Path(args.file))
            if line is not None or not 1 <= (args.number or 0) <= len(lines):
                ap.error(f"--in takes --number, a line of {args.file}, and no line as written")
            line = lines[args.number - 1]
        elif line is None:
            ap.error("give --in and --number, or the line as written")
        try:
            answer = next_occurrence(line, today)
        except ValueError as err:
            ap.error(str(err))
        emit(answer, 2)
        return 0

    root = Path(args.vault)
    if not root.is_dir():
        ap.error(f"no such vault: {root}")
    if args.command == "open-items":
        files = [root / f for f in args.files] or sorted(git_modified(root))
        emit(open_items(root, files), 2)
        return 0
    try:
        answer = (move if args.apply else move_plan)(root, args.src, args.dst) \
            if args.command in ("move", "move-plan") else dangling_links(
                root, LINK_ROOTS + (("archive",) if args.archive else ()), args.anchors)
    except (ValueError, OSError) as err:
        ap.error(str(err))
    emit(answer, 2)
    return 1 if isinstance(answer, dict) and answer.get("missed") else 0


if __name__ == "__main__":
    sys.exit(main())
