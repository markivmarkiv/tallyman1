"""Bills and invoices: the same rule as statements, only trust what adds up.

A bill states its own arithmetic: line items add up to a subtotal, tax is a rate
of the subtotal, subtotal plus tax is the total. ``check`` finds those lines in
any text (a .txt bill, the visible text of an HTML bill, an email body) and
verifies them. A bill whose total does not equal its own lines is flagged with
both numbers and is NOT recorded as owed: the owner decides, after checking with
the supplier. Tallyman never pays anything either way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from tallyman.numbers import decimal_evidence, parse_amount

CUR = r"(?:[£$€₹¥]|GBP|EUR|USD|INR|CHF)"
MONEY_LINE = re.compile(
    rf"^\s*(?P<label>[^\n]*?[A-Za-zÀ-ÿ][^\n]*?)\s*(?:[.\-_·:…=]{{2,}}|\s{{2,}}|:|\t)\s*"
    rf"(?P<cur>{CUR})?\s*(?P<amt>-?\(?\d[\d,.' ]*\d\)?|-?\d)\s*(?P<cur2>{CUR})?\s*$", re.I)
TOTAL = re.compile(r"\b(total( due| payable| to pay| amount)?|amount (due|payable|to pay)|balance (due|to pay)|"
                   r"grand total|gesamtbetrag|rechnungsbetrag|montant total|total (à|a) payer|importe total|total a pagar)\b",
                   re.I)
SUBTOTAL = re.compile(r"\b(sub\s*-?\s*total|zwischensumme|sous-total|net amount|nettobetrag)\b", re.I)
TAX = re.compile(r"\b(vat|tax|gst|hst|sales tax|mwst|ust|tva|iva)\b", re.I)
DISCOUNT = re.compile(r"\b(discount|credit|rebate|refund|less|minus)\b", re.I)
RATE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
NOT_MONEY = re.compile(r"\b(kwh|units?|litres?|liters?|m3|minutes?|mins?|gb|days?|pages?|page|ref|reference|account|"
                       r"policy|customer no|number|phone|tel)\b", re.I)
SUPPLIER = re.compile(r"^\s*(supplier|from|biller|company|vendor|merchant)\s*:\s*(.{2,60})$", re.I | re.M)
DUE = re.compile(r"\b(?:pay by|due (?:date|by|on)|payment due|please pay by|f[äa]llig (?:am|bis))\b[:\s]*(?P<when>[^\n.]{3,30})", re.I)
CHARSET = re.compile(r"charset\s*=\s*\"?utf-?8", re.I)


@dataclass
class BillLine:
    line: int
    label: str
    amount: Decimal
    role: str                 # item | subtotal | tax | discount | total
    rate: Optional[Decimal] = None


@dataclass
class BillCheck:
    is_bill: bool
    ok: bool = False
    lines: list[BillLine] = field(default_factory=list)
    total: Optional[Decimal] = None
    expected: Optional[Decimal] = None
    problems: list[str] = field(default_factory=list)
    currency: str = ""
    supplier: str = ""
    due: str = ""

    def summary(self) -> str:
        cur = self.currency
        if not self.is_bill:
            return "not a bill"
        who = f"{self.supplier} " if self.supplier else ""
        if self.ok:
            return (f"{who}bill: {cur}{self.total:,.2f} — its lines add up"
                    + (f"; due {self.due}" if self.due else ""))
        return f"{who}bill does not add up: " + "; ".join(self.problems)


def _currency(text: str) -> str:
    for sym in ("£", "€", "$", "₹", "¥"):
        if sym in text:
            return sym
    m = re.search(r"\b(GBP|EUR|USD|INR|CHF)\b", text)
    return {"GBP": "£", "EUR": "€", "USD": "$", "INR": "₹"}.get(m.group(1), m.group(1) + " ") if m else ""


def check(text: str) -> BillCheck:
    raw_lines = (text or "").splitlines()
    found: list[tuple[int, str, str]] = []
    for n, line in enumerate(raw_lines, 1):
        m = MONEY_LINE.match(line)
        if not m:
            continue
        label = m.group("label").strip(" .:-_·…=\t")
        has_cur = bool(m.group("cur") or m.group("cur2"))
        if not label or (NOT_MONEY.search(label) and not has_cur and not (TOTAL.search(label) or TAX.search(label))):
            continue
        if not (m.group("cur") or m.group("cur2") or re.search(r"\d[.,]\d{2}\s*$", m.group("amt"))):
            continue  # "Period: 1 Aug 2026" or "Flat 2": not money
        found.append((n, label, m.group("amt")))
    if not found:
        return BillCheck(False)
    decimal, _ = decimal_evidence([a for _, _, a in found])
    lines: list[BillLine] = []
    for n, label, amt in found:
        v = parse_amount(amt, decimal)
        if v is None:
            continue
        if TOTAL.search(label) and not SUBTOTAL.search(label):
            role = "total"
        elif SUBTOTAL.search(label):
            role = "subtotal"
        elif TAX.search(label):
            role = "tax"
        elif DISCOUNT.search(label):
            role = "discount"
        else:
            role = "item"
        rate = RATE.search(label)
        lines.append(BillLine(n, label[:60], v, role,
                              Decimal(rate.group(1).replace(",", ".")) if rate and role == "tax" else None))
    totals = [l for l in lines if l.role == "total"]
    if not totals or len(lines) < 2:
        return BillCheck(False, lines=lines)
    total = totals[-1]
    before = [l for l in lines if l.line < total.line]
    items = [l for l in before if l.role == "item"]
    subtotal = next((l for l in reversed(before) if l.role == "subtotal"), None)
    taxes = [l for l in before if l.role == "tax"]
    discounts = [l for l in before if l.role == "discount"]
    problems: list[str] = []
    cur = _currency(text)
    if subtotal and items:
        s_items = sum((l.amount for l in items if l.line < subtotal.line), Decimal(0))
        if s_items and s_items != subtotal.amount:
            problems.append(f"the items add up to {cur}{s_items:,.2f} but the {subtotal.label} says "
                            f"{cur}{subtotal.amount:,.2f}")
    base = subtotal.amount if subtotal else sum((l.amount for l in items), Decimal(0))
    for t in taxes:
        if t.rate is not None:
            want = (base * t.rate / 100).quantize(Decimal("0.01"))
            if abs(want - t.amount) > Decimal("0.01"):
                problems.append(f"{t.label} should be {cur}{want:,.2f} on {cur}{base:,.2f}, the bill says "
                                f"{cur}{t.amount:,.2f}")
    expected = base + sum((t.amount for t in taxes), Decimal(0)) - sum((abs(d.amount) for d in discounts), Decimal(0))
    if expected != total.amount:
        parts = (f"{subtotal.label} {cur}{base:,.2f}" if subtotal else f"the items {cur}{base:,.2f}") + "".join(
            f" + {t.label} {cur}{t.amount:,.2f}" for t in taxes) + "".join(
            f" − {d.label} {cur}{abs(d.amount):,.2f}" for d in discounts)
        diff = total.amount - expected
        problems.append(f"{total.label} is {cur}{total.amount:,.2f}, but {parts} = {cur}{expected:,.2f}: "
                        f"{cur}{abs(diff):,.2f} {'more' if diff > 0 else 'less'} than its own lines")
    sup = SUPPLIER.search(text)
    due = DUE.search(text)
    return BillCheck(True, not problems, lines, total.amount, expected, problems, cur,
                     sup.group(2).strip() if sup else "", due.group("when").strip() if due else "")


def encoding_note(raw: bytes, used_encoding: str) -> str:
    """A file that says it is UTF-8 but is not: say so plainly instead of crashing or garbling."""
    head = raw[:2000].decode("latin-1", "replace")
    if CHARSET.search(head) and used_encoding not in ("utf-8", "utf-8-sig"):
        return (f"the file declares UTF-8 but is actually {used_encoding} (it is not valid UTF-8); "
                f"decoded as {used_encoding} so symbols like £ and é read correctly")
    return ""
