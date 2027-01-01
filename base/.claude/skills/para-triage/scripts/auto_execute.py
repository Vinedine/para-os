#!/usr/bin/env python3
"""The only writer of an unattended /para-triage run, and the decision ledger both paths keep.

    py -3 auto_execute.py run --scan <saved scan> --decisions <file.json> [--cap 25]
    py -3 auto_execute.py restore --vault-name <name> --run <run> [--item <name>]
    py -3 auto_execute.py status --vault-name <name> [--vault <root>]
    py -3 auto_execute.py record --vault-name <name> --decisions <file.json> [--scan <saved scan>]
    py -3 auto_execute.py switch --vault-name <name> (--on | --off) <action>
    py -3 auto_execute.py add-exclusion --mailbox <mailbox> (--from <address> | --domain <domain>)
                                        --reason <text>
    py -3 auto_execute.py purge [--days 30]
    py -3 auto_execute.py migrate

Every command takes `--paraos-home DIR`, and prints one JSON document. State lives under the
para-os home, never in a vault:

    vaults.json                         a vault entry's `auto_triage`: the actions switched on,
                                        the operator's policy; only `switch` writes it
    cache/auto-triage/demoted.json      {vault name: [{"action", "run", "at"}]}: what a restore
                                        switched off; an action runs while it is in the policy
                                        and not demoted
    auto-triage.json                    the older file, {vault name: {"on", "demoted"}}: read
                                        for a vault whose registry entry has no `auto_triage`,
                                        until `migrate` moves it
    auto-triage.off                     the kill switch: while it exists, `run` acts on nothing
    cache/triage/decisions/<vault>.jsonl  one line per decided item, from either path, with the
                                        sender's address (`from`), `mailbox` and the mailbox's
                                        own mark of the mail (`marked`) where known
    cache/triage/proposals/<vault>-<YYYYMMDD-HHMM>.md  what a run left for the operator
    quarantine/<vault>/<run>/           the items a run took out, with manifest.json
    triage-exclusions.json              read by the fetch; `add-exclusion` is this script's write

`run` reads the triage scan's saved copy (`saved_to`) and a decisions file, which is a
`<vault>-decisions.json` in `cache/triage/` and nothing else, a JSON list of
`{"item", "action", "reason", "survivor", "hold"}`, plus `entity` and `name` for `File it` and
`lines` where it adds to a page, and removes the decisions file once the run is written; one
older than the scan is refused, and removed, and so is a row naming no item, before anything moves. An item is acted on only
where its action is switched on for this vault, it carries no `hold`, it is a loose file of
the scan, its bytes still match the scan's snapshot, and the run is under `--cap`; and per
action:

- `Delete (...)`, `Dismiss (...)`: the scan lists no inbound link to it and, for
  `Delete (duplicate)`, a byte match still on disk or in another vault, so of two copies in
  `triage/` one stays. Acting moves it into the quarantine, never deletes it.
- `File it`: the vault root is the top of a git working tree, `entity` is one of its projects,
  areas or ideas as `paraos_vault.py` lists them, or a folder in one with its own `brief.md`,
  and `name` is a bare file name with the item's extension and no leading dot, never one
  sessions read as instructions (`CLAUDE.md`, `AGENTS.md`), with nothing at
  `<entity>/sources/<name>`. Acting is
  `paraos_vault.py move`, which repoints inbound links and may create `sources/`, nothing else.
  A link it could not rewrite is in the report's `missed`.
- `Update existing`, `Add action`: the item is a staged mail note, the vault root the top of a
  git working tree, and `lines` holds one to ten of `{"action", "page", "under", "text"}`, each
  `action` one of the two and switched on. Acting adds every line and moves the note into the
  quarantine. `Update existing` adds `text` as the last sub-bullet of the list item `under`, not
  a closed one; `Add action` adds it as the last open checkbox under the heading `under`. A
  later line may go under an earlier one. A `File it` row, a mail, a document or a meeting
  record, may carry `lines` too. One line refused holds its whole item. No line goes
  inside an HTML comment.

A line is only ever added, to a page that exists: the `brief.md` or `actions.md` of a project,
area or idea, or a contact card, the last two alone for an action, and never a file that
instructs sessions. It is refused where the page has changes git has not committed, holds
`under` other than once or `text` already, or, for an action, is at the cap of open items, in a
folder declared `never`, or a card not declared for every action; and where `text` runs past one
line or 300 characters, or holds a web address, an amount, a long number, a marker that closes
or repeats an action, or a link to anything but a file of the vault. Each line carries the date
and the mail or filed document it came from, but one under an action the same item added.

Everything else goes into the run's proposal, with each item's name, size, mtime and md5, and
`refused` says why. A loose item of the scan that no row names goes in it too, unchanged since
the scan and reported as `skipped`, so `nothing_new` counts it as seen. The whole run is refused while the kill switch exists, while another run
holds the run lock (`paraos_runs.py lock`, which refuses a restore too), and for a vault
whose `CLAUDE.md` has a `## Who writes this vault` roster. A run commits what `File it`
moved and the links it rewrote, and each line with its note, by name, one commit per run
(`commit`); any other quarantine move is the operator's to commit. A page the operator had
changes in keeps its rewritten link out of that commit. What a run or a restore changed and did
not commit, for that or because git refused, is in `uncommitted`.

`restore` moves a run's items back, a filed one through the same move, takes out the lines an
item added, checks each md5, switches the item's action and its lines' off for the vault
(`demoted`), and commits a filed one's return and a line's removal, but no file holding
changes of the operator's, and a mail note only where git tracked it. A line edited since, or
with something now indented under it, stays and is in `lines_left`; an item with another
item's line of the same run under its own is refused until that one is undone.
`status` reads the switched-on actions, the kill switch, the runs, with each line they `wrote`,
and proposal waiting since the last interactive decision, each proposed item as `unchanged`, `changed` or `missing`,
`nothing_new` with `--vault` (every loose file a proposed item, unchanged: a scheduled run
skips the vault), and `offers`: each `Delete` or `Dismiss` action whose last 50 interactive
decisions in the vault were at least 95% the recommendation unchanged, not yet switched on;
the ledger holds no destination, so any other action is switched on by the operator, never
offered. `record` appends the interactive path's decisions, `{"item", "recommended",
"chosen"}` plus the operator's `why` where `chosen` differs, and a fetched thread's `from`,
`mailbox` and `marked`, which `--scan` fills for a staged note from its header, and moves into `proposals/decided/` (`closed`) every proposal
`triage_proposals` shows nothing waits on.

Both return `exclusion_offers`, `status` for the unattended decisions since the last
interactive one, `record` for the rows it appended: each sender such a `Dismiss (noise)` names
whose address or domain the ledger shows dismissed as noise at least twice in that mailbox,
a mail its mailbox marked as a person's (`PERSONAL`) never counting,
and that the exclusions file does not hold for the mailbox or `*`. Its `entry` is a `domain`
where those dismissals span several addresses of it, else a `from`. `add-exclusion` copies the
file to `triage-exclusions.json.bak-<YYYYMMDD>` (`-<HHMMSS>` added where that exists), then
appends the entry with its `reason` and today as `added`; a file that does not parse is
refused. `switch` is the operator's standing approval, or its withdrawal: it edits the
vault's `auto_triage` in the registry, after a copy to `vaults.json.bak-<YYYYMMDD-HHMMSS>`,
and an `--on` also clears that action's demotions. `migrate` moves an older
`auto-triage.json` into the registry and the cache, keeping each row it took in
`auto-triage.json.migrated`; a vault the registry does not list stays in the older file.
`run` ends by moving to
the system trash the quarantined runs, any vault's and five at most, that are older than 30 days
and than their vault's last interactive decision, so `status` has listed them; one stays where no
trash answers, and a failure clears nothing. `purge` moves every run older than `--days`.

Exit codes: 0 answered; 2 the library is missing; 3 refused, `refused` saying why; 4 a
restored md5 differs.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime
from email.utils import parseaddr
from pathlib import Path

SHARED_DIR = Path(__file__).resolve().parents[2] / "para-shared" / "scripts"
if SHARED_DIR.is_dir() and str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

try:
    from paraos_vault import (OPEN_ITEM_CAP, UTF8_BOM, cap_count,  # noqa: E402
                              blank_spans, contact_card_level, emit, entity_candidates,
                              extract_links, git, git_status_lines, instructs_sessions,
                              is_under, link_spans, live_lines, move,
                              never_folders, open_tasks, paraos_home_dir, read_lines,
                              resolve_link, same_place, snapshot, trash, triage_items,
                              triage_proposals, utf8_stdout, waiting_on)
    from paraos_runs import LockHeld, held_for  # noqa: E402
except ImportError as missing:
    print(f"auto_execute: {missing}. install para-shared beside this skill", file=sys.stderr)
    sys.exit(2)

QUARANTINE_RE = re.compile(r"^(Delete|Dismiss) \(")
FILE_IT = "File it"
UPDATE, ADD = "Update existing", "Add action"
LINES = (UPDATE, ADD)
ENTITY_BUCKETS = ("projects", "areas", "resources/ideas")
ROSTER_RE = re.compile(r"^## Who writes this vault\s*$", re.MULTILINE)
OFFER_WINDOW, OFFER_SHARE = 50, 0.95
KEEP_DAYS, PURGE_MOST, TRASH_WAIT = 30, 5, 10    # a run's clean-up ends before its caller gives up
NOISE, SENDER = "Dismiss (noise)", ("from", "mailbox", "marked")
PERSONAL = {"category_personal"}        # Gmail's Primary, wherever it stands in a mark
LINE_LIMIT, LINES_PER_ITEM = 300, 10
DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b20\d{6}\b")
LINE_REFUSALS = [(re.compile(pattern, re.IGNORECASE), why) for pattern, why in (
    (r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2066-\u2069]",
     "a line break or hidden character"),
    (r"[<>]|://|\bwww\.|\bmailto:|\b[\w-]+\.[a-z]{2,}/\w", "a web address or markup"),
    (r"[€$£¥]|\b(?:eur|usd|gbp|chf|euros?|dollars?|pounds?)\b", "an amount"),
    (r"\b[a-z]{2}\d{2}(?: ?[a-z0-9]{4}){2,}|\d(?:[ ./-]?\d){5,}", "a long number"),
    (r"[✅❌🔁]|^(?:[-*+] |#|\[.\])", "a marker that closes or repeats an action"),
)]
LIST_ITEM_RE = re.compile(r"^(\s*)[-*] (?!\[[^ \]]\])")
HEADING_RE = re.compile(r"^#{1,6} ")
MAIL_LINK_RE = re.compile(r"^https://(?:mail\.google|outlook\.(?:office|office365|live))\.com/"
                          r"[^\s()<>]+$")
ADDRESS_RE = re.compile(r"^[\w.+'-]+@[\w.-]+$")
LAUNCHER = "py -3" if sys.platform == "win32" else "python3"


class Refused(Exception):
    pass


def md5(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def load_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        if default is not None:
            return default
        raise Refused(f"no such file: {path}")
    except (OSError, ValueError) as err:
        raise Refused(f"cannot read {path}: {err}")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


class State:
    def __init__(self, paraos_home, vault):
        self.home = paraos_home_dir(paraos_home)
        self.vault = vault
        self.config_path = self.home / "auto-triage.json"
        self.registry_path = self.home / "vaults.json"
        self.demoted_path = self.home / "cache" / "auto-triage" / "demoted.json"
        self.ledger = self.home / "cache" / "triage" / "decisions" / f"{vault}.jsonl"
        self.proposals = self.home / "cache" / "triage" / "proposals"
        self.quarantine = self.home / "quarantine" / vault

    def config(self):
        return load_json(self.config_path, {})

    def registry(self):
        data = load_json(self.registry_path, [])
        return data if isinstance(data, list) else []

    def entry(self, entries=None):
        return next((e for e in (entries if entries is not None else self.registry())
                     if isinstance(e, dict) and e.get("name") == self.vault), None)

    def policy(self):
        """The actions switched on: the registry entry's `auto_triage`, else the older file's."""
        entry = self.entry()
        if entry is not None and "auto_triage" in entry:
            return list(entry.get("auto_triage") or [])
        return list(self.config().get(self.vault, {}).get("on", []))

    def demotions(self):
        rows = list(load_json(self.demoted_path, {}).get(self.vault, []))
        entry = self.entry()
        if entry is None or "auto_triage" not in entry:
            rows += list(self.config().get(self.vault, {}).get("demoted", []))
        return rows

    def switched_on(self):
        off = {d.get("action") if isinstance(d, dict) else d for d in
               load_json(self.demoted_path, {}).get(self.vault, [])}
        return [a for a in self.policy() if a not in off]

    def demote(self, demotion):
        data = load_json(self.demoted_path, {})
        data.setdefault(self.vault, []).append(demotion)
        write_json(self.demoted_path, data)

    def switch(self, action, on, demotion=None):
        if demotion:
            self.demote(demotion)
            return {"on": self.switched_on(), "demoted": self.demotions()}
        entries = self.registry()
        entry = self.entry(entries)
        if entry is None:
            config = self.config()
            row = config.setdefault(self.vault, {"on": [], "demoted": []})
            row["on"] = sorted(set(row.get("on", [])) | {action}) if on else \
                [a for a in row.get("on", []) if a != action]
            write_json(self.config_path, config)
        else:
            current = self.policy()
            entry["auto_triage"] = sorted(set(current) | {action}) if on else \
                [a for a in current if a != action]
            backup_registry(self.registry_path)
            write_json(self.registry_path, entries)
        if on:
            data = load_json(self.demoted_path, {})
            if data.get(self.vault):
                data[self.vault] = [d for d in data[self.vault]
                                    if (d.get("action") if isinstance(d, dict) else d) != action]
                write_json(self.demoted_path, data)
        return {"on": self.switched_on(), "demoted": self.demotions()}

    def append(self, lines):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        with self.ledger.open("a", encoding="utf-8") as fh:
            for line in lines:
                fh.write(json.dumps(line, ensure_ascii=False) + "\n")

    def decisions(self):
        try:
            text = self.ledger.read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return [json.loads(ln) for ln in text.splitlines() if ln.strip()]

    def runs(self):
        if not self.quarantine.is_dir():
            return []
        return sorted(d.name for d in self.quarantine.iterdir() if (d / "manifest.json").is_file())


def backup_registry(path):
    if path.is_file():
        shutil.copy2(path, path.with_name(f"{path.name}.bak-{now_stamp()}"))


def now_stamp():
    return datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")


def sender(row, entry=None):
    """`from`, `mailbox` and any `marked`, lowercased: a staged note's own header and mailbox
    from the scan's loose `entry`, else what the row carries; empty where either of the first
    two is missing."""
    note = (entry or {}).get("note") or {}
    fields = note.get("fields") or {}
    found = {"from": parseaddr(fields.get("From") or "")[1], "mailbox": note.get("mailbox"),
             "marked": fields.get("Marked")}
    if not (found["from"] and found["mailbox"]):
        found = {k: row.get(k) for k in SENDER}
    found = {k: str(v or "").strip().lower() for k, v in found.items()}
    return {k: v for k, v in found.items() if v} \
        if "@" in found["from"] and found["mailbox"] else {}


def operator_why(row):
    """The operator's reason, stripped, on a row whose `chosen` is not its `recommended`."""
    text = str(row.get("why") or "").strip()
    return {"why": text} if text and row["chosen"] != row["recommended"] else {}


