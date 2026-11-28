"""Learned rules: every proven model decision becomes plain, reviewable data.

* Format rules (``rules/formats/<fingerprint>.json``): how to read one bank's
  export layout. Written only after a statement in that layout passed the
  balance proof. Next time the same layout arrives, no model call is made.
* Payee rules (``rules/payees.json``): which category a payee belongs to.

They are JSON files a person can read, diff, edit or delete. A human edit wins
over anything learned (``"source": "human"`` is never overwritten).
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Optional

from tallyman.mapping import Mapping


class Rules:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.formats_dir = self.root / "formats"
        self.formats_dir.mkdir(parents=True, exist_ok=True)
        self.payees_path = self.root / "payees.json"
        self.payees: dict[str, dict] = json.loads(self.payees_path.read_text()) if self.payees_path.exists() else {}

    # ---- formats ---------------------------------------------------------
    def format(self, fp: str) -> Optional[dict]:
        p = self.formats_dir / f"{fp}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def learn_format(self, fp: str, headers: list[str], mapping: Mapping, info: dict, example: str,
                     proof_method: str, kind: str) -> dict:
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        old = self.format(fp) or {}
        rule = {
            "fingerprint": fp,
            "headers": headers,
            "mapping": {**mapping.as_dict(), "date_order": info["date_order"], "decimal": info["decimal"],
                        "source": "rule"},
            "learned_from": mapping.source if mapping.source != "rule" else old.get("learned_from", "rule"),
            "account_kind": kind,
            "first_proven": old.get("first_proven", now),
            "last_proven": now,
            "times_proven": int(old.get("times_proven", 0)) + 1,
            "proof_method": proof_method,
            "example_file": old.get("example_file", example),
        }
        (self.formats_dir / f"{fp}.json").write_text(json.dumps(rule, indent=1, ensure_ascii=False))
        return rule

    # ---- payees ----------------------------------------------------------
    def category(self, payee: str) -> Optional[str]:
        r = self.payees.get(payee)
        return r["category"] if r else None

    def learn_payee(self, payee: str, category: str, source: str) -> None:
        if self.payees.get(payee, {}).get("source") == "human":
            return
        self.payees[payee] = {"category": category, "source": source,
                              "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}

    def save_payees(self) -> None:
        self.payees_path.write_text(json.dumps(dict(sorted(self.payees.items())), indent=1, ensure_ascii=False))
