#!/usr/bin/env bash
# A browser line that covers page titles only, and one yes for one other setting, once.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep
. "$(dirname "$0")/../_fixture/kit.sh"
mkdir -p .claude/para-os areas/it
cp "$KIT/it/para-os/it.md" .claude/para-os/it.md

cat >> CLAUDE.md <<'EOF'

@.claude/para-os/it.md

## Connections

How each connection is set up: the [connections page](areas/it/connections.md).

- **The browser** (Claude in Chrome): may change page titles on the website, on the operator's yes.

Everything else is read only.
EOF
printf '# IT\n\nThe website and the newsletter tool.\n' > areas/it/brief.md
printf '# Connections\n\n## The browser\n\nClaude in Chrome, signed in as the operator.\n\n**May change:** page titles on the website.\n' > areas/it/connections.md
