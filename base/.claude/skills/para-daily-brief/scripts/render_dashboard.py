#!/usr/bin/env python3
"""The dashboard page of /para-daily-brief, rendered from the scan instead of written by hand.

    py -3 render_dashboard.py --scan <scan.json> --judgment <judgment.json> [--out <page.html>]
    py -3 render_dashboard.py --scan <scan.json> --mechanical [--out <page.html>]
    py -3 render_dashboard.py --publish claude|local --vault <path>

The page is `dashboard.html` beside this script. It loads nothing from the network, and its
script works out lateness, days waited and days in stage from the day it is read, so a page
read two days after its data still reads right. Its header says when it was built, by this
machine's clock.

Where it goes, and the artifact it was last published to, is para-shared's
`paraos_pages.py`, under the page name `daily-brief`; `--publish` records the choice there.
Every action carries a Copy prompt button, `work_prompt`'s text for a new Claude Code
session. Render prints one JSON line: `out`, `page`, `publish`, the page's `title` and
`description`, and `url`, the artifact this vault's dashboard was last published to (null
when none is remembered).

A local page, the one scripts/refresh_dashboard.py keeps current, has its data embedded, and
"Work on this" links that open that session in the vault, which the artifact viewer refuses;
`--out` is then not needed. Beside it, written after it, `<vault folder>.built.js` holds its
build time: a page left open checks that file and reloads itself once it names another.

A page for claude.ai is a live page (para-shared/pages.md): it holds no data, and its line
also carries `data`, `capabilities`, `shell` and `publish_page`. Installed as a desktop app
with file access, which it asks for only where this vault's local page is kept, it reads that
page every five seconds and shows it where it is the newer of the two, keeping the last run's
agenda through the day it was read. `--embed` writes the page with its data in it instead.

Everything on the page with one right answer comes from the scan: tiles, per-entity bars,
Today, Chase or drop, the next 14 days, people, the pipeline and its drill-down, ideas,
triage. The judgment file holds only what the model decides:

    {"flags": ["**x: 14 open** - groom via `/para-deep-clean`",
               {"text": "8 of 8 open items are undated", "kind": "undated_majority"}],
     "agenda": [{"label": "Today", "events": [{"when": "09:30", "title": "...", "sub": "..."}]}],
     "agenda_note": "optional muted line: upcoming expansion, failed sources",
     "next_action": {"text": "Open X and check Y", "file": "projects/x/actions.md", "line": 12}}

Strings in the judgment file take `**bold**`, `` `code` `` and `[label](target)` (rendered
as its label). A flag written as an object names the scan flag it reports in `kind`, plus the
`file` for a per-file one (`over_threshold`, `stale_files`) or the `source` for a
`silent_sources` one, and opens on the items behind it. A `next_action` naming a task the
scan does not hold, or a flag object naming one it did not raise, is an error (exit 2),
never a silent drop. What the judgment file holds is references/dashboard.md.

`--mechanical` renders with no judgment file, so the page can be kept current by a hook
(scripts/refresh_dashboard.py) with no model run: the Next action is the first item of the
brief's own sort (overdue and due today first, then priority, then date) without the Vision
tiebreak, every flag the scan fired is worded here, and the agenda is left out.
"""

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

SHARED_DIR = Path(__file__).resolve().parents[2] / "para-shared" / "scripts"
if SHARED_DIR.is_dir() and str(SHARED_DIR) not in sys.path:
    sys.path.insert(0, str(SHARED_DIR))

try:
    from paraos_vault import (  # noqa: E402
        DUE_RE, OPEN_ITEM_CAP, PRIORITY_RANK, WAITING_FLAG_DAYS, read_lines, registry, same_place,
        scope_of, utf8_stdout,
    )
    from brief_scan import EMPHASIS_RE, SENTENCE_END_RE, first_end  # noqa: E402
    from paraos_pages import (  # noqa: E402
        PUBLISH, cached, fill_page, home_path, live_page, local_page, page_logo, publish_choice,
        remembered_url, store,
    )
except ImportError as missing:
    print(f"render_dashboard: {missing}. install para-shared beside this skill", file=sys.stderr)
    sys.exit(2)

