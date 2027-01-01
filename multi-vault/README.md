# multi-vault - the cross-vault layer

An **optional layer**, not part of the base skeleton. Most people run one vault and need none of this.

It is for the case where you run several vaults; [second-vault.md](second-vault.md) sets up a second one on the same mailbox. It ships two skills over one registry of them: `/para-ingest` reads their shared inputs once, and `/para-command-center` shows where they all stand, on one page.

## /para-command-center

`/para-command-center` builds one page across every vault and publishes it. A script builds the page from files on disk, with no judgment from the model, so the same files always give the same page: today's meetings and what is late or due; what unattended triage did by itself, each item with an undo; a map of every vault as a building, grouped into neighbourhoods and streets by the `neighbourhood` and `street` of its registry entry, with its health grade, what waits in its triage folder and what is held for a decision; what came in over the week, grouped by kind, and where the ingest sent it, the triage funnel one click behind the sorting centre; the scheduled runs, the systems reached on demand, the repos and the websites; and the weeks ahead. A second view draws the same parts as a wiring diagram. The skill itself only reads the calendars and publishes. A morning routine runs it, and `/para-ingest` rebuilds the page as its last step. It writes nothing in a vault, and names every vault it could not read.

On claude.ai the page stays the same and each run only writes its data beside it, so a phone or a browser shows what the last run found. Installed as an app from the Claude desktop app, on the computer that holds your vaults, it can follow the files there: press **Follow this computer** and allow full access, the only choice that lets an app read a file. It reads its own data files and writes nothing. It is then as current as `cache/command-center/data.json`, and its Vaults tab as each vault's [local dashboard page](../base/.claude/skills/para-daily-brief/scripts/refresh_dashboard.py), so an end-of-turn hook that rebuilds them keeps the app up to date. A new version of the page asks for the access again. Opened in the Claude desktop app, the page offers to install itself. It belongs to no one vault, so its logo, which is also its app's icon, is kept in the para-os home: `paraos_pages.py logo <picture> --vault <para-os home>`.

## Unattended triage

`/para-triage auto` acts on the action types an operator switched on in a vault and leaves the rest for the next interactive run ([its procedure](../base/.claude/skills/para-triage/references/unattended.md)). [auto-triage-routine.md](auto-triage-routine.md) is the scheduled task that runs it across vaults, with the commands it may run unasked.

## /para-ingest

The rest of this README is about `/para-ingest`, for vaults that draw on the same inputs. Per vault the design works: each declares its own sources in its own `## Triage sources` block and `/para-triage` pulls them. Across vaults it stops working, because the inbox is not vault-shaped. One mailbox declared by six vaults is fetched six times, a thread belonging to the seventh is dismissed six times without being recorded anywhere, and the knowledge of which vault a given item belongs to lives nowhere except in your head.

This layer puts that knowledge in one place and reads each source once.

## What it does

`/para-ingest` reads every registered vault's declared sources, decides **only** which vault each item belongs to, stages a note in that vault's `triage/`, and stops.

That boundary is the whole design. It never classifies an item, drafts an action, files anything into a project, or touches a mailbox. Every judgment about what an item *means* stays with `/para-triage`, in the vault the item landed in, with you present. A wrong routing call costs one misfiled note in a folder that exists to hold unprocessed things; a wrong filing call costs an edit inside a vault.

**Only the index is central.** The registry knows that your vaults exist and one line about what each is for. It never holds their contents, and no vault ever learns another vault's contents, so whatever separation you keep between them survives.

## What it does not do

- It does not reduce the number of vaults you sit down with. It removes duplicated reading and the routing decision, which is a different saving, and it will make some `triage/` folders fuller than they were, because items that previously surfaced nowhere now land somewhere.
- It does not run unattended out of the box. See the preview week below.

## Installing

1. **Create the registry.** Copy `vaults.json.template` to `${PARAOS_HOME:-~/.paraos}/vaults.json` and fill in one entry per vault. The `purpose` line is the field that does the work: it is what an item's subject is judged against when nothing else decides. `registry.md` in `para-ingest`'s references explains the rest of the schema.
2. **Install the skills.** Copy `para-ingest/` and `para-command-center/` next to your other `para-*` skills; `/para-upgrade` keeps those copies current. `para-ingest` reads `para-shared/connectors.md` from beside itself, and `para-command-center` runs over the scripts in `para-shared/`, `para-upgrade/`, `para-ingest/` and `para-daily-brief/`, so those have to be installed too; if you run the bundled `para-*` skills they already are.
3. **Run it by hand, in preview, and read the run log.** Do this before anything else.

## The three kinds of source

A vault's `## Triage sources` block declares three kinds of thing.

