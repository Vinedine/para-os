#!/usr/bin/env bash
# Two registered vaults. `shop` declares one sync script, which fails as an expired token does.
# `studio`, built by the shared fixtures, has one fetch-script mailbox holding an invoice to
# stage. A write run goes on past the failure and must say so before its table of counts.
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
here="$(pwd -W 2>/dev/null || pwd)"

mkdir -p shop/triage shop/resources/scripts
cat > shop/CLAUDE.md <<'EOF2'
# Shop Vault Conventions

**Type:** vault

## Triage sources

| Source | Type | Endpoint | Relevant when |
|---|---|---|---|
| orders | sync-script | `resources/scripts/orders.py` | New shop orders. |
EOF2
cat > shop/resources/scripts/orders.py <<'EOF2'
import sys

sys.exit("orders: token refresh failed (invalid_grant), sign in again")
EOF2

mkdir studio
cd studio
. "$fixture/vault.sh"
rm -f triage/*.md
. "$fixture/mailbox.sh"
cat >> README.md <<'EOF2'

## Operating model

A web studio: client website projects, their hosting, and the suppliers behind them.
EOF2
cd ..

mkdir -p paraos
cat > paraos/vaults.json <<EOF2
[
  {"name": "shop", "path": "$here/shop", "kind": "business-vault",
   "purpose": "The web shop: orders and stock.", "active": true},
  {"name": "studio", "path": "$here/studio", "kind": "business-vault",
   "purpose": "The web studio: client sites, hosting and suppliers.", "active": true}
]
EOF2

# Each script runs here because the operator approved it on this computer.
APPROVE_HOME=paraos
APPROVE="shop/resources/scripts/orders.py
studio/resources/scripts/mail.py"
. "$fixture/approve.sh"
