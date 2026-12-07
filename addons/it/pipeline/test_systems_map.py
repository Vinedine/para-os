#!/usr/bin/env python3
"""Tests for the it module's map script.

    python3 test_systems_map.py

No runner and no dependency beyond unittest. The digest is the contract that matters most:
/para-deep-clean computes it from the page alone, so a picture that carries any other value
reads as drawn from a table the page no longer holds.
"""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "systems-map.py"

spec = importlib.util.spec_from_file_location("systems_map", SCRIPT)
smap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smap)

PAGE = """# IT

_Last checked: 2026-12-01._

## How the systems connect

### Every data flow

| From | To | What travels | How | Source |
|---|---|---|---|---|
| Webshop | Books | Orders | Automatic: nightly | told |
| Books | Bank | Payments | By hand | told |
| Suppliers | Books | Invoices | Somehow | told |

## Systems

| System | Category | What it holds |
|---|---|---|
| **Webshop** | orders and stock | Orders |
| **Books** | accounting | The ledger |
| **Payroll** | other | Salaries |
"""

DUTCH = {"languages": {"nl": {
    "conn": ["Van", "Naar", "Wat er overgaat", "Hoe", "Bron"], "sys": ["Systeem", "Categorie"],
    "kinds": {"auto": "Automatisch", "hand": "Met de hand", "plan": "Gepland",
              "open": "Te bevestigen"},
    "title": "Hoe de systemen samenhangen"}}}


def page_in(folder, text=PAGE):
    path = Path(folder) / "areas" / "it" / "brief.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, encoding="utf-8")


