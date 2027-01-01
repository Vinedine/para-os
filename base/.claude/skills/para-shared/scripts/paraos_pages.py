#!/usr/bin/env python3
"""Where a skill's page goes, for every skill that ends on one (para-shared/pages.md).

    py -3 paraos_pages.py publish claude|local --page <name> --vault <path>
    py -3 paraos_pages.py remember <url> --page <name> --title <title> [--shell <shell>] [--producer <name>] --vault <path>
    py -3 paraos_pages.py retire --page <name> --replaced-by <name>
    py -3 paraos_pages.py run --skill <skill> --scan <scan.json> --out-dir <folder> --vault <path>
    py -3 paraos_pages.py refresh --page <name> [--out-dir <folder>] --vault <path>
    py -3 paraos_pages.py match <title> [<listed title> ...]
    py -3 paraos_pages.py logo <picture> --vault <path>

A page has a name: a skill's own page is named for the skill (`daily-brief`), a page the vault
declares for its script's stem (`vendor-board`). One index, `$PARAOS_HOME/cache/pages.json`,
lists each page once per vault: `key` (the vault's path, lowercased; a page of no vault passes
the para-os home as its vault), `page`, `url` and `title` (the artifact it was last published
under, null before), `producer`, and once recorded `publish`, `shell` (the fingerprint of the
live page last published, as its script printed it) and `replaced_by`. `publish` is
where the page goes, `claude` (the default, a claude.ai artifact) or `local` (the file
`$PARAOS_HOME/cache/<page>/<vault folder>.html`, which never leaves the machine). `producer` is
the skill a kit page belongs to (`KIT_PAGES`), the vault's key for a page its `## Pages` table
declares, else the `--producer` a `remember` names, else null. `retire` sets `replaced_by`, the
page that supersedes it, on every entry of `--page`, prints them, and exits 1 when there is
none; nothing clears it. Deleting the index only sends the next publish back to the title match
in pages.md, and to the default.

Where the index is missing, it is read from every `$PARAOS_HOME/cache/<page>/dashboards.json`,
the per-page store, keyed by vault path, that older copies of this script keep, and the first
write saves it. Reading never writes, and those files are left as they are.

`run` reads the `## Pages` table of the vault's CLAUDE.md, one row per page: the skill it
belongs to (`para-pipeline`, `/para-pipeline`) and its script, a path from the vault root, in
the first two columns or the ones headed Skill and Script. For each row naming `--skill` it
runs `<script> --vault <root> --scan <scan> --out <page>`, `<page>` being the local page for
a `local` choice, else `<out-dir>/<page name>.html`. The script writes the whole page there,
data embedded, and prints one JSON line holding `title` and `description`. `run` prints one
JSON document: `pages`, one entry per row with its `page`, `script`, `out`, `publish`,
`title`, `description`, the remembered `url`, and `error`, null or why the row has no page: a
missing script, an `out` inside the vault, a non-zero exit, or a last line that is not that
JSON.

`refresh` rebuilds one declared page without its skill: it reruns the declaring skill's
`scripts/*_scan.py --vault <root>`, keeps the output beside the page, and runs the page's row
as `run` does, printing that one entry. `--out-dir` defaults to `$PARAOS_HOME/cache/<page>/`.
A page no row builds, a skill with no single scan, or a scan that fails is its `error`.

`match` finds the artifact a publish with no `url` updates: the first listed title that is
`<title>` once both are lowercased, `-` and `_` read as spaces, runs of whitespace collapsed,
and a `vault` just before `dashboard` dropped. It prints `{"match": <that title>}`, null when
no listed title is the same page.

`logo` makes a picture the logo the kit's pages show, and their installed app's icon: the one
file `logo.<ending>` in the vault's `resources/brand/`, or in `brand/` of the para-os home for
the page of no vault. An svg, png, jpg or webp, told by its content, of at most LOGO_MAX bytes;
one it replaces stays beside it as `logo-old.<ending>`, numbered from the second. It prints
`logo`, the file written, `kept`, the names of what it replaced, and `error`, why the picture was
refused, which changes nothing and exits 1. `page_logo` reads it, one put there by hand too.

A live page (pages.md) is imported, not run from here: `fill_page` puts its data, or the files
it follows, into a template beside `live-page.js`, the code every live page shares, and
`live_page` writes its database document and returns what its printed line adds.
"""

