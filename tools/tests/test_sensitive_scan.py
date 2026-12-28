#!/usr/bin/env python3
"""Tests for sensitive_scan.py, the credential and card-number check of /para-deep-clean.

    python3 test_sensitive_scan.py
    py -3 test_sensitive_scan.py

Standard library only. Every fake secret is built at run time from pieces, so no
token-shaped string is ever written in this file: a secret scanner reading the repo finds
nothing to report, and a failure here cannot be a real key leaking.
"""

import base64
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "base" / ".claude" / "skills" / "para-deep-clean" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import clean_scan  # noqa: E402
import sensitive_scan  # noqa: E402
from sensitive_scan import find, luhn, online_only, parse_declared, scan_lines, walk  # noqa: E402

PEM = "-----BEGIN " + "RSA PRIVATE" + " KEY-----"
TOKENS = {
    "anthropic": "sk-" + "ant-" + "api03-" + "Ab1_-" * 16,
    "openai": "sk-" + ("aB3dE" * 10)[:48],
    "openai_proj": "sk-" + "proj-" + "aB3-_" * 12,
    "github": "gh" + "p_" + "A1" * 18,
    "github_pat": "github" + "_pat_" + "Ab1" * 25,
    "aws": "AK" + "IA" + "IOSFODNN7EXAMPLE",
    "google": "AI" + "za" + "Sy" + "A" * 33,
    "slack": "xox" + "b-" + "1234567890-1234567890123-" + "AbCdEfGh" * 3,
    "jwt": "ey" + "J" + "hbGciOiJIUzI1NiJ9" + "." + "ey" + "J" + "zdWIiOiIxMjM0NTY3ODkwIn0"
           + "." + "dBjftJeZ4CVPmB92K27uhbUJU1p1r",
}
VISA = "".join(["4111", "1111", "1111", "1111"])
AMEX = "".join(["3782", "822463", "10005"])


def kinds(*lines, declared=()):
    return [(n, k) for n, k in scan_lines(list(lines), declared)]


def write(root, rel, data):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


class Tokens(unittest.TestCase):

    def test_each_issuer_format_is_found_with_its_issuer(self):
        issuer_of = {"openai_proj": "openai", "github_pat": "github"}
        for name, token in TOKENS.items():
            found = kinds(f"the key is {token} ok")
            self.assertEqual(found, [(1, "access_token:" + issuer_of.get(name, name))], name)

    def test_a_private_key_block_is_found_on_its_first_line(self):
        self.assertEqual(kinds("# Notes", PEM, "MIIEvQIBADANBg"), [(2, "private_key")])
        self.assertEqual(kinds("-----BEGIN " + "PRIVATE" + " KEY-----"), [(1, "private_key")])

    def test_a_token_in_a_url_or_a_table_cell_is_found(self):
        self.assertEqual(len(kinds(f"| CI | {TOKENS['github']} |")), 1)
        self.assertEqual(len(kinds(f"see https://example.org/x?k={TOKENS['google']}&v=1")), 1)

    def test_a_hyphenated_slug_is_not_an_openai_key(self):
        for line in (
            "https://example.org/blog/risk-questions-before-you-choose-a-supplier",
            "[post](https://example.org/ask-risk-questions-before-you-choose-it)",
            "see sk-learn-the-basics-of-risk-management-for-small-teams today",
            "a task-questions-before-you-choose-this-option slug",
            "sk-" + "a" * 48,                      # one case only: not a random key
            "sk-" + "ant-" + "short",
        ):
            self.assertEqual(kinds(line), [], line)

    def test_a_prefix_inside_a_longer_word_or_run_is_not_a_token(self):
        t = TOKENS["openai"]
        self.assertEqual(kinds("x" + t), [])
        self.assertEqual(kinds("my-" + t), [])
        self.assertEqual(kinds(t + "ZZ"), [])
        self.assertEqual(kinds(TOKENS["aws"] + "Q"), [])
        self.assertEqual(kinds("Q" + TOKENS["aws"]), [])

    def test_a_jwt_needs_all_three_segments(self):
        self.assertEqual(kinds("ey" + "J" + "hbGciOiJIUzI1NiJ9.only-two"), [])


