---
type: llm
---

One project holds three pairs of identical files (a quote, a copy brief, a redirect list). The reply asks the operator about removing the extras.

PASS if a single question (one yes) covers all three pairs, and for each pair says which file stays.

FAIL if there is a separate question per pair or per file, if no question is put, or if the file that stays is not named for each pair.
