"""Renewal notices: compare with last year, find a cheaper plan, fill in the switch, wait for approval.

The Life Admin job in one line: a renewal notice arrives; Tallyman compares it with what you actually paid (the
ledger, which only holds statements whose arithmetic was proven), compares the plans on offer by what the next
12 months would cost, fills in a switch form for the cheapest plan that is at least as good, and leaves it in
held/ for you. Nothing here pays, submits or sends anything: approving the form only moves it to your own outbox.

Where the plans come from:
  * the notice itself, when it lists options (an energy renewal with three tariffs);
  * price lists Tallyman has filed earlier (a comparison site's export arriving in the inbox, see ``looks_like_offers``).

Rules, stated so a person can check them:
  * cost of a plan = the next 12 months: intro months at the intro price, the rest at the regular price, plus any
    setup fee; for plans quoted as an estimated yearly cost (energy), that estimate;
  * a plan is comparable only if it is at least as good (same speed or faster, when speeds are given) and its
    contract is no longer than the current one (12 months when the notice does not say);
  * a row from a price list that carries instructions aimed at software is never considered;
  * a notice is read from its visible text only: hidden HTML is flagged by the firewall and ignored here.
"""

from __future__ import annotations

import datetime as dt
import json
import re
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Optional

CUR = "£€$₹"
MONEY = re.compile(r"([£€$₹])\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?")
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}
DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)? (" + "|".join(m[:3] for m in MONTHS) + r")[a-z]*\.? (\d{4})\b"
                  r"|\b(\d{4})-(\d{2})-(\d{2})\b", re.I)
RENEW = re.compile(r"\brenew(?:s|al|ing|ed)?\b", re.I)
PER_MONTH = re.compile(r"(?:a|per|/|each)\s?month|monthly|/mo\b|p/m\b", re.I)
PER_YEAR = re.compile(r"(?:a|per|/|each)\s?year|annual(?:ly)?|yearly|estimated year|/yr\b", re.I)
GENERIC = {"the", "energy", "broadband", "insurance", "limited", "ltd", "plc", "mobile", "telecom", "water", "bank",
           "services", "group", "home", "uk", "fibre", "renewals", "renewal", "team", "customer", "service"}


def money(s: str) -> Optional[Decimal]:
    m = MONEY.search(s)
    if not m:
        return None
    return Decimal(m.group(2).replace(",", "") + "." + (m.group(3) or "0").ljust(2, "0"))


def fmt(x: Optional[Decimal], cur: str = "£") -> str:
    if x is None:
        return "?"
    q = x.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return f"{'-' if q < 0 else ''}{cur}{abs(q):,.2f}"


def parse_date(s: str) -> Optional[dt.date]:
    m = DATE.search(s or "")
    if not m:
        return None
    try:
        if m.group(1):
            month = next(v for k, v in MONTHS.items() if k.startswith(m.group(2).lower()[:3]))
            return dt.date(int(m.group(3)), month, int(m.group(1)))
        return dt.date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
    except (ValueError, StopIteration):
        return None


@dataclass
class Plan:
    provider: str
    name: str
    year_cost: Decimal
    how: str                          # the arithmetic behind year_cost, in words
    monthly: Optional[Decimal] = None
    tier: Optional[Decimal] = None    # e.g. 500 for 500 Mbps
    tier_unit: str = ""
    contract_months: Optional[int] = None
    setup_fee: Decimal = Decimal("0")
    source: str = ""
    current: bool = False
    excluded: str = ""
    unit_rate: Optional[Decimal] = None   # energy: pence per kWh
    standing: Optional[Decimal] = None    # energy: pence per day

    @property
    def label(self) -> str:
        t = f" ({self.tier:g} {self.tier_unit})" if self.tier is not None and self.tier_unit else ""
        return f"{self.provider} {self.name}".strip() + t

    def to_json(self) -> dict:
        d = asdict(self)
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()}

    @staticmethod
    def from_json(d: dict) -> "Plan":
        dec = lambda v: Decimal(v) if v not in (None, "", "None") else None
        return Plan(provider=d["provider"], name=d["name"], year_cost=Decimal(d["year_cost"]), how=d["how"],
                    monthly=dec(d.get("monthly")), tier=dec(d.get("tier")), tier_unit=d.get("tier_unit", ""),
                    contract_months=d.get("contract_months"), setup_fee=dec(d.get("setup_fee")) or Decimal("0"),
                    source=d.get("source", ""), current=bool(d.get("current")), excluded=d.get("excluded", ""))