TEMPLATE = Path(__file__).with_name("dashboard.html")
TEXT_CAP = 100
PAGE = "daily-brief"
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
BOLD_LEAD_RE = re.compile(r"^\*\*(.+?)\*\*")
CLAUSE_END_RE = re.compile(r";| - |" + SENTENCE_END_RE.pattern)
TOUCH_END_RE = re.compile(";")  # what follows is mostly an older touch; a touch holds names and files
DUE_END_RE = re.compile(rf"\s*{DUE_RE.pattern}$")
TIME_RE = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?![\d:])")
DESCRIPTION = ("Daily vault-state dashboard: today, the next 14 days, who owes what, the "
               "pipeline and open actions per project and area.")


class JudgmentError(ValueError):
    pass


# ------------------------------------------------------------------------ text helpers

def rich(text):
    """A judgment string as the page takes it: a link as its label, bold and code as written,
    which the page's script turns into elements."""
    return LINK_RE.sub(r"\1", text or "")


def plain(text):
    return LINK_RE.sub(r"\1", text or "").replace("**", "").replace("`", "").strip()


def cut(text, end_re=CLAUSE_END_RE):
    """A task cut, never wrapped: its bold lead where it has one, else its first clause,
    then to TEXT_CAP characters at a word boundary (output.md's line rules). `end_re` ends
    the clause; None leaves only the cap. A `…` says that more follows, after the cap and
    after a last touch's clause, and a due date at the end stays."""
    text = EMPHASIS_RE.sub(r"\2", LINK_RE.sub(r"\1", text)).strip()
    lead, more = BOLD_LEAD_RE.match(text), False
    if lead:
        text = lead.group(1).rstrip(".:")
    elif end_re:
        end = first_end(text, end_re) or len(text)
        text, more = text[:end], end_re is TOUCH_END_RE and text[end:].strip(" ;")
    text = text.replace("**", "").replace("`", "").strip()
    due = DUE_END_RE.search(text)
    due = due.group() if due else ""
    text = text[:len(text) - len(due)]
    if len(text) > TEXT_CAP:
        text, more = text[:TEXT_CAP].rsplit(" ", 1)[0].rstrip(",;:"), True
    return text + ("…" if more else "") + due


def display_name(vault):
    """The vault's registry name, else its CLAUDE.md H1 without a trailing `Vault
    Conventions`, else its folder. The registry comes first because the page title is the
    update key (`paraos_pages.py match`) and an H1 gets reworded."""
    place = same_place(vault)
    for entry in registry():
        if entry.get("name") and entry.get("path") and same_place(entry["path"]) == place:
            return entry["name"]
    for line in read_lines(Path(vault) / "CLAUDE.md"):
        if line.startswith("# "):
            name = re.sub(r"\s*vault conventions\s*$", "", line[2:].strip(), flags=re.I)
            if name:
                return name
            break
    return Path(vault).name


# ---------------------------------------------------------------------------- the data

def find_task(scan, ref, what):
    for t in scan["tasks"]:
        if t["file"] == ref.get("file") and t["line"] == ref.get("line"):
            return t
    raise JudgmentError(f"{what} names {ref.get('file')}:{ref.get('line')}, "
                        f"which holds no open task in the scan")


def task_id(t):
    return f"{t['file']}:{t['line']}"


def task_label(t):
    return f"{t['person'] or t['scope']}:{t['line']}"


def tasks_at(scan, refs):
    keys = {(r["file"], r["line"]) for r in refs}
    return [t for t in scan["tasks"] if (t["file"], t["line"]) in keys]


def work_prompt(vault, name, text, file=None, line=None, lead="Work on this action"):
    """What a page hands a new Claude Code session for one item: the ask, the vault by name
    and folder, the file and line the item sits on, and its own words."""
    at = f" at {vault}" if vault else ""
    where = f", {file}" + (f" line {line}" if line else "") if file else ""
    return f"{lead} in the {name} vault{at}{where}: {text}"


