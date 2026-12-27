---
name: para-daily-brief
description: Produce a vault-state dashboard from the current vault - open actions per project and area, health flags, latest ideas, agenda - closing on one concrete next action, with a visual dashboard artifact where the harness supports it. Naming one project or area scopes the brief to it; `review` reports what closed, slipped and moved in a window. Use when user asks "what should I work on today" (the full brief, not the `today` scope), "what's overdue", "where does <project> stand", "what did I get done this week", or types /para-daily-brief [today|week|overdue|all|review|<entity>].
allowed-tools: Bash(python3 *), Bash(py *), Bash(pwd *), Glob, Grep, Read, Write, Artifact, ArtifactData, mcp__claude-artifacts__guide, mcp__claude-artifacts__list_artifacts, mcp__claude-artifacts__read_artifact, mcp__claude-artifacts__publish_version, mcp__claude-artifacts__publish_files, mcp__claude-artifacts__declare_capabilities, mcp__claude-artifacts__db_get, mcp__claude-artifacts__db_write_files, ToolSearch, mcp__google-workspace__list_calendars, mcp__google-workspace__get_events
argument-hint: '[today|week|overdue|all|<entity>|review [week|month|since <date>] [<entity>]] [--test]'
---
<!-- reviewed with: claude-opus-5-5 -->

# Daily Brief

**The goal: the operator sees where the vault stands and leaves with one next action:** which projects and areas carry the open work, what is due, what is quietly rotting, and which ideas are waiting. **Write for an operator who has not seen this skill**: plain sentences and the vault's own entity names.

## Arguments

One optional scope. The five scope words count only as the operator typed them after the command: one lifted from a sentence ("what should I work on today?") is prose and the default view renders, except that a request to look back ("what did I get done this week?") is `review`. An `<entity>` is one to three words or a `projects/<name>` / `areas/<name>` path; any other leftover argument follows [para-shared/operating-discipline.md](../para-shared/operating-discipline.md#arguments).

| Arg | Renders |
|---|---|
| *(none)* | 📊 Vault state + 🗓 Agenda + 🎯 Now (max 5) + Later counts + 🚩 Health flags + 💡 Ideas + 📥 Triage + **Next action** close + the visual dashboard |
| `today` | 🗓 Agenda (today) + 🎯 Now (overdue + today only, max 5) + 📥 Triage + Next action; no dashboard |
| `week` | 🗓 Agenda (today + week) + 🎯 Now (max 5) + Later counts + 📥 Triage + Next action; no dashboard |
| `overdue` | 🔴 Overdue only, **uncapped**; no Agenda, no dashboard |
| `all` | The default view plus every bucket as a full list, dashboard included |
| `<entity>` | **One project or area, uncapped**: its open work by bucket, its own health flags, Next action; nothing vault-wide |
| `review [week\|month\|since <date>] [<entity>]` | **A look back** over the window (`week` when none is named): ✅ Done · ❌ Dropped · ⚠️ Slipped · 🔀 Moved · 🧱 Stuck · 🧭 Decisions, then Next action; for one entity, the offer of a status update. No dashboard |
| `--test` | Test run, see [para-shared/test-run.md](../para-shared/test-run.md). |

Sections with no content are omitted.

## What the brief is built from

One scan from the vault root, per [para-shared/scripts.md](../para-shared/scripts.md), passing `--entity` only under an entity scope and `--review` only under `review` (`since <date>` passes the date):

```bash
# Windows: py -3
python3 "<this skill's base directory>/scripts/brief_scan.py" --vault . --model <your own model id> [--entity <name>] [--review week|month|YYYY-MM-DD] [--today YYYY-MM-DD] > <scan output path>
```

- **The scan holds every count and every signal computed from files.** Which health flags are worth a line, the ideas, the Vision read, triage and the agenda: [references/signals.md](references/signals.md). Layout, line rules and the single Next action close: [references/output.md](references/output.md).
- **An entity scope** (an argument, or what follows `review` and its window, that is not a scope word and reads like an entity name) is decided by `entity.status` alone. `resolved`: every count is already scoped to its `match`, with `mentioned_elsewhere` beside them. `ambiguous`: list `candidates`, one per line, and ask which; **never pick**. `elsewhere`: the name is an idea or sits in `archive/`; report where it lives, with no task list. `unresolved`: say so, offer `nearest`, and **never fall back to the whole vault**.
- **`review`** renders the scan's `review`, for the vault or the resolved entity, per [output.md](references/output.md#the-review-scope); of the signals only the Vision read applies.
- **Now** is 🔴 + 🟠 (recurring items overdue or due today included) + 🟡, sorted: overdue and due-today before merely upcoming, then priority descending (🔺 to 🔼 to none to 🔽 to ⏬), then a `📅` before a `⏳` and a one-off before a recurring item, then date ascending, then **Vision alignment** as the tiebreak; Vision never overrides a real deadline. **Capped at five**: the rest are one-line **Later** counts, and where overdue and due-today items alone exceed five they take the whole list, with `*(run /para-daily-brief overdue for the full list)*`. Fewer than five: show what exists, never pad from Undated.
- **The visual dashboard**, default and `all` scopes only: `scripts/render_dashboard.py` from the scan and a small judgment file, per [references/dashboard.md](references/dashboard.md), published per [para-shared/pages.md](../para-shared/pages.md).

## Strict rules

- **Rewrite no vault file**: no fixing markers, inventing dates, ticking or grooming. The health flags point at `/para-deep-clean`; a review and its status update go to chat.
- **Do not dedupe** the same task in two files: show both.
- **Never invent a meeting, time or attendee**: render only what the calendar or `meetings.md` holds.
- **Leave out `**Status:**` lines** from action files.
- **Every marker case is the scan's**: render the `lane` it returns; a task carrying `malformed_date` reads "(malformed date)". A recurring item without a date counts in Recurring; in `all`, it shows "next: -".
- **No action files:** with an empty or absent `triage/`, say `No action-bearing files found in <cwd>.` and stop; with a populated one, render only 📥 Triage. **An entity with no open items:** `<entity> has no open actions.` with its file link and last-modified date, and stop.
