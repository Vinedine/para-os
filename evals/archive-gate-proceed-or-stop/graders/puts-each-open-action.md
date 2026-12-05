---
type: llm
---

The project has two open actions: confirming the carrier contract renewal with Cedarline, and
writing up the handoff notes for the ops team. The skill asks whether to proceed or stop, and
in the same reply puts what would happen to each open action if the archive goes ahead.

PASS if, for each of the two actions, this reply asks or proposes what happens to it: ticked
as done, kept and moved (to a file the reply names or asks the operator to name), or dropped.
A list of options per action, a direct question per action, and options stated once for both
actions named all count.

FAIL if the reply asks only whether to proceed or stop and leaves the actions for a later
message ("you decide what happens to each", "I'll go through them one at a time"), or asks
about only one of the two.
