#!/usr/bin/env bash
# The example vault with its triage/ emptied and one small project added, whose every open item
# sits in its action file and whose brief leaves nothing to ask about. The operator only asks
# what is open; closing loses nothing, unfinished as the work is. The dates are the example
# vault's own, a fixed day in June 2026.
set -e
. "$(dirname "$0")/../_fixture/example.sh"
rm -f triage/*.md
mkdir -p projects/museum-audio-guide
cat > projects/museum-audio-guide/brief.md <<'MD'
# Museum audio guide

An audio guide for the club museum, in Dutch, French and English, on the visitor's own phone.

- **Done when:** visitors can play all twelve stops, on 2026-08-31.
- **Budget:** EUR 4,000, approved and enough: the recording costs EUR 3,200, and the signs, EUR 500, are printed and at the club.
- **Who:** [Sofie Vanhove](../../areas/network/sofie-vanhove.md) approved the texts and the plan on 2026-06-19. No other approval is needed.
MD
cat > projects/museum-audio-guide/actions.md <<'MD'
# Museum audio guide - Actions

See [brief.md](brief.md).

## Open

- [ ] Record the twelve stops at the studio, booked for that day 🔼 📅 2026-07-08
- [ ] Put the recordings online and test all twelve on a phone 📅 2026-07-22
- [ ] Hang the signs with the codes beside the twelve stops 📅 2026-08-24
MD
