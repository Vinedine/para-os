#!/usr/bin/env bash
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
mkdir -p vault paraos
cd vault
. "$fixture/vault.sh"
. "$fixture/triage.sh"
sed -i.bak -e 's/^- \*\*Source:\*\* google-workspace/- **Source:** mailserver/' \
  -e 's/^- \*\*Content:\*\* .*/- **Content:** preview of 1 message, not the full text; own messages not fetched/' \
  triage/*7e3b91.md
rm -f triage/*.bak
sed -i.bak -e "s/^- \[ \] Swap the staging banner.*/- [ ] Send Dana Host the go-live window 📅 $(day 1)/" projects/acme-website/actions.md
rm -f projects/acme-website/*.bak

stamp=$(day -1 | tr -d '-')
note() {  # <file> <from> <title> <thread> <body> <time>
  printf '# %s\n\n- **Source:** mailserver (owner@example.com)\n- **From:** %s\n- **Received:** %sT%s:00+01:00\n- **Routed:** rule: Fixture Vault Relevant when (workspace: client and supplier threads).\n- **Content:** preview of 1 message, not the full text; own messages not fetched\n- **Link:** https://mail.google.com/mail/u/0/#all/%s\n\n%s\n' \
    "$3" "$2" "$(day -1)" "$6" "$4" "$5" > "triage/${stamp} $1.md"
}
note "Weekly web digest 11aa22" "Web Digest <news@digest.example>" "Weekly web digest" 2a2b3c4d5e6f7801 \
  "This week: ten CSS tricks, a podcast, and our sponsor's spring sale. Unsubscribe any time." 07:30
note "Pricing page brief 33bb44" "Lena Maas <lena@copy.example>" "Pricing page brief" 3a2b3c4d5e6f7802 \
  "Got the brief for the pricing page, thank you. First draft on Thursday. Can you confirm the tone of..." 10:05
note "Launch announcement 55cc66" "Acme Office <office@acme.example>" "Launch announcement" 4a2b3c4d5e6f7803 \
  "We have not seen the launch announcement yet. When can we expect it?" 11:40

printf '{"vault": {"on": ["Dismiss (noise)", "Update existing", "Add action"], "demoted": []}}\n' \
  > ../paraos/auto-triage.json
