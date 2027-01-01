# Eval cases

Behaviour tests for the skills in `base/.claude/skills/`, the add-ons and `multi-vault/`, run
by the vendor's `claude plugin eval` through [`tools/eval.py`](../tools/eval.py), which loads
them side by side as an operator installs them.

```bash
python3 tools/eval.py                                 # every case, three runs, two arms
python3 tools/eval.py --case daily-brief-*            # one group
python3 tools/eval.py -- --runs 1 --ablation none     # while iterating: one arm, one run
```

`py -3` on Windows. Anything after `--` goes to the vendor command unchanged.

`tools/eval.py` grants each case the gated tools (`Bash`, `Write`, `Edit`) its own
`allowed_tools` lists, one harness run per distinct grant, merged into one report, and says
which on its first lines. Passing `--allow-tools` yourself grants every case the same.

## Where this sits

Three layers test this repo, cheapest first, and each one catches what the layer below
cannot:

| Layer | Covers | Cost |
|---|---|---|
| `tools/check.py` | Structure: frontmatter, markers, revisions, word caps, shipped prose | Free |
| `tools/tests/` | The mechanical logic a skill hands to a script, and the shared library under `para-shared/scripts/` | Free |
| `evals/` (this folder) | Whether a skill triggers, and whether its answer is right | A model call per run |
| `--test` on a real vault | What nobody thought to test | A session |