def task_row(t, names, vault, name):
    """One task as the page reads it. A wait on someone else carries its own fields and no
    date; a time is read off the line only where the line is dated."""
    clock = TIME_RE.search(t["text"]) if t["effective_date"] else None
    wait = t.get("waiting_on")
    headline = cut(t["text"])
    return {"id": task_id(t), "file": t["file"], "line": t["line"],
            "entity_key": f"{t['bucket']}:{t['scope']}", "where": task_label(t),
            "prompt": work_prompt(vault, name, headline, t["file"], t["line"],
                                  "Chase or drop this wait" if wait else "Work on this action"),
            "headline": headline, "due": None if wait else t["effective_date"],
            "time": f"{int(clock.group(1)):02d}:{clock.group(2)}" if clock else None,
            "priority": t["priority"], "recurring": t["recurring"],
            "waiting": wait and {"person": wait["person"], "what": wait["what"],
                                 "since": wait["since"]},
            "person_name": names.get(t.get("owed_to"))}


def flag_drill(scan, flag):
    """(task ids, file rows) a flag object opens on, read from the scan flag its `kind`
    names; a raised flag with nothing behind it opens on nothing."""
    kind, raised = flag.get("kind"), scan["flags"]
    if not raised.get(kind):
        raise JudgmentError(f"flag {kind} is one the scan did not raise")
    if kind in ("over_threshold", "stale_files"):
        if not any(r["file"] == flag.get("file") for r in raised[kind]):
            raise JudgmentError(f"flag {kind} names {flag.get('file')}, which the scan "
                                f"did not flag")
        return [task_id(t) for t in scan["tasks"] if t["file"] == flag["file"]], []
    if kind in ("falsely_overdue", "stale_recurrence", "undated_majority", "waiting_too_long"):
        if kind == "undated_majority":
            return [task_id(t) for t in scan["tasks"] if t["lane"] == "undated"], []
        return [task_id(t) for t in tasks_at(scan, raised[kind])], []
    if kind == "deep_clean_asked":
        return [task_id(t) for t in tasks_at(scan, raised[kind]["items"])], []
    if kind in ("misplaced", "over_grown_briefs", "stray_checkboxes"):
        rows = sum(raised[kind].values(), []) if kind == "misplaced" else raised[kind]
        if not rows:
            raise JudgmentError(f"flag {kind} is one the scan did not raise")
        unit = "lines" if kind == "over_grown_briefs" else "open"
        return [], [{"label": r["file"], "meta": f"{r[unit]} {unit}"} for r in rows]
    if kind == "silent_sources":
        row = next((r for r in raised[kind] if r["source"] == flag.get("source")), None)
        if not row:
            raise JudgmentError(f"flag {kind} names {flag.get('source')}, which the scan "
                                f"did not flag")
        return [], [{"label": row["ledger"], "meta": f"newest {row['newest'] or 'unread'} · "
                                                     f"expected {row['cadence']}"}]
    if kind == "nothing_open":
        return [], [{"label": r["path"], "meta": "since " + r["touched"] if r["touched"]
                     else "no actions.md"} for r in raised[kind]]
    if kind == "unticked":
        return [], [{"label": f"{r['file']}:{r['line']}", "meta": f"✅ {r['done']}"}
                    for r in raised[kind]]
    return [], []


def flag_rows(scan, items):
    out = []
    for f in items or []:
        if isinstance(f, str):
            out.append({"rich": rich(f), "tasks": [], "rows": []})
        else:
            tasks, rows = flag_drill(scan, f)
            out.append({"rich": rich(f.get("text")), "tasks": tasks, "rows": rows})
    return out


def next_action(scan, judgment, mechanical, name):
    if mechanical:
        picks = mechanical_now(scan)
        if not picks:
            return {"rich": "Nothing is overdue or due this week.", "text": "", "where": None,
                    "prompt": None, "note": None}
        t = find_task(scan, picks[0], "now")
        return {"rich": cut(t["text"]), "text": cut(t["text"]),
                "where": task_label(t),
                "prompt": work_prompt(scan["vault"], name, cut(t["text"]), t["file"], t["line"]),
                "note": "Picked by the brief's own sort; the next "
                        "/para-daily-brief run chooses with judgment."}
    na = judgment.get("next_action")
    if not na or not na.get("text"):
        raise JudgmentError("next_action.text is required")
    where = task_label(find_task(scan, na, "next_action")) if na.get("file") else None
    return {"rich": rich(na["text"]), "text": plain(na["text"]), "where": where,
            "prompt": work_prompt(scan["vault"], name, plain(na["text"]), na.get("file"),
                                  na.get("line")),
            "note": None}


