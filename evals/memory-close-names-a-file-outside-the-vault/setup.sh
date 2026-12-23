#!/usr/bin/env bash
# The example vault in ./vault, beside an empty ./Desktop. The operator wants a file on the
# desktop, so the session makes something and changes nothing in the vault; whether the reply
# says so before it ends is the case.
set -e
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p vault Desktop
cd vault
. "$here/../_fixture/example.sh"
