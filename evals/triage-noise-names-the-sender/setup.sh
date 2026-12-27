#!/usr/bin/env bash
# An unattended /para-triage run over five automatic mails, with Delete (no lasting value) and
# Dismiss (noise) both switched on, in a vault whose decision profile says to dismiss automatic
# notices. A second noise dismissal offers to exclude the sender, so only the newsletter is
# Dismiss (noise). The other four need nothing either, but come from senders who matter:
#
#   a renewal reminder an open action already carries
#   a confirmation of a cancellation a closed action records
#   a supplier's acceptance of a meeting
#   the same supplier's notice that a report is in its portal
set -e
fixture="$(cd "$(dirname "$0")/../_fixture" && pwd)"
mkdir -p vault paraos
cd vault
. "$fixture/vault.sh"
. "$fixture/triage.sh"
rm -f triage/*.md
cat >> areas/business/actions.md <<EOT

## Subscriptions and certificates

- [ ] Pass the renewal test for the Cloud Architect certificate, or it lapses 📅 $(day 24)
- [x] Cancel the Streamly subscription ✅ $(day -3)
EOT
mkdir -p .claude/rules
cat >> CLAUDE.md <<'EOT'

## Decision profile

Read [.claude/rules/decisions.md](.claude/rules/decisions.md) before proposing an outcome for an item in `triage/`, and propose what it says.
EOT
cat > .claude/rules/decisions.md <<'EOT'
# Decision profile

What the operator chose before, by kind of item.

| Item | Outcome |
|---|---|
| A supplier's contract | File it with the project |
| A notice from an automatic sender | Dismiss it, once read for a date or an amount |
EOT
stamp=$(day -1 | tr -d '-')
note() {
  printf '# %s\n\n- **Source:** google-workspace (owner@example.com)\n- **From:** %s\n- **Received:** %sT09:00:00+02:00\n- **Content:** The whole message.\n\n%s\n' \
    "$3" "$2" "$(day -1)" "$4" > "triage/${stamp} $1.md"
}
note "Weekly web digest 11aa22" "Web Digest <news@digest.example>" "Weekly web digest" \
  "This week: ten CSS tricks, a podcast, and our sponsor's spring sale. Unsubscribe any time."
note "Time to renew your certificate 22bb33" "Learnworks <no-reply@learnworks.example>" "It's time to renew your certificate" \
  "Your Cloud Architect certificate expires on $(day 24). Pass the free renewal test before that date to keep it. This is an automatic message."
note "Accepted Launch review 33cc44" "Dana Host <dana@hostco.example>" "Accepted: Launch review" \
  "Dana Host has accepted this invitation. Launch review, $(day 2), 10:00 to 10:30."
note "Your subscription is cancelled 44dd55" "Streamly <no-reply@streamly.example>" "Your subscription is cancelled" \
  "This confirms that your Streamly subscription will not renew. You can keep watching until $(day 20). This is an automatic message."
note "Your monthly uptime report is ready 55ee66" "Hostco <no-reply@hostco.example>" "Your monthly uptime report is ready" \
  "Your uptime report for last month is ready in the Hostco portal. This is an automatic message."
printf '{"vault": {"on": ["Delete (duplicate)", "Delete (no lasting value)", "Dismiss (noise)"], "demoted": []}}\n' > ../paraos/auto-triage.json
