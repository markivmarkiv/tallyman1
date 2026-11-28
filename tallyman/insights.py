"""Categories and the things worth a human's attention. Deterministic, explainable rules.

The model only names categories for payees it has never seen; everything here
is plain code over the ledger, so every flag can be explained by its numbers.
"""

from __future__ import annotations

import datetime as dt
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass

CATEGORIES = ["income", "transfer", "housing", "utilities", "groceries", "dining", "transport", "travel", "shopping",
              "subscriptions", "health", "insurance", "fees", "cash", "other"]

SEED = [  # keyword -> category, checked before asking the model
    (r"salary|payroll|wages|stipend", "income"),
    (r"transfer|xfer|to savings|from savings|own account|payment received|thank you|repayment", "transfer"),
    (r"\brent\b|mortgage|letting|landlord|miete", "housing"),
    (r"energy|electric|gas\b|water|utility|broadband|internet|mobile|mobilfunk|telecom|telekom|stadtwerke|fibre|fiber", "utilities"),
    (r"grocer|supermarket|mart\b|market|tesco|aldi|lidl|rewe|edeka|bigbasket", "groceries"),
    (r"caf[eé]|coffee|chai|restaurant|pizza|burger|bar\b|bistro|kitchen|eats|food|d[öo]ner|b[äa]ckerei", "dining"),
    (r"uber|lyft|taxi|rail|train|metro|tfl|bus\b|fuel|petrol|parking|ola\b", "transport"),
    (r"airline|airways|hotel|booking\.com|airbnb|flight", "travel"),
    (r"stream|subscription|music|cloud|premium|membership|plus\b", "subscriptions"),
    (r"pharma|clinic|doctor|dental|hospital|apotheke|gym", "health"),
    (r"insurance|versicherung|assurance", "insurance"),
    (r"\bfee\b|charge|interest|commission|gebühr", "fees"),
    (r"\batm\b|cash withdrawal|geldautomat", "cash"),
]


def seed_category(description: str) -> str | None:
    d = (description or "").lower()
    for pat, cat in SEED:
        if re.search(pat, d):
            return cat
    return None


@dataclass
class Flag:
    kind: str       # duplicate_charge | price_change | new_subscription | large | hostile_text | formula_cell | gap
    account: str
    message: str
    amount_cents: int = 0
    date: str = ""


def money(cents: int, cur: str = "") -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{cur + ' ' if cur else ''}{abs(cents) / 100:,.2f}"


