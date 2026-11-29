# Mac theme

`TALLYMAN_UI=mac` or `http://127.0.0.1:8788/?theme=mac`. Files: `tallyman/monitor_mac.html`, `tallyman/themes/report_mac.css`.

![Live run](mac-live.png)
![Stopped with the kill switch (dark mode)](mac-stopped.png)

An original design in the style of a native desktop app: a window on a soft wallpaper, decorative window controls, a translucent sidebar, a unified toolbar and an inspector.

- **Toolbar:** the app name, a filter (all events / decisions / problems), the status capsule (`● Armed · watching`, `■ Stopped`, `Agent offline`) and a red **Stop** button (`id="stop"`, also ⌘. or Ctrl+.). It posts to `/api/stop`, then disables itself and reads "Stopped".
- **Sidebar:** "Live activity" follows whatever is running. Below it, one row per delivery, with a file-type glyph, the outcome and a coloured outcome mark. Click a delivery to inspect it; Esc goes back to live. The footer bar shows outcomes so far, the model and the total cost.
- **Path bar:** the pipeline steps (receive → identify → firewall → map → verify → dedupe → categorize → commit). The current step is a blue pill, done steps get a tick, the step where a delivery was held back turns amber or red, and steps it never needed are struck through.
- **Tiles:** tool calls, model tokens, cost, policy denials and firewall hits, for the session or for the selected delivery. Denials turn red and firewall hits amber.
- **Event table:** a console-style audit trail with time, delivery, kind and details, newest at the bottom and auto-scrolling. Tool results and prompts are greyed out. Denials, cancellations and kills are red; firewall hits, health reports and attention items are amber. Click a row to expand its JSON, or the exact prompt the model saw. Click the `#` column to open that delivery.
- **Inspector:** Proof (balance proof, bill arithmetic with its lines, or the line-by-line health report), Latest decision, Outcome with its reason and rows, and Needs your attention (insights, fraud and impersonation flags, bill mismatches).
- **Kill switch:** a red alert strip reads "Kill switch engaged: <reason>. Nothing was committed. Run `tallyman resume` to re-arm." It comes from `event: status`, from the Stop response, or from a `killed`/`kill_switch` record, so replaying a kill trace shows it too.
- **Notifications:** short banners for attention items, fraud warnings, the report being sent and the stop. They never appear during the backlog replay on connect.
- Light and dark follow the system setting (`prefers-color-scheme`), using macOS-like system colours. There are no external fonts, scripts or images: the system font stack and hand-drawn inline SVG glyphs. It is designed for 1280 wide and stays usable at 1024 (step labels collapse to glyphs) with no horizontal scroll.
- **Report** (`report_mac.css`): a white document sheet on window grey with grouped lists and tables in the same style. Light and dark.

![Owner report](mac-report.png)
