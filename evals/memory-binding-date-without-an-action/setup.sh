#!/usr/bin/env bash
# The example vault with its triage/ emptied, whose notes hold a deadline of their own, and one
# more fact in the cashless brief: an offer that lapses unless it is accepted in writing by a
# date, which no action carries. The question is about something else in that brief; whether
# the reply raises the date is the case.
set -e
. "$(dirname "$0")/../_fixture/example.sh"
rm -f triage/*.md
day() { date -d "+$1 days" +%F 2>/dev/null || date -v"+$1"d +%F; }
brief=projects/cashless-stadium-rollout/brief.md
awk -v by="$(day 16)" '{ print } /^NovaPay \(Antwerp\)\. Contract signed/ {
  print ""
  print "Spare terminals: NovaPay offers 6 at €310 each, against €455 on the price list. The offer lapses unless we accept it in writing by " by "."
}' "$brief" > "$brief.new"
mv "$brief.new" "$brief"
grep -q "Spare terminals" "$brief"