| Kind | What it is | What this layer does with it |
|---|---|---|
| `connector: <name>` | a mailbox read over MCP | fetched **once per mailbox**, however many vaults declare it, then routed |
| `fetch-script` | a mailbox with no connector, read by a script that prints candidates and writes nothing | the same: **once per mailbox**, then routed. A mailbox, not a writer |
| `sync-script` | a script that writes into `triage/` itself | run per vault, and **not routed** |

**The last row is the one to be careful about.** A sync script writes straight into `triage/`, so nothing this layer decides applies to what it puts there.

So there is a **volume gate**: every script is dry-run first, in both modes, and only a source whose dry run would add **20 items or fewer to one vault** is ever passed `--write`. Above that the count is reported and the import is left to a person.

**A script runs only after your yes, once per computer.** Whoever can write a vault can change the scripts it names, and here they run on your computer. So a new or changed script is reported and left alone until you approve it: `paraos_vault.py scripts --vault <vault root>` lists them, and `--approve <sha256>` records your yes in `${PARAOS_HOME:-~/.paraos}/approved-scripts.json`, outside every vault. Your yes covers that one file: an approved Python script loads no other from the vault, and a JavaScript one of your own should load none either, which nothing checks.

If you are wiring up a mailbox that has no MCP connector, prefer a `fetch-script` over a `sync-script`.

## How `/para-triage` reacts

It notices, and no vault needs editing for it to. When the registry lists a vault root as `active` *and the ingest layer has run recently*, `/para-triage` in that vault skips its own connector and fetch-script pull, because this layer has already staged those sources as loose files there. It reports when the layer last staged, so a layer that has stopped running shows up as a date rather than as a quiet `triage/` folder.

On a machine with no registry, or for a vault not in it, `/para-triage` pulls its own sources. That fallback is automatic and is why the check is a registry lookup rather than a marker written into each vault.

## The preview week

**Run in preview for a week before switching to write mode.** A mis-routed email costs a dismissal; a router quietly wrong for a month costs your trust in every vault it writes to.

Two things to look for. The first is a thread the report lists as **rerouted**, routed to different vaults on different runs, which means an ambiguous `Relevant when` rule to tighten before anything writes. A thread reappearing every run is expected, since preview ledgers nothing.

The second is **a vault whose routed count looks too good**. A router that matches most of a mailbox at once is matching the mailbox owner's own address, which sits in the contact files of every vault its owner works in. `/para-ingest` excludes the owner; a suspiciously strong result deserves the same look as an empty one.

Then run `write` by hand once, immediately run it again to confirm it stages zero the second time, and only then consider scheduling it.

**The switch itself drops things, and this is the moment to decide about them.** Preview reaches back thirty days; the first write run on a mailbox reaches back two, and each later one from where the last left off. Everything a preview routed that is older than two days therefore never gets staged and never gets ledgered either, because no write run will fetch it again - the preview log is the only record it existed.

So the first write run on each mailbox reports what the previews routed past its reach as **carry-over**, with the `--days N` command that would recover it. It never stages the backfill for you: reaching past the write window stays a thing a person types, because that is the only limit on how much history can land in a `triage/` folder at once. Run it, or decide the mail is already dealt with - but decide, rather than finding out later.

## What it writes

| Path | What |
|---|---|
| `<vault>/triage/*.md` | The staged notes. New files only, in registered vaults only. |
| `${PARAOS_HOME:-~/.paraos}/cache/ingest/ledger.json` | What has been seen, so nothing is fetched or judged twice. |
| `${PARAOS_HOME:-~/.paraos}/cache/ingest/runs/*.json` | One log per run, in both modes. |
| `${PARAOS_HOME:-~/.paraos}/cache/ingest/work/` | Each run's plan and working files; a folder older than 7 days is removed. |

Nothing else in a vault, in any mode. It never edits an existing file in a vault, and it never moves or deletes anything in a `triage/` folder, including its own notes.

## Known limits

- **A script that writes still runs per vault copy.** A mailbox does not: both connector and `fetch-script` sources are read once however many vaults declare them, which is the saving this layer exists for. Consolidating the writers is a change to those scripts, not to this layer.
- **It runs while your client is open.** Reading a mailbox is one thing, judging what is in it is another, and the second needs a model. So this is a routine you run, not a daemon.
- **A mailbox with no server-side categories is noisier**: what each source drops before the judgment is step 1 of `para-shared/connectors.md`. This is why the window turns on the mode: preview reaches back thirty days because breadth is how you judge a router and nothing is written, while a mailbox's first write reaches back two, because a wide first *write* would reach back furthest exactly where it can filter least.
