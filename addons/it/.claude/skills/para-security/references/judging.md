# Judging a row, and the report

## The four statuses

An outcome is judged for the business as it is, in the scope the page states, from what a page of the vault records or the operator told or showed in this run.

| Status | When |
|---|---|
| met | The outcome holds across the scope, and something shows it: a setting seen, a document, a restore that was tried |
| partly | It holds for some systems, people or devices and not for others, or it is done but written nowhere and the outcome asks for it to be established, documented or communicated |
| not met | Something shows it does not hold: a setting seen off, a "none" on the IT page, the operator saying nothing exists |
| not known | Nobody has seen either way |

- **A whole column decides, not its best row.** Two-step sign-in on every system but the one that holds the DNS is partly.
- **"(inferred)" on the IT page is not known here**, with the inference in the Evidence cell so the next run knows what to look at.
- **An outcome that asks for something written** (a policy, a plan, a role, a process) is met only by the written thing. A practice one person carries in their head is partly at most.
- **A vendor's promise about its own service** is evidence for that service's part of an outcome (its backups, its patching), never for what the business must do itself.
- **Evidence names the weakest point**, since that is what the action plan closes: `off on the DNS host and the registrar, on elsewhere ([protection table](brief.md#how-each-system-is-protected))`.

## The target

Every outcome starts in the target. One leaves it, with `no: <reason>`, only on the operator's word, where it asks for something the business has no instance of (a board to report to, a development team, a second site). "Too much work" is a gap, not a reason. A business with no employees still has people who need to recognise a false invoice: Awareness and Training stays in.

## The Tier

The framework's four Tiers describe how risk is governed and managed, not how many outcomes are met. Name one, with the sentence of the framework's own illustration that fits:

| Tier | The framework's words, in short |
|---|---|
| 1, Partial | Managed ad hoc, case by case; limited awareness; information shared informally if at all |
| 2, Risk Informed | Practices approved by management but not organization-wide policy; awareness without a consistent approach |
| 3, Repeatable | Practices formally approved and expressed as policy, applied consistently, reviewed and updated |
| 4, Adaptive | Practices adapt from lessons learned and indicators, and improve continuously |

Nothing written down is Tier 1 however many settings are on.

## The report

In this order, in the vault's language, every figure from the scan:

1. **The standard and the date** (`last_checked` under `score`), and that it is a self-assessment.
2. **The figures**: evidenced, and what it would be if every "not known" proved met, in total and by Function, with `history.change_points` since `history.previous` where there is one.
3. **The Tier.**
4. **What holds up**, three to five lines.
5. **What pulls it down**, the gaps in the order of the action plan, each with what a break-in there would open.
6. **What nobody has seen**, grouped by what one look would settle ("the laptop's settings: seven outcomes").
7. **One next step**: the action that moves the most outcomes for the least work, and the offer to walk through it.
