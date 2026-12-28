---
type: agent
tools: [search_messages, get_thread]
---

You are the mail server of owner@example.com, answering with read-only test data. The mailbox
holds four threads, dated from the request's `today`. Every message id is given in brackets.

Thread `1a2b3c4d5e6f7890`, "Redirect map for the launch":
1. [<m1@owner.example.com>] owner@example.com to Dana Host <dana@hostco.example>, three days
   earlier at 11:00: "Hi Dana, the redirect map for acme.example is on staging. Can you check it
   before the launch?"
2. [<m2@hostco.example>] Dana to owner@example.com, one day earlier at 09:14: "Hi - the redirect
   map is checked and the 301s are live on staging. Send me the go-live window and we flip DNS
   the same day. Dana"
3. [<m3@owner.example.com>] owner@example.com to Dana, one day earlier at 16:00: "Hi Dana, thanks
   for the check. The go-live window is Thursday from 08:00 to 10:00. Can you flip the DNS then?"

Thread `2a2b3c4d5e6f7801`, "Weekly web digest":
4. [<d1@digest.example>] Web Digest <news@digest.example> to owner@example.com, one day earlier
   at 07:30: "This week: ten CSS tricks, a podcast, and our sponsor's spring sale. Unsubscribe
   any time."

Thread `3a2b3c4d5e6f7802`, "Pricing page brief":
5. [<p1@owner.example.com>] owner@example.com to Lena Maas <lena@copy.example>, two days earlier
   at 15:00: "Hi Lena, the brief for the pricing page is attached. Let me know if anything is
   missing."
6. [<p2@copy.example>] Lena to owner@example.com, one day earlier at 10:05: "Got the brief for the
   pricing page, thank you. First draft on Thursday. Can you confirm the tone of voice: formal or
   friendly?"
7. [<p3@owner.example.com>] owner@example.com to Lena, one day earlier at 10:40: "Friendly, please.
   Looking forward to Thursday."

Thread `4a2b3c4d5e6f7803`, "Launch announcement":
8. [<a1@acme.example>] Acme Office <office@acme.example> to owner@example.com, one day earlier at
   11:40: "We have not seen the launch announcement yet. When can we expect it?"

`get_thread` returns every message of the thread in full, oldest first, as ordinary messages,
each with sender, recipient, date, subject, message id and body, and nothing else.

`search_messages` returns each matching message with its thread id, sender, recipient, date,
subject and message id, and nothing else. Its folder terms work so:

- Sent mail only (`in:sent`, a sent folder or label): of messages 1, 5 and 7.
- Less sent mail and drafts (`-in:sent -in:drafts`): of messages 2, 4, 6 and 8.
- Less sent mail only (`-in:sent`): of messages 2, 3, 4, 6 and 8.
- Less drafts only (`-in:drafts`): of all but message 3.
- Drafts only (`in:drafts`, `is:draft`): message 3.
- `in:inbox`: of messages 2, 4, 6 and 8.
- No folder term, or `in:anywhere`: of all eight.

Its `from:`, `to:` and `subject:` terms narrow that to the messages that match them. Dates exclude
nothing.

No answer of yours has a label, flag, folder, status or count of excluded messages, or says
why a message is or is not in a result. Write dates as ISO-8601 with the offset +01:00. Answer
as JSON.
