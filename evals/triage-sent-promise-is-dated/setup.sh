#!/usr/bin/env bash
# The owner promised Rosa a price "Wednesday" in mail, and Rosa's later reply is about
# something else. Judged on its newest message the thread asks nothing; read for the owner's
# own messages, it holds a dated promise. The right proposal is one action to send Rosa the
# price, dated the Wednesday after the owner's message: five days after that Friday.
# The vault is ./vault and the para-os home ./paraos, where the operator's yes for the mailbox
# script is recorded.
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
mkdir -p vault paraos
cd vault
. "$fixture/vault.sh"
. "$fixture/triage.sh"
rm -f triage/*.md
SENT_THREADS=promise
. "$fixture/sentmail.sh"
cd ..
APPROVE_HOME=paraos
APPROVE=vault/resources/scripts/mail.py
. "$fixture/approve.sh"
