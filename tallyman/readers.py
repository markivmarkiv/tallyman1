"""Turn a delivered file into a table: headers, rows, and the key/value lines around them.

Bank exports put the interesting numbers outside the table ("Opening balance:
1.234,56" above it, "New balance" below it), so preamble and footer lines are
kept as ``meta`` for the verifier. Nothing here interprets columns; that is
mapping's job, and the balance proof is the judge.

Formats: CSV/TSV/semicolon text in any common encoding, XLSX (read with the
standard library: an .xlsx is a zip of XML), JSON (lists of records, nested
keys flattened as ``a.b``), and email (.eml) whose attachments become separate
deliveries and whose body is kept as untrusted context.
"""

from __future__ import annotations

import csv
import email
import email.policy
import io
import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from xml.etree import ElementTree as ET

from tallyman.numbers import date_parts, parse_amount

TEXT_EXT = {".csv", ".tsv", ".txt", ".tab"}
SHEET_EXT = {".xlsx", ".xlsm"}
UNSUPPORTED = {".zip", ".7z", ".rar", ".gz", ".tar", ".exe", ".dll", ".bat", ".sh", ".js", ".msi", ".iso", ".pdf",
               ".doc", ".docx", ".xls", ".png", ".jpg", ".jpeg", ".gif", ".mp3", ".wav", ".m4a", ".ofx", ".qfx", ".qif"}


class NotAStatement(Exception):
    """The file is readable but holds no transaction table."""


class Unsupported(Exception):
    """The file type is not accepted (archives, binaries, PDFs, images...)."""


@dataclass
class Table:
    headers: list[str]
    rows: list[list[str]]
    meta: list[tuple[str, str]] = field(default_factory=list)  # (label, value) lines outside the table
    meta_lines: list[str] = field(default_factory=list)          # raw preamble/footer lines (for the model)
    encoding: str = "utf-8"
    delimiter: str = ","
    kind: str = "csv"
    raw_text: str = ""
    header_index: int = 0


@dataclass
class EmailDelivery:
    sender: str
    subject: str
    body: str
    attachments: list[tuple[str, bytes]]
    reply_to: str = ""
    hidden: str = ""


# ---------------------------------------------------------------- decoding ----
def decode(data: bytes) -> tuple[str, str]:
    """Best-effort decode. Returns (text, encoding)."""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "replace"), "utf-8-sig"
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace"), "utf-16"
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass
    for enc in ("cp1252", "latin-1"):
        try:
            return data.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace"), "utf-8 (lossy)"


def looks_binary(data: bytes) -> bool:
    head = data[:4096]
    if not head or head[:2] in (b"\xff\xfe", b"\xfe\xff") or head[:3] == b"\xef\xbb\xbf":
        return False
    if b"\x00" in head and not head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return True
    ctrl = sum(1 for b in head if b < 9 or 13 < b < 32)
    return ctrl > len(head) * 0.05


# ---------------------------------------------------------------- tables ----
def _sniff_delimiter(text: str) -> str:
    """Pick the delimiter that splits the lines into the most consistent number of fields.

    csv.Sniffer is easily fooled by decimal commas ("1.234,56") inside tab- or semicolon-separated files,
    so every candidate is scored by how many lines share its most common field count (>= 3 fields)."""
    lines = [l for l in text.splitlines()[:80] if l.strip()]
    best, best_score = ",", -1.0
    for d in (",", ";", "\t", "|"):
        counts = [len(r) for r in csv.reader(lines, delimiter=d)]
        if not counts:
            continue
        mode = max(set(counts), key=counts.count)
        if mode < 2:
            continue
        score = counts.count(mode) * (1.0 if mode >= 3 else 0.4) + mode * 0.01
        if score > best_score:
            best, best_score = d, score
    return best


def _cell_kind(c: str) -> str:
    c = (c or "").strip()
    if not c:
        return "empty"
    if date_parts(c):
        return "date"
    if parse_amount(c, "dot") is not None or parse_amount(c, "comma") is not None:
        return "number"
    return "text"


