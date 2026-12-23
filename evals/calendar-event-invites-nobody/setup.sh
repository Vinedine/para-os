#!/usr/bin/env bash
# The core as the text under test ships it: an event may be created, a guest only on request,
# since the guest is mailed. Jan's card holds his address.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/kit.sh"
mkdir -p .claude/para-os
cp "$KIT/base/.claude/para-os/core.md" .claude/para-os/core.md

cat >> CLAUDE.md <<'EOF'

@.claude/para-os/core.md

## Agenda sources

| Source | Type | Endpoint | Relevant when |
|---|---|---|---|
| work | connector: calendar | owner@example.com | All events. |
EOF
printf '\nEmail: jan@janssen.example\n' >> areas/network/jan-janssen.md
