# Rendering the brief (Step 6)

The terminal layout, filtered to the argument's sections.

````
# Daily Brief - <YYYY-MM-DD> - <vault name>

## 📊 Vault state
```
[P] ticketing-platform-replacement  ██████████ 14 open · 2 🔴 · 10 undated
[P] cashless-stadium-rollout        █████░░░░░  7 open ·         5 undated

[A] network (3 with open items)     ███░░░░░░░  4 open · 1 🔴 ·  2 undated
(+N more entities · M open)
```
**Totals:** N open · N 🔴 overdue · N upcoming · N waiting on others · N undated (N%)
**<Lifecycle>:** <Stage> N · <Stage> N · <Stage> N - `/para-pipeline` for the board

## 🗓 Agenda
**Today**
- <time> · <title> · <where/attendees> ·(source when useful)
**This week**
- <Dow DD> · <time> · <title>
*(+N upcoming · recurring: <cadences>)*

## 🎯 Now (5 of N)
1. 🔺 <task text> - [<scope>:<line>](<relative/path>#L<line>) · 📅 <date> (<Nd> ago)
2. ...
**Later:** N this week · N next 30 days · N later · N recurring · N waiting · N waiting on others (oldest N days) · N undated

## 🚩 Health flags
- <flag lines>
**Vault health:** <healthy | watch | needs care>
- <each signal of the scan's `health` at watch or care: what is wrong, with its figure> - <its `fix`>

## 💡 Ideas (N)
- <idea-name> - touched <YYYY-MM-DD> - <Stage line, when present>
- <idea-name> - touched <YYYY-MM-DD> - ⚠️ dormant 6+ months, retirement candidate

## 📥 Triage (N to process) - /para-triage
- [<filename>](triage/<filename>)
- [<folder>/](triage/<folder>/) - <N files>
- sign-in and security codes: N

---
**Next action:** <exactly one concrete step - see below>
````

**Later counts nothing already in Now**; its `this week` takes every 🔴, 🟠 and 🟡 item the cap leaves out. When Now is empty, the line renders alone, with no `🎯 Now` heading.

**The lifecycle line follows Totals**, one per lifecycle in the scan's `lifecycles`, zeros included; the board stays `/para-pipeline`'s.

**A triage item the scan's `triage_preview` marks `auth` is never listed**: it is counted on the codes line, which is omitted at zero ([connectors.md](../../para-shared/connectors.md#sign-in-and-security-codes)).

📊 Vault state shows the top 10 entities by open count, the rest on the `(+N more)` line, in a fenced block, projects first, then areas after a blank line: bars 10 wide, the row's `bar` in `█`, padded with `░`. In `all`, append one full section per bucket, each a complete list in the Now line format, after Health flags.

**Line rules:** one line per task; link text `<scope>:<line>`, or `<person>:<line>` from the scan's `person` field for a contact item. **A long task text is cut, never wrapped:** links and emphasis reduced to their text, then its bold lead, else its first clause, at most 100 characters. **A heading's `(N)` counts the items rendered under it.**

**A health line is read by someone who has never heard of the signal**: say what is wrong in plain words of the operator's language, never by the signal's name alone. In its `fix`, a command stays as typed and a quoted question takes their language too.

**Percent-encode every link target** (spaces, commas, `#`, `&`, brackets), never the link text.

## The entity scope

The buckets lead, and every open item renders in the Now line format.

````
# <entity> - <YYYY-MM-DD>

**[P] projects/<entity>** · N open · N 🔴 overdue · N upcoming · N waiting on others · N undated · actions.md touched <YYYY-MM-DD>

The bucket letter and path are the resolved entity's, `[A] areas/<entity>` for an area. An entity whose open items live in several files (a contact area such as `areas/network/`) renders `N files, latest touched <YYYY-MM-DD>` in place of the `actions.md` clause.

## 🔴 Overdue (N)
1. 🔺 <task text> - [<entity>:<line>](<relative/path>#L<line>) · 📅 <date> (<Nd> ago)

## 🟠 Today (N)
## 🟡 This week (N)
## 🔵 Next 30 days (N) · ⚪ Later (N) · 🔁 Recurring (N) · ⏳ Waiting (N) · Waiting on others (N)
## ❓ Undated (N)

## 🔗 Mentioned elsewhere (N)
- <task text> - [<other-scope>:<line>](<relative/path>#L<line>) · *lives in <other entity>*

## 🚩 Health flags
- <flag lines, this entity only>

---
**Next action:** <exactly one concrete step>
````

Rules specific to this scope:

- **The low-urgency buckets share one heading line** while each is small; any of them past five items gets its own section.
- **`🔗 Mentioned elsewhere` is not this entity's work.** It is the scan's `mentioned_elsewhere`, five lines then `(+N more)`. Its counts never join the header totals, and each line names the file that owns it.
- **The Next action still closes it**, chosen from this entity's own items only, never from `🔗 Mentioned elsewhere`.

**The Next action close.** Exactly one item (when Now is empty, the most Vision-advancing undated item), phrased as its first physical step ("Open X and check Y") and linked. Never a question.

## The review scope

A look back over the window, every number from the scan's `review` block. The entity scope renders the same layout, titled `# Review - <entity> - <start> to <end>`.

````
# Review - <start> to <end> - <vault name>

**N done · N dropped · N slipped · N moved · N decisions** over <the last 7 days | the last 30 days | since <start>>

## ✅ Done (N)
**[P] <entity>** (N)
- <task text> - [<scope>:<line>](<relative/path>#L<line>) · ✅ <date>
*N closed items carry no completion date, so no window counts them.*

## ❌ Dropped (N)
- <task text> - [<scope>:<line>](<relative/path>#L<line>) · <reason> · ❌ <date>

## ⚠️ Slipped (N)
- <task text> - [<scope>:<line>](<relative/path>#L<line>) · 📅 <date> (<N>d late)

## 🔀 Moved
**<Lifecycle>:** N - <name> to <Stage> <date> · <name> to <Stage> <date>, closed

## 🧱 Stuck
- N overdue, the oldest: <task text> - [<scope>:<line>](<relative/path>#L<line>) · 📅 <date> (<N>d ago)
- No next step: <entity> · <entity>

## 🧭 Decisions (N)
- <date> · <entity>: <entry text> - [<scope>:<line>](<relative/path>#L<line>)

---
**Next action:** <exactly one concrete step>
````

- **Done groups by entity**; an archived entity's row adds `(archived)`, and a contact's close is linked by `<person>:<line>` as in Now.
- **The italic count line renders whenever `undated` is above zero**, whatever the window holds. Dropped, which is never part of Done, takes the same line for its own.
- **A `since` window starting before last month** adds under Done that a deep clean removes older closes once their value lives elsewhere (the vault's `writing-actions.md`), so the count is a floor.
- **Moved leads with its count**, one line per declared lifecycle and a quiet one included (`**<Lifecycle>:** nothing moved`); a terminal or closed move says so. The board stays `/para-pipeline`'s.
- **Stuck names `oldest`** and at most three entities with no next step, plus a count.
- **Moved stays when empty**; with nothing in the window at all, the count line alone says so.
- **The Next action** is the first step on the oldest slipped item, else on Stuck, by the rule above.

**For one entity, close by offering a status update** the operator can send: one line after the Next action, `Draft a status update for <entity>?`. On a yes, draft it in chat per [para-shared/drafting.md](../../para-shared/drafting.md), each recipient's address from their contact card: what was done (from Done, in plain words), what is next (the entity's soonest open items), and what we need from you (the open items waiting on the recipient's side, a paragraph omitted when none is). No links, counts, flags or undated closes.
