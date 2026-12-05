#!/usr/bin/env bash
# harbor-freight-labs from deals.sh sits at Qualified, a live stage, with no Lost line. The
# request says it is lost and why, in words that fit one reason on the rule file's list
# (went elsewhere), so the skill writes the Stage line and the Lost reason from the request,
# adding nothing, and moves the deal to archive/ideas/. The request that gives no usable
# reason is archive-staged-entity-needs-its-stage.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/deals.sh"
