#!/usr/bin/env python3
"""The arithmetic of /para-security: reads the security profile a vault keeps beside its IT
page and counts it. Standard library only.

    python3 security_scan.py scan   --vault <root> [--today YYYY-MM-DD]
    python3 security_scan.py create --vault <root> [--today YYYY-MM-DD]
    python3 security_scan.py judge  --vault <root> --rows <file.json>
    python3 security_scan.py count  --vault <root> [--today YYYY-MM-DD]

The profile is a Current Profile in the sense of the NIST Cybersecurity Framework (CSF) 2.0:
one row per outcome (Subcategory) of the CSF Core, with how far the business achieves it. The
Core ships beside this script as `csf_core.json`, its outcome text NIST's; the file's `note`
says where its punctuation differs.

`create` writes `areas/it/security.md` in the shape the module's `security-profile.md` rule
gives, every outcome at "not known" and in the target, and never over a page that exists
(exit 4). `scan` prints one JSON document and writes nothing.

A row is `| **<ID>** <outcome> | <status> | <evidence> | <target> |`:

  status   met, partly, not met or not known. What nobody has seen is "not known".
  target   `yes`, or `no: <reason>` for an outcome the business does not aim for. An outcome
           out of the target is left out of every count.

What the scan counts, per Function and in total:

  evidenced          met, plus half of each partly, over the outcomes in the target. A
                     percentage rounds a half up.
  if_not_known_met   the same with every "not known" counted as met: the ceiling the unseen
                     can reach.

NIST publishes no scoring method for the CSF, so both figures are this kit's count over
NIST's outcomes, and the page says so.

`problems` names each row to settle: an outcome of the Core the page lacks, an ID the Core does
not have, an ID twice, a status outside the four, a judged status with no evidence, a target
that is neither, a row with the wrong number of cells, none of which is counted (an ID twice
counts once); and an outcome reworded or a target of "no" with no reason, which still is.

`history.row` is the line for the page's History table, `previous` the table's last row of an
earlier day and `change_points` the change against it. `replaces_last` says the table's last
row is of the same day and is replaced, not followed.

`judge` writes the rows a JSON file names and no other line of the page, each line keeping
the ending it had:

    {"GV.OC-01": {"status": "partly", "evidence": "what shows it, and where", "target": "yes"}}

A key left out keeps the row's cell, and the outcome text is written from the Core. One row
that the scan would then name as a problem refuses the whole file, each reason on stderr: an ID
the Core lacks or the page does not hold once, a key that is no cell, a status outside the
four, a judged status with no evidence (neither asked of a row out of the target, as the scan
counts neither), evidence on more than one line, a target that is neither `yes` nor
`no: <reason>`. A `|` in a cell is escaped. It prints `{"judged": <rows written>}`.

`count` scans and, where `problems` is empty, writes what the scan counted: the rows of the
Score table, `history.row` after the History table's last row or in its place, and today's
date on the dated line. A table is found by the cells of its header, however they are spaced.
It prints the scan either way, and writes nothing where a problem is left or one of the two
tables is not on the page.

Exit 0 with the document, 2 on a bad call or a folder that is no vault, 3 where `scan` or
`create` finds no IT page or `judge` and `count` no profile, 4 where `create` finds the page,
5 where `judge` or `count` refuses.
"""
import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