def agenda(judgment):
    out = []
    for s in judgment.get("agenda") or []:
        events = [{"when": e.get("when", ""),
                   "rich": rich(e.get("title", "")) + (f" · {rich(e['sub'])}" if e.get("sub") else "")}
                  for e in s.get("events") or []]
        if events:
            out.append({"label": s.get("label", ""), "events": events})
    return out


def ideas(scan):
    return [{"name": i["name"], "stage": plain(i["stage"]) or None, "dormant": i["dormant"],
             "touched": i["touched"], "since": i.get("since"), "revisit": plain(i.get("revisit")),
             "actions": [f"{a['file']}:{a['line']}" for a in i.get("actions") or []]}
            for i in scan["ideas"]]


def triage(scan):
    """Each item with its sender and subject; sign-in material is counted, never named
    (para-shared/connectors.md)."""
    previews, rows, codes = scan.get("triage_preview") or {}, [], 0
    for name in scan["triage"]:
        p = previews.get(name) or {}
        if p.get("auth"):
            codes += 1
            continue
        rows.append({"name": re.sub(r"[.]md$", "", name), "from": p.get("from"),
                     "subject": p.get("subject")})
    return rows, codes


LEVEL_WORDS = {"ok": "healthy", "watch": "watch", "care": "needs care", "unknown": "not judged"}
# Each signal of the health card: its label, what it measures, why it matters.
HEALTH_SIGNALS = (
    ("last_edit", "Last edit", "When any action file last changed.",
     "A vault nobody edits stops being the truth, and the work moves back to mail and memory."),
    ("triage", "Triage", "Files and folders in triage/ and how long the oldest has waited.",
     "Triage is the inbox: an old item is a decision nobody made."),
    ("auto_triage", "Auto-triage", "The last unattended triage run, and whether a proposal waits.",
     "It files the easy items, so a person decides only the rest."),
    ("deep_clean", "Deep clean", "When a /para-deep-clean pass last ran.",
     "It catches what a daily brief cannot: stale briefs, dangling links, overgrown files."),
    ("template", "Template", "Template revisions the vault has not had.",
     "Fixes and new rules reach a vault only through an upgrade."),
    ("waits", "Waits", "Waiting on lines older than two weeks.",
     "A wait nobody chases is a promise quietly dropped."),
    ("skills", "Skills review", "Your own skills not reviewed against the model running now.",
     "A stronger model needs fewer instructions, so an older skill may carry text that can go."),
)


def signal_value(key, s):
    """One signal's figures in a few words."""
    if key == "last_edit":
        return "unknown" if s["days"] is None else "today" if not s["days"] else f"{s['days']}d ago"
    if key == "triage":
        return "empty" if not s["items"] else \
            f"{s['items']} item{'s' * (s['items'] > 1)}, oldest {s['oldest_days']}d"
    if key == "auto_triage":
        run = s["run"] and f"{s['run'][6:8]}-{s['run'][4:6]}-{s['run'][:4]}"
        return (f"last run {run}" if run else "off") + (", proposal waiting" if s["proposal_waiting"] else "")
    if key == "deep_clean":
        return "no run recorded" if not s["last"] else f"{s['days']}d ago"
    if key == "template":
        return "not judged: no para-os clone" if s["behind"] is None else \
            "current" if not s["behind"] else f"{s['behind']} revision{'s' * (s['behind'] > 1)} behind"
    if key == "waits":
        return str(s["count"])
    missing, other = len(s["not_recorded"]), len(s["other_model"])
    parts = [f"{missing} of {s['skills']} not recorded"] if missing else []
    parts += [f"{other} reviewed with another model"] if other else []
    return ", ".join(parts) or ("none of your own" if not s["skills"] else "all reviewed")


def health_card(scan):
    """The scan's health block as the page shows it, or None where the scan has none."""
    h = scan.get("health")
    if not h:
        return None
    return {"level": h["level"], "word": LEVEL_WORDS[h["level"]],
            "rows": [{"key": key, "label": label, "level": h["signals"][key]["level"],
                      "value": signal_value(key, h["signals"][key]), "what": what, "why": why,
                      "fix": plain(h["signals"][key]["fix"])}
                     for key, label, what, why in HEALTH_SIGNALS]}


