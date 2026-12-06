---
paths:
  - "areas/it/**"
  - ".claude/skills/*/SKILL.md"
  - "resources/scripts/**"
  - ".mcp.json"
---

# Keeping the IT pages current

What the business runs on is written once, each fact in one place, and `## Connections` in `CLAUDE.md` holds only what the module's fixed file says:

- **The IT page**, `areas/it/brief.md`: a row per system (what it holds, its owner and admin, who uses it, its vendor), a row per system on how it is protected (own accounts or a shared login, two-step sign-in, where its passwords and recovery codes are kept and who has them, what stops if it stops and for how long it may, its classification, the personal data it holds and where, the processor agreement, the backup and its last restore, the date its support ends), what each system costs where the vault keeps that there, a row per device the work runs on (who uses it, what runs on it, its disk encryption, screen lock, updates and backup), each data flow (what travels between two systems or a party outside, and how), the map drawn from them, what runs by itself, what is still to confirm, and who looks after what.
- **The security rules page**, `areas/it/security-rules.md`: who to reach when something goes wrong and what to do first, and the rules everyone follows, with who agreed them, when, and who was told.
- **The connections page**, `areas/it/connections.md`: a block per connection Claude has (a connector, a server in `.mcp.json`, a script, the browser), headed by its name as the source tables and `.mcp.json` spell it: what it reaches, where it works, what it may change, where its key lives and who signed in, and what was tested.

A system's classification is the most sensitive information it holds: **public** may be published, **internal** is for the people who work here, **confidential** would harm someone if it left (personal data, money, contracts, anything that signs in).

Together they are the inventory NIST CSF 2.0 asks for under Asset Management (ID.AM), in the business's own words. No page ever holds a password, a key or a recovery code: only where it is kept and who has it.

## When something changes

What a change writes, each new fact with who said it and when:

- the system's rows, and its own page where it has one;
- the device's row, for one that joins, leaves or changes hands;
- a data flow for each thing that now travels between two systems, its How naming the skill of the vault's own (`/skill`) that makes it travel;
- a scheduled task under What runs by itself, by its id in the task registry, with when it runs, on whose computer and what it changes;
- the connection's block, and its line under `## Connections` where it may change something;
- a script in `resources/scripts/README.md`;
- each row of the security profile, `areas/it/security.md`, whose evidence it changes, where the vault keeps one;
- every other page that states the old fact.

An own skill is named on its row in the process register where the vault declares the processes module, and on the IT page only where it makes something travel or runs by itself; without that module, the IT page names every own skill.

Changed data flows are drawn again with `resources/scripts/systems-map.py --write`, where the vault has the script. Then the dated line under the title of each page touched (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
