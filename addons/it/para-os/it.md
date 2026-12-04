# para-os it module

The fixed rules of the it module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## IT page

What the business runs on lives in three places, each fact in one of them:

- **The IT page**, `areas/it/brief.md`: every system in one row, each line along which something travels between two systems (Claude included), what runs by itself, what is still to confirm, and who looks after what.
- **The connections page**, `areas/it/connections.md`: one block per connection Claude has, with what it reaches, what it may change, where its key lives, who signed in and what was tested.
- **`## Connections` in the vault's `CLAUDE.md`**: one line per connection, saying only what Claude can reach and whether it may change anything. Every other fact about a connection goes on the connections page, and every other fact about a system on the IT page.

A session that adds or changes a system, a connection, a skill, a script or a scheduled task brings these up to date before it ends, each new fact with who said it and when: the system's row, a line for each thing that now travels between two systems, every skill of the vault's own named as `/skill`, a scheduled task with when it runs, on whose computer and what it changes, a script in `resources/scripts/README.md`, and every page that states the old fact. A session about to write somewhere a connection's line does not cover (a first send, a test campaign, a new sheet) changes that line first.

Then the dated line under the title of each page touched (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
