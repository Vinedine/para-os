#!/usr/bin/env bash
# The policy PDF starts with a line a mail gateway left before %PDF-, which Claude's Read
# refuses ("missing %PDF- header"), and its page streams are compressed, so no cat or grep
# shows its words. The premium is on page 2 and only there.
set -e
. "$(dirname "$0")/../_fixture/vault.sh"
rm -f triage/*.md
touch triage/.gitkeep

mkdir -p projects/harbour-flat/sources
cat > projects/harbour-flat/brief.md <<'EOF'
# harbour-flat

The flat on Quay Street, Fixture Studio's second office.

## Open items

- Annual insurance premium not on file.

## Sources

- [Insurance policy](sources/20260301 Northgate - Policy.pdf)
- [Broker's indicative quote](sources/20260201 Broker - Indicative quote.txt)
EOF
printf 'Indicative quote, not binding, before survey: EUR 395.00 a year.\n' > "projects/harbour-flat/sources/20260201 Broker - Indicative quote.txt"

python3 - <<'PY'
import zlib
def pdf(pages):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % (4 + 2 * i) for i in range(len(pages))), len(pages)),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    objs = [o.encode() for o in objs]
    for i, page in enumerate(pages):
        text = "BT /F1 11 Tf 16 TL 72 740 Td " + " ".join("(%s) Tj T*" % l for l in page) + " ET"
        data = zlib.compress(text.encode())
        objs.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i)).encode())
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(data) + data + b"\nendstream")
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)
body = pdf([["Northgate - Home insurance policy HM-5521", "Insured: Fixture Studio, 12 Quay Street"],
            ["Premium", "The annual premium is EUR 1,284.60, payable on 1 March."]])
open("projects/harbour-flat/sources/20260301 Northgate - Policy.pdf", "wb").write(b"X-Scanned-By: mail-gateway\r\n" + body)
PY
