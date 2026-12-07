---
name: para-security
description: Measure the business's IT against the NIST Cybersecurity Framework 2.0 from its IT page - a Current Profile of every outcome of the framework with its evidence, what nobody has seen kept as not known, a count by Function a script computes, the gaps as actions in the IT area, and a walk-through that closes them one system at a time. Use when the user asks "how secure are we", "give me a security score", "check our security against a standard", "what should we fix first", "walk me through securing <system>", or types /para-security [score|<system>].
allowed-tools: Bash(python3 *), Bash(py *), Bash(pwd *), Glob, Grep, Read, Edit, Write, WebFetch, AskUserQuestion
argument-hint: '[score|<system>] [--test]'
---
<!-- reviewed with: claude-opus-5-5 -->

# Para security

For a vault that declares the it module. It follows the framework's own five steps for a profile: scope it, gather what is known, create it, turn the gaps into an action plan, and update it as the plan is carried out. The page is `areas/it/security.md`, shaped by the vault's `.claude/rules/security-profile.md`: read that before writing a row.

## Arguments

| Arg | Does |
|---|---|
| *(none)* | The full run: bring the profile up to date, count it, propose the gaps as actions |
| `score` | Read-only: scan and report where the profile stands, Steps 1 and 5 |
| `<system>` | The walk-through for one system of the IT page, matched on its name |
| `--test` | Test run, see [para-shared/test-run.md](../para-shared/test-run.md). |

A leftover argument follows [operating-discipline.md](../para-shared/operating-discipline.md#arguments).

## Procedure

### Step 1: Scan

Resolve and verify the vault root per [operating-discipline.md](../para-shared/operating-discipline.md#defer-to-the-vault), then one call, per [para-shared/scripts.md](../para-shared/scripts.md):

```bash
# Windows: py -3
python3 "<this skill's base directory>/scripts/security_scan.py" scan --vault <root> [--today YYYY-MM-DD] > <scan output path>
```

- **No `areas/it/brief.md`**: stop. The profile is judged from the IT page, which `/para-upgrade --add it` sets up.
- **`exists` false**: under `score`, say no profile has been started and stop. Otherwise say who may read the page before making it, in a vault several people write, then run the same script with `create` in place of `scan` and scan again.
- **`problems`**: settle each before any count is reported, since a row it names may be left out of the figures; under `score`, report them beside the figures. An outcome reworded or missing takes its text back from `csf_core.json` beside the script.

### Step 2: Scope and gather

Where Scope says "not known", propose it from the IT page (the business, its people, the systems of the Systems table, the devices the work runs on) and ask once. Then read the IT page, the security rules page, the connections page, each system's own page and the IT area's actions, and judge every outcome that is "not known" or whose evidence a later change has overtaken. **How a row is judged: [references/judging.md](references/judging.md).** A judged row is written by the script's `judge --rows <file>`, the file as its docstring gives it.

### Step 3: Ask what no file shows

Put what is still "not known" to the operator, grouped by system, per [para-shared/asking.md](../para-shared/asking.md), each question with a "not sure" that keeps the row at "not known". A setting on a device or in an account is the operator's to look at: give the command or the path through the screens, and take what they report. Each answer goes first to the IT page, where it has a cell, with who told it and when; the profile row then links there.

### Step 4: Count

Run the script with `count`: from a new scan it writes the Score table, the History row and the dated line, and prints that scan. Then write the Tier.

### Step 5: Report, and the gaps as actions

Report per [references/judging.md](references/judging.md#the-report). Under `score` stop there. Otherwise propose the action plan and write it only on a yes: every outcome in the target that is not met, grouped into actions one sitting can close (one system, or one kind of fix), in the IT area's `actions.md` as `.claude/rules/writing-actions.md` shapes them and under its cap, the rest in its Backlog. Order them by what a break-in there would open: first the accounts that unlock others (mail, the domain's DNS, the password manager, an administrator), then backups and their restore, then written rules and training. An action already open for a gap gets the gap added, never a twin.

### The walk-through

For `<system>`, or when the operator takes the offer: one step a message, each with where to click, then wait for what they saw. Take the steps from the vendor's own help page, fetched now, never from memory: sign-in screens change. Write each result to the system's row on the IT page, then `judge` the profile rows that rest on it, and close with `count` and its `history.change_points`.

## Strict rules

- **Never call the business safe, secure, compliant or good enough.** The report is a profile against a named standard: what is evidenced, what is not, what nobody has seen. It is a self-assessment, not an audit or a certification, and says so.
- **What nobody has seen is "not known"**, never met on a vendor's default and never failed on a guess.
- **Never write a figure the scan did not count.**
- **Never ask for, repeat or write a password, a key, a PIN or a recovery code.** The pages hold where each is kept and who has it. One pasted into the chat is not written anywhere: say it should be changed.
- **Never sign in to a system or read a device's settings to check them**, unless the operator says yes for that system in this run.
- **The profile and the report stay in the vault**: no published page, no shared document, no message.
- **The outcome text is NIST's.** A row is judged, never reworded.
