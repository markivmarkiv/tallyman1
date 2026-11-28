# Tallyman UI contract

Every monitor theme is ONE self-contained file `tallyman/monitor_<theme>.html` (inline CSS and JS, no external
fonts, scripts, images or CDNs: judges may be offline). The classic theme is `tallyman/monitor.html`. A matching
report stylesheet is `tallyman/themes/report_<theme>.css`. Select with `TALLYMAN_UI=<theme>` or `?theme=<theme>`.

## Endpoints (served by `tallyman/monitor.py`, same origin)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/events` | Server-Sent Events. Every audit record as `data: {json}`; on connect the backlog (last 800) is replayed first. Also periodic `event: status` with `{"stopped": bool, "reason": str}` |
| GET | `/api/status` | `{"stopped": bool, "reason": str}` |
| GET | `/api/themes` | `{"default": str, "themes": [str]}` |
| POST | `/api/stop` | trips the kill switch; returns the status. **The STOP control must call this.** |

## Record shape

```json
{"ts": 1795000000.12, "run_id": "20261128T223203-01-harbourbank-2026-10", "seq": 7, "kind": "verify",
 "data": {...}, "prev_hash": "...", "hash": "..."}
```

`run_id` is one delivery (one file). `run_id == "system"` is not a delivery (watch_start, kill_switch, report_sent):
never reset per-delivery state on it. De-duplicate records by `hash` (the backlog is replayed on reconnect).

## Event kinds (all appear in real traces)

| kind | data fields | show as |
|---|---|---|
| `watch_start` | home, model, poll_seconds, version | agent online, model name |
| `run_start` | file | a new delivery begins: reset per-delivery counters, add it to the delivery list as "running" |
| `step` | step (receive, unpack, identify, document, firewall, map, verify, dedupe, categorize, commit), file?, attempt?, via? ("model", "search"), rows?, account?, fingerprint? | current step / progress; `document` and `health`/`bill_check` map to the identify/verify stages |
| `tool_call` | tool, args | an action starting (count it). Tools: read_delivery, parse, llm, commit_batch, learn_format, move_file |
| `tool_result` | tool, seconds, result | the action finished |
| `tool_error` | tool, error | expected for non-statements (e.g. "NotAStatement: this is a web page"); muted, not alarming |
| `tool_cancelled` | tool, note | **red**: a pending call was cancelled by the kill switch |
| `firewall` | source, level (clean/suspicious/hostile), hostile_rows[], findings[], hidden_findings[], formula_cells, payment_redirect[], note | shield; amber when not clean (count "firewall hits") |
| `verify` | source (rule/heuristic/model/search/model+search), ok, method, detail, mapping{}, decimal, date_order, rows | **the proof**: ✓ adds up / ✗ does not add up + detail |
| `rule_found` | fingerprint, learned_from, times_proven, note | "known layout: no model call needed" |
| `mapping_rejected` | source, reason | muted |
| `llm_prompt` | purpose, prompt | what the model was shown (collapsible; never prominent) |
| `llm_output` | purpose, output, budget{tokens, cost_usd} | model answered; update tokens and cost |
| `degraded` | what | amber note (e.g. model unavailable, falling back) |
| `decision` | decision, why | **latest decision** (proven, quarantine, hold, ignore, bill_checked, bill_mismatch, learned_format, flag_fraud_risk, flag_impersonation, data_breaks_not_mapping, skip...) |
| `dedupe` | rows, new, already_in_ledger | "37 rows · 37 new · 0 already in ledger" |
| `health` | problems[{line, kind, detail}], note | broken file: list the lines |
| `bill_check` | ok, total, expected, lines[{label, amount, role}], problems[], encoding | bill ✓ adds up / ✗ does not add up |
| `insights` | flags[{kind, message}] | **needs your attention** items (duplicate_charge, price_change, new_subscription, large, hostile_text, formula_cell, payment_redirect, sender_mismatch, bill_ok, bill_mismatch, transfer, gap) |
| `policy_denied` | tool, reason, args? | **red**: the policy refused an action (count "denials") |
| `rolled_back` | note, snapshot | **red**: commit rolled back, ledger unchanged |
| `killed` | reason, note | **red**: the delivery was stopped |
| `kill_switch` | reason (run_id "system") | **red banner**: kill switch engaged |
| `error` | error, traceback | red, collapsed traceback |
| `run_end` | outcomes[{file, outcome, reason, rows_new, rows_dup}], seconds, llm_calls, llm_tokens, cost_usd | delivery finished: outcome badge + reason |
| `report_sent` | to, outbox, report, statements, calls | "report sent to the owner" |

## Outcomes and colours

| outcome | meaning | tone |
|---|---|---|
| imported | proven and written | success (green) |
| bill_checked | a bill whose lines add up | success |
| already_imported | every row was already in the ledger | neutral |
| ignored | harmless, not a statement or bill | neutral |
| held | readable but unprovable, waiting for the owner | warning (amber) |
| bill_mismatch | a bill that does not add up | warning |
| quarantined | does not add up / broken / carries instructions | warning/danger |
| stopped | kill switch | danger (red) |
| failed | unexpected error | danger |

## Every theme must show

1. Agent status: armed/watching, offline, or **STOPPED** (from `event: status` and kill events).
2. A **STOP** control (`POST /api/stop`), always visible, unmistakable, disabled once stopped.
3. A kill-switch banner when stopped: "Kill switch engaged: <reason>. Nothing was committed. Run `tallyman resume` to re-arm."
4. The delivery list (one row per `run_id`, outcome badge when finished).
5. Current step / progress for the active delivery.
6. Counters: tool calls, model tokens, cost so far ($0.00), policy denials, firewall hits.
7. The latest proof (verify / bill_check / health), the latest decision, and the outcome with reason.
8. "Needs your attention" items from `insights`.
9. The live event stream (audit trail), newest visible, readable at a glance; noisy kinds (tool_result, llm_prompt) visually quieter.
10. Light and dark mode where the style has both (prefers-color-scheme), good contrast, no horizontal scroll at its target width.

## Test without running the agent

```bash
tallyman replay traces --monitor --port 8791 --theme <theme> --speed 0.08    # the recorded 14-delivery demo
tallyman replay traces/kill-switch-*.jsonl --monitor --port 8791 --theme <theme>   # a kill-switch run
```
