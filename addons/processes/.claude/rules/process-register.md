---
paths:
  - "resources/processes/**"
  - ".claude/skills/*/SKILL.md"
---

# Keeping the process register current

`resources/processes/register.md` holds the business's key processes, one row each, in these columns:

| Process | Phase | Owner | Trigger → outcome | Volume | Systems | Documents | Pain | How it runs |
|---|---|---|---|---|---|---|---|---|

- **Process** is its name, linked to its page: `**[Month-end close](month-end-close.md)**`.
- **Phase** is the business's own word for the stage it belongs to.
- **Owner** links the person's card.
- **Volume** is how often or how many, with its as-of date and source.
- **Systems** names each system as the IT page spells it, where the vault keeps one.
- **Documents** are what it reads and writes: an order, an invoice, a report.
- **Pain** is what goes wrong or costs time, only as told or seen.
- **How it runs** is by hand, or the skill of the vault's own that runs it, named as `/skill`, with when and on whose computer.

**A process is work the business does for someone** (a customer, a supplier, an authority, its own people), as the person who does it names it. What keeps the vault itself running (intake, a scheduled run, a recurring check) is on the IT page or a checkbox in its area's actions, never a row, and a skill or a script adds no row by itself. **A row stands once the person who does the work has walked through it.**

The row is the summary and the page is where the process is read. Together they hold what ISO 9001:2015 clause 4.4.1 asks of each process: what starts it and what it ends in (Trigger → outcome), its steps in order (The route), who owns it, what it runs on (Systems), how it is measured (Measures) and what can go wrong (Risks); Pain is where it can improve.

Rows kept for fewer readers go in a `register-<name>.md` beside it, which counts as part of the register. Two sections may follow the table, each as the skeleton gives it: the register checked against a standard list of processes, and the business's own documentation it was read from.

## When something changes

What a change writes: the process's row, each new fact with who said it and when, and every page that states the old fact. A new skill of the vault's own is named on the row of the process it runs, where it runs one.

Then the dated line under the register's title (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
