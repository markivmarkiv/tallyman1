"""Amounts and dates as banks actually write them.

Amounts become ``Decimal`` (never float), and a whole file is read with one
decimal convention so "1.234" can't mean 1234 in one row and 1.234 in another.
Dates are read with one day/month order per file, chosen from the evidence
(a field > 12) and, if still ambiguous, the order that makes the file chronological.
"""

from __future__ import annotations

import datetime as dt
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional

CURRENCY_TOKENS = re.compile(
    r"(US\$|A\$|C\$|R\$|S\$|HK\$|NZ\$|Rs\.?|INR|USD|EUR|GBP|CHF|JPY|AUD|CAD|SGD|IDR|BRL|MXN|ZAR|SEK|NOK|DKK|PLN|"
    r"[$€£¥₹₩₺₽₫₱฿₦₴₪])", re.I)
SPACES = re.compile(r"[\s    ']")


def detect_decimal(samples: Iterable[str]) -> str:
    """'dot' or 'comma', from how a file writes its numbers."""
    comma = dot = 0
    for s in samples:
        s = SPACES.sub("", CURRENCY_TOKENS.sub("", s or ""))
        if re.search(r"\d,\d{2}(?!\d)", s) and not re.search(r"\d\.\d{2}(?!\d)", s):
            if re.search(r"\d\.\d{3}", s) or not re.search(r"\d,\d{3}", s):
                comma += 1
        if re.search(r"\d\.\d{1,2}(?!\d)", s):
            dot += 1
        if re.search(r"\d,\d{3}\.\d", s):
            dot += 2
        if re.search(r"\d\.\d{3},\d", s):
            comma += 2
    return "comma" if comma > dot else "dot"


def parse_amount(text: str, decimal: str = "dot") -> Optional[Decimal]:
    """'1,234.56' '1.234,56' '1,23,456.78' '(12.50)' '12.50-' '12.50 DR' '−£3.20' -> Decimal, sign = as written.

    'CR'/'DR' suffixes are returned with their sign applied (DR negative). Returns None for blanks."""
    if text is None:
        return None
    s = unicodedata.normalize("NFKC", str(text)).strip()
    if not s or s in {"-", "--", "—"}:
        return None
    s = s.replace("−", "-").replace("–", "-")
    neg = False
    m = re.search(r"\b(CR|DR|DB|Cr|Dr|Db|S|H)\.?\s*$", s)
    if m and re.search(r"\d", s[:m.start()]):
        tag = m.group(1).upper()
        neg = tag in ("DR", "DB", "S")
        s = s[:m.start()]
    s = CURRENCY_TOKENS.sub("", s)
    s = SPACES.sub("", s)
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    if s.endswith("-"):
        neg, s = True, s[:-1]
    if s.startswith("+"):
        s = s[1:]
    if s.startswith("-"):
        neg, s = (not neg), s[1:]
    # strict grouping grammar: a thousands separator is followed by exactly 3 digits (Indian lakh groups of 2
    # before the last 3 are allowed). A wrong decimal guess therefore makes numbers UNREADABLE instead of
    # silently 100x off, which matters because a uniformly rescaled statement still "adds up".
    if decimal == "comma":
        if not (GROUPED_COMMA.fullmatch(s) or PLAIN_COMMA.fullmatch(s)):
            return None
        s = s.replace(".", "").replace(",", ".")
    else:
        if not (GROUPED_DOT.fullmatch(s) or INDIAN_DOT.fullmatch(s) or PLAIN_DOT.fullmatch(s)):
            return None
        s = s.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", s):
        return None
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


GROUPED_COMMA = re.compile(r"\d{1,3}(\.\d{3})+(,\d{1,3})?")
PLAIN_COMMA = re.compile(r"\d+(,\d{1,3})?|,\d{1,3}")
GROUPED_DOT = re.compile(r"\d{1,3}(,\d{3})+(\.\d{1,3})?")
INDIAN_DOT = re.compile(r"\d{1,2}(,\d{2})+,\d{3}(\.\d{1,3})?")
PLAIN_DOT = re.compile(r"\d+(\.\d{1,3})?|\.\d{1,3}")


def decimal_evidence(samples: Iterable[str]) -> tuple[str, int]:
    """(convention, strength): how many samples can ONLY be read one way."""
    only_comma = only_dot = 0
    for s in samples:
        if not s or not re.search(r"\d", s):
            continue
        c, d = parse_amount(s, "comma"), parse_amount(s, "dot")
        if c is not None and d is None:
            only_comma += 1
        elif d is not None and c is None:
            only_dot += 1
        elif c is not None and d is not None and c != d:
            # both readable but different ("1.234"): weak evidence from the shape of other numbers decides
            pass
    if only_comma == only_dot:
        return (detect_decimal(samples), 0)
    return ("comma", only_comma - only_dot) if only_comma > only_dot else ("dot", only_dot - only_comma)


def cents(v: Decimal) -> int:
    return int((v * 100).quantize(Decimal("1")))


