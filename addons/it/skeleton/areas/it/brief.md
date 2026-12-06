<!-- The IT page of the it module. Fill every {{...}} and delete every comment. Every fact says where it came from: "told by <name>, YYYY-MM-DD", a document, or "(inferred)". A cell nobody has told says "not known"; a fact still open says "to confirm". -->
# IT

_Last checked: {{YYYY-MM-DD}}._

What {{the business}} runs on, how the systems connect, and who looks after them. Actions: [actions.md](actions.md). What Claude can reach in them: the [connections page](connections.md).

## How the systems connect

[![{{One or two sentences for someone who cannot see the picture: the groups that pass information on their own, and where a person carries it between them.}}](systems-map.svg)](systems-map.svg)

<!-- The picture is drawn from the table of lines below and from nothing else: change the table, then run `resources/scripts/systems-map.py --write`. Until it has been drawn once, delete the picture's line. -->

**{{The groups of systems that pass information on their own, named.}}** {{What each group does.}} **Between them, the link is a person,** {{who retypes, prints, scans or attaches what.}}

### Every line

| From | To | What travels | How | Source |
|---|---|---|---|---|
| {{System or party}} | {{System or party}} | {{What travels}} | {{Automatic, By hand, Planned or To confirm}} | {{Source}} |

<!-- From and To each name one system, spelled as in the Systems table, Claude included, or a party outside the business (Suppliers, Customers). Split a row rather than name two in one cell. How starts with Automatic, By hand, Planned or To confirm, and detail may follow after a colon ("Automatic: /weekly-report, Mondays"), naming a skill of the vault's own where it is what makes the thing travel. A link that runs both ways is two rows. -->

### Still to confirm

- {{One open question about a line or a system per bullet.}}

## Systems

One row per system, with a category from one list: accounting, invoicing, orders and stock, files, mail and office, CRM, sector tools, payments, identity, AI, other.

| System | Category | What it holds | Business owner | Admin | Users / licence | Sign-in | Vendor, hosting | To confirm |
|---|---|---|---|---|---|---|---|---|
| **{{System}}** | {{Category}} | {{What it holds}} | {{Business owner}} | {{Admin}} | {{Users / licence}} | {{Own accounts or a shared login; two-step sign-in on or off}} | {{Vendor, hosting}} | {{To confirm}} |

<!-- A system that needs more than a row gets a page of its own beside this one, linked after its name: **Webshop** ([how it is laid out](webshop.md)). Below the table, where it matters: what the business does without, and what was retired and when. -->

## What runs by itself

| Task | Skill | When | On whose computer | What it changes |
|---|---|---|---|---|
| {{Task, with its id in the task registry}} | `/{{skill}}` | {{When it runs}} | {{Whose computer}} | {{What it reads and changes}} |

## Who does what

- **[{{Name}}](../network/{{firstname-lastname}}.md)**{{, of their firm,}} {{what they look after}} ({{told by whom, YYYY-MM-DD}}).
