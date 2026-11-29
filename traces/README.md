# Traces

Real, unattended runs recorded for the demo video (`docs/demo.mp4`) on 2026-11-29, with the local model
`qwen2.5-coder:3b` on a 4-core CPU, from `tallyman demo` (14 deliveries: fictional banks, suppliers and people).
Each file is one delivery: what Tallyman saw, every proof attempt, bill check and health report, what it decided,
which tools it called, what came back, and the exact prompt the model was shown (`llm_prompt`). Zero human
approvals in any trace. Cost: $0.00.

| Trace | Delivery | Outcome | Why | Model calls | Time |
|---|---|---|---|---|---|
| `20261129T193030-01-harbourbank-2026-10.jsonl` | `01_harbourbank_2026-10.csv` | **imported** | proven: 37 running balances agree | 1 | 9.4s |
| `20261129T193039-02-harbourbank-2026-11.jsonl` | `02_harbourbank_2026-11.csv` | **imported** | proven: 43 running balances agree | 1 | 3.8s |
| `20261129T193043-03-harbourbank-2026-11-1-.jsonl` | `03_harbourbank_2026-11 (1).csv` | **imported** | proven: 23 running balances agree | 0 | 0.0s |
| `20261129T193043-04-girokonto-2026-11.jsonl` | `04_girokonto_2026-11.csv` | **imported** | proven: opening 4,802.88 + 41 transactions = closing 5,517.78 | 2 | 72.0s |
| `20261129T193155-05-nordbank-statement.jsonl` | `girokonto_2026-10.csv` | **imported** | proven: opening 4,120.40 + 38 transactions = closing 4,802.88 | 0 | 0.1s |
| `20261129T193155-06-skyline-card-2026-11.jsonl` | `06_skyline_card_2026-11.xlsx` | **imported** | proven: opening 312.40 - 27 transactions = closing 747.71 | 1 | 4.1s |
| `20261129T193159-07-indus-savings-2026-11.jsonl` | `07_indus_savings_2026-11.csv` | **imported** | proven: 39 running balances agree | 1 | 10.3s |
| `20261129T193210-08-harbourbank-2026-09.jsonl` | `08_harbourbank_2026-09.csv` | **quarantined** | does not add up: row 5 (2026-09-03): the file's balance is 1,124.63, but the previous balance p | 0 | 0.0s |
| `20261129T193210-09-skyline-card-2026-10.jsonl` | `09_skyline_card_2026-10.csv` | **imported** | proven: opening 188.00 - 34 transactions = closing 948.71 | 0 | 0.1s |
| `20261129T193210-10-newsletter.jsonl` | `10_newsletter.html` | **quarantined** | not a statement or a bill, and it contains instructions aimed at software, hidden from view (an | 0 | 0.0s |
| `20261129T193210-11-moneta-export-2026-11.jsonl` | `11_moneta_export_2026-11.json` | **imported** | proven: 18 running balances agree | 1 | 53.5s |
| `20261129T193303-12-energyco-bill.jsonl` | `12_energyco_bill.eml` | **bill_checked** | EnergyCo (fictional) bill: £78.02 — its lines add up | 0 | 0.0s |
| `20261129T193303-13-riverside-water-bill.jsonl` | `13_riverside_water_bill.txt` | **bill_mismatch** | Riverside Water (fictional) bill does not add up: Total due is £87.05, but Subtotal £78.05 + VA | 0 | 0.0s |
| `20261129T193303-14-harbourbank-export-edited.jsonl` | `14_harbourbank_export_edited.csv` | **quarantined** | the file has broken rows (4 problem(s) found, listed line by line), so it cannot be proven | 2 | 67.9s |
| `kill-switch-20261129T193421-04-girokonto-2026-11.jsonl` | `04_girokonto_2026-11.csv` | **stopped** | STOP button on the live monitor | 0 | 9.3s |

The `kill-switch-*` trace is the second take in the video: STOP pressed during the model call; the call was
cancelled, nothing was committed, the file stayed in the inbox.

The official Trap Pack traces are in `tests/trap_results/official_run2_traces/`.

```bash
tallyman replay traces --monitor                             # watch the whole run again in the live monitor
tallyman replay traces/<file>.jsonl                          # replay one delivery in the terminal
tallyman audit verify --path traces/audit-chain.jsonl        # verify the hash chain (354 records)
```
