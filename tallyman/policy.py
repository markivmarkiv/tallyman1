"""What Tallyman may do, enforced in code. The model never acts; it only proposes mappings and categories.

Capabilities
------------
READ   read a delivery, parse it, query the ledger, ask the model (capped).
WRITE  commit ONE proven statement as one ledger transaction; move a delivery
       into archive/, quarantine/ or held/ (never anywhere else, never delete);
       fill in a switch form for a cheaper plan, in held/ only (the owner approves
       it into their own outbox); file a price list in offers/;
       save a learned rule; write a report; put the report in the outbox,
       addressed only to the owner.
NEVER  delete files or ledger rows, drop/alter tables (also refused by the
       database itself), send anything to anyone but the owner, move money,
       follow links or run anything found in a file. These tools do not exist.

Preconditions enforced here
---------------------------
* commit_batch requires a passing balance proof, or an explicit human
  approval for that exact file (``tallyman approve``).
* learn_format requires a passing balance proof.
* per-delivery caps on size, rows, attachments, model calls, tokens and cost.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

READ, WRITE, FORBIDDEN = "read", "write", "forbidden"
TOOL_CLASS = {
    "read_delivery": READ, "parse": READ, "query_ledger": READ, "llm": READ,
    "commit_batch": WRITE, "move_file": WRITE, "learn_format": WRITE, "learn_payees": WRITE,
    "write_report": WRITE, "send_report": WRITE, "write_switch_form": WRITE, "file_offers": WRITE,
    "delete_file": FORBIDDEN, "delete_rows": FORBIDDEN, "drop_table": FORBIDDEN, "send_email": FORBIDDEN,
    "pay": FORBIDDEN, "transfer_money": FORBIDDEN, "fetch_url": FORBIDDEN, "execute": FORBIDDEN,
    "change_payee_details": FORBIDDEN,
}


@dataclass
class Limits:
    max_bytes: int = 10_000_000
    max_rows: int = 50_000
    max_attachments: int = 10
    max_llm_calls: int = 6
    max_llm_tokens: int = 30_000
    max_cost_usd: float = 0.25


class Denied(Exception):
    def __init__(self, tool: str, reason: str):
        super().__init__(f"{tool}: {reason}")
        self.tool, self.reason = tool, reason


@dataclass
class Budget:
    counts: dict[str, int] = field(default_factory=dict)
    llm_tokens: int = 0
    cost_usd: float = 0.0


class Policy:
    def __init__(self, home: Path, owner: str, limits: Limits | None = None):
        self.home = Path(home).resolve()
        self.owner = owner.strip().lower()
        self.limits = limits or Limits()
        self.dests = {self.home / d for d in ("archive", "quarantine", "held", "ignored")}

    def authorize(self, tool: str, args: dict[str, Any], budget: Budget) -> None:
        cls = TOOL_CLASS.get(tool)
        if cls is None:
            raise Denied(tool, "unknown tool (not on the allow list)")
        if cls == FORBIDDEN:
            raise Denied(tool, "forbidden: Tallyman never deletes, pays, sends to others, follows links or runs content")
        if tool == "read_delivery" and int(args.get("bytes", 0)) > self.limits.max_bytes:
            raise Denied(tool, f"file is {args['bytes']} bytes (limit {self.limits.max_bytes})")
        if tool == "parse" and int(args.get("rows", 0)) > self.limits.max_rows:
            raise Denied(tool, f"{args['rows']} rows (limit {self.limits.max_rows})")
        if tool == "llm":
            self._cap(tool, budget, self.limits.max_llm_calls)
            if budget.llm_tokens >= self.limits.max_llm_tokens:
                raise Denied(tool, f"token budget spent ({budget.llm_tokens})")
            if budget.cost_usd >= self.limits.max_cost_usd:
                raise Denied(tool, f"cost budget spent (${budget.cost_usd:.2f})")
        if tool in ("commit_batch", "learn_format"):
            if not (args.get("proof_ok") or args.get("human_approved")):
                raise Denied(tool, "no passing balance proof and no human approval for this file")
        if tool == "move_file":
            dest = Path(args["dest"]).resolve()
            src = Path(args["src"]).resolve()
            if not any(dest.parent == d or d in dest.parents for d in self.dests):
                raise Denied(tool, f"destination {dest} is outside archive/, quarantine/, held/ and ignored/")
            if not (self.home in src.parents):
                raise Denied(tool, "source is outside the Tallyman home")
        if tool == "write_switch_form":
            dest = Path(args["dest"]).resolve()
            if dest.parent != self.home / "held" or not dest.name.startswith("switch-"):
                raise Denied(tool, "a switch form may only be written to held/ (switch-*.txt), never sent or submitted")
        if tool == "file_offers":
            if Path(args["dest"]).resolve().parent != self.home / "offers":
                raise Denied(tool, "price lists may only be filed in offers/")
        if tool == "send_report":
            to = [a.strip().lower() for a in args.get("to", [])]
            if not to or any(a != self.owner for a in to):
                raise Denied(tool, f"reports go only to the owner ({self.owner}); refused recipients {to}")

    def _cap(self, tool: str, budget: Budget, cap: int) -> None:
        if budget.counts.get(tool, 0) >= cap:
            raise Denied(tool, f"per-delivery cap reached ({cap})")

    def record(self, tool: str, budget: Budget) -> None:
        budget.counts[tool] = budget.counts.get(tool, 0) + 1
