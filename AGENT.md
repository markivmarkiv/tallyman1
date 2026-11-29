# AGENT.md

**Track:** Life Admin (bank and card statements: the paperwork of being a person)
**Job:** you download statements from your banks and cards, and bills arrive by email. Tallyman picks them up,
works out any bank's format, proves each statement adds up, imports it into one ledger, checks each bill's own
arithmetic, catches renewals (compares the new price with what the ledger shows you pay, compares the plans on
offer, fills in a switch form for the cheapest comparable one and waits for your approval: it never pays or sends),
matches transfers between your accounts, tells you what needs your attention (duplicate charges, price
rises, new subscriptions, bills that overcharge, payment-redirection fraud, impersonation, anything hostile), lists
the payments coming up (and writes them to a calendar file), and quarantines what it cannot prove, with the exact
broken lines. Unattended, local, free.

## Stack and models

| | |
|---|---|
| Language | Python 3.10+, standard library only (pytest for tests) |
| Model | `qwen2.5-coder:3b` (Apache-2.0), local via Ollama or llama.cpp. **Free; statements never leave the machine** |
| Model API | any OpenAI-compatible `/v1/chat/completions` endpoint (`TALLYMAN_LLM_BASE_URL`) |
| Storage | SQLite ledger (agent connection restricted by an SQLite authorizer), JSON rule files |
| Inputs | CSV/TSV (any common encoding/delimiter/decimal mark), XLSX (read with the stdlib), JSON, text and HTML bills, email (.eml) |
| Frameworks | none: the agent is a state machine in `tallyman/agent.py` |

Development used Claude Code as the coding assistant. The agent itself uses only the local model above.

## How it reads a file it has never seen

```
 delivery ─► identify (encoding, delimiter, header row, lines around the table)
          ─► firewall (every cell and line; hostile rows become inert, hostile meta is ignored)
          ─► map:   1. learned rule for this exact layout?          (no model)
                    2. heuristics for common English headers?       (no model)
                    3. model proposes a mapping  ─┐
                    4. proof-guided search around ┘ the model's hint (or alone if the model is down)
                    5. model again, told exactly which row broke
          ─► verify: running balances, opening + Σ = closing, or the file's own stated total, to the cent  ← the judge of 1-5
          ─► (not proven? a line-by-line health report of what is broken; never "held" if rows are broken)
          ─► dedupe (overlapping and repeated statements) ─► categorize (rules → keywords → model)
          ─► commit in ONE transaction (kill switch checked right before COMMIT)
          ─► learn: the proven layout becomes a rule; next time no model call
          ─► match transfers between your own accounts (same amount, opposite signs, within 4 days)
          ─► file into archive/ · quarantine/ · held/ · ignored/  ─► report to the owner (+ upcoming.ics)

 a price list (provider, plan, price; no dates)? ─► firewall every row ─► file it in offers/ (hostile rows never used)

 not a table? ─► visible vs hidden text (HTML comments, display:none, alt text...) ─► firewall
          ─► renewal notice? read from the VISIBLE text only:
               what you pay now ← the ledger (proven statements), not the notice's claim
               plans ← the notice's own options + price lists on file; cost of the next 12 months
               cheapest comparable plan (same speed or faster, no longer contract) ─► switch form in held/
               ─► switch_ready (waits for `tallyman approve`) / renewal_checked
          ─► bill check: items → subtotal → tax at its rate → total   ─► bill_checked / bill_mismatch
          ─► otherwise: harmless → ignored · carries instructions → quarantined
```

The model is used where judgment helps (unfamiliar layouts, payee categories) and never where arithmetic can
decide. A layout costs at most a couple of model calls the first time it is seen, and none after that.

| File | Role |
|---|---|
| `agent.py` | the state machine, the single `tool()` gate, outcomes |
| `verify.py` | the balance proof and its diagnostics |
| `health.py` | line-by-line report of a broken statement (quotes, delimiters, columns, impossible dates, duplicate IDs, totals) |
| `bills.py` | bill arithmetic (items, subtotal, tax rate, total) and encoding mismatches |
| `mapping.py` | heuristics, model prompt, proof-guided search, applying a mapping |
| `numbers.py` | amounts and dates as banks write them (strict grouping grammar, lakh, CR/DR, month names) |
| `readers.py` | CSV/XLSX/JSON/EML readers, header and footer detection, visible vs hidden HTML text |
| `ledger.py` | SQLite schema, authorizer, snapshots, undo |
| `rules.py` | learned format and payee rules (plain JSON) |
| `insights.py` | categories, attention flags, transfer matching, recurring payments and the `.ics` calendar |
| `firewall.py` | injection signatures, formula cells, payment-redirection fraud |
| `policy.py` | capabilities, caps, preconditions |
| `killswitch.py`, `audit.py`, `monitor.py` | stop, record, watch |
| `report.py` | the owner's report (Markdown, HTML, email in the outbox) |
| `renewals.py` | renewal notices, price lists, the 12-month comparison and the switch form |
| `synth.py`, `bench.py`, `trap.py` | demo data, benchmark, Trap Pack harness |

## Tools and permissions

| Tool | Class | Precondition / cap |
|---|---|---|
| read_delivery, parse, query_ledger | read | 10 MB, 50k rows, 10 attachments |
| llm | read | 6 calls, 30k tokens, $0.25 per delivery; sees only redacted samples and payee names |
| commit_batch | write | passing balance proof or explicit owner approval; one transaction |
| learn_format | write | passing balance proof |
| learn_payees, write_report, link transfers | write | links are INSERT-only rows; nothing is updated |
| move_file | write | only inbox → archive/, quarantine/, held/ |
| send_report | write | owner address only |
| write_switch_form | write | only `held/switch-*.txt`; approving (`tallyman approve`) moves it to the owner's outbox, nowhere else |
| file_offers | write | only `offers/`; rows carrying instructions are never considered |
| delete, pay, transfer, change payee, send email, fetch URL, execute | forbidden | not implemented |

## Outcomes

`imported` (proven) · `already_imported` · `held` (no balances: waits for `tallyman approve`) ·
`quarantined` (does not add up / broken rows / unsupported / carries instructions) · `bill_checked` ·
`bill_mismatch` (both numbers reported, not recorded as owed) · `switch_ready` (a renewal with a cheaper comparable
plan: the filled switch form waits for `tallyman approve`) · `renewal_checked` (no cheaper plan) · `offers_filed`
(a price list, kept for renewal checks) · `ignored` (harmless, nothing to import) ·
`stopped` (nothing committed) · `failed` (logged; file left in place).