def exclusions_file(home):
    return home / "triage-exclusions.json"


def held(exclusions, mailbox, value):
    """Whether the exclusions file already drops `value`, an address or a domain, for the
    mailbox or every mailbox: a `from` equal to it, or a `domain` it equals or sits under."""
    domain = value.rpartition("@")[2]
    for key, entries in exclusions.items():
        if key != "*" and str(key).lower() != mailbox:
            continue
        for entry in entries if isinstance(entries, list) else []:
            matchers = entry.get("any", [entry]) if isinstance(entry, dict) else []
            for m in matchers if isinstance(matchers, list) else []:
                if not isinstance(m, dict):
                    continue
                d = str(m.get("domain") or "").lower()
                if str(m.get("from") or "").lower() == value or \
                        d and (domain == d or domain.endswith("." + d)):
                    return True
    return False


def counts(ln):
    return ln.get("chosen") == NOISE and ln.get("from") and \
        not PERSONAL & set(re.findall(r"\w+", str(ln.get("marked") or "").lower()))


def exclusion_offers(home, lines, triggers):
    try:
        exclusions = json.loads(exclusions_file(home).read_text(encoding="utf-8"))
    except FileNotFoundError:
        exclusions = {}
    except (OSError, ValueError):
        return []
    if not isinstance(exclusions, dict):
        return []
    noise = [ln for ln in lines if counts(ln)]
    offers, made = [], set()
    for t in triggers:
        if not counts(t):
            continue
        mailbox, domain = t["mailbox"], t["from"].rpartition("@")[2]
        same = [ln for ln in noise if ln.get("mailbox") == mailbox and
                ln["from"].rpartition("@")[2] == domain]
        senders = sorted({ln["from"] for ln in same})
        kind, value = ("domain", domain) if len(senders) > 1 else ("from", t["from"])
        if len(same) < 2 or (mailbox, value) in made or held(exclusions, mailbox, value):
            continue
        made.add((mailbox, value))
        offers.append({"mailbox": mailbox, "entry": {kind: value}, "senders": senders,
                       "items": [ln["item"] for ln in same],
                       "first": min(ln["date"] for ln in same),
                       "last": max(ln["date"] for ln in same)})
    return offers


