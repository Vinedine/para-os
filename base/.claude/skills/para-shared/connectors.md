# Connector sources

A source is only read, through its MCP server's read tools: no send, reply, forward, trash, label or calendar answer, and no write but a draft [drafting.md](drafting.md) saves or a calendar event `core.md` allows. By the source's kind:

| Kind | Declared as | Endpoint |
|---|---|---|
| **Mail** | `connector: <server>` in `## Triage sources`, or a `fetch-script` (`outlook.py fetch`, started with `paraos_vault.py run-script`) that prints candidates and decides nothing | the mailbox |
| **Recording** | `connector: <server> recording` in `## Triage sources` | the account |
| **Calendar** | `connector: <server>` in `## Agenda sources` | the calendar account |

**Find each job's tool by its suffix**, never the full `mcp__<server>__<tool>` name, which varies by client: search the server's tools for the job (`search`, `list`, `get`, `read`) to load deferred schemas. Only an empty search means the server is absent: skip the source and note it (`<source> declared but not connected - skipped`). A refused read tool is a permission to grant, not an absence.

**Check the signed-in account first** where the server exposes it (a profile or `me` tool): one that is not the row's Endpoint stops that source, `<source>: signed in as <account>, not <Endpoint> - skipped`.

## Mail

The window is the caller's: 30 days for `/para-triage`, per mailbox for `/para-ingest`, and for a fetch-script the `--days` its row's Endpoint passes, else 7. Every reader takes all received mail in the window, inbox and archive alike, as `outlook.py` does: a connector queries the whole mailbox less sent mail and drafts (`-in:sent -in:drafts` in Gmail), never the inbox alone. Sent mail is the sent pass's.

**The sent pass** (`📤 sent` in a row's `Type`, `/para-triage` alone): sent mail of the last 14 days, or `fetch --sent`, its threads joined to the inbox pass's on the same ledger and watermark, every message read. What triage makes of them: [its sources.md](../para-triage/references/sources.md#connector-sources).

Per source:

1. **Query**: the `Relevant when` text and the window, bulk mail dropped (promotions and social categories where the server has them, else the `List-Unsubscribe` header), in the server's own syntax. Machine senders (`noreply@`) stay in; narrow only for a mailbox measurably mostly bot mail, by that application's own domain, and say so in the report.
2. **Normalise to threads.** A server returning messages: group them by thread id and report how many messages became how many threads. Fetch subject, sender, recipients, date, the RFC822 `Message-ID` and, where the source has them, the `List-Id` and the mailbox's own label for the message's kind, verbatim as `marked` (Gmail's `CATEGORY_*`). Ask the search for headers where it has that option: a message's metadata may hold the `Message-ID` and no label. A date shown or written follows [timestamps.md](timestamps.md).
3. **The script applies the operator's exclusions**, `${PARAOS_HOME:-~/.paraos}/triage-exclusions.json`: `stage.py` for `/para-ingest`, `paraos_mail.py exclude <threads.json>` for any other caller ([shared library](scripts.md)), after the fetch and never as a query operator; repeat its counts in the report. The file is keyed by mailbox, plus `*` for every mailbox. An entry is one matcher with a `reason`: `subject` (equal, trimmed, case-insensitive), `subject_contains` (a whole word or phrase in the subject, case-insensitive), `from` (equal address), `domain` (the sender's domain or a subdomain of it), `to` (an address among To or Cc) or `list` (the `List-Id`); or a `group`, a label with `any`, a list of such matchers, under one reason. A thread drops only when no message in it survives. A file that does not parse applies nothing, and the script says so.
4. **Page until the window is exhausted** ([absent-is-not-zero.md](absent-is-not-zero.md)). A cap you stop at is a finding: `<mailbox>: stopped at N pages, window not fully covered`.
5. **Dedup against the caller's ledger on a watermark, never on the thread**: the caller's script compares each thread with its entry. An entry carries `seen_through`, the dedup key of the newest message at disposition, and `seen_date`, its received instant as a full ISO-8601 timestamp with offset; one lacking either, or carrying a bare day, is rewritten on the next disposition.
6. **Get the true message list before judging**, its metadata alone where the server offers that. A thread read can show an unsent draft like a sent mail: through a connector, a message from the mailbox's own address counts only where its label says sent or a search of the sent mail returns that very message; where neither can be had, surface the thread, never as answered. The newest message that counts settles the watermark, by the key `paraos_mail.py key` prints ([shared library](scripts.md)), never one computed by hand. Say in the report where it is a `provider:` key, since cross-mailbox dedup is off there.

## Recording

Jobs: list the items in the window, read each one's transcript or summary, and dedup on the item's id in the caller's ledger as a mail thread's key. Each item is judged as a staged note is: no thread, no sent pass, and no unanswered reply.

## Calendar

Jobs: list the events from today through `T+30`, filtered by the row's `Relevant when`.

## Sign-in and security codes

A message delivering authentication material (a one-time or verification code, a sign-in or magic link, an activation, password-reset or recovery link, a token) is **Dismiss (noise)** for every caller and unrouted for `/para-ingest`: never staged, noted, filed or named in anything a run writes or shows, its ledger `subject` and `reason` reading `sign-in or security code`. Report one count per mailbox, `sign-in and security codes: 3`, and point an operator who asks to the mailbox. A message asking the operator to sign in, share a code or grant access is not this: it is held per [untrusted-content.md](untrusted-content.md).