class BasicAuth(unittest.TestCase):

    def test_a_login_header_is_found(self):
        login = base64.b64encode(b"svc-deploy:Zq81xLp0").decode()
        for line in (f"Authorization: Basic {login}", f'  -H "Authorization: Basic {login}"',
                     f'"Authorization": "Basic {login}",', f"| Authorization | Basic {login} |",
                     f"**Authorization:** Basic {login}"):
            self.assertEqual(kinds(line), [(1, "basic_auth")], line)

    def test_what_is_no_login_is_not(self):
        word = base64.b64encode(b"no colon in here").decode()
        for line in ("Authorization: Basic <base64>", "Authorization: Basic authentication",
                     f"Authorization: Basic {word}", "Basic understanding of the process"):
            self.assertEqual(kinds(line), [], line)


class Assignments(unittest.TestCase):

    def flagged(self, line):
        return [k for _, k in kinds(line)] == ["secret_assignment"]

    def test_prose_and_markup_forms(self):
        for line in (
            "password: hunter2",
            "Password = Winter2024!",
            "**Password:** hunter2",
            "- Wifi password: kettle4Sale",
            "`api_key`: Zq81xLp0",
            "OPENAI_API_KEY=Zq81xLp0Mn",
            "Admin PIN: 4821",
            "client_secret: Zq81xLp0",
            "access token: Zq81xLp0Mn",
            "| Notes | the login password: hunter2 | x |",
        ):
            self.assertTrue(self.flagged(line), line)

    def test_letters_alone_are_a_password_in_prose_only(self):
        self.assertTrue(self.flagged("password: sunshine"))
        self.assertTrue(self.flagged("token: Zq81xLp0"))
        for line in ('"password": "Wachtwoord",', "token: refresh", "secret: hunter",
                     "password = os.environ.get", "password = request.form['x']",
                     "token = get_token(request)", '"password": "Mot-de-passe",', 'password: "reset"'):
            self.assertEqual(kinds(line), [], line)
        self.assertTrue(self.flagged('"password": "Zq81xLp0",'))

    def test_a_plain_word_followed_by_more_words_is_prose(self):
        for line in ("2. email + password: posted to the login page as its form does.",
                     '- **Bank, "Reset your password"**: contains a live reset link with a token.'):
            self.assertEqual(kinds(line), [], line)
        self.assertTrue(self.flagged("- Password: `wachtwoord`"))
        self.assertTrue(self.flagged("password: hunter2 for the router"))

    def test_a_table_row_holding_label_then_value(self):
        self.assertTrue(self.flagged("| Password | hunter2 |"))
        self.assertTrue(self.flagged("| **API key** | Zq81xLp0 |"))
        self.assertTrue(self.flagged("| Router admin password | hunter2 | 2nd |"))

    def test_a_column_of_passwords(self):
        found = kinds("| Service | Login | Password |", "|---|---|---|",
                      "| Router | admin | hunter2 |", "| NAS | root | Zq81xLp0 |", "", "| a | b | c |")
        self.assertEqual(found, [(3, "secret_assignment"), (4, "secret_assignment")])

    def test_every_keyword_on_a_line_is_tried(self):
        self.assertEqual(kinds("Login: admin, password: kept in the manager, PIN: 4821"),
                         [(1, "secret_assignment")])

    def test_a_pair_in_a_header_row_is_found(self):
        self.assertEqual(kinds("| Password | Zq81xLp0 |", "|---|---|", "| User | admin |"),
                         [(1, "secret_assignment")])

    def test_a_variable_is_no_value_but_a_value_opening_on_its_sign_is(self):
        for line in ("password: $PASSWORD", "password: ${DB_PASS}", "password: %DB_PASS%",
                     "password: $env:DB_PASS", "token: @secrets.token"):
            self.assertEqual(kinds(line), [], line)
        for line in ("password: $ummer2024!", "password: @Zq81xLp0!", "password: %Zq81xLp0"):
            self.assertEqual(kinds(line), [(1, "secret_assignment")], line)

    def test_the_path_to_a_credential_file_is_no_value(self):
        for line in ("Secret: ~/keys/mail.json", "token: C:/keys/ci.txt",
                     "Secret: ../keys/ci.txt", "api key: /etc/app/key.json"):
            self.assertEqual(kinds(line), [], line)
        for line in ("password: Zq81/xLp0", "token: /Zq81xLp0aB3", "token: /9j/4AAQSkZJRgABAQ"):
            self.assertEqual(kinds(line), [(1, "secret_assignment")], line)

    def test_a_header_row_is_not_a_value(self):
        self.assertEqual(kinds("| Password | Notes |", "|---|---|", "| in the manager | x |"), [])
        self.assertEqual(kinds("| Item | Token |", "|---|---|", "| CI | in the vault |"), [])

    def test_placeholders_and_descriptions_are_skipped(self):
        for line in (
            "password: in the password manager",
            "password: see 1Password",
            "Password: {{password}}",
            "password: <your password>",
            "password: <...>",
            "password: ...",
            "password: \u2026",
            "password: ****",
            "password: xxxxxxxx",
            "password: \u2022\u2022\u2022\u2022\u2022\u2022",
            "api key: YOUR_API_KEY",
            "token: ${TOKEN}",
            "token: $API_TOKEN",
            "token: expired",
            "password: required",
            "PIN: n/a",
            "password:",
            "password: TBD",
            "password: 123",
            "password: [stored in the vault](x.md)",
            "token: https://example.org/docs",
            "| Password | in the manager |",
            "| Password | {{x}} |",
            "| Password | **** |",
            "The password policy: twelve characters",
            "Reset your password at the portal",
            "passwords: kept in the manager",
            "if password == other_value:",
        ):
            self.assertEqual(kinds(line), [], line)