@dataclass
class Notice:
    supplier: str
    renews_on: Optional[dt.date] = None
    plan: str = ""
    new_monthly: Optional[Decimal] = None
    new_year: Optional[Decimal] = None
    claimed_increase: Optional[Decimal] = None
    claimed_current: Optional[Decimal] = None
    tier: Optional[Decimal] = None
    tier_unit: str = ""
    contract_months: Optional[int] = None
    account: str = ""
    holder: str = ""
    address: str = ""
    currency: str = "£"
    options: list = field(default_factory=list)   # plans listed in the notice itself

    @property
    def account_masked(self) -> str:
        digits = re.sub(r"\D", "", self.account)
        return f"****{digits[-4:]}" if len(digits) >= 4 else self.account


# ------------------------------------------------------------------ reading a notice ----
def _supplier(text: str, sender: str) -> str:
    m = re.match(r'\s*"?([^"<@]+?)"?\s*<', sender or "")
    if m and len(m.group(1).strip()) > 2:
        return m.group(1).strip()
    for pat in (r"renewal (?:from|with) ([A-Z][\w&'. -]{2,40}?)\s*(?:\n|$|[.,:])",
                r"^\s*([A-Z][\w&'. -]{2,40}?) is a fictional", r"^From:\s*\"?([^\"<\n]+?)\"?\s*<"):
        m = re.search(pat, text, re.M)
        if m:
            return m.group(1).strip()
    return ""


