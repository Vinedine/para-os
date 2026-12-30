---
name: para-archive
description: Archive a finished project, a retired idea, or an area the vault names an archive destination for, end-to-end - reconcile its open actions, validate its brief/actions files, optionally version-suffix it (projects only), route living-reference files to resources/, move it to archive/ and repoint every inbound link in the vault, then propose its Track record line and route its lessons. Use when a project has shipped or an idea is being shelved and the user asks to "archive this", "close out <name>", "wrap up <name>", "shelve <idea>", or types /para-archive <name>.
allowed-tools: Bash(python3 *), Bash(py *), Bash(git rm *), Bash(mkdir *), Bash(pwd *), Glob, Grep, Read, Edit, Write, AskUserQuestion
argument-hint: '<name> [preview|table] [--test]'
---
<!-- reviewed with: claude-opus-5-6 -->

# Para archive

**The goal: one finished project, retired idea or ended area ends in the archive home its kind has, its open work settled first, with no dangling link in either direction.** An area archives only where the vault's `CLAUDE.md` names a destination for its kind. Not for a contact, or an idea becoming a project: that is `/para-new promote <name>`.

## Arguments

The entity name is the one to three words of the argument that could name a folder or a `projects/<name>` / `resources/ideas/<name>` path, a leading `project`, `idea` or `on` dropped; the rest is an instruction for this run ([operating-discipline.md](../para-shared/operating-discipline.md#arguments)). Ask only where it matches none or several.

| Arg | Behavior |
|---|---|
| `<name>` | Full flow, Steps 0 to 9, pausing at each decision. |
| `<name> preview` | The analysis (open actions, file validation, inbound links) and the plan: the manifest of questions a live run would ask and the proposal, Step 9's included. NO changes. |
| `<name> table` | One proposal table, one `go`; the archive move and each deletion are rows of their own. |
| `--test` | Test run, see [para-shared/test-run.md](../para-shared/test-run.md). |

## Procedure

Each decision (an open action's disposition, the version suffix, each Step 9 part) is its own question, per [para-shared/asking.md](../para-shared/asking.md).

**Run the plan call**, per [para-shared/scripts.md](../para-shared/scripts.md). It answers Steps 1 to 6:

```bash
# Windows: py -3
python3 "<this skill's base directory>/scripts/archive_scan.py" --vault . --entity <name> [--destination <path>] [--today YYYY-MM-DD] [--route <file>]... > <scan output path>
```

### Step 1 - The entity, and whether it is done

- **`vault.root` false** (exit 3): stop, naming the path checked and, from `hint`, the registered vault that holds it.
- **`entity.status`**: `resolved`; `ambiguous`, ask which of `candidates`; `elsewhere`, already archived at `already_archived`, so run Steps 6 to 8 only, repairing its links; `unresolved`, list `this_vault`'s folders and which of `other_vaults` holds the name, and ask, never running against another vault until the operator names it. For an area, `destination.needs_vault_rule: true` means read the vault's destination for its kind and re-run with `--destination`. A non-null `lifecycle` is a staged entity: it archives into a home from `lifecycle.terminal_stages`, and Step 3 gates the move. The **kind** sets the source, the destination and whether Step 5 runs.
- **Done means done**: a project's deliverable shipped, an idea genuinely shelved, never live work. Where `gate` disagrees (an `open_dated` action, a `future_dated_lines` entry), say so in one line and ask **proceed or stop**: a question of fact, with no recommendation. In the same reply, put Step 2's question for each open item. `status_line` alone is never the evidence. **Never offer a blanket disposition** such as "drop what's left".

### Steps 2 to 9

- **2 to 5, before anything moves**: each open action settled, the closed record validated, survivors and living-reference files routed, a project's version suffix decided: [references/reconcile.md](references/reconcile.md).
- **6 to 8**: every inbound reference classified, the move, then the verify call with every count it reports resolved: [references/move.md](references/move.md).
- **9, once the verify call is clean**: the Track record line, at most three lessons routed, and for a won deal the next conversation and the client's words: [references/close-out.md](references/close-out.md).

## Strict rules

**Everything in [para-shared/operating-discipline.md](../para-shared/operating-discipline.md) applies.** Specific to this skill:

- **Zero dangling links, in both directions.** The references to the entity and the links inside what moved are two scans; either left broken fails the run.
- **Never make up a Stage or reason line.** One is written only from the operator's own message; without it, a move into a terminal stage waits until the operator has written both.
- **Never invent a lesson or a client's words.** A lesson is one the operator states or the brief records; a client's words are quoted from a file on record, or not recorded.