import argparse
import base64
import gzip
import hashlib
import html
import json
import re
import subprocess
import sys
from itertools import count
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paraos_vault import (  # noqa: E402
    CELL_MARKS_RE, HEADING_RE, is_separator_row, leaves_vault, live_lines, paraos_home_dir, read_json, read_lines,
    table_cells, utf8_stdout,
)

SKILLS_DIR = Path(__file__).resolve().parents[2]
PUBLISH = ("claude", "local")
KIT_PAGES = {"daily-brief": "para-daily-brief", "command-center": "para-command-center"}
PAGES_HEADING = "pages"
RUN_TIMEOUT = 300
LIVE_SCRIPT = Path(__file__).with_name("live-page.js")
LOGO_TYPES = {"svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
LOGO_FILE_RE = re.compile(r"logo\.(svg|png|jpe?g|webp)", re.I)
# an svg by its root element, past what may stand before it: a web page holds svgs too
SVG_RE = re.compile(rb"(?:\xef\xbb\xbf)?\s*(?:(?:<\?[^>]*>|<!--(?:(?!-->).)*-->"
                    rb"|<!DOCTYPE\s+svg[^>\[]*(?:\[[^\]]*\]\s*)?>)\s*)*<svg[\s/>]", re.I | re.S)
LOGO_MAX = 512 * 1024  # the page carries it whole
# only the owner and editors write the data, and reading a file needs the desktop app's full access
CAPABILITIES = {"db": {"rules": [{"path": "", "write": "admin"}]}, "desktop": {}}


# ------------------------------------------------------- where a page goes, remembered

def index_file(paraos_home=None):
    return paraos_home_dir(paraos_home) / "cache" / "pages.json"


def page_dir(page, paraos_home=None):
    return paraos_home_dir(paraos_home) / "cache" / page


def local_page(vault, page, paraos_home=None):
    return page_dir(page, paraos_home) / f"{Path(vault).name}.html"


def vault_key(vault):
    return Path(vault).resolve().as_posix().lower()


def producer_of(vault, page):
    if page in KIT_PAGES:
        return KIT_PAGES[page]
    if any(Path(row["script"]).stem == page for row in declared_pages(vault)):
        return vault_key(vault)
    return None


def _entry(key, page, producer, old):
    entry = {"key": key, "page": page, "url": old.get("url"), "title": old.get("title"),
             "producer": producer}
    if old.get("publish") in PUBLISH:
        entry["publish"] = old["publish"]
    return entry


def _write(entries, paraos_home=None):
    path = index_file(paraos_home)
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = sorted(entries, key=lambda e: (e["key"], e["page"]))
    path.write_text(json.dumps(entries, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _migrate(paraos_home=None):
    entries = []
    for old_file in sorted((paraos_home_dir(paraos_home) / "cache").glob("*/dashboards.json")):
        page = old_file.parent.name
        old = read_json(old_file)
        for key, fields in (old.items() if isinstance(old, dict) else ()):
            if isinstance(fields, dict):
                entries.append(_entry(key, page, producer_of(key, page), fields))
    return entries


def load_index(paraos_home=None):
    path = index_file(paraos_home)
    if not path.exists():
        return _migrate(paraos_home)
    data = read_json(path)
    return [e for e in data if isinstance(e, dict) and e.get("key") and e.get("page")
            ] if isinstance(data, list) else []


def _find(entries, key, page):
    return next((e for e in entries if e["key"] == key and e["page"] == page), None)


def cached(vault, page, paraos_home=None):
    return _find(load_index(paraos_home), vault_key(vault), page) or {}


def remembered_url(vault, page, paraos_home=None):
    return cached(vault, page, paraos_home).get("url")


def publish_choice(vault, page, paraos_home=None):
    """`claude` unless the operator chose `local` for this page in this vault."""
    return "local" if cached(vault, page, paraos_home).get("publish") == "local" else "claude"


def store(vault, page, paraos_home=None, producer=None, **fields):
    key = vault_key(vault)
    entries = load_index(paraos_home)
    entry = _find(entries, key, page)
    if entry is None:
        entry = _entry(key, page, None, {})
        entries.append(entry)
    entry.update(fields)
    entry["producer"] = producer or entry.get("producer") or producer_of(vault, page)
    return _write(entries, paraos_home)


def remember(vault, page, url, title, paraos_home=None, producer=None, shell=None):
    more = {"shell": shell} if shell else {}
    return store(vault, page, paraos_home, producer, url=url, title=title, **more)


def retire(page, replaced_by, paraos_home=None):
    entries = load_index(paraos_home)
    retired = [e for e in entries if e["page"] == page]
    for entry in retired:
        entry["replaced_by"] = replaced_by
    if retired:
        _write(entries, paraos_home)
    return retired


# --------------------------------------------------------------------- a page's logo

def brand_dir(vault, paraos_home=None):
    home = vault_key(vault) == vault_key(paraos_home_dir(paraos_home))
    return Path(vault) / ("brand" if home else "resources/brand")


def logo_files(folder):
    return [p for p in sorted(folder.iterdir()) if LOGO_FILE_RE.fullmatch(p.name) and p.is_file()
            ] if folder.is_dir() else []


def logo_kind(raw):
    """The LOGO_TYPES key of a picture, by its content. Raises ValueError with why a page cannot
    show it."""
    kind = ("png" if raw.startswith(b"\x89PNG\r\n\x1a\n") else "jpg" if raw.startswith(b"\xff\xd8\xff")
            else "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
            else "svg" if SVG_RE.match(raw) else None)
    if not kind:
        raise ValueError("it is no svg, png, jpg or webp picture")
    if len(raw) > LOGO_MAX:
        raise ValueError(f"it is {len(raw) // 1024} KB, and a logo is at most {LOGO_MAX // 1024} KB")
    return kind


def page_logo(vault, paraos_home=None):
    """The logo as a data: URI, or None. One that cannot be shown is named on stderr."""
    for path in logo_files(brand_dir(vault, paraos_home)):
        try:
            raw = path.read_bytes()
            kind = logo_kind(raw)
        except (OSError, ValueError) as wrong:
            print(f"paraos_pages: {path.as_posix()} is not shown: {wrong}", file=sys.stderr)
            continue
        return f"data:{LOGO_TYPES[kind]};base64,{base64.b64encode(raw).decode('ascii')}"
    return None


def save_logo(vault, picture, paraos_home=None):
    """The logo written, and the names under which what it replaced is kept."""
    raw = Path(picture).read_bytes()
    folder = brand_dir(vault, paraos_home)
    if folder.parent.name == "resources" and not Path(vault).is_dir():
        raise ValueError(f"there is no vault at {vault}")
    path = folder / f"logo.{logo_kind(raw)}"
    folder.mkdir(parents=True, exist_ok=True)
    kept = []
    for old in logo_files(folder):
        if old.read_bytes() != raw:
            names = (f"logo-old{f'-{n}' if n > 1 else ''}{old.suffix.lower()}" for n in count(1))
            kept.append(next(name for name in names if not (folder / name).exists()))
            old.rename(folder / kept[-1])
    path.write_bytes(raw)
    for twin in logo_files(folder):   # the same picture under another ending
        if not twin.samefile(path):
            twin.unlink()
    return path.resolve(), kept


# ----------------------------------------------------------------------- a live page

def home_path(path):
    """`path` from `~/` where it is under the home folder, so a page names no user folder."""
    path = Path(path).resolve()
    try:
        return "~/" + path.relative_to(Path.home().resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def fill_page(template, title, data, live=None, logo=None):
    """The page with `data` in it, or with none and the `live` files its installed app follows.
    The data goes in last, so nothing it holds is taken for a mark."""
    text = Path(template).read_text(encoding="utf-8").replace("__PARAOS_TITLE__", html.escape(title))
    text = text.replace("__PARAOS_LIVE_SCRIPT__", LIVE_SCRIPT.read_text(encoding="utf-8").rstrip())
    for mark, value in (("__PARAOS_LOGO__", logo), ("__PARAOS_LIVE__", live), ("__PARAOS_DATA__", data)):
        blob = json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")  # no tag closes the block
        text = text.replace(mark, blob)
    return text


def live_page(vault, page, out, text, data, built, paraos_home=None):
    """Write the database document of the live page `text` beside `out`, and return the fields
    pages.md publishes it with."""
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    packed = base64.b64encode(gzip.compress(raw, 9, mtime=0)).decode("ascii")
    document = out.with_name(f"{out.stem}.data.json")
    document.write_text(json.dumps({"built": built, "gz": packed}), encoding="utf-8")
    shell = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    last = cached(vault, page, paraos_home)
    return {"data": document.as_posix(), "capabilities": CAPABILITIES, "shell": shell,
            "publish_page": not last.get("url") or last.get("shell") != shell}


# ------------------------------------------------------------ an existing page, by title

def title_key(title):
    words = re.sub(r"[-_\s]+", " ", title.lower()).split()
    return " ".join(w for i, w in enumerate(words)
                    if not (w == "vault" and words[i + 1:i + 2] == ["dashboard"]))


def match(title, listed):
    key = title_key(title)
    return next((t for t in listed if title_key(t) == key), None)


# ------------------------------------------------------------- pages a vault declares

def _skill_name(cell):
    return CELL_MARKS_RE.sub("", cell).strip().lstrip("/").strip()


def declared_pages(vault):
    """The rows of the `## Pages` table in the vault's CLAUDE.md: `line`, `skill`, `script`.
    A table inside a fenced block is a sample and is skipped, as `live_lines` skips it."""
    path = Path(vault) / "CLAUDE.md"
    if not path.is_file():
        return []
    rows, inside, cols = [], False, None
    for lineno, text in live_lines(read_lines(path)):
        heading = HEADING_RE.match(text)
        if heading and len(heading.group(1)) == 2:
            inside, cols = heading.group(2).strip().lower() == PAGES_HEADING, None
            continue
        if not inside or not text.lstrip().startswith("|"):
            continue
        cells = table_cells(text)
        if cols is None:
            names = [CELL_MARKS_RE.sub("", c).strip().lower() for c in cells]
            cols = (names.index("skill") if "skill" in names else 0,
                    names.index("script") if "script" in names else 1)
            continue
        if is_separator_row(cells) or len(cells) <= max(cols):
            continue
        script = CELL_MARKS_RE.sub("", cells[cols[1]]).strip()
        if script:
            rows.append({"line": lineno, "skill": _skill_name(cells[cols[0]]), "script": script})
    return rows


def _page_json(stdout):
    """The script's last non-empty line, read as its {title, description}, else None."""
    lines = [line for line in (stdout or "").splitlines() if line.strip()]
    try:
        out = json.loads(lines[-1]) if lines else None
    except ValueError:
        return None
    return out if isinstance(out, dict) and out.get("title") else None


def run_page(vault, row, scan, out_dir, paraos_home=None):
    vault = Path(vault).resolve()
    script = vault / row["script"]
    page = script.stem
    publish = publish_choice(vault, page, paraos_home)
    out = (local_page(vault, page, paraos_home) if publish == "local"
           else Path(out_dir).resolve() / f"{page}.html")
    entry = {"page": page, "script": row["script"], "out": out.as_posix(), "publish": publish,
             "title": None, "description": None, "url": remembered_url(vault, page, paraos_home),
             "error": None}
    if leaves_vault(row["script"]) or not script.is_file():
        entry["error"] = f"no script at {row['script']}"
        return entry
    if out.is_relative_to(vault):
        entry["error"] = "the page would be written inside the vault"
        return entry
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run([sys.executable, str(script), "--vault", str(vault),
                               "--scan", str(Path(scan).resolve()), "--out", str(out)],
                              cwd=vault, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=RUN_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as failed:
        entry["error"] = f"the script did not run: {failed}"
        return entry
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()[-1:] or [f"exit {done.returncode}"]
        entry["error"] = f"the script failed: {tail[0]}"
        return entry
    printed = _page_json(done.stdout)
    if printed is None or not out.is_file():
        entry["error"] = "the script printed no {title, description} line or wrote no page"
        return entry
    entry.update(title=printed["title"], description=printed.get("description"))
    return entry


def run(vault, skill, scan, out_dir, paraos_home=None):
    wanted = _skill_name(skill)
    return [run_page(vault, row, scan, out_dir, paraos_home)
            for row in declared_pages(vault) if row["skill"] == wanted]


def refresh(vault, page, out_dir=None, paraos_home=None, skills_dir=SKILLS_DIR):
    vault = Path(vault).resolve()
    row = next((r for r in declared_pages(vault) if Path(r["script"]).stem == page), None)
    if row is None:
        return {"page": page, "error": f"no row under ## Pages builds {page}"}
    scans = sorted((Path(skills_dir) / row["skill"] / "scripts").glob("*_scan.py"))
    if len(scans) != 1:
        return {"page": page, "error": f"no single scan for {row['skill']}"}
    try:
        done = subprocess.run([sys.executable, str(scans[0]), "--vault", str(vault)],
                              cwd=vault, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=RUN_TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as failed:
        return {"page": page, "error": f"the scan did not run: {failed}"}
    if done.returncode != 0:
        tail = (done.stderr or "").strip().splitlines()[-1:] or [f"exit {done.returncode}"]
        return {"page": page, "error": f"the scan failed: {tail[0]}"}
    out_dir = Path(out_dir) if out_dir else page_dir(page, paraos_home)
    out_dir.mkdir(parents=True, exist_ok=True)
    scan = out_dir / f"{page}.scan.json"
    scan.write_text(done.stdout, encoding="utf-8")
    return run_page(vault, row, scan, out_dir, paraos_home)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Where a skill's page goes.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("publish", help="record where a page goes for this vault")
    p.add_argument("choice", choices=PUBLISH)
    p.add_argument("--page", required=True)
    p.add_argument("--vault", required=True)
    r = sub.add_parser("remember", help="record the artifact a page was published to")
    r.add_argument("url")
    r.add_argument("--page", required=True)
    r.add_argument("--title", required=True)
    r.add_argument("--shell", help="a live page's fingerprint, as its script printed it")
    r.add_argument("--producer", help="default: the kit skill or the declaring vault")
    r.add_argument("--vault", required=True)
    t = sub.add_parser("retire", help="mark a page superseded by another")
    t.add_argument("--page", required=True)
    t.add_argument("--replaced-by", required=True)
    g = sub.add_parser("run", help="build the pages a vault declares for a skill")
    g.add_argument("--skill", required=True)
    g.add_argument("--scan", required=True, help="the skill's own scan output")
    g.add_argument("--out-dir", required=True, help="a scratch folder outside the vault")
    g.add_argument("--vault", required=True)
    f = sub.add_parser("refresh", help="rebuild one declared page from a fresh scan")
    f.add_argument("--page", required=True)
    f.add_argument("--out-dir", help="default: the page's cache folder")
    f.add_argument("--vault", required=True)
    m = sub.add_parser("match", help="the listed artifact title a page republishes to")
    m.add_argument("title")
    m.add_argument("listed", nargs="*")
    o = sub.add_parser("logo", help="make a picture the logo a vault's pages show")
    o.add_argument("picture")
    o.add_argument("--vault", required=True, help="the vault, or the para-os home")
    args = ap.parse_args(argv)
    utf8_stdout()

    if args.cmd == "publish":
        path = store(args.vault, args.page, publish=args.choice)
        print(json.dumps({"publish": args.choice, "cache": path.as_posix()}))
    elif args.cmd == "remember":
        path = remember(args.vault, args.page, args.url, args.title, producer=args.producer,
                        shell=args.shell)
        print(json.dumps({"remembered": args.url, "cache": path.as_posix()}))
    elif args.cmd == "retire":
        retired = retire(args.page, args.replaced_by)
        print(json.dumps({"retired": retired, "cache": index_file().as_posix(),
                          "error": None if retired else f"no page {args.page} in the index"},
                         ensure_ascii=False))
        return 0 if retired else 1
    elif args.cmd == "logo":
        out = {"logo": None, "kept": [], "error": None}
        try:
            path, out["kept"] = save_logo(args.vault, args.picture)
            out["logo"] = path.as_posix()
        except (OSError, ValueError) as wrong:
            out["error"] = str(wrong)
        print(json.dumps(out, ensure_ascii=False))
        return 1 if out["error"] else 0
    elif args.cmd == "match":
        print(json.dumps({"match": match(args.title, args.listed)}, ensure_ascii=False))
    elif args.cmd == "refresh":
        print(json.dumps(refresh(args.vault, args.page, args.out_dir), ensure_ascii=False))
    else:
        print(json.dumps({"pages": run(args.vault, args.skill, args.scan, args.out_dir)},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
