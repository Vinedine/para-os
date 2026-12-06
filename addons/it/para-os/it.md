# para-os it module

The fixed rules of the it module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## IT page

- **`areas/it/brief.md`**, the IT page: every system, with what it holds and how people sign in, each line along which something travels between two systems, and what runs by itself. Read it before searching for where something is kept.
- **`areas/it/connections.md`**: each connection Claude has, what it reaches and what it may change.
- **`## Connections` in the vault's `CLAUDE.md`**: each connection that may change something, and what, then "everything else is read only". Before changing something through a connection that its line does not cover, a session adds it there, on the operator's word.

A session that adds or changes a system, a connection, a skill, a script or a scheduled task brings these up to date before it ends, as `.claude/rules/it-pages.md` says. A system that needs more than a row gets a page of its own, shaped by `.claude/rules/system-page.md`.