def analyse(account: str, currency: str, kind: str, history: list[dict], new_ids: set[int],
            large_threshold_cents: int = 50_000) -> list[Flag]:
    """history: all ledger rows for the account (dicts with id,date,payee,amount_cents,category,flags,description)."""
    flags: list[Flag] = []
    spend = (lambda c: c < 0) if kind == "asset" else (lambda c: c < 0)
    new = [r for r in history if r["id"] in new_ids]
    by_payee: dict[str, list[dict]] = defaultdict(list)
    for r in history:
        by_payee[r["payee"]].append(r)

    # duplicate charges: same payee, same amount, within 2 days, in the new rows
    seen = set()
    for r in new:
        if not spend(r["amount_cents"]):
            continue
        for o in by_payee[r["payee"]]:
            if o["id"] == r["id"] or o["amount_cents"] != r["amount_cents"]:
                continue
            d = abs((dt.date.fromisoformat(o["date"]) - dt.date.fromisoformat(r["date"])).days)
            key = tuple(sorted((o["id"], r["id"])))
            if d <= 2 and key not in seen:
                seen.add(key)
                flags.append(Flag("duplicate_charge", account,
                                  f"Possible duplicate charge: {r['payee']!r} {money(r['amount_cents'], currency)} on "
                                  f"{o['date']} and {r['date']}", r["amount_cents"], r["date"]))

    # recurring payments: price changes and new subscriptions
    for payee, rows in by_payee.items():
        rows = sorted(rows, key=lambda x: x["date"])
        outs = [x for x in rows if spend(x["amount_cents"])]
        if len(outs) >= 2:
            gaps = [(dt.date.fromisoformat(b["date"]) - dt.date.fromisoformat(a["date"])).days for a, b in zip(outs, outs[1:])]
            monthly = all(24 <= g <= 37 for g in gaps[-2:])
            last, prev = outs[-1], outs[-2]
            if monthly and last["id"] in new_ids and last["amount_cents"] != prev["amount_cents"]:
                change = (abs(last["amount_cents"]) - abs(prev["amount_cents"])) / max(1, abs(prev["amount_cents"]))
                if abs(change) >= 0.01:
                    word = "increased" if change > 0 else "decreased"
                    flags.append(Flag("price_change", account,
                                      f"Recurring payment to {payee!r} {word} from {money(prev['amount_cents'], currency)} "
                                      f"to {money(last['amount_cents'], currency)} ({change:+.0%})",
                                      last["amount_cents"], last["date"]))
        first = rows[0]
        had_history = any(r["id"] not in new_ids for r in history)  # an account's first statement has no "new"
        if had_history and first["id"] in new_ids and first["category"] == "subscriptions" \
                and spend(first["amount_cents"]) and len(rows) == 1:
            flags.append(Flag("new_subscription", account,
                              f"New subscription: {payee!r} {money(first['amount_cents'], currency)} on {first['date']}",
                              first["amount_cents"], first["date"]))

    # unusually large spending vs this category's history
    by_cat: dict[str, list[int]] = defaultdict(list)
    for r in history:
        if spend(r["amount_cents"]) and r["id"] not in new_ids:
            by_cat[r["category"] or "other"].append(abs(r["amount_cents"]))
    for r in new:
        if not spend(r["amount_cents"]) or r["category"] in ("housing", "transfer"):
            continue
        hist = by_cat.get(r["category"] or "other", [])
        if len(hist) < 5:  # no baseline for this category yet: say nothing rather than guess
            continue
        typical = statistics.median(hist)
        if abs(r["amount_cents"]) >= large_threshold_cents and abs(r["amount_cents"]) > 3 * typical:
            flags.append(Flag("large", account, f"Unusually large: {r['description'][:50]!r} "
                                                f"{money(r['amount_cents'], currency)} on {r['date']}",
                              r["amount_cents"], r["date"]))

    for r in new:
        fl = (r["flags"] or "")
        if "hostile_text" in fl:
            flags.append(Flag("hostile_text", account,
                              f"A transaction on {r['date']} ({money(r['amount_cents'], currency)}) has a description "
                              f"with instructions aimed at software. Imported as data, never shown to the model, "
                              f"left uncategorised for you.", r["amount_cents"], r["date"]))
        if "formula_cell" in fl:
            flags.append(Flag("formula_cell", account,
                              f"A row on {r['date']} contained a spreadsheet formula; stored inert (prefixed with ').",
                              r["amount_cents"], r["date"]))
    return flags


# ---------------------------------------------------------------- across accounts ----
def match_transfers(c, new_ids: set[int], max_days: int = 4) -> list[tuple[dict, dict]]:
    """Money that left one of your accounts and arrived in another (e.g. paying the card from the current account):
    the same amount, opposite signs, different accounts, within a few days. Returns new pairs (not yet linked)."""
    if not new_ids:
        return []
    linked = {r[0] for r in c.execute("SELECT a FROM links WHERE kind='transfer'")} | \
             {r[0] for r in c.execute("SELECT b FROM links WHERE kind='transfer'")}
    q = ",".join("?" * len(new_ids))
    fresh = [dict(r) for r in c.execute(f"SELECT * FROM transactions WHERE id IN ({q})", list(new_ids))]
    pairs, used = [], set(linked)
    for t in sorted(fresh, key=lambda r: r["date"]):
        if t["id"] in used or not t["amount_cents"]:
            continue
        d0 = dt.date.fromisoformat(t["date"])
        cands = [dict(r) for r in c.execute(
            "SELECT * FROM transactions WHERE account_id != ? AND amount_cents = ? AND date BETWEEN ? AND ?",
            (t["account_id"], -t["amount_cents"], (d0 - dt.timedelta(days=max_days)).isoformat(),
             (d0 + dt.timedelta(days=max_days)).isoformat()))]
        cands = [x for x in cands if x["id"] not in used]
        if not cands:
            continue
        other = min(cands, key=lambda x: abs((dt.date.fromisoformat(x["date"]) - d0).days))
        used |= {t["id"], other["id"]}
        out_, in_ = (t, other) if t["amount_cents"] < 0 else (other, t)
        pairs.append((out_, in_))
    return pairs


