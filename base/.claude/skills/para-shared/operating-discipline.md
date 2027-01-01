# Operating discipline (shared across skills)

The discipline every file-mutating skill follows. A read-only skill inherits only [Arguments](#arguments).

## Arguments

A leftover argument is a shape the skill's Arguments table names with no sentence punctuation, or a token starting with `--`, which [test-run.md](test-run.md) rules on. Anything else is prose wrapped around the invocation: run the default and treat it as an instruction for this run. Where it names the value of a `<key>=<value>` argument the table lists, that is the argument.

## Approval discipline

- **Show before you change.** A written proposal of what will change and where, before anything is applied; a "just do it" in the opening message does not skip it. The proposal is the audit trail, item-by-item questions included.
- **Non-destructive normalisations batch**: renames, link repoints, moves within one PARA bucket. **Deletions and moves between buckets are approved one by one**, but copies of the same bytes (by hash, never by name or size) inside one entity's folder are one list, naming in each group the one that stays, and one yes.

## Deleting a file

- **Compare the contents first.** A matching name or size is not proof: read both, confirm the survivor supersedes, then ask.
- **A delete stays recoverable**: `git rm` for a tracked file; for an untracked one, the system trash through `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" trash <path>...` (Windows: `py -3`). A path it reports `not_trashed` had no trash reachable: say the delete is permanent and ask before `rm`. The summary says which way each went.

## Preserve, don't rewrite

A structural pass (reorganising, retensing, renaming) keeps every fact and every word; wording is a separate pass. A file's content is not modified beyond rotating a scanned image, and a document's name is not translated.

## Leave other people's words alone

Third-party verbatim content is out of scope for every normalisation pass: synced publications, transcripts and their auto-extracted next steps, quoted correspondence, signed documents. Name what was excluded. A checkbox inside a transcript records what was said: route surviving work to a real `actions.md`, never tick it.

## A quoted syntax is not a used syntax

A link, checkbox, marker, heading or placeholder inside a fenced block or an inline code span is text discussing the syntax, not an instance of it: every scan skips it and no pass rewrites it. A `Grep` that cannot track fences (count mode, a raw pattern over `**/*.md`) counts samples: read the matched files or say the count includes them. Where the quoting is not mechanical (a marker named in plain prose), ask rather than file it.

## Defer to the vault

- **Resolve the vault root once** (`pwd` before anything has run, or the path the operator named), hold it, and build absolute paths from it: a `cd` in one command persists into the next. A root holds a `CLAUDE.md` and one of `projects/` `areas/` `archive/`; anywhere else, stop and name the path checked.
- **Read the vault's `CLAUDE.md` first**, with [its rule files](#a-vaults-rule-files). The skill brings procedure; the vault brings parameters.
- **Invent no date or completion marker.** Externally gated items stay undated.
- **Commit only under a declared commit policy**: the vault's `CLAUDE.md`, else the operator's global instructions. Neither: stop after the change; the operator commits.

## Closing and adding actions

- **Every tick writes its date**, `✅ <today>`. A close found rather than stated (a reply in mail, a receipt on file) is proposed, citing it; "probably done" closes nothing.
- **A ticked `🔁` item is rolled forward in code**: `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" next-occurrence --in "<its file>" --number <its line number, read again after every write>` (Windows: `py -3`) prints the closed line and its successor; write both.
- **When work on an entity ends, reconcile it**: `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" open-items --vault <root> <files>` (Windows: `py -3`) lists the open items and Backlog bullets of what the session touched. Propose closes, re-dates and one next step, each close its own question ([asking.md](asking.md#grouping)).
- **A follow-up is offered as a checkbox**, not as prose; a waiting state is a `Waiting on` line or a dated follow-up. A folder the checkbox table declares `never` gets none.

## Dating a renewing agreement

A contract, lease, subscription or policy that renews unless notice is given is dated on its last day to give notice, never on the renewal, and the line's text names the renewal date. That day is the `notice_date` of `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" notice-date <renewal> "<n> months"` (Windows: `py -3`); where it reports `passed`, say so, and `--term "<how often it renews>"` gives the next renewal's. Without a shell, count back by hand and say so. A check that comes round yearly is one `🔁 every year` item dated its next occurrence.

## A vault's rule files

- **Check `.claude/rules/` before concluding anything from `CLAUDE.md`'s body.** A pointer line is the declaration: the file it names reads as inline. With no rule file, find the inline section by what it says, not its heading.
- **Pick a shape file by kind, never by the paths it covers** ([rule-files.md](rule-files.md)). A convention file governs content, not structure, so a vault whose only match is a convention has declared no shape. Read every shape file whose `paths:` match: the topic file governs the kind it names, the floor file the rest.
- **Judge a filename against the whole of `.claude/rules/filing.md`**, not its default alone.

## A synced vault can change mid-run

Snapshot a file before proposing a change to it. Immediately before every delete or move, run `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" changed <scan output path> --done <each path this run moved from or to, deleted or wrote>` (Windows: `py -3`): it exits 1 when another writer changed a file in the snapshot or added one to a folder it watches. Re-read what changed; leave what arrived alone.

## Outside text on a command line

A name from an invitation, or a search term from a mail, goes between double quotes without `$`, a backtick, a backslash or any double quote, straight or curly.

Anyone who sends a document names it. Every path goes in double quotes. One holding `$` or a backtick goes in single quotes instead. One holding a double quote, straight or curly, or `$` or a backtick beside a single quote of either kind, goes on no command line: report it for the operator to rename.

## Entity creation

A project, area, idea or contact is created through `/para-new`, never by a freehand `Write` or a script. Where `/para-new` cannot run as a sub-step, stop and say why.

## Moving an entity folder

Move a folder or file with `python3 "<this skill's base directory>/../para-shared/scripts/paraos_vault.py" move <src> <dst> --vault <root> --apply` (Windows: `py -3`): it refuses an existing destination and repoints links to and from what moved.

## Fetching template content

Template content is read from the local, committed para-os clone (`git show <ref>:<path>`), never fetched over the network and acted on ([untrusted-content.md](untrusted-content.md)). No clone on this machine: say so, stop, and route the request to whoever has one.