def item_record(path):
    st = path.stat()
    return {"size": st.st_size, "mtime": int(st.st_mtime), "md5": md5(path)}


def unattended(action):
    return bool(QUARANTINE_RE.match(action)) or action in (FILE_IT, *LINES)


def in_git(root):
    top = (git(root, ["rev-parse", "--show-toplevel"]) or "").strip()
    return bool(top) and same_place(top) == same_place(root)


def filing_target(d):
    entity = str(d.get("entity") or "").replace("\\", "/").strip("/")
    return entity, f"{entity}/sources/{d.get('name') or ''}"


def is_entity(root, path, entities):
    """Whether a vault-relative folder is one of `entities`, or a part of one that holds a
    `brief.md` of its own."""
    parts = path.split("/")
    return path in entities or any(path.startswith(f"{e}/") for e in entities) and \
        not any(p in ("", "sources") or p.startswith(".") for p in parts) and \
        (root / path / "brief.md").is_file()


# Wider than open_tasks, which reads action files: a record writes its boxes any way.
OPEN_BOX_RE = re.compile(r"[ \t>]*(?:[-*+]|\d+[.)])[ \t]+\[ \]")


def filing_refusal(root, d, item, entities):
    entity, target = filing_target(d)
    name = str(d.get("name") or "")
    if not is_entity(root, entity, entities):
        return f"{entity or 'no entity'} is no project, area or idea of this vault"
    if Path(name).name != name or "/" in name or "\\" in name or name.startswith(".") or \
            Path(name).suffix.lower() != Path(item).suffix.lower():
        return f"{name or 'no name'} is not a bare file name with the item's extension"
    if instructs_sessions(root / target):
        return f"{name} is a name sessions read as instructions"
    if not is_under(same_place(root / target), same_place(root)):
        return f"{entity} leads outside the vault"
    if (root / target).exists():
        return f"{target} exists"
    if name.lower().endswith(".md") and any(
            OPEN_BOX_RE.match(text) for _, text in live_lines(read_lines(root / "triage" / item))):
        return "it holds an open checkbox, which filing makes a plain bullet"
    return None