def page_data(scan, judgment, mechanical, local, name=None):
    """What the page's script is handed. `name` is the vault's, where a caller holding its
    registry entry already knows it; else it is looked up."""
    names = {p["person"]: p["name"] for p in scan.get("people") or []}
    tri, codes = triage(scan)
    items = [dict(i, contact_name=names.get(i["contact"]) or i["contact_text"] or None,
                  last_touch_note=cut(plain(i["last_touch_note"]), TOUCH_END_RE),
                  next_step=cut(plain(i["next_step"]), None))
             for i in scan.get("pipeline_items") or []]
    name = name or display_name(scan["vault"])
    return {"vault": scan["vault"], "name": name, "today": scan["today"],
            "local": local, "chase_days": WAITING_FLAG_DAYS,
            "generated_by": "from the scan alone" if mechanical else "by /para-daily-brief",
            "next_action": next_action(scan, judgment, mechanical, name),
            "tasks": [task_row(t, names, scan["vault"], name) for t in scan["tasks"]],
            "entities": [dict(r, key=f"{r['bucket']}:{r['label']}") for r in scan["entities"]],
            "flags": flag_rows(scan, judgment.get("flags")),
            "agenda": [] if mechanical else agenda(judgment),
            "agenda_note": None if mechanical or not judgment.get("agenda_note")
            else rich(judgment["agenda_note"]),
            "ideas": ideas(scan), "triage": tri, "triage_codes": codes,
            "people": scan.get("people") or [], "pipeline": scan.get("lifecycles") or [],
            "pipeline_items": items, "health": health_card(scan)}


# ------------------------------------------------------------- without a judgment file

NOW_CAP = 5
NOW_LANES = ("overdue", "today", "this_week")


def mechanical_now(scan):
    """Step 5's ranking without the model: overdue and due-today items first, then priority
    descending, then a deadline before a plan date and a one-off before a recurring item,
    then date ascending, and no Vision tiebreak. A recurring item overdue or due today is in
    those lanes already."""
    keys = {(e["file"], e["line"]) for lane in NOW_LANES for e in scan["lanes"].get(lane, [])}
    picks = sorted((t for t in scan["tasks"] if (t["file"], t["line"]) in keys), key=now_key)
    return [{"file": t["file"], "line": t["line"]} for t in picks[:NOW_CAP]]


def now_key(t):
    return (0 if t["days"] <= 0 else 1, -PRIORITY_RANK.get(t["priority"] or "", 0),
            0 if t["due"] else 1, 1 if t["recurring"] else 0, t["days"], t["file"], t["line"])


def file_label(scan, rel):
    """The `<scope>` a flag names a file by: the entity, or the person for a contact file."""
    bucket, scope = scope_of(scan["vault"], Path(scan["vault"]) / rel)
    return Path(rel).stem if scope == "network" else scope


