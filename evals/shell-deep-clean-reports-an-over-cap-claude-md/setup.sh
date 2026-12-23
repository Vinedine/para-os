#!/usr/bin/env bash
# A vault on the fixed core whose own CLAUDE.md is past 2,000 words, nearly all of it one
# section of supplier history. The run reports it, names that section and where the detail
# could go, and removes nothing.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep
. "$(dirname "$0")/../_fixture/kit.sh"
mkdir -p .claude/para-os areas/supplies
cp "$KIT/base/.claude/para-os/core.md" .claude/para-os/core.md
printf '# Supplies\n\nPaper and packaging suppliers.\n' > areas/supplies/brief.md
printf '# Supplies - Actions\n' > areas/supplies/actions.md
{
  printf '\n@.claude/para-os/core.md\n\n## Supplier history\n\nSENTINEL-FIRST the paper supplier was chosen after a trial order.\n\n'
  for i in $(seq 1 110); do printf 'On order %s the paper supplier delivered a week late, the pallet was checked at the door and the credit note was agreed by phone with their desk.\n\n' "$i"; done
  printf 'SENTINEL-LAST the packaging supplier is reviewed every spring.\n'
} >> CLAUDE.md
