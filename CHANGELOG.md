# Changelog

What a vault does for each template revision beyond what `/para-upgrade` takes from the kit on its own: the kit's files, compared by hash, and the template's change to `CLAUDE.md`, shown as a diff. Why each change was made is in its pull request and in [RELEASES.md](RELEASES.md).

Each vault's `CLAUDE.md` carries the revision it was last aligned to, as an HTML comment on line 3:

```
<!-- para-os-template: 2026.08.01 -->
```

`/para-upgrade` collects every entry after the vault's marker, up to and including the kit's; a vault with no marker predates the scheme and collects them all. Each line is one change, `<what the vault does>: <file or section>`, its condition first where it has one and its pull request's number last where it cites one. A `Retired:` line names vault paths the kit no longer ships, and the upgrade proposes deleting each, whatever the vault's marker.

Revisions are `YYYY.MM.NN`: the year and month a revision shipped, then its zero-padded number within that month, so a plain string compare orders them. A revision marks a template change an existing vault has to react to.

**One legacy label.** The first revision shipped as `2026.08` and was renumbered `2026.08.01`: a vault stamped `2026.08` is already on `2026.08.01`, collects only the entries after it, and is restamped.

## 2027.01.02

- Where `## Triage sources` names a script, and only after this run has copied its scripts, list them with the shared library's `paraos_vault.py scripts --vault <root>`, say of each whether it is the kit's own copy, and record the ones the operator says yes to with `--approve <sha256>`, or the next run leaves them out: `$PARAOS_HOME/approved-scripts.json` (#1375)
- In a vault with a `granola.config.json`, `plaud.config.json` or `pocket.config.json`, check that `meetings_subdir` is a folder inside the vault and each `route` target the folder name of a vault beside it, or `.`, since any other value now stops the run: `resources/scripts/` (#1377)

## 2027.01.01

- In a vault that declares the activity module, first bring the clone to `<clone.commit>` (`git -C <clone> merge --ff-only <clone.commit>`), then run `addons/activity/pipeline/activity_install.py --vault <vault> --commit <clone.commit>` from the clone, which puts the one hook form every vault now carries: `.claude/settings.json` (#1198)
- In a vault with no logo, ask the operator once for one for its dashboard, which is also the installed app's icon: the one on the business's website, a picture they name (a square one works best), or none; save it with `paraos_pages.py logo <picture> --vault <root>`, in the shared library: `resources/brand/` (#1231)
- If the machine has a vault registry (`$PARAOS_HOME/vaults.json`) and its para-os home holds no logo, ask the same once for the Command Center, with the para-os home as `--vault`: `$PARAOS_HOME/brand/` (#1231)
- In a vault that marks a dropped action another way, offer to rewrite each in `projects/` and `areas/` to `- [-]`, with the date and the reason its line holds and none made up, one yes per file: the `actions.md` files and contact cards (#1258)
- In a vault that declares the it module, take every change made once and finished off the lines under `## Connections`, into that connection's block on the connections page but outside its `May change` field, and leave on a line only what Claude may keep changing: `CLAUDE.md`, `areas/it/connections.md` (#1288)
- If this vault's entry in the machine's vault registry has `Delete (duplicate)` or `Dismiss (noise)` in `auto_triage`, which the example registry used to switch on: tell the operator that these clean-ups run by themselves here, and switch off each they did not choose with `auto_execute.py switch --vault-name <name> --off "<action>"`: `$PARAOS_HOME/vaults.json` (#1360)
- In a vault that declares the it module, where the comment over the map on the IT page says `systems-map.py --write`, write `systems-map.py . --write`: `areas/it/brief.md` (#1360)

## 2026.12.01

- Add `.claude/settings.local.json` under the runtime-state line, and where git already tracks that file, untrack it with `git rm --cached`: `.gitignore` (#1057)
- In a vault whose `## Triage sources` says who pulls a row other than as `pulled by <name>` with a name its `## Who writes this vault` roster holds, ask the operator who pulls it, then rewrite it in that form, or drop it in a vault with no roster: `CLAUDE.md` (#1054)
- In a vault that declares the activity module, and before its installer brings the new script, ask how many days of its activity log to keep (30 unless the operator names another number, `0` keeps every day) and write the answer as `retention_days`: `resources/scripts/activity.config.json` (#1041)
- In a vault that declares the activity module, run `addons/activity/pipeline/activity_install.py --vault <vault> --commit <clone.commit>` from the clone, which brings the module's declarations, files and hooks in line with the kit: `.claude/settings.json` (#1103)
- Put the one line "This vault's rules are in `CLAUDE.md`. Read it in full before anything else." at the top of the vault root's `AGENTS.md` where it is not there, creating the file where there is none: `AGENTS.md` (#501)
- In a vault holding a voice profile with counted traits, propose rebuilding each per `para-shared/voice-profile.md` and show it whole before saving: a line quoting the person becomes a rule, a line quoting a draft and what was sent an entry under `## Edits`, its `## Sample` the first examples, more taken from messages filed in the vault as sent, and the counted traits leave; where the operator says another vault keeps their profile, leave here only its `**Accounts:**` line, a `**Voice:**` line with the path to that profile, and this vault's own channels and edits: `.claude/rules/voice-*.md` (#1138)
- In a vault with the it module, add what the IT page lacks: a Devices table, and a Passwords and recovery codes column in the protection table after Two-step sign-in, one cell per system saying where they are kept and never the value: `areas/it/brief.md` (#1174)
- In a vault with the it module, add the security rules page from the module's skeleton and fill it in with the operator: `areas/it/security-rules.md` (#1174)
- In a vault that declares the processes module, copy the flow script with `upgrade_scan.py copy --vault <root> --clone <clone> --commit <clone.commit> addons/processes/pipeline/bpmn-draw.py resources/scripts/bpmn-draw.py`, then draw each process's flow again with `resources/scripts/bpmn-draw.py <process>.bpmn --write`: `resources/processes/*.bpmn` (#1176)
- In a vault that declares the processes module, propose moving each register row that is the vault's own upkeep (intake, a scheduled run, a recurring check) to the IT page or a checkbox in its area's actions, and name each process left without a page or a flow as one to walk through: `resources/processes/register.md` (#1176)

## 2026.11.02

- Add the paragraph and the import line `@.claude/para-os/core.md` that open `base/CLAUDE.md.template`, under the vault's description: `CLAUDE.md` (#993)
- Add one import line under the core's for each add-on the vault declares, `@.claude/para-os/<name>.md`: `CLAUDE.md` (#993)
- Remove every line the scan lists under `own.repeats`, a `retired` one on its own approval, and each heading, list parent or table header left with nothing under it; a line the vault reworded stays, as its departure from the core: `CLAUDE.md` (#993)
- Keep what a script reads, whatever repeats: the title, the `**Type:**`, `**Flavor:**`, `**Modules:**` and `**Locale:**` lines, `## Who writes this vault`, `## Triage sources`, `## Agenda sources`, `## Pages`, a stage table of the vault's own and a checkbox row that differs from the core's: `CLAUDE.md` (#993)
- Name the area for work tied to no single entity, where the vault has one, in one line: `CLAUDE.md` (#993)
- Remove the `<!-- para-os-template: -->` line last, once `.claude/para-os/core.md` is in place: `CLAUDE.md` (#993)
- Move the lines the vault added to its copy of a kit rule file into a rule file of its own, then re-copy the kit's: `.claude/rules/filing.md`, `.claude/rules/figures.md` (#993)
- Where the vault's own `brief-structure.md` fixes a shape, rename it and its pointer before the kit's file of that name is copied in: `.claude/rules/brief-structure.md` (#993)
- Rename the `README.md` that documents an area or any other entity to `brief.md` and repoint its inbound links, a property's dossier included; a bucket's own index stays: `areas/`, `archive/` (#993)
- Rename a contact card that is not `<firstname-lastname>.md`, or an organisation's own name, and repoint its inbound links: `areas/network/` (#993)
- Offer, as a job of its own the operator may leave for later, a rename plan for the dated documents not named `YYYYMMDD <Who> - <Description>.<ext>`: the old name, the new one and where the date and the party were read. Rename only what the operator approves after reading the plan, links repointed and no date or party guessed; new documents take the pattern either way: `sources/`, `archive/meetings/` (#993)
Retired: `triage/.gitkeep`, `projects/.gitkeep`, `.claude/rules/readme-structure.md`
- In a vault that declares the brainstorm module, remove `brainstorm` from the `**Modules:**` line, the line itself where it names nothing else, and the `## Brainstorms` section: `CLAUDE.md` (#994)
Retired: `.claude/skills/para-audit/`, `.claude/skills/para-brainstorm/`, `.claude/skills/para-activity-review/`

## 2026.11.01

- In a vault with a `## Who writes this vault` roster, add a Role column after Person, asking the operator for each row whether that person is the keeper (runs the vault and its upkeep), a member (a lane, no upkeep) or a steward (keeps its conventions, scripts and template current, with no lane): CLAUDE.md (#756)
- In a vault with the sales module, offer to rewrite the step's own date in each open register row's Next step as `📅 YYYY-MM-DD`, the rest of the cell unchanged, every rewritten cell shown in one batched question: the lead register (#642)
- Propose deleting each paragraph that points at a voice profile ("Drafts from <Name>'s account are written in their voice..."), all in one approval: CLAUDE.md `## Memory` (#868)
- Unattended triage's switched-on actions live in the registry: `vaults.json`, a vault entry's `auto_triage` (#913)
- What a restore switched off lives in the cache: `cache/auto-triage/demoted.json` (#913)
- In a vault with `.claude/rules/code-repos.md`, run the shared library's `paraos_repos.py convert --vault <root>`; where it reports `changed`, show the table it prints and every `dropped` line, write it with `--write` on the operator's yes, then ask for each `to_fill` entry: the repo's Vault home, and for a repo that builds a website its Site (its `site_hint` is the suggestion) and the vault that site serves: `.claude/rules/code-repos.md` (#908)
- If the machine has a vault registry (`$PARAOS_HOME/vaults.json`) and the multi-vault skills are installed: copy `multi-vault/para-command-center/` from the para-os clone beside them and propose deleting the `para-global-brief/` folder there, then run the shared library's `paraos_pages.py retire --page global-brief --replaced-by command-center` and `paraos_pages.py retire --page funnel --replaced-by command-center`, each only where the pages index lists that page, and say the two old artifacts are the operator's to delete: `$PARAOS_HOME/cache/pages.json` (#909)
- If the machine has a vault registry: ask, vault by vault, which `neighbourhood` it stands in on the Command Center and, where the operator groups vaults by theme, its `street`, and write each answer into that vault's registry entry; an operator who declines keeps the default groups: `$PARAOS_HOME/vaults.json` (#909)
- If the task registry names `"skill": "para-global-brief"`: propose changing that entry's skill to `para-command-center`, and say the scheduled task's own prompt needs the same change, which only the operator can make: `$PARAOS_HOME/tasks.json` (#909)
Retired: `.claude/skills/para-global-brief/`

## 2026.10.04

- Compare each section with base's template whole, and with each declared add-on's `CLAUDE.md.sections`, as for a vault with no marker: `CLAUDE.md` (#592)
- Re-copy a vault mirror script that carries no integration marker, keeping a local change only on the operator's yes, since an older copy can delete a folder's files from the mirror: `resources/scripts/vault-mirror/mirror.py` (#615)
- In a vault with the sales module, add `when done` after `🔁 every week` on the open weekly pipeline review line, so its next one is dated from when it is ticked: the business area's `actions.md` (#633)
- Where the vault's copy of `.claude/rules/filing.md` differs from the kit's, move the naming default and each folder variant it names into the Source documents line, then re-copy the kit's file: `CLAUDE.md`, `.claude/rules/filing.md` (#617)
- Where the vault's copy of `.claude/rules/figures.md` adds its own rule that an estimate names its basis, propose removing those lines, which the kit's file now carries: `.claude/rules/figures.md` (#632)
- In a real-estate vault whose deal-sheet template has no own-home variant, offer the one in the add-on's skeleton template, its `OWN HOME` stage line and its `VARIANT C: OWN HOME` block, merged into the vault's copy on the operator's yes: `resources/prompts/dealsheet-template.html` (#638)
Retired: `.claude/skills/para-triage/references/scan.md`, `.claude/skills/para-pipeline/references/scan.md`

## 2026.10.03

## 2026.10.02

Retired: `.claude/skills/para-*/scripts/test_*.py`
- Before re-copying anything, check for Python 3.9 or later (`py -3 --version` on Windows, `python3 --version` elsewhere) and stop where it is missing, naming https://www.python.org/downloads/: this machine (#383)
- Reaction: re-copy `/para-upgrade` and `para-shared/` from the kit as trees before anything else, `/para-audit` with them where installed, and run the re-copied skill for the rest of this upgrade: `.claude/skills/para-upgrade/`, `.claude/skills/para-shared/` (#372)
- Replace the sentence saying `/para-upgrade` never overwrites an integration script with base's: `resources/scripts/README.md` (#372)
Retired: `.claude/skills/para-upgrade/references/`
Retired: `.claude/skills/para-triage/references/after-a-meeting.md`, `.claude/skills/para-daily-brief/references/task-scan.md`, `.claude/skills/para-deep-clean/references/phase4-audit.md`
- In a real-estate vault, add the Available capital line to `## Deal sheets`, naming the page that holds the owner's available capital with its as-of date, or leave it out when there is none: `CLAUDE.md` (#321)
- In a vault with the sales module, rewrite each deal brief's `**Value:**` line that opens on words rather than an amount (`at most €18,000 (proposal cap)`) to open on what the first paid phase is expected to invoice, the rest after it, asking the operator for any amount the line does not settle: `resources/ideas/*/brief.md`, `projects/*/brief.md` (#425)
- Ask the operator whether this vault's daily-brief dashboard goes to a private claude.ai page (the default) or stays a local page on this computer, and record the answer with `.claude/skills/para-daily-brief/scripts/render_dashboard.py --publish claude|local --vault <vault root>`: this machine (#430)
- List each archived brief with a lessons section, and offer each lesson in it a home `para-archive/references/close-out.md` names, at most three per brief, one question each: archived briefs (#428)
- List each file outside `.claude/rules/` whose name or title says voice or writing style, and each block naming a greeting, a sign-off or a recipient's tone, then propose moving each into `.claude/rules/voice-<firstname-lastname>.md` in `para-shared/voice-profile.md`'s shape, one approval each, with its pointer under `## Memory` and every inbound link repointed: such files, `.claude/rules/working-preferences.md` (#427)
- Keep what a moved file or block says that is not voice, such as a length budget or what a message leaves out, as dated one-liners: `.claude/rules/working-preferences.md` (#427)
- Carry a moved trait no samples show only on the operator's yes, as an `_operator (YYYY-MM-DD, "...")_` line quoting it, else leave it for a rebuild from samples, never with an invented count: each new voice profile (#427)
- Make a worked example the moved rules hold the profile's `## Sample`, names replaced by roles, or leave it out: each new voice profile (#427)

## 2026.10.01

- In a vault on the read-only iPad delivery (a `**Delivery:** readonly-ipad` line, or `flip.ps1` at its root), run `flip.ps1 spread` before the retired scripts go, then compare each section with base's template whole, as for a vault with no marker: `CLAUDE.md`
- Propose removing the `**Delivery:**` line, whatever it names: `CLAUDE.md`
- Move the repo list under `## Code repos` verbatim into `.claude/rules/code-repos.md` as `bootstrap-prompt.md` describes it, its relative links prefixed with `../../`: `CLAUDE.md` `## Code repos`
- Propose a home for each loose file at the resources root, `README.md` aside, one approval each, inbound links repointed: `resources/`
- In a real-estate vault, rewrite the `_Stage:_` label as the four header lines `property-dossier.md` declares, `since`, `Opened` and `Source` from the dossier's Timeline and Background or `unknown`, never a guessed date: each property dossier
- In a real-estate vault, add `**Dropped reason:**` from its `## Reason for skipping`: each dropped dossier
- In a real-estate vault, list each prospect whose next step sits only under its own heading, for the operator to file as a dated checkbox in an area's `actions.md`: prospect dossiers
- Offer to delete, by count and in one question, the notes holding a one-time code, a sign-in or reset link, or a token: `triage/`
- Add the `areas/network/` row at `never` where the vault has `## Who writes this vault`, else at `yes`, never changing a level the vault already declares: `CLAUDE.md` `### Where a checkbox may live`
- In a vault at `never`, move each ticked card item to the card's `## History` as a plain bullet ending `_(closed YYYY-MM-DD)_`, and route each open one to the project or area it serves, or drop it, one approval each: `areas/network/`
- Propose a `never` row for each folder whose work the vault's own rules place in another system, such as a ticket tracker or a generated file: `CLAUDE.md` `### Where a checkbox may live`
- Offer to rewrite each open item that waits on someone else as a `Waiting on` line, `since` from the line's history (`git log -L`, else the file's date, said which) and never invented, in one batched question: action files
- Name `/para-prep` wherever the vault lists its skills: `CLAUDE.md`
- Fill the `**Locale:**` fields from what the vault already states (`README.md`'s Identity, the amounts its files hold), asking one question per field only for the rest, and never rewrite an amount or a date: `CLAUDE.md` `## Language`
- Move each `README.md` Identity row whose whole value is one of the six locale fields into the `**Locale:**` line, leaving a link, on one approval: `README.md` `## Identity`
Retired: `flip.ps1`, `render.ps1`, `render.mjs`

## 2026.09.07

- Correct each Stage line that `/para-pipeline`'s scan lists under `unknown_stage`: staged entities
- In a vault with `resources/scripts/activity.py`, add `**Modules:** activity` under the `**Type:**` line: `CLAUDE.md`
- In a vault with no `resources/scripts/activity.py`, delete the bundled skill: `.claude/skills/para-activity-review/`

## 2026.09.06

## 2026.09.05

- Rename each skill of the vault's own whose name starts `para-`: `.claude/skills/`
- Add `.pytest_cache/`: `.gitignore`

## 2026.09.04

- Where `/para-ingest` is installed, run it once with every vault mounted: its run log
- Add a row for each mailbox the vault received routed mail from on its registry `purpose` alone and should keep receiving: `CLAUDE.md` `## Triage sources`
- Remove an email opt-out written into the vault's registry `purpose` once its block declares no such mailbox: `vaults.json`
- Repoint each path naming `flavors/real-estate/` to `addons/real-estate/`: the vault's prose
- Delete `!.mcp.json` and add `.mcp.json` under the runtime-state line: `.gitignore`
- Where `git ls-files .mcp.json` lists it, untrack it with `git rm --cached .mcp.json` and tell the operator to rotate every credential it ever held: `.mcp.json`
Retired: `.vscode/settings.json`

## 2026.09.03

- Drop a qualifier an older bootstrap left, such as `vault (default flavor: ...)`: `CLAUDE.md` `**Type:**` line
- Move each inline shape section into its own shape file per `para-shared/rule-files.md`, pointed at from `## Entity structures`, a `## README structures` section renamed to it; where the shapes are already extracted, bring each file to that contract: `CLAUDE.md`
- State each archive destination the vault already uses besides `archive/projects/` and `archive/ideas/`: `CLAUDE.md` `### Lifecycle`
- In a vault already running the `property-*` skills, add `**Flavor:** real-estate` under the `**Type:**` line: `CLAUDE.md`
- In a vault already running the `property-*` skills, move every local fact the old copies hardcoded into the source register before they are re-copied (the unobtainable facts and the request that settles each, the parcel lookup and plan commands, the portals, the transaction costs, how to read a unit breakdown): `resources/property-evaluation/property-data-sources.md`
- In a vault already running the `property-*` skills, rename its property rule files to the flavor's four, a shape file for READMEs not about property becoming `readme-structure.md` and a `brief-structure.md` added: `.claude/rules/`
- In a vault already running the `property-*` skills, use the lifecycle table's stage names, `Permitting` among them: dossiers and deal-sheet badges
- In a vault already running the `property-*` skills, turn a project beside a held property's area that carries a second dossier into `projects/<property>-works/` with an ordinary brief linking the area's dossier: `projects/`
- Move each exclusion written into a `## Triage sources` row into `$PARAOS_HOME/triage-exclusions.json`, taking it out of the row only once `para-shared/` is re-copied: `CLAUDE.md` `## Triage sources`
- Where the operator wants the skills to commit and their own instructions do not already allow it, say so: `CLAUDE.md`
- Re-copy every `granola` copy on the machine in one pass, keeping `cache/granola/synced.json` until a re-copied one has run `--write`: `granola.js`

## 2026.09.02

- Change each `sync-script` row naming `outlook.py` to a `fetch-script` row calling `py resources/scripts/outlook.py fetch`: `CLAUDE.md` `## Triage sources`
- Remove the retired `keywords`, `match_all` and `match_body` keys: `outlook.config.json`
- Register `http://localhost` (Mobile and desktop applications platform, no port) as a redirect URI on every app the outlook script signs in through: the Entra app registration
- Add delegated `Mail.Read.Shared` only where an account reads a shared mailbox: the Entra app registration
- Move each open question written as prose (_to confirm_, _still to settle_) to the file that owns the fact, or resolve it: `README.md`

## 2026.09.01

- Tell the operator that every record `outlook.py` filed before this revision holds a 255-character preview of each message, a forward without what it forwarded, and that anything built on one wants the mail read again: records filed by `outlook.py`
- Change each route value naming this vault's own folder to `"."`: `granola.config.json`
- Point the seven activity hook commands at `py "$CLAUDE_PROJECT_DIR/resources/scripts/activity.py"`: `.claude/settings.json`

## 2026.08.03

- Run one grooming pass with `/para-deep-clean` Phase 3: action files
- Add `## Agenda sources` only where a connector reaches the vault's calendar: `CLAUDE.md`
- Take the secret guard from base's file: `.gitignore`
- Move the `ROUTE` map into `granola.config.json` beside the script as `{"route": {...}}`, then replace `granola-sync.js` with the kit's `granola.js`: `resources/scripts/`
- Rename `outlook_sync.py` to `outlook.py`, re-copied from the kit, and `outlook_sync.json` to `outlook.config.json`: `resources/scripts/`
- In a vault on a synced Google Drive, add a `drive` row with the drive id: `CLAUDE.md` `## Triage sources`
- In a vault several people write, add `## Who writes this vault` with its roster: `CLAUDE.md`
Retired: `.claude/skills/shared/operating-discipline.md`

## 2026.08.02

- Move each single-owner record into the owning entity's `sources/`, renamed to the source-document convention, inbound links repointed: `archive/meetings/`
- Bring the opening headings to `Identity`, `Operating model`, `Track record` and `Vision`, in that order and in English, numbered or renamed opening sections folded under them, Vision written for real, and any "Working in this vault" section cut to the one closing line: `README.md`
- Move project, deadline and status tables to the owning `brief.md` (status) or `actions.md` (deadlines as `📅` items): `README.md`
- Ask, per unmarked script, which shipped integration it copies, and stamp its marker at the revision it was installed from: `resources/scripts/`
- Take base's paragraph on integration markers: `resources/scripts/README.md`

## 2026.08.01

- Fold the open items of each `actions.md` under `resources/ideas/` into that idea's `brief.md`, then delete the file: `resources/ideas/*/actions.md`
- Rename `## Filing rules` to `## Filing and naming`: `CLAUDE.md`
Retired: `triage/README.md`
