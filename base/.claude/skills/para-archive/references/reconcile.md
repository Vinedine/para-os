# Reconcile, validate, route (Steps 2 to 5)

## Step 2 - Reconcile open actions

**Open is every `actions.open` checkbox and every `actions.backlog` item, `## Someday` lines among them, not `settled`.** `actions.other_checkbox_files` names the entity's other files still holding open checkboxes, reconciled the same way.

An idea skips this step unless `actions.file` is set. Where it is null for a project or area, settle the next steps its brief states in prose the same way, record survivors as prose, and create no `actions.md`.

One question per open item:

- **Done already**: tick it.
- **Survives**: name the destination where it is obvious (`Route to areas/business/actions.md`); otherwise Step 4 asks.
- **Drop**: mark the checkbox as the vault's `writing-actions.md` says, `- [-]` with its date and reason; a prose item keeps the line `Dropped: <reason>`.

A recurring item survives into the recurring section of the area taking the work over, or is dropped. A resolved Backlog item stays as a prose line stating its disposition and reason, undated.

## Step 3 - Validate brief and actions files

- **`brief.md`** (or the README the vault's shape gives it) reads as a closed record: a project's outcome, what shipped and its key decisions; an idea's concept and why it is shelved; an area's scope and why it ended. Offer to retense one still written as live work. With none, offer one reconstructed from the actions and artifacts, marked reconstructed, inventing nothing.
- **`actions.md`** ends as completed items plus a pointer to wherever surviving work went: no open checkbox, no unresolved Backlog item.

**A staged entity is gated.** Where `lifecycle.destination_matches` names a terminal stage ([lifecycles.md](../../para-shared/lifecycles.md)), nothing moves until the brief holds:

- **A Stage line naming that stage** (`lifecycle.stage_line_names_destination`). Show the line as it stands and as it would become.
- **Any reason line the rule file requires for that stage** (`lifecycle.reason`): `ok` false is one missing or off the `allowed` list; `ok` null means read the rule file yourself.

Where the operator's own message gives the outcome and the reason, write the lines from it: the `allowed` reason their words fit, then their words as its clause, nothing added, and show them in the report with the list they came from. Words that fit no `allowed` reason, or more than one, are not a reason given. Otherwise name everything missing in one stop, with the exact lines and where they go.

## Step 4 - Route surviving actions and living-reference files

Ask where each surviving action goes:

- A **successor idea** at `resources/ideas/<name>-vNext/`, only if chosen: a `brief.md` cross-linked to the archived original, holding what survives as open questions and prose next steps, never an `actions.md`. A dated commitment goes to one of the other homes.
- An **existing project**, or an **area's** `actions.md`.
- A **contact file**, only as `actions.route_options` lists it.
- **Drop**.

**Living-reference files** (playbooks, positioning, templates, anything live work uses as a resource) move to `resources/<name>/`; history (brief, actions, one-time plans) archives with the entity. `inbound.living_reference_candidates` lists each file a live file outside the entity links to: candidates, not a verdict.

**A stale snapshot**, an in-folder copy superseded by a live source, is proposed for deletion.

## Step 5 - Decide the version suffix (projects only)

One question: suffix the archived folder (`<name>-v1`) or not. Recommend `destination.next_suffix` when a successor exists or was just created, or the work recurs (websites, decks, seasonal work); recommend none for a one-off. `destination.suffix_siblings` lists the versions already archived.
