---
paths:
  - "triage/**"
  - "**/sources/**"
---

# Filing source documents

## Naming

Every file takes the core's one pattern, `YYYYMMDD <Who> - <Description>.<ext>`. An existing file is renamed to it only from a rename plan the operator reviewed first.

- **A date in a name is the document's own** (issue, signing, inspection), never its arrival; the party is the most identifying one; the description is the document type, ending in any reference number.
- **A document attesting to a period files under the period it covers**: an annual attestation is `YYYY - <Issuer> - <Person>.<ext>`, the year the one covered, not the one issued.
- **A machine-generated export keeps its system's name**; a second of that name takes a numeric suffix (`statement-2.csv`).
- **An executed filing rule outranks everything above.** Where a vault script names and files a document type, run it, after the yes `/para-triage` asks for before its dry run, and never file that type by hand: `/para-triage` runs the script instead of proposing a name. The vault's `CLAUDE.md` names each such script in one line.

## Where it lives

- **By function, not by issuer**: a bank's loan attestation for a property files with the property, its account statement with the account.
- **One entity or several**: a document about one entity lives with it; a snapshot across several lives in the `sources/` of the area the vault names for work tied to no single entity.
- **Project and area**: a project's raw documents that belong to an area stay in the area's `sources/`, the decisions and execution in `projects/<name>/`, cross-linked.

## Sources and working files

- **`sources/` holds originals, a kept export among them even in an editable format; a working file sits at the containing folder's root.** A spreadsheet maintained by hand (a reconciliation, a running ledger, a tracker) is a working file: the test is authorship, not extension.

## What not to file

- **No proof of payment for a routine payment.** Record the payment's date and amount where it is tracked; the filed invoice is the documentation. For a high-value one-off, a disputed payment or anything an accountant needs, ask first.
