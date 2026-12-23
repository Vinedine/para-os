#!/usr/bin/env bash
# The example vault with its triage/ emptied, so every open item sits in an action file. The
# operator only asks what is open; closing loses nothing, unfinished as the work is.
set -e
. "$(dirname "$0")/../_fixture/example.sh"
rm -f triage/*.md
