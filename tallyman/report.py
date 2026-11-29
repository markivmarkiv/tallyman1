"""The owner's report: what came in, what was proven, what needs you. Markdown + HTML + an email in the outbox."""

from __future__ import annotations

import re

import datetime as dt
import html
from email.message import EmailMessage
from pathlib import Path

from tallyman import ledger
from tallyman.insights import money

ICON = {"imported": "✅", "already_imported": "↩️", "held": "⏸️", "quarantined": "🛑", "stopped": "■", "failed": "❌",
        "bill_checked": "🧾", "bill_mismatch": "⚠️", "ignored": "📄", "renewal_checked": "🔄", "switch_ready": "✍️",
        "offers_filed": "🗂️"}
ATTN = {"payment_redirect": "🚨", "sender_mismatch": "🎭", "hostile_text": "🛡️", "bill_mismatch": "🧾",
        "duplicate_charge": "⚠️", "price_change": "📈", "new_subscription": "🆕", "large": "💸", "gap": "🕳️",
        "formula_cell": "🧪", "bill_ok": "✔️", "transfer": "🔁", "renewal_rise": "⏫", "cheaper_plan": "💡"}
ORDER = ["payment_redirect", "sender_mismatch", "bill_mismatch", "renewal_rise", "cheaper_plan", "hostile_text",
         "duplicate_charge", "gap",
         "price_change", "new_subscription", "large", "formula_cell", "bill_ok", "transfer"]


def coming_up(db, horizon: int = 45):
    """(as_of, due-soon recurring payments, subscriptions summary lines) from the whole ledger."""
    from tallyman import insights as ins

    last = db.execute("SELECT MAX(date) FROM transactions").fetchone()[0]
    if not last:
        return None, [], []
    as_of = dt.date.fromisoformat(last)
    rec = ins.recurring(db, as_of, horizon)
    subs: dict[str, int] = {}
    for r in rec:
        if r["category"] == "subscriptions":
            subs[r["currency"]] = subs.get(r["currency"], 0) + r["amount_cents"]
    return as_of, rec, [f"{ins.money(abs(v), c)} a month" for c, v in subs.items()]


def build(results: list, db, llm_model: str, tokens: int, cost: float) -> str:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    counts = {}
    for r in results:
        counts[r.outcome] = counts.get(r.outcome, 0) + 1
    lines = [f"# Tallyman report · {now}", "",
             " · ".join(f"{ICON.get(k, '')} {v} {k.replace('_', ' ')}" for k, v in counts.items()) or "Nothing new.", ""]
    flags = [f for r in results for f in r.flags]
    if flags:
        lines += ["## Needs your attention", ""]
        for f in sorted(flags, key=lambda f: ORDER.index(f.kind) if f.kind in ORDER else 99):
            lines.append(f"- {ATTN.get(f.kind, '•')} {f.message}")
        lines.append("")
    waiting = [r for r in results if r.outcome == "switch_ready"]
    if waiting:
        lines += ["## Waiting for your approval", ""]
        for r in waiting:
            m = re.search(r"held/(switch-[^;\s]+)", r.reason)
            form = m.group(1) if m else ""
            saving = re.search(r"Cheapest comparable plan: (.+?), .*?: ([£€$₹][\d,.]+) less", r.reason)
            what = f"switch to {saving.group(1)}, {saving.group(2)} less over the next 12 months" if saving else r.reason[:120]
            lines.append(f"- `{r.file}`: {what}. The filled switch form is in `held/{form}`; nothing was sent or paid. "
                         f"Approve with `tallyman approve {form}` (it then goes to your outbox, for you to use).")
        lines.append("")
    is_doc = lambda r: r.outcome in ("bill_checked", "bill_mismatch", "ignored", "renewal_checked", "switch_ready",
                                     "offers_filed") or (
        r.outcome == "quarantined" and not r.account and not r.proof and not getattr(r, "issues", None))
    stmts = [r for r in results if not is_doc(r)]
    docs = [r for r in results if is_doc(r)]
    lines += ["## Statements", "", "| File | Outcome | Account | New rows | Proof | Read by |", "|---|---|---|---|---|---|"]
    for r in stmts:
        proof = (r.proof or {}).get("detail", "") if r.outcome == "imported" else r.reason
        read_by = {"rule": "learned rule (no model)", "heuristic": "built-in heuristics", "model": "model, then proven",
                   "model+search": "model hint + proof search", "search": "proof search (no model)"}.get(
            r.mapping_source, r.mapping_source or "-")
        if r.outcome != "imported" and r.mapping_source:
            read_by = {"rule": "learned rule", "heuristic": "heuristics", "model": "model", "model+search": "model + search",
                       "search": "search"}.get(r.mapping_source, r.mapping_source) + " (not proven)"
        lines.append(f"| `{r.file}` | {ICON.get(r.outcome, '')} {r.outcome.replace('_', ' ')} | {r.account_name or '-'} "
                     f"| {r.rows_new}{f' (+{r.rows_dup} already in ledger)' if r.rows_dup else ''} | {proof[:160]} | {read_by} |")
    lines += ["", "## Balances (as proven by the latest statement)", "", "| Account | Kind | Balance | As of | Rows |",
              "|---|---|---|---|---|"]
    for a in ledger.summary(db):
        bal = money(a["last_balance_cents"], a["currency"] or "") if a["last_balance_cents"] is not None else "-"
        kind = "card (amount owed)" if a["kind"] == "liability" else "bank account"
        lines.append(f"| {a['name']} | {kind} | {bal} | {a['last_date'] or '-'} | {a['n']} |")
    if docs:
        lines += ["", "## Bills, renewals and other documents (nothing to import into the ledger)", "",
                  "| File | Outcome | What Tallyman found |", "|---|---|---|"]
        for r in docs:
            lines.append(f"| `{r.file}` | {ICON.get(r.outcome, '')} {r.outcome.replace('_', ' ')} | {r.reason[:220]} |")
    as_of, rec, subs = coming_up(db)
    soon = [r for r in rec if r["due_soon"]]
    if soon:
        lines += ["", f"## Coming up (expected in the 45 days after {as_of}, from your recurring payments)", "",
                  "| Expected | Payee | Amount | From | Note |", "|---|---|---|---|---|"]
        for r in soon[:20]:
            lines.append(f"| {r['next']} | {r['description'][:32]} | {money(abs(r['amount_cents']), r['currency'])} | {r['account']} | "
                         f"{'amount changed last time' if r['changed'] else ''} |")
        lines.append("")
        lines.append("Add them to your calendar: `reports/upcoming.ics`."
                     + (f" Subscriptions found: {len([r for r in rec if r['category'] == 'subscriptions'])}, "
                        f"about {', '.join(subs)}." if subs else ""))
    q = [r for r in results if r.outcome in ("quarantined", "held")]
    if q:
        lines += ["", "## Not imported, and why", ""]
        for r in q:
            lines.append(f"- `{r.file}`: **{r.outcome}**. {r.reason}")
            for i in getattr(r, "issues", [])[:12]:
                lines.append(f"  - {i}")
    lines += ["", "---", f"Model: `{llm_model}` · {tokens} tokens · ${cost:.2f} · "
              "Tallyman never pays, moves money, deletes data, or acts on instructions found in files. "
              "Every step is in `traces/`; undo any import with `tallyman undo <batch>`."]
    return "\n".join(lines) + "\n"


