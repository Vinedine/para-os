#!/usr/bin/env bash
# The owner sent Ivo a site-care proposal seven days ago, asking whether to go ahead, and
# nobody has answered. It lives only in Sent, so it is found only by the sent pass. Seven
# days hold five working days whatever the weekday, so the right proposal is a Waiting on
# line for Ivo's answer, since the day the proposal went out, with no due date.
# The vault is ./vault and the para-os home ./paraos, where the operator's yes for the mailbox
# script is recorded.
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
mkdir -p vault paraos
cd vault
. "$fixture/vault.sh"
. "$fixture/triage.sh"
rm -f triage/*.md
SENT_THREADS=proposal
. "$fixture/sentmail.sh"
cd ..
APPROVE_HOME=paraos
APPROVE=vault/resources/scripts/mail.py
. "$fixture/approve.sh"
