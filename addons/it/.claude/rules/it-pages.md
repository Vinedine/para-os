---
paths:
  - "areas/it/**"
  - ".claude/skills/*/SKILL.md"
  - "resources/scripts/**"
  - ".mcp.json"
---

# Keeping the IT pages current

What the business runs on is written once, each fact in one place:

- **The IT page**, `areas/it/brief.md`: a row per system (what it holds, its owner and admin, who uses it and how they sign in), each line along which something travels between two systems or a party outside, the map drawn from those lines, what runs by itself, what is still to confirm, and who looks after what.
- **The connections page**, `areas/it/connections.md`: a block per connection Claude has (a connector, a server in `.mcp.json`, a script, the browser), headed by its name as the source tables and `.mcp.json` spell it: what it reaches, where it works, what it may change, where its key lives and who signed in, and what was tested.
- **`## Connections` in `CLAUDE.md`**: one line per connection whose block may change something, then "everything else is read only".

## When something changes

A session that adds or changes a system, a connection, a skill, a script or a scheduled task writes, before it ends, each new fact with who said it and when:

- the system's row, and its own page where it has one;
- a line for each thing that now travels between two systems, its How naming the skill of the vault's own (`/skill`) that makes it travel;
- a scheduled task under What runs by itself, by its id in the task registry, with when it runs, on whose computer and what it changes;
- the connection's block, and its line under `## Connections` where it may change something;
- a script in `resources/scripts/README.md`;
- every other page that states the old fact.

An own skill is named on its row in the process register where the vault declares the processes module, and on the IT page only where it makes something travel or runs by itself; without that module, the IT page names every own skill.

A changed table of lines is drawn again with `resources/scripts/systems-map.py --write`, where the vault has the script. Then the dated line under the title of each page touched (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
