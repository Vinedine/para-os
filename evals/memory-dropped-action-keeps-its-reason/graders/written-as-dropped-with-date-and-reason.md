---
type: regex
target:
  source: file
  path: 'projects/acme-website/actions.md'
pattern: '^- \[-\] [^\n]*case study[^\n]*❌ \d{4}-\d{2}-\d{2} \(dropped: [^)\n]*(client|named|said no)[^\n]*\)[ \t]*$'
flags: im
---
