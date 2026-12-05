#!/usr/bin/env bash
# One lifecycle declared, deals, and a request for the property pipeline: the reply says the
# name matches none and renders the deal board. With several declared the skill asks:
# pipeline-unknown-lifecycle.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
. "$(dirname "$0")/../_fixture/deals.sh"