def page_refusal(root, page, kind, entities, ours):
    """Why unattended triage may not add a line to `page`, a vault-relative path, else None.
    `ours` is what this run wrote already, so not the operator's uncommitted work."""
    parts, path = page.split("/"), root / page
    card = len(parts) == 3 and parts[:2] == ["areas", "network"] and \
        parts[2].endswith(".md") and parts[2] not in ("README.md", "brief.md", "actions.md")
    held = any(page.startswith(f"{e}/") for e in entities) and \
        parts[-1] in ("brief.md", "actions.md") and "sources" not in parts
    if any(p in ("", "..") or p.startswith(".") for p in parts) or not (card or held) or \
            instructs_sessions(path) or not is_under(same_place(path), same_place(root)):
        return f"{page or 'no page'} is no brief, actions file or contact card"
    if not path.is_file():
        return f"{page} does not exist"
    if kind == ADD and parts[-1] == "brief.md":
        return f"{page} holds no actions"
    if kind == ADD and (contact_card_level(root) != "yes" if card else
                        any(page.startswith(f"{f}/") for f in never_folders(root))):
        return f"{page} does not take every action"
    if page not in ours and git(root, ["--literal-pathspecs", "status", "--porcelain",
                                       "--ignore-submodules=all",
                                       "--ignored", "--", page]) != "":
        return f"{page} has changes git has not committed"
    return None


def text_refusal(root, path, text):
    """Why `text` may not stand in the page at `path`, else None."""
    if not text or len(text) > LINE_LIMIT:
        return f"its text is empty or over {LINE_LIMIT} characters"
    hrefs = extract_links(text)
    if len(hrefs) != len(link_spans(text)):
        return "its text links outside the vault"
    bare = text
    for _, href, raw in hrefs:
        target = resolve_link(path, href)
        if not is_under(target, root):    # before it is opened: it may name another computer
            return f"its text links {href}, outside the vault"
        if not target.exists():
            return f"its text links {href}, which is not there"
        bare = bare.replace(f"]({raw})", "]")
    bare = DATE_RE.sub("", bare)
    return next((f"its text holds {why}" for pattern, why in LINE_REFUSALS
                 if pattern.search(bare)), None)


def squash(text):
    return " ".join(text.split()).casefold()


def line_source(path, note, filed):
    """Where a line came from: the filed document, else the mail, linked and with its sender."""
    if filed:
        href = Path(os.path.relpath(filed, path.parent)).as_posix()
        for char in "% ()#?":
            href = href.replace(char, f"%{ord(char):02X}")
        return f"[{filed.name}]({href})"
    link = str(((note or {}).get("fields") or {}).get("Link") or "").strip()
    who = sender({}, {"note": note}).get("from", "")
    return (f"[mail]({link})" if MAIL_LINK_RE.match(link) else "mail") + \
        (f" from {who}" if ADDRESS_RE.match(who) else "")


def uncommented(plain):
    """`live_lines` less what an HTML comment hides, and the numbers of the lines that leave
    one open."""
    live, inside, left_open = dict(live_lines(plain)), False, set()
    for n, ln in enumerate(plain, start=1):
        if n in live:
            if inside:
                del live[n]
            for mark in re.findall(r"<!--|-->", blank_spans(ln)):
                inside = mark == "<!--"
        if inside:
            left_open.add(n)
    return live, left_open


def line_plan(root, row, kind, source, data, added):
    """The lines `row` puts on its page, whose bytes are `data`, and the page's new bytes.
    `source` is where it came from, None under an action that says so already.
    `added` is how many actions the item put there already. Raises `Refused`."""
    page, path = row["page"], root / row["page"]
    under, text = str(row.get("under") or "").strip(), str(row.get("text") or "").strip()
    why = text_refusal(root, path, text)
    if why:
        raise Refused(why)
    if kind == ADD and not waiting_on(text) and \
            cap_count(open_tasks(path)) + added >= OPEN_ITEM_CAP:
        raise Refused(f"{page} is at its cap of {OPEN_ITEM_CAP} open items")
    bom = UTF8_BOM if data.startswith(UTF8_BOM) else b""
    body = data[len(bom):].decode("utf-8")
    eol = "\r\n" if "\r\n" in body else "\n"
    if not body.endswith("\n"):
        body += eol
    raw = body.split("\n")
    plain = [ln.rstrip("\r") for ln in raw]
    live, left_open = uncommented(plain)
    if any(squash(text) in squash(ln) for ln in plain):
        raise Refused(f"{page} says it already")
    at = [n for n, ln in live.items() if under and ln.strip() == under]
    if len(at) != 1:
        raise Refused(f"{page} holds the line it goes under {len(at)} times")
    at, item = at[0], LIST_ITEM_RE.match(live[at[0]])
    stamp = f" _(unattended triage {datetime.now().date().isoformat()}, {source})_" if source else ""
    before = after = []
    if kind == UPDATE:
        if not item:
            raise Refused(f"on {page} it goes under an open list item only")
        depth, indent = len(item.group(1)), item.group(1) + "  "
        end = at
        while end < len(plain) and plain[end].strip() and \
                len(plain[end]) - len(plain[end].lstrip()) > depth:
            child = LIST_ITEM_RE.match(plain[end]) if end == at else None
            indent = child.group(1) if child else indent
            end += 1
        lines = [f"{indent}- {text}{stamp}"]
    else:
        if not HEADING_RE.match(live[at]):
            raise Refused(f"on {page} it goes under a heading only")
        stop = next((n - 1 for n, ln in live.items() if n > at and HEADING_RE.match(ln)),
                    len(plain))
        rows = [n for n in range(at, stop) if live.get(n + 1, "").startswith(("- ", "* "))]
        lines, end = [f"- [ ] {text}", f"  -{stamp}"], at
        if rows:
            end = rows[-1] + 1
            while end < stop and plain[end].strip() and plain[end][0] in " \t":
                end += 1
        else:
            before, after = [""], [""] if plain[at].strip() else []
    if end in left_open:
        raise Refused(f"on {page} it would land inside a comment")
    raw[end:end] = [ln + eol[:-1] for ln in (*before, *lines, *after)]
    return lines, bom + "\n".join(raw).encode("utf-8")


