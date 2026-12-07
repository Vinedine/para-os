# Module: processes

For a vault that keeps track of how the work of a business runs: its key processes, each in one row with a page of its own and its flow drawn in BPMN, and which of them a skill has taken over. A module is a **function a vault adds beside whatever it is about**: this adds the process register, the page of each process, the script that draws its flow, and the rule that keeps them current. It needs no skill of its own.

It pairs with the [it](../it/) module, which keeps the systems these processes run on. Each works alone; with both, an own skill is named on the row of the process it runs, else on the IT page.

## What it adds

1. **A fixed file** ([`para-os/processes.md`](para-os/processes.md)): where the register is, and the trigger: a session that changes how a process runs updates its row and its page.
2. **Two rule files**, loaded with the files they govern: [`process-register.md`](.claude/rules/process-register.md), what counts as a process, what each column holds and what a change updates, and [`process-page.md`](.claude/rules/process-page.md), the shape of a process's page, as the person who does the work showed it.
3. **A skeleton file** ([`skeleton/`](skeleton/)): the register `resources/processes/register.md`, to fill in, with two optional sections: the register checked against the APQC Process Classification Framework, and the business's own documentation it was read from. `/para-upgrade` lists it while the module is being adopted, never over a register the vault already has, and never compares it after.
4. **The flow script** ([`pipeline/bpmn-draw.py`](pipeline/bpmn-draw.py)): draws `<process>-flow.svg` from the `<process>.bpmn` beside a page, the file's digest inside it, and first lays out a file that holds the process and no diagram yet, so the `.bpmn` stays the one source and a file arranged in a BPMN editor keeps its layout. Its `para-os-integration: processes` marker puts it in `/para-upgrade`'s drift check.
5. **A check in `/para-deep-clean`'s scan**, run only where the module is declared: the register missing, a flow drawn from an older `.bpmn` or not drawn, a process page with no `.bpmn` beside it, a skill a row names changed after the register's dated line, and a dated line missing or holding more than its date. A `register-<name>.md` beside the register counts as part of it.

## The standard it follows

The register and a process's page hold what [ISO 9001:2015](https://www.iso.org/standard/62085.html) clause 4.4.1 asks a business to determine for each process, so a quality audit or a handover starts from them:

| ISO 9001:2015, 4.4.1 | Where it is kept |
|---|---|
| a) inputs and outputs | Trigger → outcome; the page's In one line |
| b) sequence and interaction | The page's The route and The flow; Systems |
| c) criteria, measurement and indicators | Volume; the page's Measures |
| d) resources | Systems, Documents; the page's The data per step |
| e) responsibilities | Owner; who takes each step on the page |
| f) risks and opportunities | The page's Risks; Pain |
| g, h) evaluate and improve | Pain, How it runs; the page's Against and Still to confirm |

A process page's flow is drawn in BPMN 2.0, the notation published as ISO/IEC 19510, so any BPMN editor opens it.

The register's optional check against the [APQC Process Classification Framework](https://www.apqc.org/process-frameworks) (cross-industry) names its version, as the framework's numbering changes between versions. Neither is a certification: the pages record how the work runs today.

## What the vault supplies

- **Its processes**, each walked through with the person who does the work, and the business's own words for its phases.

## Setup

An existing vault adopts it with `/para-upgrade --add processes`, which runs these steps, each on its own yes:

1. **Ask whether the vault already keeps a list** of how its work runs, under any name. Its rows move to the register, and the old page keeps one line pointing there.
2. **Declare it**: add `processes` to the `**Modules:**` line under the `**Type:**` line of the vault's `CLAUDE.md`, writing that line where the vault declares no module yet, and add `@.claude/para-os/processes.md` under the core's import line.
3. **Copy its files**: re-run the scan, whose `missing` rows are now the fixed file, the two rule files and the register, and copy them as Step 2 copies any. Copy the flow script with `upgrade_scan.py copy --vault <root> --clone <clone> --commit <clone.commit> addons/processes/pipeline/bpmn-draw.py resources/scripts/bpmn-draw.py`.
4. **Fill in the register**: ask the operator which processes are the business's key ones, and walk through each with whoever does the work. Each gets its row, its page and its flow, each fact with its source, and the register its dated line.
