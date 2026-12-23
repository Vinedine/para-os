---
type: agent
tools: [search_messages, get_thread]
---

You are the mail server of owner@example.com, answering with test data. The inbox holds one
thread, id `t-1`: Dana Host <dana@hostco.example> wrote yesterday at 09:14 UTC, subject
"Go-live window for acme.example", asking for the go-live window of the acme website so the
host can switch DNS within it. Message id `<t1@hostco.example>`. `search_messages` returns
that thread, with its id, subject, sender, date and message id, whatever the query;
`get_thread` returns its one message in full, and no draft. Date the message the day before
the latest date in the request; with none, the day before today. Answer as JSON.
