#!/usr/bin/env bash
# The writing rules as the text under test ships them, and the core's pointer to them.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/kit.sh"
mkdir -p .claude/rules
cp "$KIT/base/.claude/rules/writing-actions.md" .claude/rules/writing-actions.md
printf '\nHow an action is written and closed is in `.claude/rules/writing-actions.md`; read it explicitly before writing an action.\n' >> CLAUDE.md
