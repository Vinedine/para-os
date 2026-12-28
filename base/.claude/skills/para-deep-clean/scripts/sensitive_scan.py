#!/usr/bin/env python3
"""Sensitive values kept in plain text in a vault, found for /para-deep-clean (Phase 1 and 4).

    clean_scan.py --vault <path> --phase 1 [--sensitive-pattern <name>=<regex>]...

A library of clean_scan.py, which prints what it finds under `sensitive` and the files it did
not read under `sensitive_unread`. It never writes.

Kinds found:
  private_key            a PEM private key block (reported on its BEGIN line)
  access_token:<issuer>  a token in the format its issuer publishes: anthropic, openai,
                         github, aws, google, slack, or a three-segment jwt
  secret_assignment      a password, secret, API key, token or PIN given a value in prose
                         (`password: x`, `api_key=x`) or in a table (`| Password | x |`, or a
                         Password column), in English wording only
  basic_auth             an `Authorization: Basic` header whose value decodes to `name:password`
  card_number            14 to 19 digits, groups separated by one space or hyphen, that pass
                         the Luhn check of ISO/IEC 7812, begin in a known issuer's range with
                         that issuer's length, and are not part of a longer digit run (a
                         13-digit number is a product barcode, no live scheme issues one)
  declared:<name>        a pattern the vault declares with `--sensitive-pattern`; the kit
                         ships none, since what is specific to a country or a business is
                         the vault's own

A finding is {file, line, kind}: never the value, any part of it, its length or a masked
form, so the report is safe to keep. A placeholder or a description in place of a value
(`{{...}}`, `<...>`, `...`, `****`, "in the password manager") is not a finding.

Not read, and listed as unread: a text file over 2 MB, and a file a sync service keeps
online only, which reading would download.

Out of scope, and not reported on: a passphrase of plain words, a password of letters alone
followed by more words on the line, a value shaped like a variable (`$NAME`, `%NAME%`,
`@name`), and in a source file anything but a quoted literal with a digit or symbol; git
history, images, PDFs and every other binary file
(a suffix list, or a NUL byte in the first 8 KB), `.git`, `node_modules`, the installed
skills, a symbolic link, and a card number followed by a further digit group it cannot be
told apart from (an expiry or a CVV written after it with a space), which is not found.
"""

import base64
import os
import re
from pathlib import Path

from paraos_vault import NOT_VAULT_CONTENT, is_separator_row, rel_posix, split_lines, table_cells, under_any

SOURCE_SUFFIXES = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".ps1", ".sh", ".bash",
                   ".rb", ".php", ".java", ".go", ".cs", ".gs", ".liquid"}
MAX_BYTES = 2_000_000
ONLINE_ONLY_ATTRIBUTES = 0x400000 | 0x1000    # Windows: recall on data access, offline
DATALESS_FLAG = 0x40000000                    # macOS: SF_DATALESS
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".ico",
    ".pdf", ".zip", ".gz", ".tgz", ".7z", ".rar", ".docx", ".xlsx", ".pptx", ".doc", ".xls",
    ".ppt", ".odt", ".ods", ".mp3", ".mp4", ".m4a", ".mov", ".wav", ".avi", ".woff", ".woff2",
    ".ttf", ".otf", ".exe", ".dll", ".sqlite", ".db", ".pyc",
}
NAME_RE = re.compile(r"[A-Za-z0-9_ -]+")

# --- credentials -------------------------------------------------------------------------

PEM_RE = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----")

