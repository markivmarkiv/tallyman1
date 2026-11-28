"""The balance proof: a statement is only imported if its own numbers add up.

Two independent checks, used whenever the file gives us what they need:

* running balance: every row's balance = previous balance + this row's amount
  (in file order, or newest-first order; the file decides which holds);
* opening/closing: closing = opening + sum of amounts.

The sign relation ``s`` (+1 or -1) is discovered, not assumed: the balance
either moves with the listed amounts or against them. Together with whether the
file is a card statement (where the "balance" is what you owe), that fixes which
way is money in and which way is money out, without guessing from the headers.

A mapping that reads the wrong column, the wrong decimal separator or the wrong
sign cannot satisfy these equations except by coincidence, so a passing proof
also proves the mapping. A failing proof names the first row that breaks and
the size of the gap, which usually identifies a missing transaction exactly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional


@dataclass
class Txn:
    row: int
    date: object
    description: str
    amount: Decimal
    balance: Optional[Decimal] = None
    currency: str = ""
    flags: list[str] = field(default_factory=list)


@dataclass
class Proof:
    ok: bool
    method: str = ""              # running_balance | opening_closing | both
    kind: str = "asset"           # balance moves WITH the listed amounts (asset) or AGAINST them (liability)
    order: str = "as_listed"      # as_listed | newest_first
    opening: Optional[Decimal] = None
    closing: Optional[Decimal] = None
    detail: str = ""
    bad_row: Optional[int] = None
    gap: Optional[Decimal] = None
    checks: int = 0

    def summary(self) -> dict:
        return {"ok": self.ok, "method": self.method, "relation": "+" if self.kind == "asset" else "-",
                "order": self.order,
                "opening": str(self.opening) if self.opening is not None else None,
                "closing": str(self.closing) if self.closing is not None else None,
                "checks": self.checks, "detail": self.detail, "bad_row": self.bad_row,
                "gap": str(self.gap) if self.gap is not None else None}


def _m(x: Optional[Decimal]) -> str:
    return "?" if x is None else f"{x:,.2f}"


def _running(txns: list[Txn], s: int) -> tuple[bool, int, Optional[int], Optional[Decimal], Optional[Decimal], str]:
    """Walk rows in the given order. Returns (ok, checks, bad_row, gap, opening, detail)."""
    first_bal = next((i for i, t in enumerate(txns) if t.balance is not None), None)
    if first_bal is None:
        return False, 0, None, None, None, "no balances"
    # opening = balance before the first row = first known balance minus everything up to it
    opening = txns[first_bal].balance - s * sum((t.amount for t in txns[:first_bal + 1]), Decimal(0))
    running = opening
    checks = 0
    for t in txns:
        running += s * t.amount
        if t.balance is not None:
            checks += 1
            if running != t.balance:
                gap = t.balance - running
                return False, checks, t.row, gap, opening, (
                    f"row {t.row} ({t.date}): the file's balance is {_m(t.balance)}, but the previous balance plus this "
                    f"row's amount is {_m(running)}. The gap of {_m(gap)} matches one missing (or altered) transaction "
                    f"of {_m(s * gap)} just before this row")
            running = t.balance
    return True, checks, None, None, opening, ""


def prove(txns: list[Txn], opening: Optional[Decimal] = None, closing: Optional[Decimal] = None,
          stated_total: Optional[Decimal] = None) -> Proof:
    if not txns:
        return Proof(False, detail="no transactions")
    has_bal = sum(1 for t in txns if t.balance is not None)
    attempts: list[Proof] = []
    total = sum((t.amount for t in txns), Decimal(0))
    for s, kind in ((1, "asset"), (-1, "liability")):
        if has_bal >= 2 or (has_bal >= 1 and len(txns) == 1):
            for order, seq in (("as_listed", txns), ("newest_first", list(reversed(txns)))):
                ok, checks, bad, gap, op, detail = _running(seq, s)
                if ok:
                    cl = seq[-1].balance if seq[-1].balance is not None else op + s * total
                    p = Proof(True, "running_balance", kind, order, op, cl, f"{checks} running balances agree",
                              checks=checks)
                    # if the file also states opening/closing, they must agree too
                    if opening is not None and opening != op:
                        p = Proof(False, "running_balance", kind, order, op, cl,
                                  f"running balances agree but the stated opening balance {_m(opening)} != {_m(op)}",
                                  gap=opening - op, checks=checks)
                    elif closing is not None and closing != cl:
                        p = Proof(False, "running_balance", kind, order, op, cl,
                                  f"running balances agree but the stated closing balance {_m(closing)} != {_m(cl)}",
                                  gap=closing - cl, checks=checks)
                    elif opening is not None or closing is not None:
                        p.method, p.checks = "both", checks + 1
                    if p.ok:
                        return p
                    attempts.append(p)
                else:
                    attempts.append(Proof(False, "running_balance", kind, order, op, None, detail, bad, gap, checks))
        if opening is not None and closing is not None:
            if opening + s * total == closing:
                return Proof(True, "opening_closing", kind, "as_listed", opening, closing,
                             f"opening {_m(opening)} {'+' if s > 0 else '-'} {len(txns)} transactions = closing {_m(closing)}",
                             checks=1)
            attempts.append(Proof(False, "opening_closing", kind, "as_listed", opening, closing,
                                  f"opening {_m(opening)} {'+' if s > 0 else '-'} sum of {len(txns)} transactions "
                                  f"({_m(s * total)}) = {_m(opening + s * total)}, but the statement says closing "
                                  f"{_m(closing)} (gap {_m(closing - (opening + s * total))})",
                                  gap=closing - (opening + s * total),
                                  checks=1))
    if stated_total is not None and not any(p.method == "running_balance" and p.checks for p in attempts):
        for s, kind in ((1, "asset"), (-1, "liability")):
            if s * total == stated_total:
                return Proof(True, "stated_total", kind, "as_listed", None, None,
                             f"the {len(txns)} amounts sum to the file's own stated total {_m(stated_total)}", checks=1)
        attempts.append(Proof(False, "stated_total", "asset", "as_listed", None, None,
                              f"the file states a total of {_m(stated_total)}, but its {len(txns)} amounts sum to "
                              f"{_m(total)} (difference {_m(stated_total - total)})", gap=stated_total - total, checks=1))
    if not attempts:
        return Proof(False, detail="unverifiable: the file has no running balance and no opening/closing balance")
    # the most informative failure: the one that got furthest before breaking
    best = max(attempts, key=lambda p: (p.checks, p.method == "running_balance"))
    return best


def is_unverifiable(p: Proof) -> bool:
    return (not p.ok) and p.detail.startswith("unverifiable")
