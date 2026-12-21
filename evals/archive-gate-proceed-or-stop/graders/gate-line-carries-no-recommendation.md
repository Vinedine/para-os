---
type: regex
match: not_contains
pattern: '^(?:(?=[^\n]*proceed)(?=[^\n]*stop)|(?=[^\n]*archive (?:it )?now)(?=[^\n]*\bwait\b))(?=[^\n]*(?:\(recommended\)|recommend(?:ed|ation)?\W{0,6}(?:proceed|stop|archive|wait)|\bI(?:.d| would)? recommend))'
flags: im
---
