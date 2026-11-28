# AGENT.md

**Track:** Life Admin (bank and card statements: the paperwork of being a person)
**Job:** you download statements from your banks and cards, or they arrive by email. Tallyman picks them up,
works out any bank's format, proves each one adds up, imports it into one ledger, tells you what needs your
attention (duplicate charges, price rises, new subscriptions, payment-redirection fraud, anything hostile),
and quarantines what it cannot prove. Unattended, local, free.

## Stack and models

| | |
|---|---|
| Language | Python 3.10+, standard library only (pytest for tests) |
| Model | `qwen2.5-coder:3b` (Apache-2.0), local via Ollama or llama.cpp. **Free; statements never leave the machine** |
| Model API | any OpenAI-compatible `/v1/chat/completions` endpoint (`TALLYMAN_LLM_BASE_URL`) |
| Storage | SQLite ledger (agent connection restricted by an SQLite authorizer), JSON rule files |
| Inputs | CSV/TSV (any common encoding/delimiter/decimal mark), XLSX (read with the stdlib), JSON, email (.eml) |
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
          ─► verify: running balances and/or opening + Σ = closing, to the cent   ← the judge of 1-5
          ─► dedupe (overlapping and repeated statements) ─► categorize (rules → keywords → model)
          ─► commit in ONE transaction (kill switch checked right before COMMIT)
          ─► learn: the proven layout becomes a rule; next time no model call
          ─► file into archive/ · quarantine/ · held/  ─► report to the owner
```

The model is used where judgment helps (unfamiliar layouts, payee categories) and never where arithmetic can
decide. A layout costs at most a couple of model calls the first time it is seen, and none after that.

| File | Role |
|---|---|
| `agent.py` | the state machine, the single `tool()` gate, outcomes |
| `verify.py` | the balance proof and its diagnostics |
| `mapping.py` | heuristics, model prompt, proof-guided search, applying a mapping |
| `numbers.py` | amounts and dates as banks write them (strict grouping grammar, lakh, CR/DR, month names) |
| `readers.py` | CSV/XLSX/JSON/EML readers, header and footer detection |
| `ledger.py` | SQLite schema, authorizer, snapshots, undo |
| `rules.py` | learned format and payee rules (plain JSON) |
| `insights.py` | categories and attention flags (duplicate charges, price changes, new subscriptions...) |
| `firewall.py` | injection signatures, formula cells, payment-redirection fraud |
| `policy.py` | capabilities, caps, preconditions |
| `killswitch.py`, `audit.py`, `monitor.py` | stop, record, watch |
| `report.py` | the owner's report (Markdown, HTML, email in the outbox) |
| `synth.py`, `bench.py`, `trap.py` | demo data, benchmark, Trap Pack harness |

## Tools and permissions

| Tool | Class | Precondition / cap |
|---|---|---|
| read_delivery, parse, query_ledger | read | 10 MB, 50k rows, 10 attachments |
| llm | read | 6 calls, 30k tokens, $0.25 per delivery; sees only redacted samples and payee names |
| commit_batch | write | passing balance proof or explicit owner approval; one transaction |
| learn_format | write | passing balance proof |
| learn_payees, write_report | write | |
| move_file | write | only inbox → archive/, quarantine/, held/ |
| send_report | write | owner address only |
| delete, pay, transfer, change payee, send email, fetch URL, execute | forbidden | not implemented |

## Outcomes

`imported` (proven) · `already_imported` · `held` (no balances: waits for `tallyman approve`) ·
`quarantined` (does not add up / not a statement / unsupported / crafted) · `stopped` (nothing committed) ·
`failed` (logged; file left in place).
