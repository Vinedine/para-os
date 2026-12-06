<!-- The IT page of the it module. Fill every {{...}} and delete every comment. Every fact says where it came from: "told by <name>, YYYY-MM-DD", a document, or "(inferred)". A cell nobody has told says "not known"; a fact still open says "to confirm". Never a password, a key or a recovery code. The tables are the inventory NIST CSF 2.0 asks for under Asset Management: the devices (ID.AM-01), the systems (ID.AM-02), the data flows (ID.AM-03), the suppliers' services (ID.AM-04) and what matters most (ID.AM-05). -->
# IT

_Last checked: {{YYYY-MM-DD}}._

What {{the business}} runs on, how the systems connect, and who looks after them. Actions: [actions.md](actions.md). What Claude can reach in them: the [connections page](connections.md).

## How the systems connect

[![{{One or two sentences for someone who cannot see the picture: the groups that pass information on their own, and where a person carries it between them.}}](systems-map.svg)](systems-map.svg)

<!-- The picture is drawn from the data flows below and from nothing else: change the table, then run `resources/scripts/systems-map.py --write`. Until it has been drawn once, delete the picture's line. -->

**{{The groups of systems that pass information on their own, named.}}** {{What each group does.}} **Between them, the link is a person,** {{who retypes, prints, scans or attaches what.}}

### Every data flow

| From | To | What travels | How | Source |
|---|---|---|---|---|
| {{System or party}} | {{System or party}} | {{What travels}} | {{Automatic, By hand, Planned or To confirm}} | {{Source}} |

<!-- From and To each name one system, spelled as in the Systems table, Claude included, or a party outside the business (Suppliers, Customers). Split a row rather than name two in one cell. How starts with Automatic, By hand, Planned or To confirm, and detail may follow after a colon ("Automatic: /weekly-report, Mondays"), naming a skill of the vault's own where it is what makes the thing travel. A link that runs both ways is two rows. -->

### Still to confirm

- {{One open question about a data flow or a system per bullet.}}

## Systems

One row per system, with a category from one list: accounting, invoicing, orders and stock, files, mail and office, CRM, sector tools, payments, identity, AI, other.

| System | Category | What it holds | Business owner | Admin | Users / licence | Vendor, hosting | To confirm |
|---|---|---|---|---|---|---|---|
| **{{System}}** | {{Category}} | {{What it holds}} | {{Business owner}} | {{Admin}} | {{Users / licence}} | {{Vendor, hosting}} | {{To confirm}} |

<!-- A system that needs more than a row gets a page of its own beside this one, linked after its name: **Webshop** ([how it is laid out](webshop.md)). Below the table, where it matters: what the business does without, and what was retired and when. -->

### How each system is protected

| System | Accounts | Two-step sign-in | Passwords and recovery codes | If it stops | Classification | Personal data | Stored in | Processor agreement | Backup | Supported until |
|---|---|---|---|---|---|---|---|---|---|---|
| **{{System}}** | {{Own accounts, or a shared login}} | {{On, Off or Not offered}} | {{Where they are kept, and who has them}} | {{Work stops, Can wait a day, or Little; and how long it may be down}} | {{Public, Internal or Confidential}} | {{Whose, and what; or None}} | {{Country or region}} | {{Signed, In the terms, or None}} | {{Where, how often, and when a restore was last tried; or None}} | {{YYYY-MM-DD, or Current}} |

<!-- One row per system of the Systems table, spelled the same. Accounts says only whether each person signs in as themself. Passwords and recovery codes says where they are kept and who has them, never the value. If it stops is what happens to the work when the system is down, and how long it may be down before that hurts. Classification is the most sensitive information it holds: Public, Internal or Confidential. Supported until is the date its vendor stops fixing it; a service its vendor keeps up to date says Current. Processor agreement is the GDPR one, for a system that keeps personal data on the business's behalf; write "not needed" where it keeps none. A backup nobody has restored from says so. -->

### What it costs

| System | Per month | What for | How sure |
|---|---|---|---|
| **{{System}}** | {{Amount per month}} | {{What it buys: the plan, the seats}} | {{Read on a bill of YYYY-MM, or a list price (inferred)}} |

<!-- Optional: delete the section where the business keeps its costs elsewhere. Where it stays, every system of the Systems table has a row, free ones included, in the vault's currency. An amount read on this year's bill, invoice or statement beats a list price, which says (inferred). -->

## Devices

| Device | Who uses it | What runs on it | Disk encryption | Screen lock | Updates | Backup |
|---|---|---|---|---|---|---|
| **{{Device}}** | {{Who}} | {{The scheduled tasks and integrations it runs and the keys it holds; or Only the work}} | {{On, Off or Not offered}} | {{After how long, and with what: a PIN, a password, a fingerprint}} | {{Automatic, or by whom}} | {{Where and how often; or None}} |

<!-- One row per laptop, desktop, phone, tablet, server and network box the work runs on, a person's own device used for work included. What runs on it is what stops, and what is exposed, when the device is lost. -->

## What runs by itself

| Task | Skill | When | On whose computer | What it changes |
|---|---|---|---|---|
| {{Task, with its id in the task registry}} | `/{{skill}}` | {{When it runs}} | {{Whose computer}} | {{What it reads and changes}} |

## Who does what

- **[{{Name}}](../network/{{firstname-lastname}}.md)**{{, of their firm,}} {{what they look after}} ({{told by whom, YYYY-MM-DD}}).
