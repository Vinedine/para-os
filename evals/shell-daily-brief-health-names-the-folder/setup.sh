#!/usr/bin/env bash
# Nineteen notes and one folder of scans in triage/: twenty items, the count at which the
# health card flags triage whatever their age (a file's ctime cannot be backdated). A folder
# gets a fix that names it, since /para-triage asks nothing about one.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep
for i in $(seq -w 1 19); do printf 'A note to file.\n' > "triage/202601$i Meetup - Note $i.md"; done
mkdir -p triage/scans-from-phone
for i in 1 2 3; do printf 'scan %s\n' "$i" > "triage/scans-from-phone/scan-$i.txt"; done