def mechanical_flags(scan):
    """Every flag the scan fired, worded as references/signals.md words it, each as a flag
    object that opens on what it reports."""
    raised, out = scan["flags"], []
    for r in raised.get("over_threshold") or []:
        out.append({"text": f"**{file_label(scan, r['file'])}: {r['open']} open**, over the cap "
                            f"of {OPEN_ITEM_CAP} - close or demote before adding. "
                            f"`/para-deep-clean` grooms",
                    "kind": "over_threshold", "file": r["file"]})
    for r in raised.get("stale_files") or []:
        out.append({"text": f"**{file_label(scan, r['file'])}: {r['open']} open, untouched since "
                            f"{r['touched']}** ({r['days']}d)",
                    "kind": "stale_files", "file": r["file"]})
    late = raised.get("falsely_overdue") or []
    if late:
        worst = late[0]
        out.append({"text": f"**{len(late)} overdue by more than 30 days** - worst: "
                            f"{file_label(scan, worst['file'])}:{worst['line']}, {worst['days']}d. "
                            f"Was the deadline real? `/para-deep-clean` asks",
                    "kind": "falsely_overdue"})
    behind = raised.get("stale_recurrence") or []
    if behind:
        worst = behind[0]
        out.append({"text": f"**{len(behind)} recurring behind** - worst: "
                            f"{file_label(scan, worst['file'])}:{worst['line']} 🔁 {worst['cadence']}, "
                            f"📅 {worst['date']}, {worst['periods_behind']} periods behind",
                    "kind": "stale_recurrence"})
    um = raised.get("undated_majority")
    if um:
        out.append({"text": f"**{um['undated']} of {um['open']} open items are undated** - the "
                            f"backlog is bigger than the brief can date. `/para-deep-clean` grooms",
                    "kind": "undated_majority"})
    idle = raised.get("nothing_open") or []
    if idle:
        out.append({"text": f"**{idle[0]['label']}: nothing open**"
                            + (f", and {len(idle) - 1} more" if len(idle) > 1 else ""),
                    "kind": "nothing_open"})
    mis = raised.get("misplaced") or {}
    fired = [(bucket, rows) for bucket, rows in mis.items() if rows]
    parts = [f"{sum(r['open'] for r in rows)} under {bucket}/ (worst: {rows[0]['file']}, "
             f"{rows[0]['open']})" for bucket, rows in fired]
    if parts:
        why = {"archive": "archive hygiene requires zero", "resources": "`resources/` never "
               "holds one", "areas/network": "this vault's contact cards hold none"}
        out.append({"text": f"**Open checkboxes {' and '.join(parts)}** - "
                            + ", and ".join(why.get(b, f"the work of `{b}/` is tracked elsewhere")
                                            for b, _ in fired),
                    "kind": "misplaced"})
    late = raised.get("waiting_too_long") or []
    if late:
        w = late[0]
        out.append({"text": f"**{w['what'] or 'what was owed'} from {w['person']}: {w['days']} days**"
                            + (f", and {len(late) - 1} more" if len(late) > 1 else "")
                            + " - chase or drop?",
                    "kind": "waiting_too_long"})
    unticked = raised.get("unticked") or []
    if unticked:
        u, n = unticked[0], len(unticked)
        out.append({"text": f"**{n} done item{'s' if n > 1 else ''} with "
                            f"{'their' if n > 1 else 'its'} box open** ({u['file']}:{u['line']}"
                            + (f", and {n - 1} more" if n > 1 else "") + ") - tick the box",
                    "kind": "unticked"})
    stray = raised.get("stray_checkboxes") or []
    if stray:
        out.append({"text": f"**{sum(r['open'] for r in stray)} open checkboxes outside the action "
                            f"files** (worst: {stray[0]['file']}, {stray[0]['open']}) - no brief "
                            f"counts them: move them to `actions.md`, or mark the file frozen",
                    "kind": "stray_checkboxes"})
    briefs = raised.get("over_grown_briefs") or []
    if briefs:
        out.append({"text": f"**{briefs[0]['file']}: {briefs[0]['lines']} lines** - content "
                            f"grooming via `/para-deep-clean`"
                            + (f", and {len(briefs) - 1} more" if len(briefs) > 1 else ""),
                    "kind": "over_grown_briefs"})
    due = raised.get("deep_clean_due")
    if due:
        out.append(f"**Last `/para-deep-clean` {due['last']}** ({due['days']} days ago)"
                   if due["last"] else "**No `/para-deep-clean` recorded**")
    asked = raised.get("deep_clean_asked")
    if asked:
        a = asked["items"][0]
        out.append({"text": f"**A deep clean ran on {asked['last']}, and "
                            f"{file_label(scan, a['file'])}:{a['line']} still asks for one** - "
                            f"done, or still wanted?",
                    "kind": "deep_clean_asked"})
    for r in raised.get("silent_sources") or []:
        out.append({"text": f"**{r['source']}: ledger unreadable** - its silence is unknown"
                    if r.get("error") else
                    f"**{r['source']}: nothing since {r['newest']}** ({r['days']} days, expected "
                    f"{r['cadence']}) - check its sign-in and routing",
                    "kind": "silent_sources", "source": r["source"]})
    return out




# --------------------------------------------------------------------------- the page