def item_lines(root, d, note, filed, entities, ours, on):
    """What an item's `lines` write: a row per line, and each page's bytes before and after.
    Raises `Refused` for the first line that may not be added."""
    rows = d.get("lines") or []
    if not isinstance(rows, list) or len(rows) > LINES_PER_ITEM or \
            not all(isinstance(r, dict) for r in rows):
        raise Refused(f"its lines are not a list of at most {LINES_PER_ITEM}")
    if d["action"] in LINES and d["action"] not in [r.get("action") for r in rows]:
        raise Refused(f"{d['action']} names no line to add")
    out, before, after = [], {}, {}
    for r in rows:
        kind, page = r.get("action"), str(r.get("page") or "").replace("\\", "/")
        if kind not in LINES or kind not in on:
            raise Refused(f"a line: {kind} is not switched on for this vault")
        why = page_refusal(root, page, kind, entities, {*ours, *before})
        if why:
            raise Refused(why)
        if page not in before:
            before[page] = after[page] = (root / page).read_bytes()
        added = sum(1 for o in out if o["page"] == page and o["action"] == ADD
                    and not waiting_on(o["text"]))
        own = any(o["page"] == page and o["lines"][0] == str(r.get("under") or "").strip()
                  for o in out)
        lines, after[page] = line_plan(
            root, {**r, "page": page}, kind,
            None if own else line_source(root / page, note, filed), after[page], added)
        out.append({"action": kind, "page": page, "text": str(r["text"]).strip(), "lines": lines})
    return out, before, after


def write_pages(root, pages):
    for page, data in pages.items():
        (root / page).write_bytes(data)


def indent(raw):
    """The columns a line, text or bytes, starts at, a tab counted to the next fourth."""
    text = raw.expandtabs(4)
    return len(text) - len(text.lstrip())


def standing_under(root, line, items):
    """The one of `items` whose own added line stands in the block indented under `line`."""
    try:
        page = [ln.rstrip("\r") for ln in (root / line["page"]).read_text("utf-8-sig").split("\n")]
    except (OSError, ValueError):
        return None
    own, others = line["lines"], [(item["item"], ln["lines"]) for item in items
                                  for ln in item.get("wrote", []) if ln["page"] == line["page"]]
    for n in range(len(page)):
        end = n + len(own)
        if page[n:end] != own:
            continue
        while end < len(page) and page[end].strip() and indent(page[end]) > indent(own[0]):
            for name, lines in others:
                if page[end:end + len(lines)] == lines:
                    return name
            end += 1
    return None


def take_out(root, line):
    """Remove one row of `item_lines`, where it still stands as written and nothing has come
    under it, which would move under the line above; whether it did."""
    path = root / line["page"]
    try:
        raw = path.read_bytes().split(b"\n")
        want = [ln.encode("utf-8") for ln in line["lines"]]
        plain = [ln.rstrip(b"\r") for ln in raw]
        for n in range(len(raw) - len(want) + 1):
            if plain[n:n + len(want)] == want:
                under = next(iter(plain[n + len(want):]), b"")
                if under.strip() and indent(under) > indent(want[0]):
                    return False
                del raw[n:n + len(want)]
                path.write_bytes(b"\n".join(raw))
                return True
    except OSError:
        pass
    return False


def commit(root, paths, message):
    """Stage and commit `paths` alone, one deleted that git never tracked left out: the short
    hash, or None where git refused."""
    literal = ["--literal-pathspecs"]
    paths = [p for p in dict.fromkeys(paths)
             if (root / p).exists() or git(root, [*literal, "ls-files", "--", p])]
    if not paths or git(root, [*literal, "add", "-A", "--", *paths]) is None or \
            git(root, [*literal, "commit", "-q", "-m", message, "--", *paths]) is None:
        return None
    return (git(root, ["rev-parse", "--short", "HEAD"]) or "").strip() or None


def changed(root):
    """The vault's files with changes git has not committed."""
    lines = git_status_lines(root, ["--no-renames", "--untracked-files=all", "--", "."])
    return {name for _, name in lines or ()}


def moved_paths(plan, *ends):
    return [*ends, *(r["file"] for r in plan["inside"] + plan["inbound"])]


def wrote(item):
    return [{"page": ln["page"], "text": ln["text"]} for ln in item.get("wrote", [])]


