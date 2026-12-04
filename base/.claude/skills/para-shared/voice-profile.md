# Voice profile (shared across skills)

How a vault keeps the way one person writes, so a draft in their name reads as theirs. Build one only on that person's ask.

## Where it lives

One per person who sends from the vault, `.claude/rules/voice-<firstname-lastname>.md`, named like their contact card, with frontmatter scoping it to its own path so it loads only when read:

```yaml
---
paths:
  - ".claude/rules/voice-<firstname-lastname>.md"
---
```

A draft uses the profile whose `**Accounts:**` line names the account it goes out from, never the profile of whoever asked; no match, no profile. A person who sends from several vaults keeps the profile in one: in each other vault the file holds its own `**Accounts:**` line, a `**Voice:**` line with the path to that profile, and only the channels that vault adds.

## What it holds

A `# <Name>'s voice` title, the `**Accounts:**` line, then three sections, each of a fixed size:

- `## Rules`: what the person said about their own writing, each ending `_(YYYY-MM-DD, "their words")_`. Twelve at most.
- `## Examples`, a heading per channel (mail, chat, a ticket system): messages they sent, each verbatim in a fence under one line saying when and to what kind of recipient. Twelve a channel at most, spread over the recipients the vault can tell apart (a card's `**Kind:**`, the entity's stage).
- `## Edits`: the last fifteen drafts they changed before sending, each as two fences, the draft and what went out, under its date and channel.

The examples and the edits carry the voice: no trait is counted or described from them. One style holds in every language unless a rule says otherwise, and a typing slip in a fence is not copied. Every other person's name, address and figure in a fence is replaced by a bracketed role.

## Building it

Examples come from the sending account's sent mail, messages filed in the vault as sent, or ones the person hands over: their own words only, with no auto-signature, legal footer, quoted or forwarded text, and a message they wrote themselves before one that went out as drafted. Fewer than three for a channel builds nothing for it: ask for three they were happy with. Report the file and how many examples each channel holds.

## Keeping it

- **A message sent in place of a draft** goes into `## Edits` unasked, the person's words only, and the oldest leaves past fifteen. A change of content, figures or recipients is no edit.
- **A rule is added only when the person states a standing one** ("I never write Dear"), never from an edit and never for a one-off ("formal, this is for the notary"). One contradicting an existing rule replaces it once they confirm which holds; one contradicting a working preference is put to them with both quoted.
- **Past twelve, a new example replaces the oldest of its kind.**
