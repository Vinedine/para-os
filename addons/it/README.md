# Module: it

For a vault that keeps track of the systems a business runs on and what Claude can reach in them. A module is a **function a vault adds beside whatever it is about**: this adds the IT page, the connections page, a short `## Connections` section in the vault's `CLAUDE.md`, and the rule that keeps all three current. It needs no skill of its own: `/para-deep-clean` reports where the pages no longer match the files.

It pairs with the [processes](../processes/) module, which keeps how the work runs across these systems. Each works alone.

**Each fact in one place.** `CLAUDE.md` loads on every request, so it holds one line per connection and nothing more; the detail lives on two pages a session opens only when it needs them. In the trial behind this module, a first version that kept the detail in `CLAUDE.md` as well grew it by half in a week and had it rewritten on twenty requests a day; with one line per connection it went back to its size and was touched a few times a day, in short lines.

## What it adds

1. **A fixed file** ([`para-os/it.md`](para-os/it.md)): `## IT page`, naming the three places and what each holds, the rule that a session which adds or changes a system, a connection, a skill, a script or a scheduled task brings them up to date before it ends, and the dated line that holds its date only.
2. **Skeleton files** ([`skeleton/`](skeleton/)): the IT page `areas/it/brief.md` and the connections page `areas/it/connections.md`, empty, to fill in.
3. **A check in `/para-deep-clean`'s scan**, run only where the module is declared: a page missing, an own skill the IT page does not name, a server in `.mcp.json` that `## Connections` does not name, a script `resources/scripts/README.md` does not name, any file of a skill, or `.mcp.json`, changed after a page's dated line (by its last commit where git tracks it, else its modified time), and a dated line missing or holding more than its date.

Not the machine's manifest: `~/.paraos/connections.json` lists the scripts one computer runs, and the connections page everything the business's Claude reaches, on every computer.

## What the vault supplies

- **Its systems, its connections and who looks after them**, filled in. How a vault is first filled in (interviews, a walk through each admin screen, a discovery round) is the adopter's own method.
- **The `## Connections` lines** in its own `CLAUDE.md`, and how people sign in to each connection.
- **Its own rules for writing to a system**, where it has any (a backup before a change, who approves), in its own `CLAUDE.md`.

## Setup

An existing vault adopts it with `/para-upgrade --add it`, which runs these steps:

1. Add `it` to the `**Modules:**` line under the `**Type:**` line of the vault's `CLAUDE.md`, writing that line where the vault declares no module yet. Copy `para-os/it.md` to the vault's `.claude/para-os/` and add `@.claude/para-os/it.md` under the core's import line.
2. Copy `skeleton/` into the vault, keeping any page the vault already has, and give the area an `actions.md` in the vault's heading shape with one open item: filling in the IT page.
3. Add `## Connections` to the vault's `CLAUDE.md`: one line per connection Claude has, saying what it reaches and whether it may change anything, then a link to the connections page. Move every other fact about a connection from `CLAUDE.md` to its block there.
4. Fill in both pages, each fact with its source, and date their dated lines. Then run `/para-deep-clean audit` once: it lists every own skill, server and script the pages do not name yet.