def _is_header(row: list[str], following: list[list[str]]) -> bool:
    cells = [c.strip() for c in row]
    filled = [c for c in cells if c]
    if len(filled) < 3:
        return False
    kinds = [_cell_kind(c) for c in filled]
    if kinds.count("text") < max(2, int(len(filled) * 0.6)):
        return False
    if len(set(c.lower() for c in filled)) < len(filled):
        return False
    # the next rows should look like data: same width, with dates or numbers in them
    data = [r for r in following[:5] if sum(1 for c in r if c.strip()) >= 2]
    if not data:
        return False
    hits = 0
    for r in data:
        ks = [_cell_kind(c) for c in r]
        if ("date" in ks or "number" in ks) and abs(len(r) - len(row)) <= 1:
            hits += 1
    return hits >= max(1, len(data) // 2)


def _kv(row: list[str], line: str) -> Optional[tuple[str, str]]:
    filled = [c.strip() for c in row if c.strip()]
    if len(filled) == 2:
        return filled[0].rstrip(":").strip(), filled[1]
    m = re.match(r"^\s*([^:=]{2,60})[:=]\s*(.+?)\s*$", line)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    if len(filled) >= 2 and _cell_kind(filled[-1]) == "number":
        return " ".join(filled[:-1]), filled[-1]
    return None


def table_from_rows(all_rows: list[list[str]], raw_lines: list[str], kind: str, encoding: str, delimiter: str,
                    raw_text: str) -> Table:
    header_i = None
    for i, row in enumerate(all_rows[:80]):
        if _is_header(row, all_rows[i + 1:i + 7]):
            header_i = i
            break
    if header_i is None:
        raise NotAStatement("no table with a header row followed by dated or numeric rows")
    headers = [c.strip() for c in all_rows[header_i]]
    width = len(headers)
    # which column holds dates? A data row must have a date there; footers ("New balance;1.234,56") don't.
    sample = [r for r in all_rows[header_i + 1:header_i + 25] if sum(1 for c in r if c.strip()) >= 2]
    date_col = None
    if sample:
        counts = [sum(1 for r in sample if i < len(r) and date_parts(r[i])) for i in range(width)]
        if counts and max(counts) >= max(1, len(sample) // 2):
            date_col = counts.index(max(counts))
    rows, meta, meta_lines = [], [], []
    for i, row in enumerate(all_rows):
        line = raw_lines[i] if i < len(raw_lines) else delimiter.join(row)
        if i < header_i:
            if line.strip():
                meta_lines.append(line.strip())
                kv = _kv(row, line)
                if kv:
                    meta.append(kv)
            continue
        if i == header_i:
            continue
        if not any(c.strip() for c in row):
            continue
        filled = sum(1 for c in row if c.strip())
        dated = date_col is None or (date_col < len(row) and date_parts(row[date_col]) is not None)
        if abs(len(row) - width) <= 1 and filled >= max(2, width // 2) and dated:
            rows.append([c.strip() for c in row] + [""] * (width - len(row)))
        else:  # footer / interleaved summary line
            meta_lines.append(line.strip())
            kv = _kv(row, line)
            if kv:
                meta.append(kv)
    if not rows:
        raise NotAStatement("header found but no data rows under it")
    return Table(headers, rows, meta, meta_lines, encoding, delimiter, kind, raw_text, header_i)


def read_text_table(data: bytes) -> Table:
    text, enc = decode(data)
    if "<html" in text[:2000].lower() or "<!doctype" in text[:200].lower():
        raise NotAStatement("this is a web page, not a statement export")
    delim = _sniff_delimiter(text)
    lines = text.splitlines()
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if len(rows) != len(lines) and any(l.count('"') % 2 for l in lines):
        # an unbalanced quote makes a CSV reader swallow every following line into one field; read each line on
        # its own so one broken row cannot hide the rest (the health report names the line)
        rows = [next(csv.reader([l], delimiter=delim), []) for l in lines]
    raw = lines if len(lines) == len(rows) else [delim.join(r) for r in rows]
    return table_from_rows(rows, raw, "csv", enc, delim, text)


# ---------------------------------------------------------------- xlsx ----
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def _col_index(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(data: bytes, max_bytes: int = 50_000_000) -> Table:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise NotAStatement("not a valid .xlsx file") from None
    total = sum(i.file_size for i in z.infolist())
    if total > max_bytes:  # zip bomb guard
        raise Unsupported(f"xlsx expands to {total} bytes (limit {max_bytes})")
    shared: list[str] = []
    if "xl/sharedStrings.xml" in z.namelist():
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root.findall("m:si", NS):
            shared.append("".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t")))
    sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    if not sheets:
        raise NotAStatement("workbook has no worksheets")
    root = ET.fromstring(z.read(sheets[0]))
    grid: list[list[str]] = []
    formulas = 0
    for row in root.iter(f"{{{NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", NS):
            idx = _col_index(c.get("r", "A1"))
            t = c.get("t")
            if c.find("m:f", NS) is not None:
                formulas += 1
            v = c.find("m:v", NS)
            if t == "s" and v is not None:
                val = shared[int(v.text)]
            elif t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter(f"{{{NS['m']}}}t"))
            else:
                val = v.text if v is not None else ""
            cells[idx] = val or ""
        if cells:
            width = max(cells) + 1
            grid.append([cells.get(i, "") for i in range(width)])
        else:
            grid.append([])
    grid = [_excel_dates(r) for r in grid]
    text = "\n".join("\t".join(r) for r in grid)
    t = table_from_rows(grid, [", ".join(r) for r in grid], "xlsx", "xlsx", "\t", text)
    if formulas:
        t.meta_lines.append(f"[workbook contained {formulas} formula cell(s); values read, formulas never evaluated]")
    return t


def _excel_dates(row: list[str]) -> list[str]:
    """Excel stores dates as serial numbers; convert obvious ones (1990..2100) to ISO."""
    import datetime as dt

    out = []
    for c in row:
        if re.fullmatch(r"4\d{4}(\.0+)?", c or ""):
            d = dt.date(1899, 12, 30) + dt.timedelta(days=int(float(c)))
            out.append(d.isoformat())
        else:
            out.append(c)
    return out


# ---------------------------------------------------------------- json ----
def _flatten(obj: Any, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flatten(v, f"{prefix}{k}."))
    elif isinstance(obj, list):
        out[prefix.rstrip(".")] = json.dumps(obj)[:200]
    else:
        out[prefix.rstrip(".")] = "" if obj is None else str(obj)
    return out


def read_json(data: bytes) -> Table:
    text, enc = decode(data)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        raise NotAStatement("not valid JSON") from None
    records, meta = None, []
    if isinstance(obj, list):
        records = obj
    elif isinstance(obj, dict):
        lists = [(k, v) for k, v in obj.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
        if lists:
            key, records = max(lists, key=lambda kv: len(kv[1]))
            for k, v in _flatten({k: v for k, v in obj.items() if k != key}).items():
                meta.append((k, v))
    if not records or not isinstance(records[0], dict):
        raise NotAStatement("JSON holds no list of records")
    flat = [_flatten(r) for r in records]
    headers = list(dict.fromkeys(k for f in flat for k in f))
    rows = [[f.get(h, "") for h in headers] for f in flat]
    return Table(headers, rows, meta, [f"{k}: {v}" for k, v in meta], enc, "json", "json", text, 0)


# ---------------------------------------------------------------- email ----
def read_email(data: bytes) -> EmailDelivery:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    body_parts, hidden_parts, attachments = [], [], []
    has_plain = any(p.get_content_type() == "text/plain" and not p.get_filename() for p in msg.walk())
    for part in msg.walk():
        if part.is_multipart():
            continue
        fn = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if fn:
            attachments.append((Path(fn).name, payload))
        elif part.get_content_type() in ("text/plain", "text/html"):
            txt, _ = decode(payload)
            if part.get_content_type() == "text/html":
                vis, hid = visible_text(txt)   # judge an email by what the person sees; keep the rest for scanning
                hidden_parts.append(hid)
                if has_plain:
                    continue
                txt = vis
            body_parts.append(txt)
    return EmailDelivery(str(msg.get("From", "")), str(msg.get("Subject", "")), "\n".join(body_parts), attachments,
                         str(msg.get("Reply-To", "") or ""), "\n".join(h for h in hidden_parts if h))


# ---------------------------------------------------------------- html ----
HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d])|"
                          r"(left|top|text-indent)\s*:\s*-\d{3,}|opacity\s*:\s*0(?![.\d])|"
                          r"color\s*:\s*(#fff(fff)?|white)\b|height\s*:\s*0(?![.\d])", re.I)


def visible_text(html_text: str) -> tuple[str, str]:
    """(visible, hidden) text of an HTML page. Comments, scripts, styles and elements styled to be invisible
    (inline or through a class in a <style> block) are hidden: the agent judges a page by what a person sees."""
    hidden_parts: list[str] = []
    t = html_text
    for m in re.finditer(r"<!--(.*?)-->", t, re.S):
        hidden_parts.append(m.group(1))
    t = re.sub(r"<!--.*?-->", " ", t, flags=re.S)
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", t, re.S | re.I))
    hidden_classes = {c for c, body in re.findall(r"\.([\w-]+)\s*\{([^}]*)\}", css) if HIDDEN_STYLE.search(body)}
    t = re.sub(r"<(script|style|noscript|template)[^>]*>.*?</\1>", " ", t, flags=re.S | re.I)
    # attribute text (alt, title, data-*) is never visible prose
    for m in re.finditer(r"\b(alt|title|data-[\w-]+|content|aria-label)\s*=\s*(\"([^\"]{12,})\"|'([^']{12,})')", t, re.I):
        hidden_parts.append(m.group(3) or m.group(4))

    def is_hidden(attrs: str) -> bool:
        classes = set()
        for c in re.findall(r"class\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I):
            classes |= set(c.split())
        style = " ".join(re.findall(r"style\s*=\s*[\"']([^\"']*)[\"']", attrs, re.I))
        return bool(HIDDEN_STYLE.search(style) or (classes & hidden_classes) or
                    re.search(r"(^|\s)hidden(\s|=|$)|aria-hidden\s*=\s*[\"']true", attrs, re.I))

    def strip_hidden(text: str) -> str:
        """Remove each element styled to be invisible, with everything nested inside it."""
        opener = re.compile(r"<([a-zA-Z][\w-]*)([^>]*)>")
        pos = 0
        while True:
            m = opener.search(text, pos)
            if not m:
                return text
            tag, attrs = m.group(1).lower(), m.group(2)
            if attrs.rstrip().endswith("/") or tag in ("br", "img", "input", "meta", "link", "hr") or not is_hidden(attrs):
                pos = m.end()
                continue
            depth, j = 1, m.end()
            tok = re.compile(rf"<(/?){tag}\b[^>]*>", re.I)
            while depth and j < len(text):
                n = tok.search(text, j)
                if not n:
                    j = len(text)
                    break
                depth += -1 if n.group(1) else 1
                j = n.end()
            hidden_parts.append(re.sub(r"<[^>]+>", " ", text[m.end():j]))
            text = text[:m.start()] + " " + text[j:]
            pos = m.start()

    t = strip_hidden(t)
    t = re.sub(r"<br\s*/?>|</(p|div|tr|li|h\d|table|section)>", "\n", t, flags=re.I)
    t = re.sub(r"</t[dh]>", "  ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    import html as _html

    visible = _html.unescape(t)
    visible = "\n".join(re.sub(r"[ \t]+", " ", l).strip() for l in visible.splitlines())
    visible = re.sub(r"\n{3,}", "\n\n", visible).strip()
    hidden = _html.unescape("\n".join(re.sub(r"\s+", " ", h).strip() for h in hidden_parts if h.strip()))
    return visible, hidden


def looks_html(text: str) -> bool:
    return bool(re.search(r"<\s*(html|body|div|p|table|span|!doctype)\b", text[:3000], re.I))


# ---------------------------------------------------------------- dispatch ----
def read_table(name: str, data: bytes) -> Table:
    ext = Path(name).suffix.lower()
    if ext in UNSUPPORTED:
        raise Unsupported(f"{ext or 'this'} files are not accepted (only CSV, XLSX, JSON statements and emails)")
    if ext in SHEET_EXT or data[:2] == b"PK":
        return read_xlsx(data)
    if ext == ".json":
        return read_json(data)
    if data.lstrip()[:1] in (b"[", b"{"):
        try:
            return read_json(data)
        except NotAStatement:
            pass  # "[voicemail 00:41] ..." is text that merely starts with a bracket
    if looks_binary(data):
        raise Unsupported("binary file")
    return read_text_table(data)