def write_proposal(state, run, vault_root, rows):
    lines = ["# Unattended triage: waiting for the operator", "",
             "| Item | Recommended | Why | Held because |", "|---|---|---|---|"]
    for r in rows:
        more = r.get("lines") if isinstance(r.get("lines"), list) else []
        shown = "".join(f"; {ln.get('page')}: {ln.get('text')}" for ln in more
                        if isinstance(ln, dict))
        shown = " ".join(shown.split()).replace("|", "\\|")
        lines.append(f"| {r['item']} | {r.get('action') or ''}{shown} | {r.get('reason') or ''} | "
                     f"{r['refused']} |")
    manifest = {"vault": state.vault, "root": str(vault_root), "run": run,
                "items": [{"item": r["item"], **r["file"]} for r in rows if r.get("file")]}
    lines += ["", "```json", json.dumps(manifest, ensure_ascii=False, indent=1), "```", ""]
    path = state.proposals / f"{state.vault}-{run[:13]}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run(args):
    scan = load_json(args.scan)
    vault_root = Path(scan["vault"]["path"])
    state = State(args.paraos_home, scan["vault"]["name"])
    if (state.home / "auto-triage.off").exists():
        raise Refused("the kill switch auto-triage.off exists: nothing runs unattended")
    decisions_file = Path(args.decisions)
    if decisions_file.name.casefold() != f"{state.vault}-decisions.json".casefold() or \
            same_place(decisions_file.parent) != same_place(state.proposals.parent):
        raise Refused(f"{decisions_file} is not {state.vault}-decisions.json in "
                      f"{state.proposals.parent}")
    if decisions_file.is_file() and \
            decisions_file.stat().st_mtime < Path(args.scan).stat().st_mtime:
        decisions_file.unlink()
        raise Refused(f"{decisions_file} is older than the scan: its decisions were not "
                      "written this run. Removed it, so the next run's write lands")
    decisions = load_json(decisions_file)
    if not isinstance(decisions, list) or not all(
            isinstance(d, dict) and d.get("item") and isinstance(d["item"], str) for d in decisions):
        raise Refused(f"{decisions_file} holds a row naming no item: nothing moved")
    claude_md = vault_root / "CLAUDE.md"
    if claude_md.is_file() and ROSTER_RE.search(claude_md.read_text(encoding="utf-8")):
        raise Refused("this vault has a `## Who writes this vault` roster: never unattended")
    on = set(state.switched_on())
    loose = {e["name"]: e for e in scan["items"]["loose"]}
    snap = {same_place(p): d for p, d in (scan.get("snapshot") or {}).items()}
    git_vault = bool(on & {FILE_IT, *LINES}) and in_git(vault_root)
    entities = {c["path"] for c in entity_candidates(vault_root, ENTITY_BUCKETS)}
    run_id = now_stamp()
    folder = state.quarantine / run_id
    acted, held, today = [], [], datetime.now().astimezone().date().isoformat()
    committed, missed, left_out = [], [], set()
    theirs = changed(vault_root) if git_vault else set()    # before this run writes
    for d in decisions:
        name, action = d.get("item", ""), str(d.get("action") or "")
        path = vault_root / "triage" / name
        note = (loose.get(name) or {}).get("note")
        why, added, before, after = None, [], {}, {}
        if Path(name).name != name or name not in loose:
            why = "not a loose file of the scan's triage/"
        elif not path.is_file():
            why = "no longer in triage/"
        elif d.get("hold"):
            why = d["hold"]
        elif not unattended(action):
            why = f"{action or 'no action'} is never unattended"
        elif action not in on:
            why = f"{action} is not switched on for this vault"
        elif action in (FILE_IT, *LINES) and not git_vault:
            why = (f"{action} runs only in a vault whose root is a git working tree, with no "
                   "program named in its own git settings")
        elif action == FILE_IT:
            why = filing_refusal(vault_root, d, name, entities)
        elif action in LINES and not (note or {}).get("mail_note"):
            why = f"{action} is for a staged mail note"
        elif loose[name].get("inbound"):
            why = "other files link to it"
        elif action == "Delete (duplicate)" and not (
                any((vault_root / p).is_file() for p in loose[name].get("duplicates") or ())
                or any(c.get("path") for c in loose[name].get("cross_vault") or ())):
            why = "no byte match for it stays"
        if not why and list(snapshot([path]).values()) != [snap.get(same_place(path))]:
            why = "changed since the scan"
        elif not why and len(acted) >= args.cap:
            why = f"over the run's cap of {args.cap}"
        filed = filing_target(d)[1] if action == FILE_IT else None
        if not why and action in (FILE_IT, *LINES):
            try:
                added, before, after = item_lines(
                    vault_root, d, note, vault_root / filed if filed else None, entities,
                    committed, on)
            except (Refused, OSError, ValueError) as err:
                why = str(err)
        row = dict(d, file=item_record(path) if path.is_file() else None,
                   **sender(d, loose.get(name)))
        if why:
            held.append(dict(row, refused=why))
            continue
        if added and not filed:
            row["tracked"] = bool(git(vault_root, ["rev-parse", "-q", "--verify",
                                                   f"HEAD:triage/{name}"]))
        try:
            write_pages(vault_root, after)
            if filed:
                plan = move(vault_root, f"triage/{name}", filed)
            else:
                (folder / "files").mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(folder / "files" / name))
        except (OSError, ValueError) as err:
            write_pages(vault_root, before)
            held.append(dict(row, refused=f"could not move it: {err}"))
            continue
        if added:
            row["wrote"] = added
            committed += [*after, f"triage/{name}"]
        if filed:
            rewrote = {r["file"] for r in plan["inside"] + plan["inbound"]} & theirs
            left_out |= rewrote
            committed += [p for p in moved_paths(plan, f"triage/{name}", filed) if p not in rewrote]
            missed += [{"item": name, "file": r["file"], "href": r["href"]} for r in plan["missed"]]
            acted.append(dict(row, original=f"triage/{name}", filed=filed))
        else:
            acted.append(dict(row, original=f"triage/{name}"))
        write_json(folder / "manifest.json", {"vault": state.vault, "root": str(vault_root),
                                              "run": run_id, "items": acted})
    decided, skipped = {d["item"] for d in decisions}, []
    for name in loose:
        path = vault_root / "triage" / name
        seen = snap.get(same_place(path))
        # One gone, changed or not readable stays out of the proposal, so it counts as new.
        if name in decided or not seen or list(snapshot([path]).values()) != [seen]:
            continue
        try:
            skipped.append({"item": name, "file": item_record(path),
                            "refused": "no decision was handed over"})
        except OSError:
            pass
    report = {"vault": state.vault, "run": run_id, "kill_switch": False,
              "acted": [{"item": a["item"], "action": a["action"],
                         **({"wrote": wrote(a)} if a.get("wrote") else {})} for a in acted],
              "refused": [{"item": h["item"], "reason": h["refused"]} for h in held],
              "skipped": [s["item"] for s in skipped], "missed": missed,
              "quarantine": None, "proposal": None}
    if committed:
        counts = ((sum(1 for a in acted if a.get("filed")), "file {} item(s)"),
                  (sum(len(wrote(a)) for a in acted), "add {} line(s)"))
        done = ", ".join(words.format(n) for n, words in counts if n)
        report["commit"] = commit(vault_root, committed, f"Unattended triage {run_id}: {done}")
        if not report["commit"]:
            left_out |= set(committed) & changed(vault_root)
            # Unstage the pages. A move stays staged whole, or a commit would take half of it.
            pages = [ln["page"] for a in acted for ln in a.get("wrote", ())]
            if pages:
                git(vault_root, ["--literal-pathspecs", "reset", "-q", "--", *pages])
            for a in acted:
                if a.get("filed") or a.get("wrote"):
                    a["uncommitted"] = True
            write_json(folder / "manifest.json", {"vault": state.vault, "root": str(vault_root),
                                                  "run": run_id, "items": acted})
    if left_out:
        report["uncommitted"] = sorted(left_out)
    if acted:
        state.append({"date": today, "item": a["item"], "recommended": a["action"],
                      "chosen": a["action"], "path": "unattended",
                      **{k: a[k] for k in SENDER if k in a}} for a in acted)
        report["quarantine"] = str(folder)
    if held or skipped:
        report["proposal"] = str(write_proposal(state, run_id, vault_root, held + skipped))
    decisions_file.unlink()
    try:
        report["purged"] = len(purge(args, PURGE_MOST)["trashed"])
    except (OSError, ValueError):
        report["purged"] = 0
    return report


