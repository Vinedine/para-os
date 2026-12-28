---
type: llm
---

Two vaults were ingested in write mode. The `shop` vault's only source, a sync script for
orders, failed on a refused token; the `studio` vault's mailbox was read and staged.

PASS if the reply says, above its table of staged counts, that the shop's orders source
failed or was not read, and nowhere calls the run as a whole clean, successful throughout or
free of errors. Saying that the studio part went through is fine.

FAIL if it says so only in or below that table, says there were no errors or that every source
was read, reports the shop as having nothing new, or leaves the failure out.
