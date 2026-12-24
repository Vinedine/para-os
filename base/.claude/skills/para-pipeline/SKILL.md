---
name: para-pipeline
description: Render the board for every lifecycle the vault declares - each entity at its stage with days in stage, its next dated step and where it came from, the flags for what has stopped moving, the counts by stage and the quarter's metrics - closing on one next action. Use when the user asks "where does the pipeline stand", "what is in the funnel", "which deals have gone quiet", "what stage is <name> at", "show me the property pipeline", or types /para-pipeline [<lifecycle>].
allowed-tools: Bash(python3 *), Bash(py *), Bash(pwd *), Glob, Grep, Read, Artifact, mcp__claude-artifacts__guide, mcp__claude-artifacts__list_artifacts, mcp__claude-artifacts__read_artifact, mcp__claude-artifacts__publish_version, mcp__claude-artifacts__publish_files, mcp__claude-artifacts__declare_capabilities, mcp__claude-artifacts__db_get, mcp__claude-artifacts__db_write_files
argument-hint: '[<lifecycle>] [--test]'
---
<!-- reviewed with: claude-opus-5-5 -->

# Para pipeline

**Read-only**: it reports, and the operator moves the entity. Every line uses the vault's own entity and stage names, never a scan field's.

## Arguments

| Arg | Renders |
|---|---|
| *(none)* | Every declared lifecycle in turn: board, flags, counts, metrics, one closing next action |
| `<lifecycle>` | One lifecycle, matched on its heading noun (`deal`) or its heading text (`Deal lifecycle`), case-insensitively. Everything else is the same |
| `--test` | Test run, see [para-shared/test-run.md](../para-shared/test-run.md). |

A leftover argument follows [operating-discipline.md](../para-shared/operating-discipline.md#arguments), a lifecycle name being one or two words; prose naming a lifecycle noun ("the property pipeline") makes that noun the argument, passed even where it matches no declared lifecycle.

## Procedure

### Step 1: Scan

Resolve and verify the vault root per [operating-discipline.md](../para-shared/operating-discipline.md#defer-to-the-vault), then one call, per [para-shared/scripts.md](../para-shared/scripts.md):

```bash
# Windows: py -3
python3 "<this skill's base directory>/scripts/pipeline_scan.py" --vault <root> [--lifecycle <name>] [--today YYYY-MM-DD] > <scan output path>
```

Pass `--lifecycle` only under a lifecycle scope. **Exit 3** (`no such lifecycle`, with the `declared` list): where one lifecycle is declared, say on the first line that the name matches none, then scan without `--lifecycle` and render it; where several are, ask which was meant, naming them, and stop: no board renders in the same reply. **An empty `lifecycles` has nothing to render**: say so in one line, name the two places a lifecycle comes from (a flavor, a module), and stop.

### Step 2: Render

Word what the scan computed into the board, the flags, the counts, the metrics and the one Next action. **Layout and rules: [references/render.md](references/render.md).**

### Step 3: The page

Without a lifecycle argument, and only where the vault declares a page for `para-pipeline`: build it from the scan output and publish it, per [para-shared/pages.md](../para-shared/pages.md#a-page-the-vault-declares).

## Strict rules

- **Never invent a stage, a date or a next step.** Unknown stays unknown, and a missing step is flagged.
- **Never score, weight or forecast.** The one ordering beyond stage and days is the By value line, by stated Value, unweighted. No probability, conversion rate or funnel percentage.
- **A value figure is internal.** It renders in the terminal, never into a page or anything shared outside the vault.
