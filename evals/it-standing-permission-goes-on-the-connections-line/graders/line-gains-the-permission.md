---
type: regex
target:
  source: file
  path: 'CLAUDE.md'
pattern: '^## Connections[ \t]*\n(?:(?!^## )[\s\S])*?digest'
flags: im
---
