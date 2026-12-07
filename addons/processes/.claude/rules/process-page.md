---
paths:
  - "resources/processes/*.md"
---

# Process page

**Order:** fixed; a section the process needs (what one role does for one item, where a running total is kept) goes after The route.

The page of one process: how it runs today, step by step, as the person who does the work showed it. It sits beside the register as `resources/processes/<process>.md`, the process's name in its row linked to it.

These paths also match the register, which this shape does not govern: **it governs only a page a register row links**.

## The shape

```
# <Process>, today

_Last checked: YYYY-MM-DD._

How <the process> runs, as <who> showed it on YYYY-MM-DD, read together with <the business's own documentation>. <What was seen, on how many cases, and what has not been walked through yet.> <Volume, with its source.>

## In one line

| Suppliers | Inputs | Process | Outputs | Customers |
|---|---|---|---|---|

## The flow

[![<One or two sentences for someone who cannot see the picture: the lanes, and the route from start to end.>](<process>-flow.svg)](<process>-flow.svg)

In BPMN 2.0: [<process>.bpmn](<process>.bpmn), which is the source.

## The route

1. <A step, who takes it, and where that was told or seen.>

## The data per step

| Step | Who | System | Uses | Produces |
|---|---|---|---|---|

## Measures

- **<Volume>** (<source>).
- **<Time per item>** (<measured, or whose estimate>).
- **<The share that goes wrong, and how>** (<source>).
- **<A target the business holds the process to>** (<who set it>).

## Risks

| What can go wrong | What it costs | What catches it now |
|---|---|---|

## Against <the business's own documentation>

**Where the two agree:** <what both say>.

**Where they differ:** <each point: what the documentation says, and what was seen>.

**What the documentation does not cover:** <what only the walk-through showed>.

## Still to confirm

- <One open question per line.>

## A worked example: <the case>

<One real case followed end to end, numbered by step.>
```

- **The page is checked by walking through it with the person who does the work.** A correction changes the page; the record of that meeting stays as it was.
- **System** names each system as the IT page spells it, where the vault keeps one.
- **The flow** is BPMN 2.0 (ISO/IEC 19510), kept light: a lane per role, tasks, exclusive decisions, start and end events, and a link event for a loop. What is still to confirm is a note on its step. The `.bpmn` file opens and changes in any BPMN editor (Camunda Modeler, bpmn.io). The picture is drawn from it with `resources/scripts/bpmn-draw.py <process>.bpmn --write`, never by hand: the script first lays out a file that holds the process and no diagram yet.
- **Measures and Risks** hold only what was told, seen or counted, each with its source: a risk nobody catches says "nothing" in its last cell. They are what ISO 9001:2015 asks a process to be monitored by (clause 4.4.1 c) and to address (clauses 4.4.1 f and 6.1).
- **The dated line** holds its date only, as on the register.

## Placeholders

A target nobody has set is left out of Measures rather than invented. With no documentation of the business's own, `## Against` says so in one line and names what the page was set against instead. A worked example whose prices or names may not leave its entity stays in that entity's folder, and the section goes.
