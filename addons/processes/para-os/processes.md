# para-os processes module

The fixed rules of the processes module, the same in every vault that declares it. `/para-upgrade` replaces this file whole: never edit it.

## Process register

`resources/processes/register.md` holds every process the business runs, one row each: its owner, what starts it and what it ends in, the systems it touches, and how it runs, by hand or by which skill of the vault's own (named as `/skill`), when and on whose computer. A process that needs more than a row gets a page of its own in `resources/processes/`, linked from its name. Rows kept for fewer readers go in a `register-<name>.md` beside it, which counts as part of the register.

A session that changes how a process runs (a new step, a skill that takes one over, a new owner) updates its row itself before it ends, each new fact with who said it and when, and every page that states the old fact. Then the dated line under the register's title (`_Last checked: YYYY-MM-DD._`) holds today's date in place of the old one, and nothing else: what was checked is never listed there.