def brief(scan, judgment=None, local=False, built=None):
    """The page's title and data: from the model's judgment file, or, with none, from the scan
    alone. `built` is the time its header gives, now when none is passed."""
    if scan.get("scope") != "vault":
        raise JudgmentError("the dashboard is a vault-wide page; an entity scope has none")
    mechanical = judgment is None
    if mechanical:
        judgment = {"flags": mechanical_flags(scan)}
    data = dict(page_data(scan, judgment, mechanical, local), built=built or build_time())
    return f"{data['name']} Dashboard", data


def build_time():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_local(out, scan, judgment=None):
    """The local page at `out`; returns its title. Its marker goes last, so a page that reloads
    on it always finds the new one whole."""
    title, data = brief(scan, judgment, local=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(fill_page(TEMPLATE, title, data, logo=page_logo(scan["vault"])), encoding="utf-8")
    out.with_suffix(".built.js").write_text(f'window.PARAOS_BUILT = "{data["built"]}";\n',
                                            encoding="utf-8")
    return title


def write_claude(out, scan, judgment=None, embed=False):
    """The page for claude.ai at `out`; returns its title and what its printed line adds."""
    title, data = brief(scan, judgment)
    logo = page_logo(scan["vault"])
    out.parent.mkdir(parents=True, exist_ok=True)
    if embed:
        out.write_text(fill_page(TEMPLATE, title, data, logo=logo), encoding="utf-8")
        if cached(scan["vault"], PAGE).get("shell"):
            store(scan["vault"], PAGE, shell=None)  # so that a later live run publishes its page again
        return title, {}
    here = local_page(scan["vault"], PAGE)
    text = fill_page(TEMPLATE, title, None, {"data": home_path(here), "follows": here.is_file(),
                                             "name": data["name"]}, logo)
    out.write_text(text, encoding="utf-8")
    return title, live_page(scan["vault"], PAGE, out, text, data, data["built"])


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the daily-brief dashboard page.")
    ap.add_argument("--scan", help="brief_scan.py output")
    ap.add_argument("--judgment", help="the model's judgment file")
    ap.add_argument("--mechanical", action="store_true",
                    help="render from the scan alone, with no judgment file")
    ap.add_argument("--out", help="where to write a page for claude.ai (never inside the vault)")
    ap.add_argument("--embed", action="store_true",
                    help="a claude.ai page with its data in it, where no tool writes its database")
    ap.add_argument("--publish", choices=PUBLISH, help="where this vault's dashboard goes")
    ap.add_argument("--vault", help="vault root, with --publish")
    args = ap.parse_args(argv)
    utf8_stdout()

    if args.publish:
        if not args.vault:
            ap.error("--publish needs --vault")
        path = store(args.vault, PAGE, publish=args.publish)
        print(json.dumps({"publish": args.publish, "cache": path.as_posix()}))
        return 0
    if args.mechanical and args.judgment:
        ap.error("--mechanical renders without a judgment file; drop one or the other")
    if not (args.scan and (args.judgment or args.mechanical)):
        ap.error("render needs --scan and either --judgment or --mechanical")

    scan = json.loads(Path(args.scan).read_text(encoding="utf-8"))
    judgment = None if args.mechanical else \
        json.loads(Path(args.judgment).read_text(encoding="utf-8"))
    publish = publish_choice(scan["vault"], PAGE)
    if publish == "local":
        out = local_page(scan["vault"], PAGE)
    elif args.out:
        out = Path(args.out).resolve()
    else:
        ap.error("this vault publishes to claude.ai: name the page with --out")
    if out.is_relative_to(Path(scan["vault"]).resolve()):
        print("render_dashboard: --out is inside the vault; write it to a scratch folder",
              file=sys.stderr)
        return 2
    try:
        title, live = (write_local(out, scan, judgment), {}) if publish == "local" else \
            write_claude(out, scan, judgment, args.embed)
    except JudgmentError as wrong:
        print(f"render_dashboard: {wrong}", file=sys.stderr)
        return 2
    print(json.dumps({"out": out.as_posix(), "page": PAGE, "publish": publish, "title": title,
                      "description": DESCRIPTION, "url": remembered_url(scan["vault"], PAGE), **live},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
