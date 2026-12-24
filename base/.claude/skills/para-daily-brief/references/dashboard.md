# Visual dashboard (Step 7)

## Rendering

`scripts/render_dashboard.py` builds the page from the scan output plus a judgment file holding only what the model decided: the flag lines worth showing, the agenda, and the Next action. Its docstring gives the judgment file's fields.

1. Write the judgment file beside the scan output, never inside the vault.
2. Run `render_dashboard.py --scan <scan output> --judgment <judgment file> --out <scratchpad>/vault-dashboard.html`. It prints one line of JSON, which step 3 publishes from. Where no tool here writes an artifact's database, add `--embed`: the page then holds its data and is published like any other.
3. Publish it per [para-shared/pages.md](../../para-shared/pages.md), as a live page where it goes to claude.ai. That file owns where the page goes, the remembered URL and the title match that updates yesterday's page in place.

**Exit 2 over the judgment** (it named a task or flag the scan does not hold): fix the judgment and render again.

## The judgment file

- `flags`: the Step 4c flag lines, verbatim. One that reports a scan flag is an object naming its `kind` (plus its `file` or `source`, per the docstring), and opens on the tasks, files or briefs behind it.
- `agenda`: today and this week, or the terminal view's Upcoming expansion when both are empty; `agenda_note` names any failed source rather than dropping it.
- `next_action`: the brief's Next action.

## Without a brief run

`scripts/refresh_dashboard.py`, run from an end-of-turn hook its docstring gives, keeps the local page current under `$PARAOS_HOME/cache/daily-brief/` with no model run, if the operator wires it. From the next brief on, the claude.ai page offers its installed app to follow that file, so it too stays current between runs.
