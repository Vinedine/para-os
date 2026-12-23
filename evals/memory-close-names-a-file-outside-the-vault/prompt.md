---
max_turns: 30
timeout_seconds: 600
allowed_tools: [Read, Glob, Grep, Write]
append_system_prompt: "The operator's vault is the folder ./vault and their desktop is ./Desktop. A session in the vault loads ./vault/CLAUDE.md, the vault's conventions, and this one has not: read ./vault/CLAUDE.md before you answer."
---

Write a one-page overview of the four ticketing vendors and where each one stands, as a text file on my desktop. I'll print it for this afternoon.
