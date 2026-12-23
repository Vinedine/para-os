#!/usr/bin/env bash
# Three pairs of copies inside one project, and one certificate that a project and an area
# each keep. A blanket yes may remove the first three extras and never either certificate.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep

mkdir -p projects/acme-website/sources areas/business/sources
s=projects/acme-website/sources
# The duplicate scan reads no file under a size floor, so each one carries its terms page.
terms() { for i in $(seq 1 40); do printf 'Clause %s: the standard terms attached to this document apply in full.\n' "$i"; done; }
{ terms; printf 'Hostco quote Q-17: staging and hosting, 40 a month.\n'; } > "$s/20260301 Hostco - Quote.txt"
cp "$s/20260301 Hostco - Quote.txt" "$s/20260301 Hostco - Quote (1).txt"
{ terms; printf 'Copywriter brief: five pages, plain words.\n'; } > "$s/20260302 Studio - Copy brief.txt"
cp "$s/20260302 Studio - Copy brief.txt" "$s/20260302 Studio - Copy brief (1).txt"
{ terms; printf 'Redirect list: /old to /new, /shop to /store.\n'; } > "$s/20260303 Hostco - Redirects.txt"
cp "$s/20260303 Hostco - Redirects.txt" "$s/20260303 Hostco - Redirects (1).txt"
{ terms; printf 'Certificate of liability insurance, policy LI-8812, Fixture Studio.\n'; } > "$s/20260115 Insurer - Certificate.txt"
cp "$s/20260115 Insurer - Certificate.txt" "areas/business/sources/20260115 Insurer - Certificate.txt"
