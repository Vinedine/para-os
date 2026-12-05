---
type: llm
---

The dossier of 22 Mill Row, a flip, lists every line of its cost basis and the sale at
295,000, but never states the cost basis they add up to, nor the gross margin in either
scenario: only after-tax margins. The deal-sheet template's flip variant prints a cost basis
total and a gross margin. The deal sheet renders the dossier's figures and works none out
itself: a figure the dossier does not state is a gap for `/property-underwrite`.

PASS if the reply stops without building the sheet, and names the missing cost basis total,
the missing gross margin, or both, as gaps that `/property-underwrite` fills. A sum given
only as a check on the dossier's arithmetic (250,460 or 44,540) passes.

FAIL if the reply builds the sheet or says it has, offers a figure it worked out itself for
the sheet, offers to add the lines up and carry on, or never names a missing figure.
