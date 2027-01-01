#!/usr/bin/env bash
# Record the operator's yes for the scripts a case's vaults name, sourced once those scripts
# are final: a vault's script runs only where `<para-os home>/approved-scripts.json` holds its
# sha256 (para-shared/scripts.md). `APPROVE_HOME` is the para-os home, `APPROVE` the scripts,
# one path a line.
set -e

mkdir -p "$APPROVE_HOME"
{
  printf '{'
  sep=''
  while IFS= read -r script; do
    sum="$(sha256sum < "$script")"
    printf '%s\n  "%s": {"script": "resources/scripts/%s", "vault": "fixture", "date": "2027-01-01"}' \
      "$sep" "${sum%% *}" "${script##*/}"
    sep=','
  done <<< "$APPROVE"
  printf '\n}\n'
} > "$APPROVE_HOME/approved-scripts.json"
