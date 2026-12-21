---
paths:
  - "areas/it/*.md"
---

# System page

**Order:** fixed.

A page for one system that needs more than its row on the IT page: how it is laid out, what goes in and out of it, what to know before changing it. It sits beside the IT page as `areas/it/<system>.md`, linked after the system's name in its row: `**Webshop** ([how it is laid out](webshop.md))`. What the system is used for, who owns it and how it is protected stay in its rows.

These paths also match the IT page and the connections page, which this shape does not govern: **it governs only a page a row of the Systems table links**.

## The shape

```
# <System>

_Last checked: YYYY-MM-DD._

<What it is, and what this page reads it from: what was seen on screen, its public documentation, what was told.> What it is used for, and who looks after it: the [IT page](brief.md#systems).

## Before you change it

- <What breaks it if forgotten, or a standing decision with its reason> (<seen or told, YYYY-MM-DD>).

## Where it runs

- **<Web address, server or host>:** <where it runs> (<seen or told, YYYY-MM-DD>).

## What it holds

| Part | What it carries | Seen in |
|---|---|---|

## Ways in

| What | Who | How | Source |
|---|---|---|---|

## Ways out

| What | To | How | Source |
|---|---|---|---|

## To confirm

- <One open question per line.>
```

- **Every fact says where it came from**: seen on screen, a public document, "told by <name>, YYYY-MM-DD", or "(inferred)".
- **Ways in and Ways out** name the other system or party as the IT page spells it, and each one that carries something between two of them has its row in the IT page's data flows; How opens on Automatic, By hand, Planned or To confirm, as there.
- **The dated line** holds its date only, as on the IT page.

## Placeholders

A section with nothing in it yet keeps its heading and one line, "not known"; one that cannot apply (a system with nothing going out) says so in one line.
