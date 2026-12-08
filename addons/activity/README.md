# Module: activity

Record how a vault is actually used, so the vault can be improved against evidence instead of impressions. A module is a **function a vault adds beside whatever it is about**, and this one is a ledger a hook writes. Nothing in the kit reads it: it is the vault's own record.

```
Claude Code session  ──▶  hook: activity.py  ──▶  <vault>/resources/logs/sessions/*.jsonl
```

Git tells you what changed in a vault. This tells you what someone **asked for**, which skills they reached for, where a session failed, and what they never touched at all. Those are different questions, and only the second one improves the product: a skill nobody invokes and a `triage/` that fills while `/para-triage` is never run are both invisible to a commit log.

**Opt-in, deliberately.** No vault gets it by bootstrapping. It is installed by a decision, per vault, by someone who has said what it collects to everyone it collects from. A knowledge vault that quietly logs its readers would be a worse product than one with no telemetry at all. It runs on Claude Code only: the ledger is its hooks.

## What it adds

1. **A fixed file** ([`para-os/activity.md`](para-os/activity.md)): `## Activity ledger`, stating that the vault records its use, where the ledger lives, and that no skill and no hand edit changes a ledger file.
2. **The ledger script** ([`pipeline/activity.py`](pipeline/activity.py)), copied into the vault's `resources/scripts/`. Its `para-os-integration: activity` marker puts it in `/para-upgrade`'s drift check like any integration.

## When it earns its place

- A **team** shares a vault and you maintain it for them. The most valuable thing in the ledger is the capabilities nobody used once.
- You are **rolling para-os out** to people who did not build it, and the first weeks are the only chance to see the unlearned version of the system.
- You maintain a vault **for yourself** and want the same answer about your own habits. It works unchanged.

It earns nothing on a vault nobody else touches and nobody is improving. Skip it there.

## Prerequisites