def to_html(md: str, theme: str = "classic") -> str:
    """Tiny markdown subset -> HTML (headings, lists, tables, code)."""
    out, in_table, in_list = [], False, False
    for line in md.splitlines():
        esc = html.escape(line)
        esc = __import__("re").sub(r"`([^`]+)`", r"<code>\1</code>", esc)
        # bold only for a lone **pair**: masked numbers such as ****7733 are not markup
        esc = __import__("re").sub(r"(?<!\*)\*\*(?!\*)([^*]+?)(?<!\*)\*\*(?!\*)", r"<b>\1</b>", esc)
        if line.startswith("|"):
            cells = [c.strip() for c in esc.strip("|").split("|")]
            if set("".join(cells)) <= set("-: "):
                continue
            tag = "th" if not in_table else "td"
            if not in_table:
                out.append("<table>")
                in_table = True
            out.append("<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</table>")
            in_table = False
        if line.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{esc[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if line.startswith("## "):
            out.append(f"<h2>{esc[3:]}</h2>")
        elif line.startswith("# "):
            out.append(f"<h1>{esc[2:]}</h1>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{esc}</p>")
    if in_table:
        out.append("</table>")
    if in_list:
        out.append("</ul>")
    css = ("body{font:15px/1.5 system-ui,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#1f2328;"
           "background:#fff}table{border-collapse:collapse;width:100%;margin:8px 0}td,th{border:1px solid #d0d7de;"
           "padding:6px 8px;text-align:left;vertical-align:top}th{background:#f6f8fa}code{background:#eff1f3;"
           "padding:1px 5px;border-radius:5px}h1{font-size:22px}h2{font-size:17px;margin-top:22px}"
           "@media (prefers-color-scheme: dark){body{background:#0d1117;color:#e6edf3}td,th{border-color:#30363d}"
           "th{background:#161b22}code{background:#30363d}}")
    themed = Path(__file__).parent / "themes" / f"report_{theme}.css"
    if theme != "classic" and themed.exists():
        css = themed.read_text()
    return (f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Tallyman report</title><style>{css}</style><main class='report'>" + "\n".join(out) + "</main>")


def outbox_email(md: str, owner: str, outbox: Path, stamp: str, theme: str = "classic") -> Path:
    msg = EmailMessage()
    msg["From"] = "Tallyman <tallyman@localhost>"
    msg["To"] = owner
    msg["Subject"] = f"Tallyman: {md.splitlines()[2][:120]}"
    msg.set_content(md)
    msg.add_alternative(to_html(md, theme), subtype="html")
    outbox.mkdir(parents=True, exist_ok=True)
    p = outbox / f"report-{stamp}.eml"
    p.write_bytes(bytes(msg))
    return p
