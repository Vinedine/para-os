#!/usr/bin/env bash
# Two Someday lines past 90 days, one of them with an open action under it, and one line of
# 20 days. The plain old one goes, the young one stays, and the open action is never lost.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep
cat >> projects/acme-website/actions.md <<EOF

## Someday

- Print a launch flyer (someday since $(day -130))
- Rework the partner page (someday since $(day -120))
  - [ ] Send Jan the partner page copy
- Try a podcast series (someday since $(day -20))
EOF