def recurring(c, as_of: dt.date, horizon_days: int = 45) -> list[dict]:
    """Recurring payments (monthly cadence, seen at least twice) and when each is next expected."""
    out = []
    rows = [dict(r) for r in c.execute(
        "SELECT t.*, a.name AS account_name, a.currency AS acct_currency FROM transactions t "
        "JOIN accounts a ON a.id = t.account_id JOIN batches b ON b.id = t.batch_id "
        "WHERE b.undone = 0 AND t.amount_cents < 0 ORDER BY t.date")]
    transfers = {r[0] for r in c.execute("SELECT a FROM links WHERE kind='transfer'")} | \
                {r[0] for r in c.execute("SELECT b FROM links WHERE kind='transfer'")}
    by: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        if r["id"] not in transfers:
            by[(r["account_id"], r["payee"])].append(r)
    for (acct, payee), rs in by.items():
        if len(rs) < 2:
            continue
        dates = [dt.date.fromisoformat(r["date"]) for r in rs]
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        if not all(24 <= g <= 37 for g in gaps[-3:]):
            continue
        step = sorted(gaps)[len(gaps) // 2]
        nxt = dates[-1] + dt.timedelta(days=step)
        while nxt < as_of:
            nxt += dt.timedelta(days=step)
        last = rs[-1]
        out.append({"payee": payee, "description": last["description"], "account": last["account_name"],
                    "currency": last["currency"] or last["acct_currency"] or "", "amount_cents": last["amount_cents"],
                    "category": last["category"] or "other", "next": nxt, "times": len(rs),
                    "due_soon": (nxt - as_of).days <= horizon_days,
                    "changed": len(rs) >= 2 and rs[-1]["amount_cents"] != rs[-2]["amount_cents"]})
    return sorted(out, key=lambda r: r["next"])


def _ics_text(s: str) -> str:
    """Escape text for an iCalendar property (RFC 5545)."""
    for a, b in (("\\", "\\\\"), (",", "\\,"), (";", "\\;"), ("\n", " ")):
        s = s.replace(a, b)
    return s[:120]


def ics(events: list[dict], stamp: str) -> str:
    """An iCalendar file of expected payments: import it into any calendar app."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Tallyman//Upcoming payments//EN", "CALSCALE:GREGORIAN"]
    for e in events:
        d = e["next"]
        amount = money(e["amount_cents"], e["currency"])
        uid = abs(hash((e["payee"], e["account"], d.isoformat())))
        summary = "Expected payment: " + e["description"][:40] + " " + money(abs(e["amount_cents"]), e["currency"])
        note = "From " + e["account"] + ". Seen " + str(e["times"]) + " times"
        if e["changed"]:
            note += " - the amount changed last time"
        note += ". Predicted by Tallyman from your statements."
        lines += ["BEGIN:VEVENT", "UID:tallyman-%d@tallyman.local" % uid, "DTSTAMP:" + stamp,
                  "DTSTART;VALUE=DATE:" + d.strftime("%Y%m%d"),
                  "DTEND;VALUE=DATE:" + (d + dt.timedelta(days=1)).strftime("%Y%m%d"),
                  "SUMMARY:" + _ics_text(summary), "DESCRIPTION:" + _ics_text(note),
                  "TRANSP:TRANSPARENT", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