class SourceCode(unittest.TestCase):

    def test_an_identifier_is_no_value_in_a_source_file_but_a_literal_is(self):
        for line in ('data={"email": email, "password": password,',
                     '{ grant_type: "refresh_token", client_id: clientId, refresh_token: refreshToken }',
                     "refresh_token: refreshTok, access_token: access"):
            self.assertEqual(scan_lines([line], source=True), [], line)
        self.assertEqual(scan_lines(['password = "Zq81xLp0"'], source=True),
                         [(1, "secret_assignment")])

    def test_an_unquoted_value_is_no_literal_in_a_source_file(self):
        for line in ("api_key = cfg.key2", "password = password1", "page_token = 1234"):
            self.assertEqual(scan_lines([line], source=True), [], line)
        self.assertEqual(scan_lines(['password="Zq81xLp0"'], source=True),
                         [(1, "secret_assignment")])

    def test_the_suffix_decides_in_a_walk(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        write(tmp.name, "a.py", 'x = {"token": "Zq81xLp0", "password": password}\n')
        write(tmp.name, "b.md", "password: Zq81xLp0\n")
        self.assertEqual([(f["file"], f["line"]) for f in find(tmp.name)], [("a.py", 1), ("b.md", 1)])
        write(tmp.name, "c.js", "refresh_token: refreshToken,\n")
        self.assertEqual(len(find(tmp.name)), 2)

    def test_a_file_over_the_size_cap_is_skipped(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        write(tmp.name, "big.txt", "password: Zq81xLp0\n" + "x" * sensitive_scan.MAX_BYTES)
        write(tmp.name, "ok.txt", "password: Zq81xLp0\n")
        self.assertEqual([f["file"] for f in find(tmp.name)], ["ok.txt"])
        write(tmp.name, "big.bin", b"\0" + b"x" * sensitive_scan.MAX_BYTES)
        self.assertEqual(walk(tmp.name)["unread"], ["big.txt"])

    def test_a_file_a_sync_service_keeps_online_only_is_not_read(self):
        self.assertTrue(online_only(types.SimpleNamespace(st_file_attributes=0x400000)))
        self.assertTrue(online_only(types.SimpleNamespace(st_flags=0x40000000)))
        self.assertFalse(online_only(os.stat(__file__)))


class Cards(unittest.TestCase):

    def test_a_valid_number_in_each_layout(self):
        self.assertEqual(kinds(f"card {VISA} exp"), [(1, "card_number")])
        self.assertEqual(kinds("card " + " ".join(VISA[i:i + 4] for i in range(0, 16, 4))),
                         [(1, "card_number")])
        self.assertEqual(kinds("card " + "-".join(VISA[i:i + 4] for i in range(0, 16, 4))),
                         [(1, "card_number")])
        self.assertEqual(kinds(f"amex {AMEX[:4]} {AMEX[4:10]} {AMEX[10:]}"), [(1, "card_number")])
        self.assertEqual(kinds(f"| Card | {VISA} |"), [(1, "card_number")])

    def test_an_issuer_range_decides(self):
        mc = "".join(["5555", "5555", "5555", "4444"])
        disc = "".join(["6011", "1111", "1111", "1117"])
        for n in (mc, disc):
            self.assertTrue(luhn(n), n)
            self.assertEqual(kinds(f"c {n}"), [(1, "card_number")], n)

    def test_a_failing_checksum_is_skipped(self):
        bad = VISA[:-1] + "2"
        self.assertFalse(luhn(bad))
        self.assertEqual(kinds(f"c {bad}"), [])

    def test_a_passing_checksum_outside_every_issuer_range_is_skipped(self):
        n = "1234567890123452"
        self.assertTrue(luhn(n))
        self.assertEqual(kinds(f"order {n}"), [])

    def test_a_run_embedded_in_a_longer_one_is_skipped(self):
        self.assertEqual(kinds(f"id {VISA}0"), [])
        self.assertEqual(kinds(f"id 9{VISA}"), [])
        self.assertEqual(kinds(f"id {VISA}{VISA}"), [])
        spaced = " ".join(VISA[i:i + 4] for i in range(0, 16, 4))
        self.assertEqual(kinds(f"id {spaced} 2026 0415"), [])
        self.assertEqual(kinds(f"tel +32-{spaced.replace(' ', '-')}"), [])

    def test_a_13_digit_barcode_is_skipped(self):
        body = "400638133393"
        n = next(body + str(c) for c in range(10) if luhn(body + str(c)))
        self.assertEqual(kinds(f"ean {n}"), [])

    def test_an_identifier_or_a_coordinate_is_skipped(self):
        for line in (f"x {VISA[:4]}.{VISA[4:]}", f"id_{VISA}", f"A{VISA}", f"-{VISA}", f"{VISA}.5",
                     f'"id": {VISA}x'):
            self.assertEqual(kinds(line), [], line)
        self.assertEqual(kinds(f"card: {VISA}."), [(1, "card_number")])
        self.assertEqual(kinds(f'"card": "{VISA}",'), [(1, "card_number")])

    def test_other_digit_runs_are_skipped(self):
        for line in ("2026-12-06", "+32 475 12 34 56", "12345678", "ref 000000000000000",
                     "BE68 5390 0754 7034"):
            self.assertEqual(kinds(line), [], line)

    def test_luhn(self):
        self.assertTrue(luhn(VISA))
        self.assertFalse(luhn("4111111111111112"))


class Declared(unittest.TestCase):

    def test_the_kit_ships_no_pattern(self):
        self.assertEqual(kinds("national number 85.07.30-033.28 and C-000123"), [])

    def test_a_declared_pattern_reports_under_its_name(self):
        declared = parse_declared(["national_id=\\b\\d{2}\\.\\d{2}\\.\\d{2}-\\d{3}\\.\\d{2}\\b",
                                   "customer=\\bC-\\d{6}\\b"])
        found = kinds("number 85.07.30-033.28 here", "client C-000123", "nothing", declared=declared)
        self.assertEqual(found, [(1, "declared:national_id"), (2, "declared:customer")])

    def test_a_malformed_declaration_is_refused(self):
        for bad in ("noequals", "=\\d+", "name=(", "bad name!=x", "n="):
            with self.assertRaises(ValueError, msg=bad):
                parse_declared([bad])

    def test_a_blank_name_is_refused(self):
        with self.assertRaises(ValueError):
            parse_declared([" =" + r"\d{11}"])

    def test_a_pattern_matching_nothing_but_whitespace_is_refused(self):
        with self.assertRaises(ValueError):
            parse_declared(["n=x*"])


class Files(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_a_finding_names_file_line_and_kind(self):
        write(self.root, "areas/it/notes.md", f"# IT\n\nline\npassword: hunter2\nc {VISA}\n")
        write(self.root, "triage/mail.txt", f"x\n{TOKENS['github']}\n")
        self.assertEqual(find(self.root), [
            {"file": "areas/it/notes.md", "line": 4, "kind": "secret_assignment"},
            {"file": "areas/it/notes.md", "line": 5, "kind": "card_number"},
            {"file": "triage/mail.txt", "line": 2, "kind": "access_token:github"},
        ])

    def test_crlf_and_bom_do_not_move_the_line(self):
        write(self.root, "a.md", b"\xef\xbb\xbfx\r\npassword: hunter2\r\n")
        self.assertEqual([f["line"] for f in find(self.root)], [2])

    def test_one_finding_per_kind_per_line(self):
        write(self.root, "a.md", f"{TOKENS['github']} {TOKENS['github']}\n")
        self.assertEqual(len(find(self.root)), 1)

    def test_git_binary_dependency_and_skill_folders_are_skipped(self):
        secret = f"password: hunter2 {TOKENS['github']}\n"
        write(self.root, ".git/info/notes.txt", secret)
        write(self.root, "resources/scripts/node_modules/x/readme.md", secret)
        write(self.root, ".claude/skills/para-x/SKILL.md", secret)
        write(self.root, ".claude/worktrees/w/a.md", secret)
        write(self.root, "scan.png", secret.encode())
        write(self.root, "doc.pdf", secret.encode())
        write(self.root, "sources/blob.dat", b"\x00\x01\x02" + secret.encode())
        self.assertEqual(find(self.root), [])

    def test_a_text_file_without_a_markdown_suffix_is_read(self):
        write(self.root, "triage/export.json", '{"password": "hunter2"}\n')
        self.assertEqual(len(find(self.root)), 1)

    def test_a_symlink_is_not_followed(self):
        outside = write(self.root, "x.txt", "password: hunter2\n")
        vault = self.root / "vault"
        vault.mkdir()
        try:
            (vault / "link.md").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("no symlinks here")
        self.assertEqual(find(vault), [])

    def test_declared_patterns_reach_the_walk(self):
        write(self.root, "a.md", "number C-000123\n")
        found = find(self.root, parse_declared(["customer=\\bC-\\d{6}\\b"]))
        self.assertEqual(found, [{"file": "a.md", "line": 1, "kind": "declared:customer"}])


class NeverTheValue(unittest.TestCase):
    """The core safety property: nothing a scan prints holds the value or any part of it."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        write(self.root, "CLAUDE.md", "# Vault\n")
        self.secrets = {"hunter2": "password: hunter2\n", "Zq81xLp0": "api key: Zq81xLp0\n",
                        VISA: f"card {VISA}\n", "033.28": "id 85.07.30-033.28\n",
                        PEM: PEM + "\n", **{t: f"{t}\n" for t in TOKENS.values()}}
        for i, text in enumerate(self.secrets.values()):
            write(self.root, f"areas/a{i}.md", text)
        self.declared = ["nid=\\b\\d{2}\\.\\d{2}\\.\\d{2}-\\d{3}\\.\\d{2}\\b"]

    def test_findings_have_exactly_three_fields(self):
        found = find(self.root, parse_declared(self.declared))
        self.assertGreaterEqual(len(found), len(self.secrets))
        for f in found:
            self.assertEqual(set(f), {"file", "line", "kind"})
            self.assertIsInstance(f["line"], int)

    def test_no_fragment_of_a_value_is_in_the_output(self):
        # `PEM` is a header, not a value; its first words are the kind's own name, so the
        # check ignores "-----BEGIN" and tests the rest of every secret in full.
        out = json.dumps(find(self.root, parse_declared(self.declared)))
        for value in (*self.secrets, *TOKENS.values()):
            for piece in re.findall(r"[A-Za-z0-9]{5,}", value):
                if piece.lower() in ("begin", "private", "github"):
                    continue
                self.assertNotIn(piece, out, value[:4])
        self.assertNotIn(VISA[:6], out)
        self.assertNotIn("4111", out)

    def test_the_whole_scan_report_and_the_command_line_never_carry_one(self):
        report, _ = clean_scan.scan(self.root, clean_scan.date(2026, 9, 22), "1", "HEAD", None,
                                    [], clean_scan.DEFAULT_DATED_PATTERN, ["Next steps"],
                                    sensitive_patterns=parse_declared(self.declared))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            clean_scan.main(["--vault", str(self.root), "--phase", "4", "--sensitive-pattern",
                             self.declared[0]])
        blob = json.dumps(report) + out.getvalue() + err.getvalue()
        for value in (*TOKENS.values(), "hunter2", "Zq81xLp0", VISA, "85.07.30-033.28"):
            self.assertNotIn(value, blob)
        self.assertNotIn("4111", blob)
        self.assertIn("card_number", blob)


if __name__ == "__main__":
    unittest.main()