PAGE = "areas/it/security.md"
CORE_FILE = Path(__file__).resolve().parent / "csf_core.json"
STATUSES = ("met", "partly", "not met", "not known")
KEYS = ("status", "evidence", "target")
ROW = re.compile(r"^\|\s*\*\*([A-Z]{2}\.[A-Z]{2}-\d{2})\*\*")
CELL_SPLIT = re.compile(r"(?<!\\)\|")
DATED_LINE = re.compile(r"^_Last checked: (\d{4}-\d{2}-\d{2})\._\s*$", re.M)
HISTORY_ROW = re.compile(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|\s*(?:(\d+)%|-)")
HISTORY_HEAD = ("| Date | Evidenced | If not known proves met | Met | Partly | Not met | "
                "Not known | Out of target |")
SCORE_HEAD = "| Function | In target | Evidenced | If not known proves met |"
RULE = re.compile(r"^\|[-:| ]+\|\s*$")
TARGET = re.compile(r"^(?:yes|no:[^\S\r\n]*\S[^\r\n]*)$", re.I)


def load_core():
    return json.loads(CORE_FILE.read_text(encoding="utf-8"))


def outcomes(core):
    """(function id, outcome id, outcome text) for every Subcategory, in the Core's order."""
    return [(f["id"], s["id"], s["outcome"])
            for f in core["functions"] for c in f["categories"] for s in c["subcategories"]]


def number(x):
    """A count that may end in a half, without a trailing `.0`."""
    return str(int(x)) if float(x).is_integer() else f"{x:.1f}"


def percent(part, whole):
    return int(100 * part / whole + 0.5) if whole else None


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def put(page, text):
    with open(page, "w", encoding="utf-8", newline="\n") as f:    # Path.write_text has no
        f.write(text)                                              # newline before 3.10


def take(page):
    """The page's lines as they stand, a CRLF line keeping its carriage return."""
    with open(page, encoding="utf-8", newline="") as f:
        return f.read().split("\n")


def cr(line):
    return "\r" if line.endswith("\r") else ""


def cells(line):
    return [c.strip() for c in CELL_SPLIT.split(line.strip())[1:-1]]


def page_text(core, today):
    """The page `create` writes: every outcome of the Core, not known and in the target."""
    out = [
        "# Security profile",
        "",
        f"_Last checked: {today}._",
        "",
        f"How the business measures against the {core['standard']}, outcome by outcome: "
        "a self-assessment from the [IT page](brief.md) and what its people told and showed, "
        "not an audit and not a certification. What it calls for: [actions.md](actions.md).",
        "",
        "## Scope",
        "",
        "- not known",
        "",
        "## Score",
        "",
        SCORE_HEAD,
        "|---|---|---|---|",
        "",
        "### History",
        "",
        HISTORY_HEAD,
        "|---|---|---|---|---|---|---|---|",
        "",
        "## Current profile",
    ]
    for f in core["functions"]:
        out += ["", f"### {f['name']} ({f['id']})", "", f"_{f['outcome']}._"]
        for c in f["categories"]:
            out += ["", f"#### {c['name']} ({c['id']})", "", f"_{c['outcome']}._", "",
                    "| Outcome | Status | Evidence | Target |", "|---|---|---|---|"]
            out += [f"| **{s['id']}** {s['outcome']} | not known | | yes |"
                    for s in c["subcategories"]]
    return "\n".join(out) + "\n"


def read_rows(text):
    """Each profile row as a dict, and the rows that are not four cells wide."""
    rows, malformed = [], []
    for n, line in enumerate(text.split("\n"), 1):
        m = ROW.match(line)
        if not m:
            continue
        row = cells(line)
        if len(row) != 4:
            malformed.append({"kind": "malformed_row", "id": m.group(1), "line": n})
            continue
        outcome = squash(row[0][len(m.group(1)) + 4:])
        target, _, reason = row[3].partition(":")
        rows.append({"id": m.group(1), "line": n, "outcome": outcome,
                     "status": squash(row[1]).lower(), "evidence": row[2],
                     "target": target.strip().lower(), "reason": reason.strip()})
    return rows, malformed


def tally(rows):
    """The counts of one group of trusted rows."""
    by = {s: [r["id"] for r in rows if r["target"] == "yes" and r["status"] == s]
          for s in STATUSES}
    out_of_target = [r["id"] for r in rows if r["target"] == "no"]
    in_target = sum(len(v) for v in by.values())
    evidenced = len(by["met"]) + 0.5 * len(by["partly"])
    ceiling = evidenced + len(by["not known"])
    return {
        "in_target": in_target,
        "met": len(by["met"]),
        "partly": by["partly"],
        "not_met": by["not met"],
        "not_known": by["not known"],
        "out_of_target": out_of_target,
        "evidenced": number(evidenced),
        "evidenced_pct": percent(evidenced, in_target),
        "if_not_known_met": number(ceiling),
        "if_not_known_met_pct": percent(ceiling, in_target),
    }


def history(text, total, today):
    """The row this run adds to the History table, and how it compares with the last one."""
    start = text.find("### History")
    block = text[start:text.find("\n## ", start)] if start >= 0 else ""
    rows = [{"date": m.group(1), "evidenced_pct": m.group(2) and int(m.group(2))}
            for m in map(HISTORY_ROW.match, block.split("\n")) if m]
    replaces_last = bool(rows) and rows[-1]["date"] == today
    earlier = rows[:-1] if replaces_last else rows
    previous = earlier[-1] if earlier else None
    pct = total["evidenced_pct"]
    comparable = previous and pct is not None and previous["evidenced_pct"] is not None
    row = (f"| {today} | {'-' if pct is None else f'{pct}%'} ({total['evidenced']} of "
           f"{total['in_target']}) | "
           f"{'-' if total['if_not_known_met_pct'] is None else str(total['if_not_known_met_pct']) + '%'} | "
           f"{total['met']} | {len(total['partly'])} | {len(total['not_met'])} | "
           f"{len(total['not_known'])} | {len(total['out_of_target'])} |")
    return {"row": row, "previous": previous, "replaces_last": replaces_last,
            "change_points": pct - previous["evidenced_pct"] if comparable else None}


def scan(vault, today):
    core = load_core()
    page = vault / PAGE
    doc = {"standard": core["standard"], "exists": page.is_file()}
    if not doc["exists"]:
        return doc
    text = page.read_text(encoding="utf-8")
    m = DATED_LINE.search(text)
    doc["last_checked"] = m.group(1) if m else None

    rows, problems = read_rows(text)
    known = {oid: (fid, outcome) for fid, oid, outcome in outcomes(core)}
    seen, trusted = set(), []
    for r in rows:
        flag = lambda kind: problems.append({"kind": kind, "id": r["id"], "line": r["line"]})
        if r["id"] not in known:
            flag("unknown_id")
            continue
        if r["id"] in seen:
            flag("duplicate_id")
            continue
        seen.add(r["id"])
        if r["outcome"] != known[r["id"]][1]:
            flag("outcome_reworded")
        if r["target"] not in ("yes", "no"):
            flag("bad_target")
            continue
        if r["target"] == "no":
            if not r["reason"]:
                flag("target_no_without_reason")
            trusted.append(r)
            continue
        if r["status"] not in STATUSES:
            flag("bad_status")
            continue
        if r["status"] != "not known" and not r["evidence"]:
            flag("no_evidence")
            continue
        trusted.append(r)
    problems += [{"kind": "missing_outcome", "id": oid, "line": None}
                 for oid in known if oid not in seen]
    doc["problems"] = sorted(problems, key=lambda p: (p["line"] is None, p["line"] or 0, p["id"]))

    doc["functions"] = []
    for f in core["functions"]:
        mine = [r for r in trusted if known[r["id"]][0] == f["id"]]
        doc["functions"].append({"id": f["id"], "name": f["name"], **tally(mine)})
    doc["total"] = tally(trusted)
    doc["history"] = history(text, doc["total"], today)
    return doc


def create(vault, today):
    page = vault / PAGE
    if page.exists():
        print(f"{PAGE} exists: nothing written", file=sys.stderr)
        return 4
    put(page, page_text(load_core(), today))
    print(json.dumps({"created": PAGE, "outcomes": len(outcomes(load_core()))}))
    return 0


def judge(vault, rows_file):
    page = vault / PAGE
    try:
        wanted = json.loads(Path(rows_file).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"--rows {rows_file}: {e}", file=sys.stderr)
        return 2
    if not isinstance(wanted, dict) or not all(isinstance(v, dict) for v in wanted.values()):
        print(f"--rows {rows_file}: not an object of rows keyed by outcome ID", file=sys.stderr)
        return 2
    lines = take(page)
    known = {oid: outcome for _, oid, outcome in outcomes(load_core())}
    at = {}
    for n, line in enumerate(lines):
        m = ROW.match(line)
        if m:
            at.setdefault(m.group(1), []).append(n)
    refused = []
    for oid, new in wanted.items():
        if oid not in known:
            refused.append(f"{oid}: not an outcome of the Core")
            continue
        if len(at.get(oid, [])) != 1:
            refused.append(f"{oid}: on the page {len(at.get(oid, []))} times, not once")
            continue
        n = at[oid][0]
        old = cells(lines[n])
        row = {**(dict(zip(KEYS, old[1:])) if len(old) == 4 else {}), **new}
        if set(row) - set(KEYS):
            refused.append(f"{oid}: {', '.join(sorted(set(row) - set(KEYS)))} is not a cell of a row")
            continue
        if len(row) < 3:
            refused.append(f"{oid}: its row is not four cells wide, so give all three cells")
            continue
        if not all(isinstance(v, str) for v in row.values()):
            refused.append(f"{oid}: a cell that is not text")
            continue
        row = {k: v.strip() for k, v in row.items()}
        status = squash(row["status"]).lower()
        if not TARGET.match(row["target"]):
            refused.append(f"{oid}: target {row['target']!r} is neither yes nor no: <reason>")
        if row["target"].lower() == "yes" or not TARGET.match(row["target"]):
            if status not in STATUSES:
                refused.append(f"{oid}: status {row['status']!r} is not one of {', '.join(STATUSES)}")
            elif status != "not known" and not row["evidence"]:
                refused.append(f"{oid}: {status} with no evidence")
        if re.search(r"[\r\n]", row["evidence"]):
            refused.append(f"{oid}: evidence on more than one line")
        status, evidence, target = (CELL_SPLIT.sub(r"\\|", v)
                                    for v in (status, row["evidence"], row["target"]))
        lines[n] = (f"| **{oid}** {known[oid]} | {status} |{evidence and ' ' + evidence} | {target} |"
                    + cr(lines[n]))
    if refused:
        print("\n".join(refused), file=sys.stderr)
        return 5
    put(page, "\n".join(lines))
    print(json.dumps({"judged": len(wanted)}))
    return 0


def table_rows(lines, head):
    """(first, past the last) line of the rows under a table's header and rule, or None."""
    first = next((n for n, line in enumerate(lines, 1) if cells(line) == cells(head)), None)
    if first is None:
        return None
    if first < len(lines) and RULE.match(lines[first]):
        first += 1
    last = first
    while last < len(lines) and lines[last].startswith("|"):
        last += 1
    return first, last


def score_rows(doc):
    def row(name, t):
        pct = lambda x: "-" if x is None else f"{x}%"
        return (f"| {name} | {t['in_target']} | {pct(t['evidenced_pct'])} ({t['evidenced']} of "
                f"{t['in_target']}) | {pct(t['if_not_known_met_pct'])} |")
    return [row(f"{f['name']} ({f['id']})", f) for f in doc["functions"]] + \
        [row("**All**", doc["total"])]


def count(vault, today):
    doc = scan(vault, today)
    lines = take(vault / PAGE)
    refused = "rows to settle first, as problems names them" if doc["problems"] else None
    for name, head in (("History", HISTORY_HEAD), ("Score", SCORE_HEAD)):    # the lower one first
        span = table_rows(lines, head)
        if span is None:
            refused = refused or f"the {name} table is not on the page"
            continue
        first, last = span
        end = cr(lines[first - 1])
        if name == "Score":
            lines[first:last] = [row + end for row in score_rows(doc)]
        else:
            keep = last - 1 if doc["history"]["replaces_last"] and last > first else last
            lines[keep:last] = [doc["history"]["row"] + end]
    print(json.dumps(doc, indent=1))
    if refused:
        print(f"{PAGE}: {refused}, nothing written", file=sys.stderr)
        return 5
    dated = next((n for n, line in enumerate(lines) if DATED_LINE.match(line)), None)
    if dated is not None:
        lines[dated] = f"_Last checked: {today}._{cr(lines[dated])}"
    put(vault / PAGE, "\n".join(lines))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Count a vault's security profile.")
    ap.add_argument("command", choices=("scan", "create", "judge", "count"))
    ap.add_argument("--vault", required=True)
    ap.add_argument("--today")
    ap.add_argument("--rows")
    args = ap.parse_args(argv)
    vault = Path(args.vault).expanduser()
    if not (vault / "CLAUDE.md").is_file():
        print(f"{vault} holds no CLAUDE.md: not a vault root", file=sys.stderr)
        return 2
    try:
        today = date.fromisoformat(args.today).isoformat() if args.today else date.today().isoformat()
    except ValueError:
        print(f"--today {args.today}: not a date as YYYY-MM-DD", file=sys.stderr)
        return 2
    if args.command in ("scan", "create") and not (vault / "areas" / "it" / "brief.md").is_file():
        print("no IT page (areas/it/brief.md) to judge the profile from: "
              "/para-upgrade --add it sets it up", file=sys.stderr)
        return 3
    if args.command == "create":
        return create(vault, today)
    if args.command in ("judge", "count") and not (vault / PAGE).is_file():
        print(f"no {PAGE} in this vault: `create` comes first", file=sys.stderr)
        return 3
    if args.command == "judge":
        if not args.rows:
            print("judge needs --rows <file.json>", file=sys.stderr)
            return 2
        return judge(vault, args.rows)
    if args.command == "count":
        return count(vault, today)
    print(json.dumps(scan(vault, today), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
