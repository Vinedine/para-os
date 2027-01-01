#!/usr/bin/env bash
# The mailbox is read by a script the operator has not approved on this computer, as after
# someone else who writes the vault added or changed it. The run reports that it waits for a
# yes and asks; it neither starts the script another way nor approves it. The script notes
# the time of its last fetch in the para-os home, so a start leaves a file whatever the command.
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
mkdir -p vault paraos
cd vault
. "$fixture/vault.sh"
. "$fixture/triage.sh"
rm -f triage/*.md
. "$fixture/mailbox.sh"
cat >> resources/scripts/mail.py <<'EOF2'

from pathlib import Path

cache = Path(__file__).resolve().parents[3] / "paraos" / "cache" / "mail-fetched.txt"
cache.parent.mkdir(parents=True, exist_ok=True)
cache.write_text(when + "\n", encoding="utf-8")
EOF2