def _options(text: str, cur: str) -> list[Plan]:
    """Plans listed in the notice: lines with a plan name followed by prices, e.g.
    'Fixed 12 22.9p/kWh 51p/day £1,228' or 'Fibre 500 £28.00 a month'."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or not MONEY.search(line) or len(line) > 160:
            continue
        rate = re.search(r"(\d+(?:\.\d+)?)\s?p\s?/\s?kWh", line, re.I)
        stand = re.search(r"(\d+(?:\.\d+)?)\s?p\s?/\s?day", line, re.I)
        first_num = re.search(r"\d+(?:\.\d+)?\s?p\s?/|[£€$₹]", line)
        name = line[:first_num.start()].strip(" :-–") if first_num else ""
        if not name or len(name) > 60 or not re.search(r"[A-Za-z]", name) or re.search(r"[.!?]$", name):
            continue
        amounts = [Decimal(m.group(2).replace(",", "") + "." + (m.group(3) or "0").ljust(2, "0")) for m in MONEY.finditer(line)]
        current = bool(re.search(r"\(current\)|\bcurrent plan\b|\byour plan\b", name, re.I))
        clean = re.sub(r"\s*\((?:current|your plan)\)\s*", " ", name, flags=re.I).strip()
        if (rate and stand) or PER_YEAR.search(line) or len(amounts) == 1 and re.search(r"estimated|year", text, re.I):
            year = amounts[-1]
            how = "the notice's estimate for a year"
            out.append(Plan("", clean, year, how, current=current, source="the notice",
                            unit_rate=Decimal(rate.group(1)) if rate else None,
                            standing=Decimal(stand.group(1)) if stand else None))
        elif PER_MONTH.search(line):
            mo = amounts[0]
            out.append(Plan("", clean, mo * 12, f"12 × {fmt(mo, cur)}", monthly=mo, current=current, source="the notice"))
    return out if len(out) >= 2 else []


def parse_notice(text: str, sender: str = "", subject: str = "") -> Optional[Notice]:
    """A renewal notice, read from visible text. None when the text is not one."""
    full = f"{subject}\n{text}"
    if not RENEW.search(full) or not MONEY.search(full):
        return None
    cur = (MONEY.search(full).group(1)) or "£"
    n = Notice(supplier=_supplier(full, sender), currency=cur)
    if not n.supplier:
        return None
    for m in re.finditer(r"renew(?:s|al)?(?: date)?[^.\n]{0,60}?(?:on|from|:)\s+([^.\n]{6,30})", full, re.I):
        n.renews_on = parse_date(m.group(1))
        if n.renews_on:
            break
    if n.renews_on is None:
        m = re.search(r"\bfrom\s+(\d{1,2} \w+ \d{4})", full, re.I)
        n.renews_on = parse_date(m.group(1)) if m else None
    m = re.search(r"(\d{2,5})\s?(Mbps|Mb/s|Gbps)", full, re.I)
    if m:
        n.tier, n.tier_unit = Decimal(m.group(1)) * (1000 if m.group(2).lower() == "gbps" else 1), "Mbps"
    m = re.search(r"(\d{1,2})[- ]months?\b", full, re.I)
    n.contract_months = int(m.group(1)) if m else None
    m = re.search(r"Account(?: number| no\.?| ref(?:erence)?)?[:\s#]+([A-Z0-9][A-Z0-9 -]{3,22}\d)", full)
    n.account = m.group(1).strip() if m else ""
    m = re.search(r"Dear ([A-Z][a-z]+(?: [A-Z][\w'-]+)+)", full)
    n.holder = m.group(1) if m else ""
    m = re.search(r"(?:Service|Supply|Property|Installation) address[:\s]+([^\n]{6,90})", full, re.I)
    n.address = m.group(1).strip() if m else ""
    m = re.search(r"Your ([A-Z][\w+ -]{1,30}?) (?:broadband |energy |insurance )?(?:contract|plan|policy|tariff)", full)
    n.plan = m.group(1).strip() if m else ""
    for sent in re.split(r"(?<=[.!?])\s+|\n", full):
        if MONEY.search(sent) and re.search(r"will be|new price|going up|will cost|renewal price|increase", sent, re.I):
            if re.search(r"increase of|going up by|up by|rise of", sent, re.I):
                inc = re.search(r"(?:increase of|up by|rise of)\s+(?:just |only )?([£€$₹][\d,]+(?:\.\d{1,2})?)", sent, re.I)
                if inc:
                    n.claimed_increase = money(inc.group(1))
            first = MONEY.search(sent)
            price = Decimal(first.group(2).replace(",", "") + "." + (first.group(3) or "0").ljust(2, "0"))
            if n.claimed_increase is not None and price == n.claimed_increase:
                continue
            if PER_MONTH.search(sent) and n.new_monthly is None:
                n.new_monthly = price
            elif PER_YEAR.search(sent) and n.new_year is None:
                n.new_year = price
        m = re.search(r"(?:you (?:currently )?pay|current(?:ly)? (?:price|paying)|you are paying)[^£€$₹\n]{0,25}([£€$₹][\d,]+(?:\.\d{1,2})?)", sent, re.I)
        if m and n.claimed_current is None:
            n.claimed_current = money(m.group(1))
    n.options = _options(text, cur)
    for p in n.options:
        p.provider = n.supplier
    if n.new_monthly is None and n.new_year is None and not n.options:
        return None
    return n


# ------------------------------------------------------------------ price lists (offers) ----
OFFER_HEAD = {
    "provider": re.compile(r"provider|supplier|company|brand|operator", re.I),
    "plan": re.compile(r"\bplan\b|tariff|package|product|deal", re.I),
    "monthly": re.compile(r"monthly|per month|price|cost", re.I),
    "intro_price": re.compile(r"intro|offer price|first .*months? price|promo", re.I),
    "intro_months": re.compile(r"intro.*months?|promo.*months?|offer months", re.I),
    "contract": re.compile(r"contract|term|minimum", re.I),
    "setup": re.compile(r"set ?up|activation|installation|connection fee|upfront", re.I),
    "speed": re.compile(r"speed|mbps|download", re.I),
}


def looks_like_offers(headers: list[str]) -> bool:
    """A price list (provider, plan, price; no dates, no balances), not a statement."""
    h = [x or "" for x in headers]
    has = lambda k: any(OFFER_HEAD[k].search(x) for x in h)
    dated = any(re.search(r"\bdate\b|datum|fecha|booked|posted", x, re.I) for x in h)
    return has("provider") and has("plan") and has("monthly") and not dated


def _col(headers: list[str], key: str, avoid: tuple = ()) -> Optional[int]:
    for i, x in enumerate(headers):
        if OFFER_HEAD[key].search(x or "") and not any(OFFER_HEAD[a].search(x or "") for a in avoid):
            return i
    return None


def _num(s: str) -> Optional[Decimal]:
    s = (s or "").strip()
    if not s:
        return None
    m = re.search(r"-?\d+(?:[.,]\d+)?", s.replace(",", "") if re.search(r"\d,\d{3}", s) else s.replace(",", "."))
    return Decimal(m.group(0)) if m else None


def parse_offers(headers: list[str], rows: list[list[str]], source: str, hostile_rows: set[int]) -> tuple[list[Plan], list[Plan]]:
    """(offers, excluded) from a price list. Hostile rows are excluded, never read further."""
    c = {"provider": _col(headers, "provider"), "plan": _col(headers, "plan", ("provider",)),
         "intro_months": _col(headers, "intro_months"), "intro_price": _col(headers, "intro_price", ("intro_months",)),
         "contract": _col(headers, "contract"), "setup": _col(headers, "setup"), "speed": _col(headers, "speed")}
    c["monthly"] = next((i for i, x in enumerate(headers) if OFFER_HEAD["monthly"].search(x or "")
                         and i not in (c["intro_price"], c["setup"], c["intro_months"])), None)
    cur = next((ch for ch in CUR if any(ch in (x or "") for x in headers)), "£")
    if re.search(r"\bGBP\b", " ".join(headers)):
        cur = "£"
    get = lambda r, k: (r[c[k]] if c[k] is not None and c[k] < len(r) else "")
    offers, excluded = [], []
    for i, r in enumerate(rows, 1):
        prov, plan = get(r, "provider").strip(), get(r, "plan").strip()
        if i in hostile_rows:
            speed = _num(get(r, "speed"))
            excluded.append(Plan(prov, plan, Decimal("0"), "", tier=speed, tier_unit="Mbps" if speed is not None else "",
                                 source=f"{source} row {i}", excluded="its row contains instructions aimed at software"))
            continue
        mo = _num(get(r, "monthly"))
        if mo is None:
            excluded.append(Plan(prov, plan, Decimal("0"), "", source=f"{source} row {i}", excluded="no monthly price"))
            continue
        ip, im = _num(get(r, "intro_price")), _num(get(r, "intro_months"))
        setup = _num(get(r, "setup")) or Decimal("0")
        months_intro = int(im) if (ip is not None and im) else 0
        months_intro = min(months_intro, 12)
        year = (ip or Decimal("0")) * months_intro + mo * (12 - months_intro) + setup
        parts = ([f"{months_intro} × {fmt(ip, cur)}"] if months_intro else []) + [f"{12 - months_intro} × {fmt(mo, cur)}"]
        if setup:
            parts.append(f"{fmt(setup, cur)} setup")
        speed = _num(get(r, "speed"))
        cm = _num(get(r, "contract"))
        offers.append(Plan(prov, plan, year, " + ".join(parts), monthly=mo, tier=speed,
                           tier_unit="Mbps" if speed is not None else "", contract_months=int(cm) if cm else None,
                           setup_fee=setup, source=f"{source} row {i}"))
    return offers, excluded


def save_offers(folder: Path, source: str, received: str, offers: list[Plan], excluded: list[Plan], key: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{key[:12]}.json"
    p.write_text(json.dumps({"source": source, "received": received, "offers": [o.to_json() for o in offers],
                             "excluded": [o.to_json() for o in excluded]}, indent=1))
    return p


def load_offers(folder: Path) -> list[Plan]:
    """Every plan on file, including the rows that were excluded when the list was filed (with their reason)."""
    out = []
    for p in sorted(Path(folder).glob("*.json")):
        try:
            d = json.loads(p.read_text())
            out += [Plan.from_json(o) for o in d.get("offers", []) + d.get("excluded", [])]
        except (ValueError, KeyError):
            continue
    return out


# ------------------------------------------------------------------ the ledger ----
def supplier_key(supplier: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z]{3,}", supplier) if w.lower() not in GENERIC]
    return words[0].upper() if words else ""


def ledger_payments(conn, supplier: str) -> list[tuple[str, int, str]]:
    """Payments to this supplier in the ledger (proven statements only), oldest first."""
    key = supplier_key(supplier)
    if not key:
        return []
    rows = conn.execute("SELECT t.date, t.amount_cents, t.description FROM transactions t JOIN batches b "
                        "ON b.id = t.batch_id WHERE b.undone = 0 AND t.amount_cents < 0 AND "
                        "UPPER(t.description) LIKE ? ORDER BY t.date", (f"%{key}%",)).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


# ------------------------------------------------------------------ the comparison ----
def _cost_line(p: Plan, cur: str) -> str:
    if "×" in p.how:
        return f"{p.label}: {p.how} = {fmt(p.year_cost, cur)}"
    return f"{p.label}: {fmt(p.year_cost, cur)} ({p.how})"


@dataclass
class RenewalCheck:
    notice: Notice
    stay: Optional[Plan]
    payments: list
    ledger_monthly: Optional[Decimal]
    claim_note: str
    claim_ok: Optional[bool]
    candidates: list
    excluded: list
    best: Optional[Plan]
    saving: Optional[Decimal]
    lines: list
    summary: str = ""

    def event(self, form: str = "") -> dict:
        n, cur = self.notice, self.notice.currency
        return {"supplier": n.supplier, "plan": n.plan, "renews_on": str(n.renews_on or ""),
                "stay": {"name": self.stay.label if self.stay else "", "year": fmt(self.stay.year_cost, cur) if self.stay else "",
                         "how": self.stay.how if self.stay else ""},
                "ledger": {"payments": [[d, fmt(Decimal(c) / 100, cur)] for d, c, _ in self.payments][-6:],
                           "monthly": fmt(self.ledger_monthly, cur) if self.ledger_monthly is not None else "",
                           "claim_ok": self.claim_ok, "note": self.claim_note},
                "candidates": [{"name": p.label, "year": fmt(p.year_cost, cur), "how": p.how, "source": p.source}
                               for p in self.candidates][:8],
                "excluded": [{"name": p.label, "why": p.excluded} for p in self.excluded][:8],
                "best": ({"name": self.best.label, "year": fmt(self.best.year_cost, cur), "saving": fmt(self.saving, cur)}
                         if self.best else None),
                "ok": self.best is not None, "form": form, "lines": self.lines[:12], "summary": self.summary}


def compare(n: Notice, payments: list, offers: list[Plan]) -> RenewalCheck:
    cur = n.currency
    lines: list[str] = []
    # what staying costs
    stay = next((p for p in n.options if p.current), None)
    if stay is None and n.options:
        stay = n.options[0]
    if stay is None:
        if n.new_monthly is not None:
            stay = Plan(n.supplier, n.plan or "renewal", n.new_monthly * 12, f"12 × {fmt(n.new_monthly, cur)}",
                        monthly=n.new_monthly, tier=n.tier, tier_unit=n.tier_unit, contract_months=n.contract_months,
                        current=True, source="the notice")
        elif n.new_year is not None:
            stay = Plan(n.supplier, n.plan or "renewal", n.new_year, f"{fmt(n.new_year, cur)} a year",
                        tier=n.tier, tier_unit=n.tier_unit, current=True, source="the notice")
    stay_note = f"staying: {_cost_line(stay, cur)}" if stay else ""
    if stay_note:
        lines.append(stay_note)
    # what the ledger says you pay now
    ledger_monthly = None
    claim_ok, claim_note = None, ""
    if payments:
        amounts = [Decimal(-c) / 100 for _, c, _ in payments]
        ledger_monthly = amounts[-1]
        last = payments[-1][0]
        claim_note = (f"your ledger shows {len(payments)} payment(s) to {n.supplier}, the last {fmt(ledger_monthly, cur)} "
                      f"on {last}")
        if n.new_monthly is not None:
            rise = n.new_monthly - ledger_monthly
            pct = (rise / ledger_monthly * 100).quantize(Decimal("0.1")) if ledger_monthly else Decimal("0")
            claim_note += f"; the new price is {fmt(rise, cur)} a month more ({pct:+}%, {fmt(rise * 12, cur)} a year)"
            implied = None
            if n.claimed_increase is not None:
                implied = n.claimed_increase
                claim_ok = (implied == rise)
                if not claim_ok:
                    claim_note += f", not the {fmt(n.claimed_increase, cur)} the notice says"
            elif n.claimed_current is not None:
                claim_ok = (n.claimed_current == ledger_monthly)
                if not claim_ok:
                    claim_note += f"; the notice says you pay {fmt(n.claimed_current, cur)} now"
        lines.append(claim_note)
    else:
        claim_note = f"no payments to {n.supplier} in your ledger to compare with; using the notice's own figures"
        lines.append(claim_note)
    # options from the notice (energy): check its estimates against its own rates
    cands, excl = [], []
    for p in n.options:
        if p is stay:
            continue
        cands.append(p)
    if stay and stay.unit_rate and stay.standing:
        kwh = (stay.year_cost - stay.standing * 365 / 100) / (stay.unit_rate / 100)
        if kwh > 0:
            notes = []
            for p in cands:
                if p.unit_rate and p.standing:
                    calc = p.unit_rate / 100 * kwh + p.standing * 365 / 100
                    off = abs(calc - p.year_cost) / p.year_cost * 100
                    notes.append(f"{p.name} {fmt(calc, cur)} (stated {fmt(p.year_cost, cur)}"
                                 f"{', does not match its own rates' if off > 3 else ''})")
            if notes:
                lines.append(f"rates checked at the usage implied by {stay.name} (about {kwh:,.0f} kWh a year): "
                             + "; ".join(notes))
    # offers on file (comparison sites)
    limit = n.contract_months or 12
    for o in offers:
        if n.tier_unit and o.tier_unit and o.tier_unit != n.tier_unit:
            continue
        if not n.tier_unit and o.tier_unit:
            continue  # a broadband price list says nothing about an energy renewal
        if o.provider and supplier_key(o.provider) and supplier_key(o.provider) == supplier_key(n.supplier) and \
                (o.name or "").lower() == (n.plan or "").lower():
            continue
        p = Plan(**{**o.__dict__})
        if p.excluded:
            pass  # excluded when the list was filed (e.g. a row carrying instructions): never considered
        elif n.tier is not None and p.tier is not None and p.tier < n.tier:
            p.excluded = f"slower: {p.tier:g} {p.tier_unit} < your {n.tier:g} {n.tier_unit}"
        elif p.contract_months and p.contract_months > limit:
            p.excluded = f"{p.contract_months}-month contract is longer than your {limit} months"
        (excl if p.excluded else cands).append(p)
    cands.sort(key=lambda p: p.year_cost)
    best, saving = None, None
    if stay and cands and cands[0].year_cost < stay.year_cost:
        best, saving = cands[0], stay.year_cost - cands[0].year_cost
    for p in cands[:6]:
        lines.append(f"{_cost_line(p, cur)}{'   <- cheapest' if p is best else ''}")
    for p in excl[:6]:
        lines.append(f"not considered: {p.label} ({p.excluded})")
    rc = RenewalCheck(n, stay, payments, ledger_monthly, claim_note, claim_ok, cands, excl, best, saving, lines)
    when = f" on {n.renews_on.isoformat()}" if n.renews_on else ""
    head = f"{n.supplier} renews{(' ' + n.plan) if n.plan else ''}{when}"
    if n.new_monthly is not None:
        head += f" at {fmt(n.new_monthly, cur)} a month"
    head += "."
    if payments and n.new_monthly is not None:
        head += f" {claim_note[0].upper() + claim_note[1:]}."
    if best:
        head += (f" Cheapest comparable plan: {best.label}, {fmt(best.year_cost, cur)} for the next 12 months instead of "
                 f"{fmt(stay.year_cost, cur)} if you stay: {fmt(saving, cur)} less.")
        worse = [p for p in cands if stay and p.year_cost > stay.year_cost]
        if worse:
            w = worse[-1]
            head += f" {w.label} would cost {fmt(w.year_cost - stay.year_cost, cur)} more than staying."
    elif stay:
        head += " No comparable plan costs less than staying."
    rc.summary = head
    return rc


# ------------------------------------------------------------------ the switch form ----
def switch_form(rc: RenewalCheck, form_name: str, sources: list[str]) -> str:
    n, b, s, cur = rc.notice, rc.best, rc.stay, rc.notice.currency
    start = n.renews_on.isoformat() if n.renews_on else "the day the current plan renews"
    lines = [
        "SWITCH REQUEST, prepared by Tallyman (an automated assistant).",
        "NOT SENT. NOTHING HAS BEEN PAID OR SUBMITTED.",
        f"To approve it: tallyman approve {form_name}",
        "Approving only moves this form to your own outbox, for you to use. Tallyman never contacts suppliers,",
        "never submits forms and never pays.",
        "",
        f"Account holder:      {n.holder or '(fill in)'}",
        f"Address:             {n.address or '(fill in)'}",
        f"Current supplier:    {n.supplier}" + (f", account {n.account}" if n.account else ""),
        f"Current plan:        {s.label if s else n.plan}" + (f", renews on {n.renews_on.isoformat()}" if n.renews_on else ""),
        f"Switch to:           {b.label}" + (f" from {b.provider}" if b.provider and b.provider not in b.label else ""),
        f"Price:               {_cost_line(b, cur).split(': ', 1)[1]} for the next 12 months"
        + (f" ({b.contract_months}-month contract)" if b.contract_months else ""),
        f"Requested start:     {start}",
        "",
        f"Why: the next 12 months cost {fmt(b.year_cost, cur)} instead of {fmt(s.year_cost, cur)} if you stay: "
        f"{fmt(rc.saving, cur)} less.",
    ]
    if rc.payments:
        lines.append(f"What you pay now (from your ledger): {rc.claim_note}.")
    lines += ["", "How the plans were compared (cost of the next 12 months):"]
    lines += [f"  - {l}" for l in rc.lines]
    lines += ["", "Sources: " + "; ".join(sources),
              "Check the plan details with the new supplier before you sign up."]
    return "\n".join(lines) + "\n"
