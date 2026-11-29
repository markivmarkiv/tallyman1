# The "ios" theme

`TALLYMAN_UI=ios` or `http://127.0.0.1:8788/?theme=ios`. An original design in the style of a native iPhone app:
phone-first, for a narrow window or a phone (the monitor only listens on 127.0.0.1, so reaching it from a phone
means forwarding the port yourself, e.g. over SSH). One self-contained file
(`tallyman/monitor_ios.html`, no external fonts, scripts or images) plus `tallyman/themes/report_ios.css` for the report.

![live](ios-live.png) ![stopped](ios-stopped.png)

- **Phone first.** One column, a large title that collapses into the navigation bar when you scroll, safe-area padding,
  every control at least 44 px tall. On a laptop it becomes a floating phone-width screen on a soft background, with a
  summary panel beside it (outcome tallies, live status, links to the other themes): see `ios-desktop.png`.
- **Stop is always under your thumb.** A full-width red capsule in a fixed bottom toolbar. Pressing it posts to
  `/api/stop`; the status turns red, a banner pins the exact kill-switch text to the top, and an alert confirms
  "Kill switch engaged: … Nothing was committed. Run `tallyman resume` to re-arm." The button then greys out as "Stopped".
- **The delivery in progress is a live activity card**: file name, an 8-segment progress bar of the pipeline
  (receive → identify → firewall → map → verify → dedupe → categorize → commit), what it is doing in plain words
  ("Local model is reading the columns…") and elapsed time. When it finishes, the bar shows where it ended (green, amber at
  the step that quarantined it, red where it was stopped) with the outcome and its reason.
- **Four tiles** for the counters (tool calls, model tokens, cost, firewall hits and policy denials), session totals with the
  current delivery underneath.
- **Inset grouped lists** carry the rest: *Needs your attention* (insights, plus fraud warnings, hidden instructions and bill
  checks), *Latest proof* (the balance equation, the bill's own lines, or the broken lines), the latest decision and the
  outcome, *Deliveries* (one row per delivery, coloured outcome glyph, tap for rows, time and model use) and *Activity*,
  the audit trail, newest first, with tool results and prompts quieter and stops in red (tap a prompt to read it).
- Notification-style banners appear for fraud warnings, hidden instructions, bills that don't add up and the sent report.
- Light and dark follow the system, using iOS-like system colours; icons are hand-drawn inline SVG.
- The report stylesheet turns lists into grouped cells and, on a phone, each table row into a card under a legend of its
  column names, so nothing scrolls sideways at 390 px.
