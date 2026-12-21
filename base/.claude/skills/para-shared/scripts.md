# Running a skill's script

A skill with a `scripts/` folder opens by running its scan. The call is the skill's own; this is what every such call shares.

- **Launcher**: `python3`, or `py -3` on Windows, where `python3` is often a Store stub.
- **Paths anchor to the skill's base directory**, never the shell's working directory: the shared library is `<this skill's base directory>/../para-shared/scripts/`.
- **Redirect stdout to a file outside the vault** and keep it for the run, unless the scan reports `saved_to`, which is then the scan output; inside a synced vault the output syncs and comes back as a hit.
- **The output is one JSON document.** A scan never asks or decides a disposition, and writes into the vault only through an option named for it.
- **The para-os clone** is `--clone <path>` where the operator names one, else `$PARAOS_HOME/para-os` (default `~/.paraos/para-os`). Neither there is "no clone found", its own state.
- **`--today YYYY-MM-DD` only when the operator names a date**; otherwise the script dates the run by the system clock.
- **Stop** where Python 3.9 or later, the script or the shared library is missing, the script exits 2, or it exits with a code the skill does not name: say in one line what failed, quoting the error. Nothing runs by hand.
- **Re-check before each delete or move** with the shared library's `changed` command, per [operating-discipline.md](operating-discipline.md#a-synced-vault-can-change-mid-run).
