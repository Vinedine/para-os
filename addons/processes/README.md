# Module: processes

For a vault that keeps track of how the work of a business runs: every process in one row, and which of them a skill has taken over. A module is a **function a vault adds beside whatever it is about**: this adds the process register and the rule that keeps it current. It needs no skill of its own: `/para-deep-clean` reports an own skill the register does not name.

It pairs with the [it](../it/) module, which keeps the systems these processes run on. Each works alone.

## What it adds

1. **A fixed file** ([`para-os/processes.md`](para-os/processes.md)): `## Process register`, saying what a row holds, where a process's own page goes, the rule that a session which changes how a process runs updates its row itself, and the dated line that holds its date only.
2. **A skeleton file** ([`skeleton/`](skeleton/)): the register `resources/processes/register.md`, empty, to fill in.
3. **A check in `/para-deep-clean`'s scan**, run only where the module is declared: the register missing, an own skill no row names, any file of a skill changed after the register's dated line, and a dated line missing or holding more than its date. A `register-<name>.md` beside the register counts as part of it.

## What the vault supplies

- **Its processes**, filled in, and the business's own words for its phases. How a vault is first filled in (the business's own process description, interviews, a standard list to compare against) is the adopter's own method.
- **Which processes get a page of their own**, where a row is not enough.

## Setup

An existing vault adopts it with `/para-upgrade --add processes`, which runs these steps:

1. Add `processes` to the `**Modules:**` line under the `**Type:**` line of the vault's `CLAUDE.md`, writing that line where the vault declares no module yet. Copy `para-os/processes.md` to the vault's `.claude/para-os/` and add `@.claude/para-os/processes.md` under the core's import line.
2. Copy `skeleton/` into the vault, keeping a register the vault already has.
3. Fill in the register, each fact with its source, and date its dated line. Then run `/para-deep-clean audit` once: it lists every own skill no row names yet.
