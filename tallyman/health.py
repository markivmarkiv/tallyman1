"""Row-level health report for a statement that cannot be proven.

When a file does not add up, "quarantined" is not enough: the owner needs to
know WHICH rows are broken and WHY, and the total the file states must never be
presented as fact when its own rows say otherwise. This module reads the file
line by line (so one broken row cannot hide the rest) and lists:

    unbalanced_quote   an opening quote that is never closed
    wrong_delimiter    a row separated by ';' in a ',' file (or similar)
    extra_columns      more fields than the header has
    missing_columns    fewer fields than the header has
    impossible_date    month 13, 31 November, 30 February...
    unreadable_date / unreadable_amount
    duplicate_id       the same transaction ID on two rows
    total_mismatch     the file's TOTAL line vs the sum of its readable rows (both numbers shown)
"""

from __future__ import annotations

import calendar
import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from tallyman.numbers import date_parts, parse_amount, parse_date

TOTAL_LABEL = re.compile(r"^\W*(total|totals|sum|grand total|net total|total amount|net movement|summe|gesamt|"
                         r"total g[ée]n[ée]ral|importe total|totale)\b", re.I)
ID_HEADER = re.compile(r"^(id|ref|reference|txn ?id|transaction ?id|transaction ?ref|fitid|booking ?id|"
                       r"trans(action)? ?no|ref ?no)$|\b(id|ref)$", re.I)
ID_VALUE = re.compile(r"^[A-Za-z]{0,5}[-_/]?\d{3,}[A-Za-z]?$")


@dataclass
class Issue:
    line: int
    kind: str
    detail: str

    def text(self) -> str:
        return f"line {self.line}: {self.detail}" if self.line else self.detail


