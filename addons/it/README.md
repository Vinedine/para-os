# Module: it

For a vault that keeps track of the systems a business runs on and what Claude can reach in them. A module is a **function a vault adds beside whatever it is about**: this adds the IT page, the connections page and the map drawn from them, a short `## Connections` section in the vault's `CLAUDE.md`, and the rule that keeps them current. It needs no skill of its own: `/para-deep-clean` reports where the pages no longer match the vault's files.

It pairs with the [processes](../processes/) module, which keeps how the work runs across these systems. Each works alone.

## Who reads the pages

- **Claude, before it searches**: which system keeps what, so a question goes to the right place first.
- **People, for reference**: what runs where, who looks after it, how it is protected.
- **Every session, for what Claude may change**: `## Connections` names the connections that may change something, and everything else is read only.
- **A security check or an IT plan**: every system, every data flow between them and how each is protected, in the inventory a security framework asks for (below).

## Each fact in one place

`CLAUDE.md` loads on every request, so the module keeps two short things there: its fixed file, which points at the pages and says when to update them, and `## Connections`, one line per connection that may change something. The rest loads only when it is needed: the pages when a session reads them, and the rule that keeps them current with the pages, the vault's skills, its scripts and `.mcp.json`. A read-only connection has its block on the connections page and nothing in `CLAUDE.md`, whose source tables already name the ones it reads.

## What it adds

1. **A fixed file** ([`para-os/it.md`](para-os/it.md)): where each page is, what `## Connections` holds, and the trigger: a session that changes a system, a connection, a skill, a script or a scheduled task updates the pages.
2. **Two rule files**, loaded with the files they govern: [`it-pages.md`](.claude/rules/it-pages.md), what each page holds and what a change updates, and [`system-page.md`](.claude/rules/system-page.md), the shape of a page for one system.
3. **Skeleton files** ([`skeleton/`](skeleton/)): the IT page `areas/it/brief.md` and the connections page `areas/it/connections.md`, to fill in. `/para-upgrade` lists them while the module is being adopted, never over a page the vault already has, and never compares them after.
4. **The map script** ([`pipeline/systems-map.py`](pipeline/systems-map.py)): draws `areas/it/systems-map.svg` from the IT page's data flows, their digest inside it. English is built in; `resources/scripts/it.config.json` adds the words of another language. Its `para-os-integration: it` marker puts it in `/para-upgrade`'s drift check.
5. **A check in `/para-deep-clean`'s scan**, run only where the module is declared, against the pages the vault holds: what the pages do not name yet (an own skill, which the register names instead where processes is declared; a server in `.mcp.json`; a connector the source tables read; a scheduled task the task registry lists for this vault; a script the scripts README does not name), a connection the connections page lets change something that `## Connections` does not name, a map drawn from older data flows, a page missing, a dated line missing or holding more than its date, and a skill or `.mcp.json` changed after it.

## The standard it follows

The IT page is laid out as the [NIST Cybersecurity Framework 2.0](https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.29.pdf) asks a business to know itself, with the [ISO/IEC 27001:2022](https://www.iso.org/standard/27001) Annex A controls a security check asks about beside it, so a security check, an insurer's questionnaire or an IT plan starts from it rather than from a new interview:

| On the IT page | Standard |
|---|---|
| The Systems table | NIST ID.AM-02, inventories of software, services and systems; ISO A.5.9, inventory of information and other associated assets |
| The data flows, and the map drawn from them | NIST ID.AM-03, representations of data flows |
| Vendor, hosting | NIST ID.AM-04, inventories of services provided by suppliers |
| If it stops, with how long it may be down | NIST ID.AM-05, assets prioritized by criticality; ISO A.5.30, ICT readiness for business continuity |
| Classification | ISO A.5.12, classification of information |
| Personal data, Stored in | NIST ID.AM-07, inventories of data |
| Accounts, Two-step sign-in | NIST PR.AA-03, users and services authenticated |
| Backup | NIST PR.DS-11, backups created, protected and tested; ISO A.8.13, information backup |
| Supported until | ISO A.5.9 (an asset's lifecycle); UK Cyber Essentials, which asks for supported software only |

Belgium's CyberFundamentals framework, from the Centre for Cybersecurity Belgium, is built on the NIST framework and asks for the same inventories. Processor agreement is the one GDPR Article 28 requires of a supplier that keeps personal data on the business's behalf. What it costs, optional, is no standard's: it is what an IT plan and a savings review start from. The pages record what is in place; they are not a certification, and a framework's other functions (detecting, responding, recovering) stay with whoever runs them.

Not the machine's manifest: `~/.paraos/connections.json` lists the connections one computer runs, and the connections page what the business's Claude reaches, on every computer.

## What the vault supplies

- **Its systems, its connections and who looks after them**, filled in. How a business's IT is first found out (interviews, a walk through each admin screen, a discovery round) is the adopter's own method.
- **Its own rules for writing to a system** (a backup before a change, who approves), in its own `CLAUDE.md`.

## Setup

An existing vault adopts it with `/para-upgrade --add it`, which runs these steps, each on its own yes:

1. **Ask whether the vault already keeps a list** of its systems or its connections, under any name. Its facts move to the IT page or the connections page, and the old page keeps one line pointing there.
2. **Declare it**: add `it` to the `**Modules:**` line under the `**Type:**` line of the vault's `CLAUDE.md`, writing that line where the vault declares no module yet, and add `@.claude/para-os/it.md` under the core's import line.
3. **Copy its files**: re-run the scan, whose `missing` rows are now the fixed file, the two rule files and the two pages, and copy them as Step 2 copies any. Copy the map script with `upgrade_scan.py copy --vault <root> --clone <clone> --commit <clone.commit> addons/it/pipeline/systems-map.py resources/scripts/systems-map.py`, and give the area an `actions.md` in the vault's heading shape with one open item: filling in the IT page.
4. **Write `## Connections`** in the vault's `CLAUDE.md`, after its source tables: one line per connection that may change something, saying what, then "Everything else is read only." Every other fact about a connection moves from `CLAUDE.md` to its block on the connections page.
5. **Fill in the pages**: run `/para-deep-clean audit` once, whose module findings list every own skill, server, connector, scheduled task and script the pages do not name yet. Fill in both pages, each fact with its source, draw the map, and date their dated lines. Where the vault's own list held how people sign in, that moves to the protection table.