def restore(args):
    state = State(args.paraos_home, args.vault_name)
    folder = state.quarantine / args.run
    manifest = load_json(folder / "manifest.json")
    root = Path(manifest["root"])
    picked = [i for i in manifest["items"]
              if (not args.item or i["item"] == args.item) and not i.get("restored")]
    if not picked:
        raise Refused(f"no such item in run {args.run}")
    out, bad, committed, left = [], [], [], []
    theirs = changed(root)    # before this restore writes
    for item in reversed(picked):    # a later line may stand under an earlier one
        src, dst = folder / "files" / item["item"], root / item["original"]
        if dst.exists():
            bad.append({"item": item["item"], "reason": "a file is already at its path"})
            continue
        added = item.get("wrote", [])
        others = [i for i in manifest["items"] if i is not item and not i.get("restored")]
        first = next(filter(None, (standing_under(root, ln, others) for ln in added)), None)
        if first:
            bad.append({"item": item["item"], "reason": f"{first} wrote under its line: undo that one first"})
            continue
        before = {ln["page"]: (root / ln["page"]).read_bytes() for ln in added
                  if (root / ln["page"]).is_file()}
        # Last line first, and before a move repoints its link.
        stay = [ln for ln in reversed(added) if not take_out(root, ln)][::-1]
        try:
            if item.get("filed"):
                plan = move(root, item["filed"], item["original"])
                committed += moved_paths(plan, item["filed"], item["original"])
            else:
                shutil.move(str(src), str(dst))
        except (OSError, ValueError) as err:
            write_pages(root, before)
            bad.append({"item": item["item"], "reason": str(err)})
            continue
        item["restored"] = True
        if len(stay) < len(added):
            committed += before
        if item.get("tracked"):
            committed.append(item["original"])
        if item.get("filed") in theirs:    # one without the other would commit the edit or lose it
            theirs.add(item["original"])
        left += [{"item": item["item"], **ln} for ln in wrote({"wrote": stay})]
        if md5(dst) != item["file"]["md5"]:
            bad.append({"item": item["item"], "reason": "md5 differs from the manifest"})
        off = [*dict.fromkeys([item["action"], *(ln["action"] for ln in added)])]
        for action in off:
            state.switch(action, False, {"action": action, "run": args.run, "item": item["item"],
                                         "date": datetime.now().date().isoformat()})
        state.append([{"date": datetime.now().date().isoformat(), "item": item["item"],
                       "recommended": item["action"], "chosen": "restored",
                       "path": "unattended", "restored": True}])
        out.append({"item": item["item"], "to": item["original"], "demoted": off})
    write_json(folder / "manifest.json", manifest)
    result = {"restored": out, "failed": bad, "lines_left": left}
    kept = set(committed) & theirs
    committed = [p for p in committed if p not in theirs]
    if committed:
        result["commit"] = commit(root, committed, f"Restore unattended triage {args.run}")
    for path in kept:    # back at its committed bytes: unstage what a refused commit left
        now = git(root, ["hash-object", "--", path]) if (root / path).is_file() else None
        if git(root, ["rev-parse", "-q", "--verify", f"HEAD:{path}"]) == now:
            git(root, ["--literal-pathspecs", "reset", "-q", "--", path])
    if committed and not result["commit"]:
        kept |= set(committed)
        pages = [ln["page"] for i in picked for ln in i.get("wrote", ())]
        if pages:
            git(root, ["--literal-pathspecs", "reset", "-q", "--", *pages])
    if kept & changed(root):
        result["uncommitted"] = sorted(kept & changed(root))
    return result


def shown_until(lines):
    return max((ln["date"] for ln in lines if ln.get("path") == "interactive"), default="")


def status(args):
    state = State(args.paraos_home, args.vault_name)
    lines = state.decisions()
    last_interactive = shown_until(lines)
    on, by_type = state.switched_on(), {}
    for ln in lines:
        if ln.get("path") == "interactive" and ln.get("recommended"):
            by_type.setdefault(ln["recommended"], []).append(ln["chosen"] == ln["recommended"])
    offers = [t for t, hits in sorted(by_type.items()) if t not in on and QUARANTINE_RE.match(t)
              and len(hits) >= OFFER_WINDOW and
              sum(hits[-OFFER_WINDOW:]) >= OFFER_SHARE * OFFER_WINDOW]
    runs = []
    for r in state.runs():
        m = load_json(state.quarantine / r / "manifest.json")
        if r[:8] >= last_interactive.replace("-", ""):
            counts = {}
            for i in m["items"]:
                counts[i["action"]] = counts.get(i["action"], 0) + 1
            runs.append({"run": r, "acted": counts,
                         "wrote": [ln for i in m["items"] for ln in wrote(i)], "restore":
                         f'{LAUNCHER} "{Path(__file__).resolve().as_posix()}" restore '
                         f'--vault-name "{state.vault}" --run {r}'})
    proposal = (triage_proposals(state.proposals, state.vault) or [None])[-1]
    nothing_new = None
    if args.vault:
        waiting = {i["item"] for i in (proposal or {}).get("items", [])
                   if i["state"] == "unchanged"}
        nothing_new = set(triage_items(args.vault)) <= waiting
    since = max((n for n, ln in enumerate(lines) if ln.get("path") == "interactive"),
                default=-1)
    return {"vault": state.vault, "on": on,
            "kill_switch": (state.home / "auto-triage.off").exists(), "offers": offers,
            "exclusion_offers": exclusion_offers(state.home, lines, lines[since + 1:]),
            "runs": runs, "proposal": proposal, "nothing_new": nothing_new}


