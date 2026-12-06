---
paths:
  - "areas/it/security.md"
---

# Security profile

**Order:** fixed.

The business's Current Profile under the NIST Cybersecurity Framework (CSF) 2.0: how far it achieves each outcome of the CSF Core, on one page beside the IT page. `/para-security` creates it, counts it and turns its gaps into actions; a session that changes what a row rests on updates that row, as `it-pages.md` says.

## The shape

```
# Security profile

_Last checked: YYYY-MM-DD._

How <the business> measures against the NIST Cybersecurity Framework (CSF) 2.0, outcome by outcome: a self-assessment from the [IT page](brief.md) and what its people told and showed, not an audit and not a certification. What it calls for: [actions.md](actions.md).

## Scope

- <What the profile covers: the whole business or a part of it, which people, devices and systems, and what it assumes.>

## Score

| Function | In target | Evidenced | If not known proves met |
|---|---|---|---|

<The Tier, with the sentence of the framework that fits.> NIST publishes no score for the CSF: the figures are a count over its outcomes, a met as one and a partly as a half.

### History

| Date | Evidenced | If not known proves met | Met | Partly | Not met | Not known | Out of target |
|---|---|---|---|---|---|---|---|

## Current profile

### <Function> (<ID>)

#### <Category> (<ID>)

| Outcome | Status | Evidence | Target |
|---|---|---|---|
| **<ID>** <the outcome, as NIST words it> | <met, partly, not met or not known> | <what shows it, and where> | <yes, or no: reason> |
```

- **One row per outcome of the Core**, its ID and its words NIST's: never reword, add or drop one. A national or sector list the business must also answer to gets a page of its own, in this shape.
- **What nobody has seen is "not known"**: a vendor's default, a setting assumed, a rule remembered but written nowhere. It is neither a pass nor a fail.
- **Evidence says what shows the status and links where the fact is kept**, the row of the IT page, the connections page or the security rules page, never the fact a second time. A fact with no cell there carries its own source, as on the IT page: seen on screen, a document, "told by <name>, YYYY-MM-DD", or "(inferred)".
- **Target** is `yes`, or `no: <reason>` for an outcome the business does not aim for, which leaves every count.
- **Score and History hold what the scan counted**, never a figure worked out by hand.
- **Never a password, a key or a recovery code**: only where it is kept and who has it.
- **The page lists every gap, so it stays in the vault**: never on a published page, in a shared document or in a message.
- **The dated line** holds its date only, as on the IT page.

## Placeholders

An outcome nobody has judged says "not known" with no evidence. A Scope not agreed yet says "not known" in one line.