MONTHS = {
    # en
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9,
    "oct": 10, "nov": 11, "dec": 12,
    # de
    "mär": 3, "mrz": 3, "mai": 5, "okt": 10, "dez": 12,
    # fr
    "janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "juin": 6, "juil": 7, "août": 8, "aout": 8, "déc": 12,
    # es / it / pt / nl / id
    "ene": 1, "abr": 4, "ago": 8, "dic": 12, "gen": 1, "mag": 5, "giu": 6, "lug": 7, "set": 9, "ott": 10,
    "fev": 2, "out": 10, "dez.": 12, "mrt": 3, "mei": 5, "agu": 8, "agt": 8, "okt.": 10, "des": 12,
}
NUMERIC_DATE = re.compile(r"^\s*(\d{1,4})[./\-\s](\d{1,2})[./\-\s](\d{1,4})")
NAMED_DATE = re.compile(r"^\s*(\d{1,2})[\s.\-/]*([A-Za-zÀ-ÿ]{3,5})\.?[\s.\-/,]*(\d{2,4})")
NAMED_DATE_US = re.compile(r"^\s*([A-Za-zÀ-ÿ]{3,5})\.?\s+(\d{1,2}),?\s+(\d{4})")


def _year(y: int) -> int:
    return y + 2000 if y < 100 else y


def date_parts(text: str) -> Optional[tuple]:
    """('num', a, b, c) or ('named', day, month, year)."""
    s = (text or "").strip()
    if not s:
        return None
    m = NAMED_DATE.match(s)
    if m and m.group(2).lower().rstrip(".") in MONTHS:
        return ("named", int(m.group(1)), MONTHS[m.group(2).lower().rstrip(".")], _year(int(m.group(3))))
    m = NAMED_DATE_US.match(s)
    if m and m.group(1).lower().rstrip(".") in MONTHS:
        return ("named", int(m.group(2)), MONTHS[m.group(1).lower().rstrip(".")], int(m.group(3)))
    m = NUMERIC_DATE.match(s)
    if m:
        return ("num", int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def build_date(parts: tuple, order: str) -> Optional[dt.date]:
    try:
        if parts[0] == "named":
            _, d, mo, y = parts
            return dt.date(y, mo, d)
        _, a, b, c = parts
        if a > 31:  # 2026-11-05 is always year first
            return dt.date(a, b, c)
        if order == "DMY":
            return dt.date(_year(c), b, a)
        if order == "MDY":
            return dt.date(_year(c), a, b)
        if order == "YMD":
            return dt.date(_year(a), b, c)
    except (ValueError, TypeError):
        return None
    return None


def infer_date_order(samples: list[str], hint: Optional[str] = None) -> tuple[str, str]:
    """Returns (order, how). how is 'evidence', 'chronology', 'hint', 'iso' or 'assumed'."""
    parts = [p for p in (date_parts(s) for s in samples) if p]
    nums = [p for p in parts if p[0] == "num"]
    if not nums:
        return ("DMY", "iso")  # named months / no numeric dates: order irrelevant
    if all(p[1] > 31 for p in nums):
        return ("YMD", "iso")
    if any(p[1] > 12 and p[1] <= 31 for p in nums) and not any(p[2] > 12 for p in nums if p[1] <= 31):
        return ("DMY", "evidence")
    if any(p[2] > 12 and p[2] <= 31 for p in nums) and not any(p[1] > 12 for p in nums if p[1] <= 31):
        return ("MDY", "evidence")
    # ambiguous everywhere: prefer the order that makes the dates monotonic
    scores = {}
    for order in ("DMY", "MDY"):
        ds = [build_date(p, order) for p in nums]
        if any(d is None for d in ds):
            continue
        asc = sum(1 for x, y in zip(ds, ds[1:]) if y >= x)
        desc = sum(1 for x, y in zip(ds, ds[1:]) if y <= x)
        scores[order] = max(asc, desc)
    if len(scores) == 2 and scores["DMY"] != scores["MDY"]:
        return (max(scores, key=scores.get), "chronology")
    if hint in ("DMY", "MDY", "YMD"):
        return (hint, "hint")
    return ("DMY", "assumed")


def parse_date(text: str, order: str) -> Optional[dt.date]:
    p = date_parts(text)
    return build_date(p, order) if p else None


_NOISE = re.compile(r"\b(card|pos|purchase|payment|debit|credit|dd|so|bacs|fpi|fps|ref|visa|mastercard|contactless|"
                    r"online|transaction|txn|upi|neft|imps|rtgs|ach|sepa|lastschrift|überweisung|kartenzahlung)\b|"
                    r"[\d#*/\\:.\-_]+", re.I)


def payee_key(description: str) -> str:
    """'CARD PAYMENT TO BEAN THERE 4421 12/11' -> 'bean there' (stable key for rules and insights)."""
    s = unicodedata.normalize("NFKC", description or "").lower()
    s = _NOISE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    stop = {"to", "from", "at", "by", "the", "for", "via", "an"}
    words = [w for w in s.split() if len(w) > 1 and w not in stop][:4]
    return " ".join(words) or (description or "").strip().lower()[:30]
