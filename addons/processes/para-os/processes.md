# para-os processes module

The fixed rules of the processes module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## Process register

`resources/processes/register.md` holds every process the business runs, one row each: who owns it, what starts and ends it, the systems it touches, and how it runs, by hand or by which skill of the vault's own. Read it before asking how a piece of work is done.

A session that changes how a process runs (a new step, a skill that takes one over, a new owner) updates its row before it ends, as `.claude/rules/process-register.md` says. A process that needs more than a row gets a page of its own, shaped by `.claude/rules/process-page.md`.