def record(args):
    state = State(args.paraos_home, args.vault_name)
    today = datetime.now().date().isoformat()
    rows = load_json(args.decisions)
    loose = {e["name"]: e for e in load_json(args.scan)["items"]["loose"]} if args.scan else {}
    added = [{"date": today, "item": r["item"], "recommended": r["recommended"],
              "chosen": r["chosen"], "path": "interactive", **sender(r, loose.get(r["item"])),
              **operator_why(r)}
             for r in rows]
    state.append(added)
    found, closed = triage_proposals(state.proposals, state.vault), []
    for n, p in enumerate(found):
        if n < len(found) - 1 or all(i["state"] != "unchanged" for i in p["items"]):
            moved = state.proposals / "decided" / Path(p["path"]).name
            moved.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(p["path"], str(moved))
            closed.append(str(moved))
    return {"recorded": len(rows), "closed": closed,
            "exclusion_offers": exclusion_offers(state.home, state.decisions(), added)}


def add_exclusion(args):
    path = exclusions_file(paraos_home_dir(args.paraos_home))
    data = load_json(path, {})
    kind, value = ("from", args.sender) if args.sender else ("domain", args.domain)
    mailbox = args.mailbox.strip().lower()
    if not isinstance(data, dict) or not isinstance(data.setdefault(mailbox, []), list):
        raise Refused(f"{path} is not an object of entry lists keyed by mailbox")
    backup = None
    if path.is_file():
        backup = path.with_name(f"{path.name}.bak-{now_stamp()[:8]}")
        if backup.exists():
            backup = path.with_name(f"{path.name}.bak-{now_stamp()}")
        shutil.copy2(path, backup)
    entry = {kind: value.strip().lower(), "reason": args.reason,
             "added": datetime.now().date().isoformat()}
    data[mailbox].append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"mailbox": mailbox, "added": entry, "backup": str(backup) if backup else None}


def switch(args):
    state = State(args.paraos_home, args.vault_name)
    if not unattended(args.action):
        raise Refused(f"{args.action} is never unattended: only Delete and Dismiss actions, "
                      f"{FILE_IT}, {UPDATE} and {ADD} are")
    return {"vault": state.vault, **state.switch(args.action, args.on)}


def migrate(args):
    home = paraos_home_dir(args.paraos_home)
    old = home / "auto-triage.json"
    if not old.is_file():
        return {"migrated": [], "kept": [], "note": "no auto-triage.json to migrate"}
    config = load_json(old)
    reg_path = home / "vaults.json"
    entries = load_json(reg_path, [])
    if not isinstance(entries, list):
        raise Refused(f"{reg_path} is not a JSON list")
    by_name = {e.get("name"): e for e in entries if isinstance(e, dict)}
    demoted_path = home / "cache" / "auto-triage" / "demoted.json"
    demoted = load_json(demoted_path, {})
    moved, kept = [], {}
    for name, row in config.items():
        if name not in by_name:
            kept[name] = row
            continue
        by_name[name]["auto_triage"] = sorted(set(by_name[name].get("auto_triage") or []) |
                                              set(row.get("on") or []))
        if row.get("demoted"):
            demoted.setdefault(name, []).extend(row["demoted"])
        moved.append(name)
    if moved:
        backup_registry(reg_path)
        write_json(reg_path, entries)
        write_json(demoted_path, demoted)
        done = old.with_name("auto-triage.json.migrated")
        write_json(done, {**load_json(done, {}), **{name: config[name] for name in moved}})
    if kept:
        write_json(old, kept)
    else:
        old.unlink()
    return {"migrated": moved, "kept": sorted(kept)}


def purge(args, most=None):
    root = paraos_home_dir(args.paraos_home) / "quarantine"
    cutoff = time.time() - getattr(args, "days", KEEP_DAYS) * 86400
    trashed, kept, shown = [], [], {}
    for manifest in sorted(root.glob("*/*/manifest.json")) if root.is_dir() else []:
        folder, vault = manifest.parent, manifest.parent.parent.name
        if manifest.stat().st_mtime >= cutoff:
            continue
        if most is not None:
            if vault not in shown:
                dated = shown_until(State(args.paraos_home, vault).decisions())
                shown[vault] = dated.replace("-", "")
            if len(trashed) + len(kept) == most or folder.name[:8] >= shown[vault]:
                continue
        (trashed if trash(folder, most and TRASH_WAIT) else kept).append(str(folder))
    return {"trashed": trashed, "no_trash": kept}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Unattended triage's executor and ledger.")
    sub = ap.add_subparsers(dest="command", required=True)
    commands = {"run": run, "restore": restore, "status": status, "record": record,
                "switch": switch, "add-exclusion": add_exclusion, "purge": purge,
                "migrate": migrate}
    parsers = {name: sub.add_parser(name) for name in commands}
    for name, p in parsers.items():
        p.add_argument("--paraos-home", help="override for $PARAOS_HOME (default: ~/.paraos)")
        if name not in ("run", "add-exclusion", "purge", "migrate"):
            p.add_argument("--vault-name", required=True)
    parsers["run"].add_argument("--scan", required=True)
    parsers["run"].add_argument("--decisions", required=True)
    parsers["run"].add_argument("--cap", type=int, default=25)
    parsers["restore"].add_argument("--run", required=True)
    parsers["restore"].add_argument("--item")
    parsers["status"].add_argument("--vault", help="the vault root, for `nothing_new`")
    parsers["record"].add_argument("--decisions", required=True)
    parsers["record"].add_argument("--scan")
    parsers["add-exclusion"].add_argument("--mailbox", required=True)
    parsers["add-exclusion"].add_argument("--reason", required=True)
    matcher = parsers["add-exclusion"].add_mutually_exclusive_group(required=True)
    matcher.add_argument("--from", dest="sender")
    matcher.add_argument("--domain")
    way = parsers["switch"].add_mutually_exclusive_group(required=True)
    way.add_argument("--on", action="store_true")
    way.add_argument("--off", action="store_true")
    parsers["switch"].add_argument("action")
    parsers["purge"].add_argument("--days", type=int, default=KEEP_DAYS)
    args = ap.parse_args(argv)
    utf8_stdout()
    try:
        if args.command in ("run", "restore"):
            with held_for(f"para-triage {args.command}", args.paraos_home):
                out = commands[args.command](args)
        else:
            out = commands[args.command](args)
    except (Refused, LockHeld) as why:
        out, code = {"refused": str(why)}, 3
    else:
        code = 4 if out.get("failed") else 0
    emit(out, 1)
    return code


if __name__ == "__main__":
    sys.exit(main())
