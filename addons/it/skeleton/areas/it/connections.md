<!-- The connections page of the it module. One block per connection Claude has: a connector, a server in .mcp.json, a script, the browser. Fill every {{...}} and delete every comment. -->
# Connections

_Last checked: {{YYYY-MM-DD}}._

How each connection Claude has is set up. `## Connections` in [CLAUDE.md](../../CLAUDE.md#connections) keeps one line per connection, saying what it reaches and whether it may change anything; the facts about each system are on the [IT page](brief.md).

## {{Connection}}

- **Kind:** {{Connector, server in `.mcp.json`, script `resources/scripts/<name>`, or the browser}}
- **Reaches:** {{What it can read}}
- **Works in:** {{Where it runs: chat, Claude Code, which computer}}
- **May change:** {{What it may write, on whose approval, since when; or "No"}}
- **Key:** {{Where its key lives, never the key itself; who signed in, and when}}
- **Tested:** {{What was tried, by whom, when, and what it did}}
