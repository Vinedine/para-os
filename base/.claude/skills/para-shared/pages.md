# A skill's page

For a skill's own page and one the vault declares for it. [scripts/paraos_pages.py](scripts/paraos_pages.py) does the mechanics; its docstring is the specification.

## Publishing it

- **Never inside the vault.** A page is written to a scratch folder, or to its local page under `$PARAOS_HOME/cache/`.
- **Where it goes is the vault's choice, per page**: a private claude.ai artifact by default, or a local page that never leaves the machine, recorded with `paraos_pages.py publish claude|local --page <page> --vault <vault root>`. Change it only when the operator asks; the daily brief's is asked at onboarding and by `/para-upgrade`.
- **A local page is already in place** at `out`: give that path and stop.
- **Otherwise publish `out`** to the printed `url`, with the printed `description`; icon `chart` on the first publish, none on a republish. A conversation that did not publish that artifact reads it with the Artifact tool first, or the publish is refused; the page is rebuilt whole, so nothing of the live version is merged. Then record it: `paraos_pages.py remember <url> --page <page> --title <title> --vault <vault root>`, `page` and `title` as printed.
- **A live page**, one whose script printed `data`, holds no data: it reads it from the artifact's database. Publish it as above only where `publish_page` is true, with the printed `capabilities` declared and `--shell <shell>` added to `remember`. On every run, set the document `page/data` of that database from the `data` file, with the tool that sends a file, never typed out: the document is large. The version it needs comes from a read saved to a file.
- **No `url`, or the publish refuses it:** list existing artifacts and pass their titles to `paraos_pages.py match <title> <listed title>...`. Read the artifact whose title it prints, then republish to its `url`; create a new artifact only when it prints null, and never rename one: a matched page keeps its title.
- **The logo** on the kit's own pages, also their installed app's icon, is the operator's to give or change: `paraos_pages.py logo <picture> --vault <vault root>`. The next run publishes the page with it; name what it prints as `kept`, the logo it replaced.
- **Without an Artifact tool, or when the publish fails,** say so in one line and move on. Otherwise give the page's link on one line.
- **A page another replaces** is retired before the operator deletes its artifact: `paraos_pages.py retire --page <page> --replaced-by <page>`.

## A page the vault declares

A vault names pages of its own under `## Pages` in its `CLAUDE.md`, one row per page, the script's path from the vault root:

| Skill | Script |
|---|---|
| para-pipeline | `resources/scripts/vendor-board.py` |

A skill whose steps link here runs the rows naming it after its own output, with `paraos_pages.py run --skill <skill> --scan <its scan output> --out-dir <scratch folder> --vault <vault root>`, and publishes each page it prints as above. A page with an `error` is said in one line and skipped. The script is the vault's, and the skill's strict rules hold for what it shows. A later step that changes what a page shows rebuilds it with `paraos_pages.py refresh --page <page> --vault <vault root>` and republishes it, never the whole skill.
