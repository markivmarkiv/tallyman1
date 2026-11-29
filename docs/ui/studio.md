# Studio theme

A dark-first, dev-tool style monitor: one screen that answers "what is it doing, is it right, and can I stop it?"
Select it with `TALLYMAN_UI=studio` or `?theme=studio`.

![Studio theme, mid-run](studio-live.png)

- **Layout.** An icon rail; a header with breadcrumbs, a working search over the audit trail (⌘K, Ctrl+K or `/`), the model chip, the status badge and a red **Stop** (`#stop`, `POST /api/stop`) that never moves. Below: five KPI cards; the deliveries table and the audit trail on the left; the delivery inspector and *Needs your attention* on the right.
- **KPI cards.** Tool calls, model tokens, cost, policy denials and firewall hits are session totals. Each sparkline plots that number per delivery, so a spike points at the file that caused it.
- **Deliveries.** One row per `run_id`, with an outcome badge: green for imported and bill checked, grey for already imported and ignored, amber for quarantined, held and bill mismatch, red for stopped and failed. Each row also shows the reason, the rows added and the time. The running row shimmers. Click any row to inspect it; *Back to live* returns to the delivery in progress.
- **Inspector.** A vertical timeline of the eight pipeline steps, each with its evidence: bytes, layout, firewall findings, who read the file, the proof, dedupe counts and the commit batch. Below it are the latest decision and the proof. A proof is ✓ or ✗ with its method, which is one of running balances, opening + Σ = closing, the bill's lines, or the broken-line health report. `{ }` shows the column mapping that was checked, syntax-highlighted.
- **Audit trail.** Every record in monospace, coloured by kind, with highlighted JSON. Tool results and prompts are dimmed, denials and kills are red, and firewall hits are amber. Filters are All, Signal, Security and Model. The trail sticks to the newest event unless you scroll up.
- **Kill switch.** When it engages:
  - a red top bar shows the contract text;
  - the badge reads *Kill switch engaged* and Stop is disabled;
  - the step where it stopped gets a red square ("stopped here · nothing committed"), and later steps read "not reached".
- **Toasts** announce decisions and attention items. On a desktop they sit over the audit trail, never over the inspector. The backlog replayed on connect is silent.
- **Light and dark.** The theme follows `prefers-color-scheme`. The rail's half-circle button switches between Auto, Dark and Light (remembered) and lists the installed monitor themes. `?mode=dark` forces dark, which matters for recordings because headless browsers default to light.
- **Works offline.** It is one HTML file with inline CSS, JS and SVG, and no web fonts or CDNs. Inter and JetBrains Mono are used only if they are installed. It respects reduced motion and has no horizontal scroll from 1024 px up. Below 900 px it becomes a single scrolling column.
- **Report** (`themes/report_studio.css`). It is light for email clients and dark with `prefers-color-scheme`. The summary sits in a card, attention items are cards, and the tables are quiet.

Screenshots: `studio-live.png` (mid-run), `studio-stopped.png` (Stop pressed during a model call), `studio-report.png` (the owner's report, dark).
