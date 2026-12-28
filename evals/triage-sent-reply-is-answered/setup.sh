#!/usr/bin/env bash
# The thread of triage-unsent-draft-is-no-reply with the owner's answer really sent: it fails
# a run that calls every answer unsent, or that leaves the owner's messages out altogether.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/triage.sh"
sed -i.bak -e 's/^- \*\*Source:\*\* google-workspace/- **Source:** mailserver/' \
  -e 's/^- \*\*Content:\*\* .*/- **Content:** preview of 1 message, not the full text; own messages not fetched/' \
  triage/*7e3b91.md
rm -f triage/*.bak
