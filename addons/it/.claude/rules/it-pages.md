---
paths:
  - "areas/it/**"
  - ".claude/skills/*/SKILL.md"
  - "resources/scripts/**"
  - ".mcp.json"
---

# Keeping the IT pages current

What the business runs on is written once, each fact in one place, and `## Connections` in `CLAUDE.md` holds only what the module's fixed file says:

- **The IT page**, `areas/it/brief.md`: its systems, how each is protected and what it costs, its devices, every data flow and the map drawn from them, what is still to confirm, what runs by itself, and who does what, each in the skeleton's table.
- **The security rules page**, `areas/it/security-rules.md`: who to reach when something goes wrong and what to do first, and the rules everyone follows, with who agreed them, when, and who was told.
- **The connections page**, `areas/it/connections.md`: a block per connection Claude has (a connector, a server in `.mcp.json`, a script, the browser), headed by its name as the source tables and `.mcp.json` spell it: what it reaches, where it works, what it may change, where its key lives and who signed in, and what was tested.

A system's classification is the most sensitive information it holds: **public** may be published, **internal** is for the people who work here, **confidential** would harm someone if it left (personal data, money, contracts, anything that signs in).

No page ever holds a password, a key or a recovery code: only where it is kept and who has it.

## When something changes

What a change writes, each new fact with who said it and when:

- the system's rows, and its own page where it has one;
- the device's row, for one that joins, leaves or changes hands;
- a data flow for each thing that now travels between two systems, its How naming the skill of the vault's own (`/skill`) that makes it travel;
- a scheduled task under What runs by itself, by its id in the task registry, with when it runs, on whose computer and what it changes;
- the connection's block (a script's too), and its line under `## Connections` where it may change something;
- each row of the security profile, `areas/it/security.md`, whose evidence it changes, where the vault keeps one;
- every other page that states the old fact.

The IT page names every own skill that no row of the process register names, where the vault declares the processes module.

Changed data flows are drawn again with `resources/scripts/systems-map.py --write`, where the vault has the script. Then the dated line under the title of each page touched (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
