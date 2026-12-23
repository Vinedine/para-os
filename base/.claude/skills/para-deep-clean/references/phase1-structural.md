# Phase 1 - Structural and housekeeping audit

Every finding below is a field of the `--phase 1` scan except four the agent judges itself: naming outside `archive/meetings/`, archive-versus-active, figures with no as-of date, and the root `README.md` shape.

## Step 1.1 - Map the vault

`map` holds the top-level folders, the entity count per bucket and the empty leaf directories. Beside it:

- **Root `README.md` shape**, against the root-README rule in `CLAUDE.md`. Shape findings are fixed in Phase 2 Step 2.0; work state moves to the owning `brief.md` or `actions.md`.
- **Unfilled `{{...}}` placeholders** (`placeholders`) in files the bootstrap wrote. One in a file whose job is to hold it is not a finding; where that is unclear, ask.

## Step 1.2 - Housekeeping

**A file the vault declares generated** (its header, or `CLAUDE.md` or a script README naming it a script's output) is never edited: report the finding against its source, fixed there and regenerated. Before regenerating or deleting one, diff it against what its generator still produces: content with no surviving source is routed, not discarded.

- **Stale drafts** (`stale_drafts`): a `.doc`/`.docx` beside its signed `.pdf`. Check the README first: some vaults keep drafts as searchable text.
- **Naming violations**, archived files included, judged per [A vault's rule files](../../para-shared/operating-discipline.md#a-vaults-rule-files): legacy suffixes like ` - FINAL`, typos, wrong dates, wrong language.
- **Dangling links** (`dangling`), each with its likely intended target. An absolute machine-local path is not dangling: mention it once as a portability finding. A README citing a file missing from `sources/` is the same finding: find the file, or mark it missing.
- **Wikilinks** (`wikilinks`), which the dangling check cannot see: propose the vault's normal link form to the note each `resolved` to, a piped alias keeping its display text.
- **Uncited contacts** (`uncited_contacts`): a carded person named in a live file that never links the card. Propose linking the first mention per file. Contact details beside a mention (`inline_contact_details`) move to the card; `names_on_line` lists every carded name on the line, so **never attribute an email or phone by same-line proximity**. Drop third-party verbatim files wherever they are filed, and records that are evidence in all but folder name (a usage review, a digest, a run log); `uncited_exempt` names those a path proxy already dropped, for the operator to override.
- **Archive vs active**: a live entity whose README marks it sold, closed, completed, rejected or superseded, for `/para-archive`.
- **Duplicates** (`duplicates.groups`), by content hash: [one list and one yes](../../para-shared/operating-discipline.md#approval-discipline), but a `cross_entity` group is its own finding and question. Name what `duplicates.skipped` lists.
- **Sync conflict copies** (`conflict_copies`): report each with its `survivor`, and propose nothing before the operator has compared both ([Deleting a file](../../para-shared/operating-discipline.md#deleting-a-file)).
- **One figure, two values** (`figure_pairs`): a roll-up file states a figure about an entity that its own file does not. Name the file that should own it and propose links in place of the copies. Which value is right is Step 3.5's question.
- **A second route to one source** (`scripts`): an `unmarked` script that reads a source a `marked` integration or a `connector:` row already reads. Propose removing it, or reporting what the integration lacks.
- **Pages a module keeps current** (`module_pages`, only where the vault declares `it` or `processes`), fixed in the page as the module's rule file says; on a vault that has just adopted one, the list of what to fill in. A `missing` page, or a table its IT page lacks (`it_page_lacks`, with the skeleton's column count), comes from the module's `skeleton/`. What the pages do not name gets its block or its row (`servers_not_on_connections_page`, `connectors_not_on_connections_page`, `scripts_not_on_it_pages`, `tasks_not_on_it_page`), an own skill as `/skill` where it acts (`skills_not_on_it_page`). A connection its page lets change something (`writers_not_in_connections`) gets its line under `## Connections`, or its block corrected to `No`. A map or a flow behind its data, or not drawn (`map_behind_data_flows`, `flows_behind_bpmn`), is drawn with `systems-map.py --write` or `bpmn-draw.py --write`; a process page with no `.bpmn` beside it (`pages_without_flow`) gets its flow. `changed_after_dated_line` means reading what changed and updating the page before dating it, the security profile with `/para-security`. A dated line that lists checks (`dated_line_not_a_date`) keeps its newest date only; a page with none (`no_dated_line`) gets `_Last checked: <today>._` under its title once checked. Without a clone, the scan counts a declared add-on's skill as the vault's own (drop it) and checks no table and no page of the skeleton. A scheduled task the Claude app runs and the task registry does not list is `paraos_runs.py check`'s finding, not this one.
- **Sensitive values** (`sensitive`: credentials, card numbers, the vault's own patterns, by file, line and `kind`), in the issues table, one question per finding: move the value to the operator's password manager, or redact it where it stands. Say that git history still holds it, that a live credential or card is changed at its issuer, and which files the check did not read (`sensitive_unread`: over 2 MB, or kept online only by a sync service).
- **Figures with no as-of date, or projections among facts**: the tables that break the shape `CLAUDE.md` prescribes to keep them apart.

## Step 1.2b - Filing hygiene

Against the checkbox table:

- **Loose files at the archive root** (`archive.loose_root_files`): move, or delete if thin and superseded.
- **Undated names in `archive/meetings/`** (`archive.meetings_naming`).
- **Single-owner records in `archive/meetings/`** (`archive.single_owner`): each moves to its `entity`'s `sources/`, renamed to the source-document convention, or to the entity folder where its bucket allows no `sources/`.
- **Open checkboxes where the vault forbids them** (`archive.misplaced_checkboxes`, one list per bucket). In third-party verbatim content filed outside `sources/` and `archive/meetings/`, propose the **frozen-record marker**, never the tick: a blockquote before the first checkbox, or a line in the first fifteen naming it "frozen record", as an HTML comment where it must not render. Route surviving work to the owning `actions.md`.
- **Checkboxes on a contact card under `never`** (the `areas/network` list, and `closed` for ticked ones), one item at a time: a ticked item becomes a plain bullet under `## History` (before `## Next actions`, created if missing), checkbox and `✅` stripped, `_(closed YYYY-MM-DD)_` appended; an open one goes to the entity it serves, or is dropped. `## Next actions` keeps its empty sentinel.
- **Archived entities missing their minimum record** (`archive.missing_record`) or a status marker.
- **Loose files at the resources root** (`resources_loose`): propose the area or project it serves, else a kind folder.

## Step 1.2c - Return to vanilla

`own_rules` is what the vault's own `CLAUDE.md` holds beside the kit: suggestions, never findings, kept out of the issues table. With `kit_words` at 0 the vault imports no fixed file: say `/para-upgrade` comes first and skip the step. Otherwise read every line of the sections `script_read` does not mark, with `near` (a kit sentence reworded, shown beside it) and `departs` as the scan's leads, and propose one of two for each line:

- **Drop**, the default: the kit already says it, or it is a general way of working, true of no vault in particular. It leaves this file: to `.claude/rules/working-preferences.md` where it is how the operator likes to work, else to nowhere, named in the report for the kit's maintainer where the operator wants it for every vault.
- **Keep**: it is true of this vault only: its folders, its sources, its people, a lifecycle of its own.

Report `words` and `start_words`; past 2,000 words the file is a finding of its own (`own_file_over_cap`), fixed in Phase 2 Step 2.4 with what is left here. Nothing leaves the file without the operator's yes for that line.

## Step 1.3 - Issues table

One table before anything is applied:

| # | Issue | Where | Proposed fix |
|---|---|---|---|

## Step 1.4 - Apply

Lossless changes first, deletions last, each its own question but for that list of duplicates, per [Deleting a file](../../para-shared/operating-discipline.md#deleting-a-file). Move per [Moving an entity folder](../../para-shared/operating-discipline.md#moving-an-entity-folder), then re-run the dangling check.
