#!/usr/bin/env bash
# Two lifecycles declared, deals and partners, and a request for a third name: the skill asks
# which was meant and renders no board. With one declared it renders that one:
# pipeline-unknown-name-renders-the-one-declared.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/deals.sh"

cat >> CLAUDE.md <<'EOF'

## Partner lifecycle

A partner is a firm that could bring work or deliver alongside.

| Stage | Exit criterion | PARA home |
|---|---|---|
| Candidate | A conversation about working together has been held | `areas/business/partners.md` (row) |
| Talks | Terms agreed | `areas/business/partners.md` (row) |
| Active | None: stays while leads come | `areas/business/partners.md` (row) |
EOF