- **Python 3.9+**, no packages, as `py` or `python3`.
- **Claude Code**, terminal or the Desktop app's Code tab. Both read the same project settings, and hooks fire in both.
- **The people using the vault know it is on.** Not a technical prerequisite. See [What to tell people](#what-to-tell-people).

## Setup

1. Run the installer from the para-os clone, at the commit `/para-upgrade` measures the vault against (its scan's `clone.commit`; `origin/stable` when left out):

   ```bash
   # Windows: py -3
   python3 <clone>/addons/activity/pipeline/activity_install.py --vault <vault> --commit <commit>
   ```

   It adds the module to the vault's `CLAUDE.md`, copies `para-os/activity.md` and `activity.py`, merges [`pipeline/hooks.json`](pipeline/hooks.json) into `.claude/settings.json`, adds a row to the scripts README's file table where the vault keeps one, and proves the hook records through every shell it finds (the Windows form below, started directly). The hooks' one command runs in `sh`, Git Bash and PowerShell alike and tries `py -3`, then `python3`: the first that starts takes the event, and the other finds nothing left to read. Where everyone who works in the vault is on Windows, add `--platform windows`: each hook then starts `py -3` itself, with no shell, so a PC without Git Bash opens its sessions without Claude Code's warning that a hook ran in PowerShell. `--platform any` puts the shared command back. Run again, the installer keeps the form the vault has and changes nothing; with `--check` it lists what an installed vault has drifted from, and writes nothing.

2. Each person accepts the **workspace trust prompt** once, the first time they open the folder. Project hooks do not run before that. It is stored per folder per machine, so it is a first-open step, not a recurring one. Say so in the walkthrough or it reads as a security warning about your own vault.

3. Verify before trusting it: open a session, ask one thing, then look for a file in `resources/logs/sessions/`. No file means the hook did not fire, which is nearly always step 2.

## Configuration

Optional `resources/scripts/activity.config.json`, beside the script:

```json
{ "record_prompts": true, "prompt_max_chars": 500 }
```

| Key | Default | Effect |
|---|---|---|
| `record_prompts` | `true` | Record what people typed. Setting it `false` keeps the structural signal - which skills, which files, what failed - and drops the words: a prompt that opens with a slash command still records that command alone, since `/para-triage` is an invocation rather than something someone said |
| `prompt_max_chars` | `500` | Truncation. A prompt's first lines carry the intent |
| `record_touched` | `true` | The `touched` scan below. Set `false` to drop it and get the un-scanned behaviour |
| `touched_max_files` | `40` | Cap on paths listed in one line. The uncapped count survives as `touched_total` |
| `touched_slack_ms` | `2000` | How far before the tool's own start the window reaches, covering this hook's start-up. Raise it on a slow machine; every extra second widens the window for a false positive |
| `record_summary` | `true` | The `SessionEnd` summary below. Set `false` to drop it |
| `retention_days` | `30` | Days of ledger kept: each session start deletes the session files of older days. `0` keeps every day, and so does a value that is not a whole number or a config file that does not parse |

Each person can also keep their own words out of a shared ledger with `{"record_prompts": false}` in `~/.paraos/activity.json`, on their own machine and outside the vault. Only `record_prompts` is read from it, and the stricter of the two files wins.

## What it records, and what it refuses to

One JSONL line per event: timestamp, event name, session id, prompt id, the prompt, the tool name, what the tool was pointed at, duration, permission mode, and how the session ended. For a skill or a subagent, "what it was pointed at" is the skill or agent **name**, since `Skill` alone says a skill ran but never which.

### `touched`: the files a script wrote

Keeping only a command's first token leaves a wide gap. A script run through Bash writes files the hook never sees, so a run that wrote sixty files is recorded as `py`, and those files look never written.

So on any completed tool call that does not already name its own path, the hook asks the filesystem which vault files moved while the tool was running, and records them as `touched` (with `touched_total` when the list is capped). The tools in `PATH_NAMING_TOOLS` are skipped: they already name their file, and scanning them would make one edit look like two.

This stays inside the privacy rule - a path, never content, and only inside the vault - and it costs one directory walk per scanned tool call, about 25 ms on a 330-file vault. The tools in `READ_ONLY_TOOLS` are skipped as well, which is not an optimisation: on a synced library something lands a file every few seconds, so scanning a read is a machine for attributing other people's writes to whoever was reading at the time.

**It is inferred, not observed, and the field name says so.** The window is the tool's own duration widened by `touched_slack_ms`, so on a synced library a file that another person's sync client landed inside that window looks exactly like one this call wrote, and a long-running command widens the window further. Read `touched` as evidence of what changed, never as proof of who changed it. `resources/logs/` is excluded, or the hook would report its own log on every call.

### `summary`: what the session did, because `reason` cannot say

`SessionEnd` carries a `reason`, and it belongs to the harness, not to this script. Its documented values are `clear`, `resume`, `logout`, `prompt_input_exit` and `other`, and **a client is free to report `other` for every ending** - one did, for every session in a real ledger, which left "how did sessions end" unanswerable from it.

No amount of care here makes that field vary, and inventing a livelier value would be fabricating data. So `reason` is still recorded exactly as received, and alongside it the `SessionEnd` line now carries a `summary` counted from the session's own ledger file:

| Field | Meaning |
|---|---|
| `prompts` | Distinct requests, counted **per `prompt_id`** - a slash command fires both a `UserPromptExpansion` and a `UserPromptSubmit` under one id, and counting the pair would double every skill invocation |
| `tools` | Tool calls, failures included |
| `writes` | Calls that changed a file, `touched` included, so a script's work still counts |
| `failures`, `denials` | `PostToolUseFailure` and `PermissionDenied` counts |
| `duration_s` | First event to session end |
| `last_prompt_tools` | Tool calls after the final prompt |

`prompts: 0` is the one that matters most in practice: a client opens a session per window or tile, so a session count computed from file names is a multiple of the sessions anyone worked in. Stated as a field, a reader excludes them by one number instead of inferring it.

`last_prompt_tools: 0` says the final request produced no tool call. That is a fact and not a verdict: a question answered in prose looks identical here to one abandoned.

A prompt is recorded as typed, except that a path outside the vault becomes `<outside the vault>`, a URL's query string `[redacted: query]` and an access key or other token `[redacted: token]`. A password typed as plain words is still recorded, so switch `record_prompts` off where that is a real risk.

Three refusals, each closing a way this could quietly become surveillance:

- **`tool_response` is never written.** It carries file contents. The ledger records that someone read `areas/network/x.md`, never what the file said.
- **A Bash or PowerShell command keeps its first token and loses the rest.** `curl` survives; the URL and the bearer token in it do not. A command line is exactly where a credential gets pasted by accident.
- **An unrecognised tool records its name only.** An MCP call's arguments can hold a mail body, and a list of keys that look safe today is a list that rots. Silence is the default; file tools are the exception.

The **full session transcript is not read**, though every hook event names its path. Doing so would be the richest source available and a different bargain entirely: "what you asked the vault to do" is not "everything you said". If you ever want it, ask the people first.

## Where the log goes

`<vault>/resources/logs/sessions/YYYYMMDD-<user>-<session>.jsonl`, one file per session per person per day. Several people syncing one folder cannot share one append target: that produces conflict copies, not a log.

Parallel tool calls fire their hooks at once, and neither Windows nor a synced drive keeps two appends to one file apart: lines land on each other and others vanish. So each hook takes a lock in its own machine's temp folder (`paraos-activity`) before it appends, which works because a ledger file is only ever written from one machine. A lock still held after five seconds is ignored, a lock that cannot be made at all lets the line through unlocked, and a session's start deletes lock files two days old.

This is machine output living inside a human vault, which the [scripts convention](../../base/resources/scripts/README.md) otherwise avoids by putting runtime state under `~/.paraos/`. It is deliberate and it is the only choice that works: state outside the vault never reaches the person maintaining it. What keeps it honest: the files are small and machine-readable rather than something a reader must skim.

If the vault has a git mirror, exclude `resources/logs/` from it. The files arrive through the sync anyway, and vault history should record decisions, not keystrokes.

## What to tell people

Whoever uses the vault should hear this before the first session, in their words, not yours:

- What is recorded: what you ask, which tools run, what fails. Not file contents, not your conversation.
- Why: to fix the parts of this that do not work, which is otherwise guesswork.
- Where it lives: in your own vault, in your own tenant. Readable by everyone who can open the vault folder, so in a shared vault by every writer.
- How long it is kept: the number of days the vault's `retention_days` says, in the vault's folder. A copy that git or a drive's version history already holds stays there.
- What it is not: an audit of individuals or a measure of anyone's output.

If any of that is uncomfortable to say plainly, that discomfort is the finding, and the honest move is not to install this.

## Removing it

Only on the keeper's word, and only while no session is open in the vault on any machine.

1. Run the installer with `--remove`:

   ```bash
   # Windows: py -3
   python3 <clone>/addons/activity/pipeline/activity_install.py --vault <vault> --remove
   ```

   It takes the hooks out of `.claude/settings.json` first, then the module out of `CLAUDE.md` and the row out of the scripts README, and deletes `activity.md`, `activity.py` and `activity.config.json`. A settings file it lists under `elsewhere` still holds an activity hook: take it out there by hand.

2. Delete `resources/logs/sessions/`, in the vault and in its mirror.
