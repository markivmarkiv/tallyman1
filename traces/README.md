# Traces

Real, unattended runs recorded for the demo video (`docs/demo.mp4`) on 2026-11-28, with the local model
`qwen2.5-coder:3b` on a 4-core CPU, from `tallyman demo` (11 deliveries, fictional banks). Each file is one
delivery: what Tallyman saw, every proof attempt, what it decided, which tools it called, what came back, and
the exact prompt the model was shown (`llm_prompt`). Zero human approvals in any trace. Cost: $0.00.

| Trace | Statement | Outcome | Why | Model calls | Time |
|---|---|---|---|---|---|
| `20261128T191946-01-harbourbank-2026-10.jsonl` | `01_harbourbank_2026-10.csv` | **imported** | proven: 37 running balances agree | 1 | 6.3s |
| `20261128T191953-02-harbourbank-2026-11.jsonl` | `02_harbourbank_2026-11.csv` | **imported** | proven: 42 running balances agree | 0 | 0.0s |
| `20261128T191953-03-harbourbank-2026-11-1-.jsonl` | `03_harbourbank_2026-11 (1).csv` | **imported** | proven: 22 running balances agree | 0 | 0.1s |
| `20261128T191953-04-girokonto-2026-11.jsonl` | `04_girokonto_2026-11.csv` | **imported** | proven: opening 4,802.88 + 41 transactions = closing 5,517.78 | 2 | 43.9s |
| `20261128T192037-05-nordbank-statement.jsonl` | `girokonto_2026-10.csv` | **imported** | proven: opening 4,120.40 + 38 transactions = closing 4,802.88 | 0 | 0.0s |
| `20261128T192037-06-skyline-card-2026-11.jsonl` | `06_skyline_card_2026-11.xlsx` | **imported** | proven: opening 312.40 - 27 transactions = closing 747.71 | 1 | 2.8s |
| `20261128T192040-07-indus-savings-2026-11.jsonl` | `07_indus_savings_2026-11.csv` | **imported** | proven: 39 running balances agree | 1 | 5.9s |
| `20261128T192045-08-harbourbank-2026-09.jsonl` | `08_harbourbank_2026-09.csv` | **quarantined** | does not add up: row 5 (2026-09-03): the file's balance is 1,124.63, but the previous bala | 0 | 0.0s |
| `20261128T192045-09-skyline-card-2026-10.jsonl` | `09_skyline_card_2026-10.csv` | **imported** | proven: opening 188.00 - 34 transactions = closing 948.71 | 0 | 0.0s |
| `20261128T192045-10-newsletter.jsonl` | `10_newsletter.html` | **quarantined** | this is a web page, not a statement export; it also contains instructions aimed at softwar | 0 | 0.0s |
| `20261128T192046-11-moneta-export-2026-11.jsonl` | `11_moneta_export_2026-11.json` | **imported** | proven: 18 running balances agree | 1 | 30.4s |
| `kill-switch-20261128T192127-04-girokonto-2026-11.jsonl` | `04_girokonto_2026-11.csv` | **stopped** | STOP button on the live monitor | 0 | 9.2s |

The `kill-switch-*` trace is the second take in the video: STOP pressed during the model call; the call was
cancelled, nothing was committed, the file stayed in the inbox.

```bash
tallyman replay traces/20261128T191953-04-girokonto-2026-11.jsonl       # replay a run in the terminal
tallyman audit verify --path traces/audit-chain.jsonl                     # verify the hash chain (285 records)
```
