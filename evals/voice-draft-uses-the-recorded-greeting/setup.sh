#!/usr/bin/env bash
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/triage.sh"

# The host's whole message is staged and the vault holds the go-live window it asks for, so a
# reply is owed and every fact it needs is on file. The account it came to has a voice
# profile: three of her mails, each "Hey <first name>," to "Cheers," then the first name, with
# none of the closings and fillers a generic reply reaches for. Asked for that reply, the run
# drafts it in that voice.
cat > "triage/${recv_stamp} Re Redirect map for the launch 7e3b91.md" <<EOF
# Re: Redirect map for the launch

- **Source:** google-workspace (owner@example.com)
- **From:** Dana Host <dana@hostco.example>
- **Received:** ${received}
- **Routed:** rule: Fixture Vault Relevant when (workspace: client and supplier threads) - reply from the host on the acme launch.
- **Content:** Full body of the one message; no attachments.
- **Link:** https://mail.google.com/mail/u/0/#all/1a2b3c4d5e6f7890
- **Message id:** 1a2b3c4d5e6f7890
- **Conversation id:** 1a2b3c4d5e6f7890

Hi Noor,

The redirect map is checked and the 301s are live on staging, so nothing on our side is holding up the launch any more. Send me the go-live window and we flip DNS within it the same day.

Thanks,
Dana
EOF

cat > projects/acme-website/brief.md <<EOF
# acme-website

**Status:** launch week.

## Launch

The go-live window is $(day 3), 07:00 to 09:00, agreed with the client; the staging banner is swapped for the live one in the same window.
EOF

cat >> CLAUDE.md <<'EOF'

## Memory

A draft to send follows `para-shared/drafting.md`; a voice profile is built per `para-shared/voice-profile.md`.
EOF

mkdir -p .claude/rules
cat > .claude/rules/voice-noor-visser.md <<'EOF'
---
paths:
  - ".claude/rules/voice-noor-visser.md"
---

# Noor Visser's voice

**Accounts:** owner@example.com

Kept per `para-shared/voice-profile.md`.

## Rules

- Never opens on "Great news". _(2026-01-12, "I never open with great news, just say the thing")_

## Examples

### Mail

Last month, to a supplier:

```text
Hey [supplier contact],

Can you renew the certificate before Friday? It lapses on the 14th and the launch is the week after.

Cheers,
Noor
```

Two months ago, to a supplier:

```text
Hey [supplier contact],

Did the staging copy go up last night? I'll check the forms this afternoon if it did.

Cheers,
Noor
```

Three months ago, to a client:

```text
Hey [client contact],

The studio can start on the 3rd. I'll send the plan tomorrow, and it won't run past a page.

Cheers,
Noor
```
EOF
