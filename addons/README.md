# Add-ons

Everything a vault declares under the `**Type:**` line of its `CLAUDE.md`, one folder per name. `base/` is the vault every adopter copies; an add-on is layered on it, and each folder's README opens on its kind and says how to install it.

## Two kinds

| Kind | What it is | Declared as | Per vault |
|---|---|---|---|
| Flavor | what a vault is about | `**Flavor:** <name>` | at most one |
| Module | a function beside whatever it is about | `**Modules:** <name>, <name>` | any number |

Both ship one fixed file, `para-os/<name>.md`, copied whole to the vault's `.claude/para-os/` and imported by its `CLAUDE.md` under the core's line; where the two differ, the vault's own file wins. The test between them: a flavor changes what every entity in the vault *is*; a module adds a kind of entity, or a function, beside them (a property developer carries the real-estate flavor for its properties and the sales module for its buyers).

## Available

- [`real-estate/`](real-estate/), a flavor for buying, renovating, selling and holding property.
- [`sales/`](sales/), a module for prospects, demos and deals.
- [`activity/`](activity/), a module that records how a vault is used.
- [`it/`](it/), a module for the systems a business runs on and what Claude can reach in them.
- [`processes/`](processes/), a module for how the work runs, one row per process.

## What a folder may ship

`README.md` (its first line naming the kind) and `para-os/<name>.md`; then, as needed, `.claude/rules/` for the shapes it governs, `.claude/skills/` installed beside base's, `skeleton/` for the pages it starts a vault with, and `pipeline/` for scripts, each carrying a `para-os-integration` marker like an [integration](../integrations/).

`/para-upgrade` resolves every declared name to `addons/<name>/` and compares each file it ships as it compares base's, and names a declared one the ref does not ship; the declaration lines themselves are never removed. A `skeleton/` file it lists only while the add-on is being adopted (none of its fixed files is in the vault yet), only where the vault holds nothing at that path, and never compares after: a page once in place is the vault's. `/para-upgrade --add <name>` adopts one, running its README's Setup. `tools/check.py` holds an add-on's skills to the same contract as base's.