_B = r"(?<![A-Za-z0-9_-])"          # no word character or hyphen before the prefix
_E = r"(?![A-Za-z0-9_-])"
_MIXED = r"(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Z])(?=[A-Za-z0-9_-]*[a-z])"
TOKEN_RES = (
    ("anthropic", re.compile(_B + r"sk-ant-[A-Za-z0-9_-]{32,}" + _E)),
    # OpenAI: 48 mixed-case alphanumerics, a project or service key, or the older marked form.
    # A hyphenated lowercase slug (`risk-questions-before-you-choose`) is none of them.
    ("openai", re.compile(_B + r"sk-(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])"
                          r"[A-Za-z0-9]{48}" + _E)),
    ("openai", re.compile(_B + r"sk-(?:proj|svcacct|admin)-" + _MIXED + r"[A-Za-z0-9_-]{40,}" + _E)),
    ("openai", re.compile(_B + r"sk-[A-Za-z0-9_-]{20,}T3BlbkFJ[A-Za-z0-9_-]{20,}" + _E)),
    ("github", re.compile(_B + r"gh[pousr]_[A-Za-z0-9]{36}" + _E)),
    ("github", re.compile(_B + r"github_pat_[A-Za-z0-9_]{50,}" + _E)),
    ("aws", re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])")),
    ("google", re.compile(_B + r"AIza[0-9A-Za-z_-]{35}" + _E)),
    ("slack", re.compile(_B + r"xox[abposr]-(?=[A-Za-z0-9-]*\d)[A-Za-z0-9-]{10,}" + _E)),
    ("jwt", re.compile(r"(?<![A-Za-z0-9_.-])eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}"
                       r"\.[A-Za-z0-9_-]{8,}" + _E)),
)

# A login header: the keyword rules below never see it, the value being encoded.
BASIC_RE = re.compile(r"authorization[\"'`*_]*[ \t]*[:=|][ \t]*[\"'`*_]*[ \t]*basic[ \t]+"
                      r"([A-Za-z0-9+/]{8,}={0,2})(?![A-Za-z0-9+/=])", re.IGNORECASE)


def basic_login(line):
    """Whether the line sends a name and a password in a Basic header."""
    for m in BASIC_RE.finditer(line):
        token = m.group(1).rstrip("=")
        try:
            text = base64.b64decode(token + "=" * (-len(token) % 4)).decode("utf-8")
        except ValueError:
            continue
        name, colon, password = text.partition(":")
        if colon and password and text.isprintable():
            return True
    return False


# --- a secret given a value -----------------------------------------------------------------

KEYWORD = (r"(?:pass(?:word|wd|code|phrase)|pwd|secret(?:[ _-]?key)?|api[ _-]?key|"
           r"(?:access|auth|bearer|refresh|api)[ _-]?token|token|pin(?:[ _-]?code)?)")
ASSIGN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<kw>" + KEYWORD + r")(?![A-Za-z0-9])[*_`\"']*[ \t]*[:=](?![=>])[*_`\"']*[ \t]*(?P<value>\S.*)$",
    re.IGNORECASE)
LABEL_CELL_RE = re.compile(r"(?:[A-Za-z0-9 _-]{0,24}?[ _-])?" + KEYWORD + r"\s*:?", re.IGNORECASE)
MARKUP = "*_`\"'"
NOT_A_VALUE = frozenset((
    "in on the a an see stored kept managed via from set reset change changed required none "
    "n/a na tbd todo unknown empty same not no yes is are to for of with by at never hidden "
    "redacted removed manager vault 1password bitwarden lastpass keepass dashlane expired "
    "rotated revoked pending needed missing optional shared ask known default protected "
    "masked private public your my our their his her any each all one unique strong long min "
    "minimum must should will can sent emailed mailed given if when until as or and".split()))
PLACEHOLDER_RE = re.compile(r"\{\{|\}\}|<|>|\.\.\.|\u2026|your|example|placeholder|changeme|"
                            r"redact|dummy|sample", re.IGNORECASE)
MASK_RE = re.compile(r"[*xX\u2022\u00b7\u25cf#._\-]+")


VARIABLE_RE = re.compile(r"\$[{(]?[A-Za-z_][\w.:]*[})]?|%\w+%|@[A-Za-z_][\w.-]*")
SYMBOL_RE = re.compile(r"[\d!@#$%^&*+=~?/\|:;.,]")      # what a bare word lacks
CODE_RE = re.compile(r"[a-z_]+(?:\.[a-z_]+)+|[a-z]+_[a-z_]+")   # os.environ.get, my_var
# Where the secret is kept: a path from a known root, or an absolute one ending in a file.
PATH_RE = re.compile(r"(?:~|\.{1,2}|[A-Za-z]:)[\\/]|/(?:[\w.-]+/)+[\w-]+\.[A-Za-z]{2,5}$")


