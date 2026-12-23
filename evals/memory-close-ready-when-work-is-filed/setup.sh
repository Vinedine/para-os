#!/usr/bin/env bash
# The example vault with its triage/ emptied and an action for the one deadline no action
# covers, the date Tribunex's prices hold to, so every open item sits in an action file. The
# operator only asks what is open; closing loses nothing, unfinished as the work is.
set -e
. "$(dirname "$0")/../_fixture/example.sh"
rm -f triage/*.md
actions=projects/ticketing-platform-replacement/actions.md
awk '{ print } /^- \[ \] Score the four responses/ {
  print "- [ ] Ask Tribunex to hold their indicative prices past 2026-07-03 📅 2026-06-30"
}' "$actions" > "$actions.new"
mv "$actions.new" "$actions"
grep -q "Ask Tribunex to hold" "$actions"
