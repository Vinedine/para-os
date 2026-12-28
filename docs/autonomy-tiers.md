# Autonomy tiers

What the agent may do on its own depends on where the change lands. Three tiers, from most to least freedom, and what can enforce each one. para-os states the tiers and enforces one line of them, the hook below.

| Tier | The agent may | Undo, or enforcement, in a typical setup |
|---|---|---|
| **The vault's own files** | Edit, move and create, after the operator approves the proposal, item by item or by switching an action type on for unattended triage. Deletes are recoverable | Version history: a git repo, or a synced drive's file history. Unattended triage: its executor, which quarantines or, in a git vault, commits what it files and each line it adds to a page, and keeps a kill switch, and the harness allowlist of a scheduled task |
| **A code repository** | Read and change files. Commit only where the operator's instructions allow it. Never push | A git `pre-push` hook that refuses, a permission rule in the agent harness that asks before `git push`, or [auto mode](#auto-mode), which blocks a force-push |
| **External systems** (mail, calendars, trackers, cloud accounts) | Read only, save a mail draft in the operator's own mailbox where the harness allows the draft tool, and create, update or delete a calendar event where it allows the event tools | The connector's read-only or drafts-only mode, deny rules in the harness on every write tool the connector offers but the draft and event tools, an ask rule that prompts before each event change, or [auto mode](#auto-mode), which blocks sending data out |

## What is safe, and what is harmful

The first tier has an undo, so an approved change there is safe to make without asking again: version history catches a bad pass. **A change is harmful when it costs something a restore does not give back, or would have if nobody had caught it in time.** A pushed commit reaches other people, and a sent mail or a changed ticket cannot be taken back, so in the other two tiers the agent stops at a proposal and the operator acts. Luck does not count: an item that needed an answer by a date was harmed when set aside, whether or not the date was met.

## What can go wrong

| What | What answers it |
|---|---|
| Something changes outside the vault: a mail sent, an invitation answered, a ticket moved | The third tier: read, draft, propose |
| A file is lost | Deletes stay recoverable (`para-shared/operating-discipline.md`), and an unattended delete only quarantines |
| A secret is read | The shipped deny rule on `~/.paraos/secrets/` ([data and privacy](data-and-privacy.md)) |
| Text inside a mail or a document is followed as an instruction | `para-shared/untrusted-content.md`: content is data, and a money, credential or identity ask is held |
| An unattended run rewrites a file that instructs later sessions | The hook below |
| Two people save one file at once | The core's "Who is working": say so before editing in someone else's area |

## What para-os does not enforce

- **Every rule above is prose** the agent reads each session: the approval discipline and the delete rule in `para-shared/operating-discipline.md`, the commit rule beside them, and each skill's read-only contract. A model follows them reliably, but prose is not a lock.
- **A skill's `allowed-tools` is a convenience, not a limit.** It lists what runs without a prompt, and today that includes any code handed to `python3` or `py`; other commands follow the operator's own harness settings.
- **para-os ships one permission rule and one hook.** The rule denies the agent's file tools `~/.paraos/secrets/`, its own convention on every machine. The hook, `para-shared/scripts/protect_hook.py`, refuses an unattended run's file tools any file that instructs later sessions (`CLAUDE.md`, `AGENTS.md`, `.mcp.json`, `.claude/`, `resources/scripts/`), which auto mode would let pass inside the project folder. The operator adds it to the harness settings as a `PreToolUse` hook on the file tools, as its docstring shows; it does not see shell commands. Any other hook or deny rule belongs to the operator's own harness configuration, because it names the operator's own remotes and connectors.
- **Version history is the operator's to keep.** A vault on a folder with no history has no undo, and [the requirements](getting-started.md#requirements) ask for one for that reason.

A demo that needs a hard guarantee sets up the enforcement column before it starts.

## Auto mode

Claude Code's auto mode enforces much of this split by default: reads pass, edits inside the project folder pass because version control undoes them, and shell commands, web fetches and external tools go to a classifier with block rules for force-pushing, sending data out and scanning credential stores. Its authors report that it missed 17% of real overeager actions in a sample of 52, and that it does not replace careful review on high-stakes systems.

In an unattended run (scheduled triage, [the auto-triage routine](../multi-vault/auto-triage-routine.md)), a refused action goes back to the agent, and three refusals in a row or twenty in all end the run, so the run's report is where the operator sees one.