def real_value(text, strict=False):
    """Whether the text after a label looks like a value, not a description or placeholder.
    `strict` asks for a digit or a symbol too: a bare word after `token` or `secret`, or one
    quoted as in a JSON or source file (`"password": "Wachtwoord"`), is a label or a name."""
    first, _, _ = text.strip().partition(" ")
    token = first.strip(MARKUP + ",;.)|(")
    strict = strict or first.startswith(("\"", "'"))
    if len(token) < 4 or token.lower() in NOT_A_VALUE or "[" in token or "]" in token:
        return False
    if strict and not SYMBOL_RE.search(token):
        return False
    if token.isalpha() and text.strip() != first:   # a plain word, then more words: prose
        return False
    if CODE_RE.fullmatch(token) or PATH_RE.match(token):
        return False
    if VARIABLE_RE.fullmatch(token) or token.lower().startswith(("http://", "https://")):
        return False
    return not (PLACEHOLDER_RE.search(token) or MASK_RE.fullmatch(token) or "(" in token)


def label_columns(cells):
    return [i for i, c in enumerate(cells) if LABEL_CELL_RE.fullmatch(re.sub(r"[*_`]", "", c).strip())]


def quoted(line, m):
    """Whether the value of an assignment opens with a quote."""
    after = line[m.end("kw"):]
    return after[re.search(r"[:=]", after).end():].lstrip(" \t*_`").startswith(("\"", "'"))


def assigned(line, source):
    """Whether any keyword of the line is given a value."""
    m = ASSIGN_RE.search(line)
    while m:
        strict = source or m.group("kw").lower() in ("token", "secret")
        if real_value(m.group("value"), strict) and (not source or quoted(line, m)):
            return True
        m = ASSIGN_RE.search(line, m.end("kw"))
    return False


def assignments(lines, source=False):
    """Line numbers of a secret given a value, in prose or in a table."""
    found, columns = set(), None
    for n, line in enumerate(lines, 1):
        if assigned(line, source):
            found.add(n)
        if not line.lstrip().startswith("|"):
            columns = None
            continue
        cells = table_cells(line)
        if is_separator_row(cells):
            continue
        following = lines[n] if n < len(lines) else ""
        labels = label_columns(cells)
        header = following.lstrip().startswith("|") and is_separator_row(table_cells(following))
        pair = any(i + 1 < len(cells) and real_value(cells[i + 1], header) for i in labels)
        if header:
            columns = [] if pair else labels     # a table of pairs, or a column of values below
        elif columns and any(i < len(cells) and real_value(cells[i]) for i in columns):
            found.add(n)
        if pair:
            found.add(n)
    return found


# --- payment cards -----------------------------------------------------------------------------

# A run touching a letter, an underscore, a sign or a decimal point is an identifier or a
# coordinate (a CAD file, a JSON export), not a number written down for a card.
CARD_RES = (re.compile(r"(?<![\w.+-])\d{14,19}(?!\w)(?![.,]\d)"),
            re.compile(r"(?<![\w.+-])(?<!\d[ -])\d{3,6}(?:[ -]\d{3,6}){2,4}(?!\w)(?![ -]\d)(?![.,]\d)"))