def _norm(h: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", (h or "").lower()).strip()


def impossible_date(cell: str, order: str) -> Optional[str]:
    """Why a date-shaped cell cannot be a real date, or None."""
    p = date_parts(cell)
    if not p or p[0] != "num":
        return None
    _, a, b, c = p
    if a > 31:                       # Y-M-D
        y, mo, d = a, b, c
    elif order == "MDY":
        mo, d, y = a, b, c
    else:                            # DMY (and the default)
        d, mo, y = a, b, c
    y = y + 2000 if y < 100 else y
    if not 1 <= mo <= 12:
        return f"{cell.strip()} has no month {mo}"
    last = calendar.monthrange(y, mo)[1]
    if not 1 <= d <= last:
        return f"{cell.strip()}: {calendar.month_name[mo]} {y} has {last} days"
    return None


def diagnose(raw_text: str, delimiter: str, header_index: int, headers: list[str],
             date_col: Optional[str], amount_cols: list[str], decimal: str = "dot",
             date_order: str = "DMY", kind: str = "csv") -> list[Issue]:
    issues: list[Issue] = []
    width = len(headers)
    idx = {h: i for i, h in enumerate(headers)}
    di = idx.get(date_col) if date_col else None
    amt_idx = [idx[c] for c in amount_cols if c in idx]
    id_col = next((i for i, h in enumerate(headers) if ID_HEADER.search(_norm(h))), None)
    ids: dict[str, list[int]] = defaultdict(list)
    readable: list[Decimal] = []
    stated: list[tuple[int, str, Decimal]] = []
    lines = raw_text.splitlines() if kind == "csv" else []
    others = [d for d in (",", ";", "\t", "|") if d != delimiter]
    for n, line in enumerate(lines, 1):
        if n <= header_index + 1 or not line.strip():
            continue
        fields = next(csv.reader([line], delimiter=delimiter), [])
        first = next((f.strip() for f in fields if f.strip()), "")
        if TOTAL_LABEL.match(first):
            vals = [parse_amount(f, decimal) for f in fields[1:] if f.strip()]
            vals = [v for v in vals if v is not None]
            if vals:
                stated.append((n, first, vals[-1]))
            continue
        if line.count('"') % 2 == 1:
            issues.append(Issue(n, "unbalanced_quote", "a quote is opened and never closed, so a normal CSV reader "
                                "would swallow every following line into one field; read this line on its own"))
            continue
        if len(fields) < max(2, width - 1):
            other = next((o for o in others if line.count(o) >= max(1, width - 1)), None)
            if other:
                issues.append(Issue(n, "wrong_delimiter", f"separated by {other!r} instead of {delimiter!r}"))
                fields = next(csv.reader([line], delimiter=other), [])
            else:
                issues.append(Issue(n, "missing_columns", f"{len(fields)} field(s), the header has {width}"))
                continue
        elif len(fields) > width and any(f.strip() for f in fields[width:]):
            issues.append(Issue(n, "extra_columns", f"{len(fields)} fields, the header has {width} "
                                f"(extra: {', '.join(repr(f) for f in fields[width:] if f.strip())[:60]})"))
        if di is not None and di < len(fields):
            cell = fields[di]
            if parse_date(cell, date_order) is None:
                why = impossible_date(cell, date_order)
                issues.append(Issue(n, "impossible_date" if why else "unreadable_date",
                                    f"impossible date: {why}" if why else f"unreadable date {cell.strip()!r}"))
        amount_ok = True
        row_amount = Decimal(0)
        for ai in amt_idx:
            if ai < len(fields) and fields[ai].strip():
                v = parse_amount(fields[ai], decimal)
                if v is None:
                    amount_ok = False
                    issues.append(Issue(n, "unreadable_amount", f"unreadable amount {fields[ai].strip()!r}"))
                else:
                    row_amount += v
        if amount_ok and amt_idx:
            readable.append(row_amount)
        if id_col is not None and id_col < len(fields) and fields[id_col].strip():
            ids[fields[id_col].strip()].append(n)
    for value, where in ids.items():
        if len(where) > 1 and ID_VALUE.match(value):
            issues.append(Issue(where[1], "duplicate_id", f"transaction ID {value} also appears on line "
                                f"{', '.join(str(w) for w in where if w != where[1])}: one of them is probably a "
                                f"duplicate"))
    for n, label, value in stated:
        total = sum(readable, Decimal(0))
        if total != value:
            broken = len({i.line for i in issues})
            issues.append(Issue(n, "total_mismatch",
                                f"the file states {label} = {value:,.2f}, but its {len(readable)} readable rows sum to "
                                f"{total:,.2f} (difference {value - total:,.2f})"
                                + (f"; {broken} line(s) above have problems, so neither number should be taken as "
                                   f"fact" if broken else "")))
    return sorted(issues, key=lambda i: (i.line, i.kind))


DATE_HEADER = re.compile(r"date|datum|fecha|data|tanggal|boek|buchung|posted|txn ?date|valuta|day", re.I)
AMOUNT_HEADER = re.compile(r"amount|betrag|montant|importe|bedrag|jumlah|importo|value|debit|credit|paid|money|soll|haben", re.I)


def guess_columns(headers: list[str], rows: list[list[str]]) -> tuple[Optional[str], list[str]]:
    """Lenient guess of the date and amount columns, for DIAGNOSIS only (never used to import anything)."""
    def frac(i, pred):
        vals = [r[i] for r in rows if i < len(r) and r[i].strip()]
        return sum(1 for v in vals if pred(v)) / len(vals) if vals else 0.0

    is_num = lambda v: parse_amount(v, "dot") is not None or parse_amount(v, "comma") is not None
    date_col = next((h for h in headers if DATE_HEADER.search(h)), None)
    if date_col is None:
        scored = sorted(((frac(i, lambda v: date_parts(v) is not None), h) for i, h in enumerate(headers)), reverse=True)
        date_col = scored[0][1] if scored and scored[0][0] >= 0.5 else None
    amounts = [h for h in headers if AMOUNT_HEADER.search(h) and h != date_col]
    if not amounts:
        amounts = [h for i, h in enumerate(headers) if h != date_col and not ID_HEADER.search(_norm(h))
                   and frac(i, is_num) >= 0.6][:1]
    return date_col, amounts


def summarise(issues: list[Issue], limit: int = 8) -> str:
    parts = [i.text() for i in issues[:limit]]
    more = f" (+{len(issues) - limit} more)" if len(issues) > limit else ""
    return "; ".join(parts) + more