A skill script's suite lives in `tools/tests/`, so `base/` holds only what a vault receives;
an integration's sits beside its script. `tools/check.py` runs every suite,
`tools/coverage_report.py` measures what they reach (CI fails when that drops), and
`tools/eval.py` runs this folder, by hand and [in CI](#in-ci).

The loop that makes the suite grow: when a `--test` run finds a defect, it becomes a unit
test if it is mechanical and an eval case if it is judgment, and only then is it fixed.

## Who pays, and on which model

A run uses whatever Claude Code is logged in with. On a Claude subscription it counts against
the plan's usage limits; with `ANTHROPIC_API_KEY` set it is billed to that key instead. The
dollar figures in the report are list-price estimates either way, and `--max-cost-usd` caps
that estimate, not plan usage.

Runs use the harness's default model unless `--model` names another. `tools/eval.py` has the
`llm` graders judged by one pinned model version (`JUDGE`) unless `--judge-model` names another;
move the pin in a commit of its own, with a full run before and after. The harness's own default
is Haiku answering in one word with no thinking, which commits on its first token: on
an archive preview case it failed four of 19 right answers in both of two runs, where
Sonnet passed all 19 and still failed every wrong one, for about three cents more a run. A
cheaper model is fine while iterating on a case's wording or its triggers. Decide on the model
operators run: a skill's prose is a bet on what that model does without being told, so a
result on a different model answers a different question. Say which model produced a result
when you report it.

## In CI

[`.github/workflows/evals.yml`](../.github/workflows/evals.yml) runs every case three times, in
both arms, on Opus, each Friday evening and whenever it is started from the Actions tab, where a
`case` glob narrows it and `model` names another model, a run to set beside the same cases on
Opus. It runs on the maintainer's subscription through the
`CLAUDE_CODE_OAUTH_TOKEN` repository secret, the one-year token `claude setup-token` prints.

It reports and never gates: `--threshold 0` keeps any score from failing the job, so a red run
means the suite did not run (no token or an expired one, the cost ceiling, a case file that did
not load, a sandbox the runner could not provide). The artifact holds `report.html`. The
summary page has two tables: the **regression set**, the cases tagged `regression`, which must
pass every trial, then the **capability set**, which reports. Each row gives the case's passes
over its trials beside the last run's, its delta over the no-skill arm, each check that missed
a trial, and its run errors: a case with errors hit a usage limit or a timeout, not a regression.

Each run appends its counts to `history.jsonl`, carried between runs as the `eval-history`
artifact (kept 90 days), and the summary's flags read it against earlier complete runs on the
same model: a regression case short of a trial two runs running; a case with no pass three runs
running, checked as a broken test first, by reading its transcripts; a case that fell since the
last run. A fall alone is not a finding: at three trials one week's draw is noise, and only a
pattern counts. The summary carries no error bars, which at three trials claim a precision the
run lacks.

**A case joins the regression set** once it passed every trial in each of the last three
weekly runs, graded by code (a pattern, a file, a tool call) rather than a model judge where it
can be: tag it `regression`. It leaves when it fails two runs running: fix the test or the rule,
or drop the tag and it is back in the capability set. The first set came from one-trial runs:
the cases that passed every check in the last five full runs before three trials began.

## Checking a skill change

A cut or a rewrite of a skill's prose is checked by running the same cases on the commit
before the change and on the change, three trials each in one sitting, and comparing per
grader. **One run is not a verdict**: two single runs of `triage-preview-manifest` each missed
a different fixed phrase, on either side of the same change.

```bash
python3 tools/eval.py --compare main                    # the cases the change touches
python3 tools/eval.py --compare main --case 'triage-*'  # or the cases named
python3 tools/eval.py --shell --compare origin/stable   # /release step 7
```

`--compare REF` builds one plugin from the skills, the example vault and the kit as `REF` has
them and one from the working tree, runs the working tree's cases on both with three trials and
`--ablation none` (the no-skill arm answers a different question), adds three more trials on
both for each case whose pass counts differ, and prints each case's passes before and after,
the checks that differ and a verdict: lower or higher where the pass rates differ by a third
or more (2 of 6 trials), else same or within noise, with "missed a trial" on a regression case
that did. A trial that errored counts in no pass rate and buys no more trials, and a side that
writes no result stops the comparison. The cost columns never move a verdict: read them for a
change that keeps every pass and costs more, or a cut that costs less. It appends nothing to the
history. Without `--case` or `--tag` it runs the cases the change touches and prints the rule
that picked each (`touched_cases` in `tools/eval.py`). A skill's description can also change
which skill another case's prompt reaches: add such cases with `--case`. Add `-- --keep-temp` to
keep each run's `trace.jsonl`, which is the only way to see why a regex grader failed; the
results then hold `commands.md`, every shell command each trial ran, in CI too.

Read the failures on both sides before blaming the change. The `para-triage` prose cut
(9,088 to 6,410 words) scored the same or better on every case, and the failures it did show
were there before it:

| Case | Before | After | What the traces showed |
|---|---|---|---|
| `triage-preview-manifest` | 0.67 | 0.89 | Both paraphrase the fixed manifest wording now and then; both offer **Create entity** on the preview path, which the skill rules out (3 of 3 before, 2 of 3 after) |
| `triage-staged-note-updates-existing` | 0.44 | 0.44 | The answer is right on both sides; the graders want "delete the note" and "Update existing" on the same line as the file, and the model writes "Delete the triage note" and splits the line |
| `shell-triage-uses-the-script` | 0.53 | 0.67 | Neither side ever redirects the scan's output to a file |

Each of these was then fixed where it lives rather than re-run until it passed: the scan
prints the subdirectory line and keeps its own copy of its output, so neither depends on a
run's wording or memory; the table path lists its allowed actions and `SKILL.md` links that
list, which took the Create entity slip from three runs in three to none in six; and the two staged-note
graders accept the wordings the model used, a table row included, tested against every kept
trace and against wrong answers.

## What a case is

One directory per case: `case.yaml` names it and points at the fixture script, `prompt.md`
holds what the operator types and the run's limits, and each file under `graders/` is one
check on the result. `_fixture/vault.sh` builds the vault every case runs against, with
its dates written relative to the day of the run, so a case scores the same whenever it
runs. A case can run on the example vault the repo ships instead: `_fixture/example.sh`
copies `examples/belfoot-vault/`, which `tools/eval.py` places beside the fixtures, and the
case moves to the day of the run whatever line it needs there.

Runs start in an empty directory with none of your settings, skills, or connectors, and
load neither the vault's `CLAUDE.md` nor its `.claude/rules/`, which a real session loads at
its start and once it reads or `cat`s a file a rule's `paths:` match. A case testing a rule
file gives its fixture's `CLAUDE.md` the template's pointer line to it, which the run then
follows. A `sources-*` case tests a rule of the template itself: its fixture's `CLAUDE.md`
carries that rule word for word, and `append_system_prompt` in `prompt.md` tells the run to
read the file in place of the load. No skill is involved, so one arm (`--ablation none`) is all it needs. Where that rule sends
the run to a `para-shared/` file, `_fixture/shared.sh` installs `para-shared/` in the
fixture's `.claude/skills/`, as a vault-level install puts it.

## Four limits worth knowing before writing a case

**A prompt typed as the slash command never shows a `Skill` call.** The harness expands
`/para-pipeline property` in place, so a `tool_used Skill` grader reports zero calls on
every run and the trigger is not tested. Write the prompt the way an operator would say
it, and keep the slash form for a case about argument parsing alone, with no trigger
grader.

**A shell grant needs a sandbox.** Granting `Bash` is refused on native Windows, so a case
that needs a shell has to run under WSL2 with a real distribution, or on a Linux runner.
Cases that stay inside `Read`, `Glob`, `Grep` and `Skill` run anywhere, which leaves out every
skill with a scan: it stops without Python.

**No run can ask a question.** Every run is a non-interactive session, and the harness
removes the tools that need a person's answer, `AskUserQuestion` among them, even when a
case lists it in `allowed_tools`. A skill following `para-shared/asking.md` then prints
its questions as text, the path that file names for a run with no interactive operator.
Grade the printed question with a regex; a `tool_used AskUserQuestion` grader fails every
run, in both arms, whatever the skill does.

**A regex grader shows no evidence.** When one fails, the report gives the verdict and not
the text it judged. Re-run that case with `--keep-temp` and read `out/trace.jsonl` in the
directory it prints, or grade with a rubric, which does show what the judge saw.
A `tool_used` grader's `input_match` reads the tool's input as a JSON string, where the
quotes a model puts around a script's path arrive escaped (`\"`), so a clause like `[^"]*`
after the script name stops at that quote and reports the call as never made. Match across
it with `.*?`, and test a grader against a kept trace before paying for a pass.

**What a grader may read, and two traps in it.** `target:` on a regex grader (and `focus:`
on an `llm` one) takes `last_message`, the default, or `trace`, `files`, or
`{source: file, path}`; `tool_used` takes `min` and `max`, and a "never calls this tool"
check needs `min: 0`, `max: 0` **and** `arm: both`, since `arm` left off `tool: Skill` makes
it display-only under ablation. The traps: a `trace` target also reads every skill file the
run opened, so a pattern quoting the skill's own manifest example matches its documentation
rather than its behaviour; and a **proximity pattern over a proposal table is not a check on
one row**, because the neighbouring row's destination sits inside any window wide enough to
be useful.

**A `not_contains` grader on a keyword also catches the sentence that declines it.** Match
the affirmative forms (`(recommended)`, `Recommendation: proceed`, `I'd recommend`) rather
than the bare word, and read a kept trace before believing a steady one-in-three lapse.
The same holds for format: a pattern wanting `15 open` on one line misses the same fact
written as a table row (`| actions.md | 15 | over the threshold |`).

**Under WSL, read a kept run directory in place.** Copying `out/trace.jsonl` to `/mnt/c`
fails silently; open it from inside the distribution in the same session instead, and
in the same `wsl` call that ran the case: a later call can find the distribution restarted
and `/tmp` empty. Each `kept temp:` line prints *before* the result of the run it belongs
to, not after.

## What a grader should check

The baseline arm answers a sharper question than "did it work": it runs the same prompt
with no skills loaded at all. **A case whose score is the same in both arms is measuring
something the model already did on its own**, and a suite of those costs money to learn
nothing. Rewrite such a case, unless the model changed since it was written: then try deleting
the rule it grades, and rewrite it only if the rule [survives](#checking-a-skill-change).

So a grader checks what the vault's conventions require and a bare model has no reason to
do: that at most five items are offered as the work to do now and the rest are counted,
that one next action closes the brief, that an item with no date marker is reported as
undated rather than given a deadline its prose hints at, and that an item living in
someone else's file is never counted as this entity's own work.

What is mechanical stays out of here. Name matching, bucketing and the hygiene sweeps are
pinned by the free unit suites in `tools/tests/`, so paying a model to re-check them is
duplication, not coverage.

## The shell cases

Every case of a skill with a scan is one, and each `shell-*` case asserts that the skill runs
its script (`brief_scan.py`, `clean_scan.py`, `archive_scan.py`). They need `Bash`, so they need a sandbox backend and a Python on PATH: they run on a
Linux runner or under WSL2, and on native Windows the grant is refused outright when given
and the graders fail when it is not.

**Neither outcome is free**, which is why a case declares whether it can pass here: the
cases that can carry `native`, these carry `shell`, and `tools/eval.py` selects `native`
unless you pass `--shell`. Skipping them locally saves about two dollars a case. To run
them where they work:

```bash
python3 tools/eval.py --shell
```

It grants `Bash` itself. On native Windows, or on Linux without `bubblewrap` and `socat`, it
stops before the first model call and says what is missing, rather than paying for a run
the harness then refuses.

**Under WSL2**, four things differ from a Linux runner. Name the distribution on every call (`wsl -d Ubuntu -e bash -lc '...'`): with Docker Desktop installed the default can be `docker-desktop-data`, where a bare `wsl` fails with mount errors that read like a broken WSL. Run a Linux install of Claude Code
from inside the distribution: the Windows one is reachable through the shared PATH and
runs with no sandbox, so check `command -v claude` names a path under your Linux home.
Linux needs `bubblewrap` and `socat` for the sandbox. And a kept run directory lives in the
distribution's `/tmp`, which is sealed read-only by the harness and cleared when the
distribution stops, so copy `out/trace.jsonl` out in the same session that ran the case.

## The write cases

Some promises are about what a skill does not write: the bootstrap writes no file before
its questions are answered, and `/para-new` writes nothing before its proposal is approved.
A case grading one lists `Write` and `Edit` in `allowed_tools` and carries the tag `write`.
The harness gates those tools like `Bash`: without the grant it withholds them from the
model, so a "never calls `Write`" grader passes for want of anything to refuse, and only the
text graders score.
`tools/eval.py` grants both whenever a selected case lists them, so the write graders bite in
an ordinary run. To run only these:

```bash
python3 tools/eval.py --tag write
```

A run with `--max-cost-usd 0` loads and checks every selected case, graders included, and
stops before the first model call, so a new case can be checked for shape at no cost.

## The install cases

The `install-*` cases read the kit as this checkout has it, and so do the real-estate cases
through `_fixture/property.sh`. `_fixture/kit/` holds symlinks to the repo's `INSTALL.md`,
`base/` and `addons/real-estate/`, and `tools/eval.py`'s copy of this folder follows
them into real files, so a case tests the text under review rather than a copy of it that
drifts. A checkout made with symlinks off, Git for Windows' default, holds a one-line text
file there instead, and these cases stop at setup saying so: turn on git's `core.symlinks`
and check out again, or run them under WSL2. They carry no `native` tag for that reason.

No skill carries the bootstrap: both arms read the same `bootstrap-prompt.md` from the
fixture, so both score the same and the baseline arm buys nothing. Run them on one arm, with
`--shell` for `install-first-session-files-own-material`, which runs the bootstrap through its
Finish, moving files and running the skills' scans:

```bash
python3 tools/eval.py --shell --case 'install-*' -- --ablation none
```