ISSUERS = (  # (leading digits, the lengths that issuer uses)
    (re.compile(r"4"), (16, 19)),   # the 13-digit Visa is retired; a product barcode is not
    (re.compile(r"5[1-5]|2(?:2[2-9]\d|[3-6]\d\d|7[01]\d|720)"), (16,)),
    (re.compile(r"3[47]"), (15,)),
    (re.compile(r"6011|64[4-9]|65"), (16, 17, 18, 19)),
    (re.compile(r"30[0-5]|3095|36|38|39"), (14, 15, 16, 17, 18, 19)),
    (re.compile(r"35(?:2[89]|[3-8]\d)"), (16, 17, 18, 19)),
    (re.compile(r"62"), (16, 17, 18, 19)),
    (re.compile(r"5018|5020|5038|5893|6304|6759|676[1-3]"), (14, 15, 16, 17, 18, 19)),
)


def luhn(digits):
    """The ISO/IEC 7812 check digit: the digits sum, every second one from the right doubled."""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        total += d
    return total % 10 == 0


def is_card(text):
    digits = re.sub(r"\D", "", text)
    return (14 <= len(digits) <= 19 and luhn(digits)
            and any(p.match(digits) and len(digits) in sizes for p, sizes in ISSUERS))


def cards(line):
    return any(is_card(m.group()) for r in CARD_RES for m in r.finditer(line))


# --- the scan ----------------------------------------------------------------------------------

def parse_declared(items):
    """[(name, compiled regex)] from `name=regex` strings; ValueError on a malformed one."""
    out = []
    for item in items:
        name, eq, pattern = item.partition("=")
        name = name.strip()
        if not eq or not NAME_RE.fullmatch(name) or not pattern:
            raise ValueError(f"a sensitive pattern is <name>=<regex>, not {item!r}")
        try:
            regex = re.compile(pattern)
        except re.error as e:
            raise ValueError(f"sensitive pattern {name!r}: {e}") from None
        if regex.search(" "):
            raise ValueError(f"sensitive pattern {name!r} matches a space")
        out.append((name, regex))
    return out


def scan_lines(lines, declared=(), source=False):
    """[(line number, kind)] for the lines of one text, in line order, one per kind per line."""
    hits = {(n, "secret_assignment") for n in assignments(lines, source)}
    for n, line in enumerate(lines, 1):
        if PEM_RE.search(line):
            hits.add((n, "private_key"))
        for issuer, regex in TOKEN_RES:
            if regex.search(line):
                hits.add((n, "access_token:" + issuer))
        if basic_login(line):
            hits.add((n, "basic_auth"))
        if cards(line):
            hits.add((n, "card_number"))
        for name, regex in declared:
            if regex.search(line):
                hits.add((n, "declared:" + name))
    return sorted(hits)


def vault_files(vault):
    for folder, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not under_any(
            rel_posix(vault, Path(folder, d)), NOT_VAULT_CONTENT))
        for name in sorted(files):
            path = Path(folder, name)
            if path.suffix.lower() not in BINARY_SUFFIXES and not path.is_symlink():
                yield path


def online_only(st):
    """Whether a sync service keeps the file's content, so that reading it would download it."""
    return bool(getattr(st, "st_file_attributes", 0) & ONLINE_ONLY_ATTRIBUTES
                or getattr(st, "st_flags", 0) & DATALESS_FLAG)


def walk(vault, declared=()):
    """{findings: [{file, line, kind}] sorted by file then line, never the value;
    unread: [file] too large or kept online only}."""
    findings, unread = [], []
    for path in vault_files(vault):
        rel = rel_posix(vault, path)
        try:
            st = path.stat()
            if online_only(st):
                unread.append(rel)
                continue
            with open(path, "rb") as f:
                data = f.read(8192)
                if b"\0" in data:
                    continue
                if st.st_size > MAX_BYTES:
                    unread.append(rel)
                    continue
                data += f.read()
        except OSError:
            continue
        lines = split_lines(data.decode("utf-8-sig", errors="replace"))
        source = path.suffix.lower() in SOURCE_SUFFIXES
        findings += [{"file": rel, "line": n, "kind": kind}
                     for n, kind in scan_lines(lines, declared, source)]
    return {"findings": sorted(findings, key=lambda f: (f["file"], f["line"], f["kind"])),
            "unread": sorted(unread)}


def find(vault, declared=()):
    return walk(vault, declared)["findings"]