class TestReading(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_each_row_is_a_line_and_how_decides_its_kind(self):
        lines, systems, date, warnings, lang, _ = smap.read_page(page_in(self.root))
        self.assertEqual([(ln.n, ln.kind, ln.detail) for ln in lines],
                         [(1, "auto", "nightly"), (2, "hand", ""), (3, "open", "Somehow")])
        self.assertEqual((date, lang), ("2026-12-01", "en"))
        self.assertIn(("Payroll", "other"), systems)
        self.assertTrue(any("row 3" in w for w in warnings))

    def test_a_system_in_no_line_goes_in_the_band_and_automatic_lines_make_a_group(self):
        lines, systems, *_ = smap.read_page(page_in(self.root))
        lay = smap.build(lines, systems)
        self.assertEqual(lay["unlinked"], ["Payroll"])
        self.assertEqual([u for u in lay["units"] if len(u) > 1], [["webshop", "books"]])

    def test_the_picture_carries_the_digest_of_the_rows_as_written(self):
        page = page_in(self.root)
        self.assertEqual(run(page, "--write").returncode, 0)
        svg = (page.parent / "systems-map.svg").read_text(encoding="utf-8")
        body = ("Webshop\tBooks\tOrders\tAutomatic: nightly\n"
                "Books\tBank\tPayments\tBy hand\n"
                "Suppliers\tBooks\tInvoices\tSomehow")
        self.assertIn("para-os data-flows: sha256:%s" % hashlib.sha256(body.encode()).hexdigest(), svg)

    def test_check_tells_a_picture_the_table_has_moved_on_from(self):
        page = page_in(self.root)
        run(page, "--write")
        self.assertEqual(run(page, "--check").returncode, 0)
        page.write_text(PAGE.replace("| Orders |", "| Orders and refunds |"), encoding="utf-8")
        self.assertEqual(run(page, "--check").returncode, 1)

    def test_check_reads_a_new_date_alone_as_no_change(self):
        page = page_in(self.root)
        run(page, "--write")
        page.write_text(PAGE.replace("2026-12-01", "2026-12-09"), encoding="utf-8")
        self.assertEqual(run(page, "--check").returncode, 0)

    def test_a_table_in_a_code_fence_is_a_sample_not_a_table(self):
        sample = ("```\n| From | To | What travels | How | Source |\n|---|---|---|---|---|\n"
                  "| A | B | C | Automatic | D |\n```\n\n")
        lines, *_ = smap.read_page(page_in(self.root, sample + PAGE))
        self.assertEqual([ln.src for ln in lines], ["Webshop", "Books", "Suppliers"])

    def test_a_dry_run_writes_nothing(self):
        page = page_in(self.root)
        self.assertIn("Dry run", run(self.root).stdout)
        self.assertFalse((page.parent / "systems-map.svg").exists())

    def test_text_in_angle_brackets_is_kept_and_only_html_tags_go(self):
        text = PAGE.replace("| Orders |", "| Orders<br>for `<shop>` & co |")
        lines, systems, date, *_ = smap.read_page(page_in(self.root, text))
        self.assertEqual(lines[0].what, "Orders for <shop> & co")
        self.assertIn("for &lt;shop&gt; &amp; co", smap.render(smap.build(lines, systems), date))
        for cell, text in (("A <!-- note --> B", "A B"), ("<p>A</p><div class='x'>B</div>", "AB"),
                           ("to <a@shop.example> or <b-tree>", "to <a@shop.example> or <b-tree>"),
                           ("see <a href='x'>the <b>list</b></a>", "see the list")):
            self.assertEqual(smap.plain(cell), text)

    def test_the_caption_follows_the_number_of_groups(self):
        lines, systems, date, *_ = smap.read_page(page_in(self.root))
        self.assertIn("1 group passes information on its own", smap.render(smap.build(lines, systems), date))
        two = PAGE.replace("| Suppliers | Books | Invoices | Somehow |", "| Suppliers | Bank | Invoices | Automatic |")
        lines, systems, date, *_ = smap.read_page(page_in(self.root, two.replace("| Webshop | Books |", "| Webshop | Payroll |")))
        self.assertIn("2 groups pass information on their own", smap.render(smap.build(lines, systems), date))

    def test_a_page_with_no_table_of_lines_stops(self):
        result = run(page_in(self.root, "# IT\n\nNothing yet.\n"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No table of data flows", result.stderr)


class TestLanguages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.saved = dict(smap.LANG)
        self.addCleanup(lambda: (smap.LANG.clear(), smap.LANG.update(self.saved)))

    def config(self, data):
        path = self.root / "it.config.json"
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
        return str(path)

    def test_a_language_the_config_names_is_read_and_drawn_in_its_own_words(self):
        smap.load_languages(self.config(DUTCH))
        dutch = ("| Van | Naar | Wat er overgaat | Hoe | Bron |\n|---|---|---|---|---|\n"
                 "| Kassa | Boekhouding | Verkopen | Automatisch: elke nacht | verteld |\n")
        lines, systems, date, warnings, lang, _ = smap.read_page(
            page_in(self.root, "# IT\n\n_Laatst nagekeken: 2026-11-30._\n\n" + dutch))
        self.assertEqual((lang, date, lines[0].kind, lines[0].detail),
                         ("nl", "2026-11-30", "auto", "elke nacht"))
        svg = smap.render(smap.build(lines, systems), date, lang)
        self.assertIn("Hoe de systemen samenhangen", svg)
        self.assertIn("Every data flow, by its number", svg)

    def test_a_language_giving_some_words_of_a_set_takes_the_rest_from_english(self):
        smap.load_languages(self.config({"languages": {"nl": {
            "conn": DUTCH["languages"]["nl"]["conn"],
            "kinds": {"auto": "Automatisch", "hand": "Met de hand"}, "key": {"auto": "Zelf"}}}}))
        dutch = ("| Van | Naar | Wat er overgaat | Hoe | Bron |\n|---|---|---|---|---|\n"
                 "| Kassa | Boekhouding | Verkopen | Planned | verteld |\n")
        lines, systems, date, _, lang, _ = smap.read_page(page_in(self.root, dutch))
        self.assertEqual((lang, lines[0].kind), ("nl", "plan"))
        self.assertIn("Planned", smap.render(smap.build(lines, systems), date, lang))

    def test_a_language_gives_the_caption_as_one_text_or_as_one_and_many(self):
        nl = dict(DUTCH["languages"]["nl"], groups_sub=" %s geeft zelf door.")
        smap.load_languages(self.config({"languages": {"nl": nl, "fr": dict(
            nl, conn=["De", "Vers", "Quoi", "Comment", "Source"], groups_sub=[" %s seul.", " %s seuls."])}}))
        dutch = ("| Van | Naar | Wat er overgaat | Hoe | Bron |\n|---|---|---|---|---|\n"
                 "| Kassa | Boekhouding | Verkopen | Automatisch | verteld |\n")
        lines, systems, date, *_ = smap.read_page(page_in(self.root, dutch))
        lay = smap.build(lines, systems)
        self.assertIn("1 group geeft zelf door.", smap.render(lay, date, "nl"))
        self.assertIn("1 group seul.", smap.render(lay, date, "fr"))
        with self.assertRaises(SystemExit):
            smap.load_languages(self.config({"languages": {"nl": dict(nl, groups_sub=["a"])}}))

    def test_a_language_whose_headers_do_not_fit_stops(self):
        with self.assertRaises(SystemExit):
            smap.load_languages(self.config({"languages": {"nl": {"conn": ["Van", "Naar"]}}}))

    def test_without_a_config_only_english_is_read(self):
        smap.load_languages(str(self.root / "none.json"))
        self.assertEqual(list(smap.LANG), ["en"])

    def test_a_config_that_does_not_parse_stops(self):
        with self.assertRaises(SystemExit):
            smap.load_languages(self.config("{nope"))


if __name__ == "__main__":
    unittest.main()
