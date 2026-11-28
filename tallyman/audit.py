"""Append-only, hash-chained audit trail.

Every event the agent emits is written to two places:

* ``audit/audit.jsonl`` - one global chain across all runs. Each record holds
  the SHA-256 of the previous record, so deleting or editing any line breaks
  the chain and ``tallyman audit verify`` reports exactly where.
* ``traces/<run_id>.jsonl`` - the per-run trace a judge reads: what the agent
  saw, what it decided, which tools it called and what came back.

Writes are flushed and fsync'd before the call returns, so a kill mid-run still
leaves a complete record of everything up to the kill.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

GENESIS = "0" * 64


def _canonical(record: dict[str, Any]) -> bytes:
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def hash_record(record: dict[str, Any]) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(_canonical(body)).hexdigest()


class AuditLog:
    def __init__(self, audit_dir: Path, trace_dir: Path):
        self.audit_dir = Path(audit_dir)
        self.trace_dir = Path(trace_dir)
        self.audit_dir.mkdir(parents=True, exist_ok=True)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.audit_dir / "audit.jsonl"
        self._lock = threading.Lock()
        self._listeners: list[Callable[[dict[str, Any]], None]] = []
        self._prev = self._last_hash()
        self._seq: dict[str, int] = {}

    def _last_hash(self) -> str:
        if not self.path.exists():
            return GENESIS
        last = None
        with self.path.open("rb") as f:
            for line in f:
                if line.strip():
                    last = line
        if last is None:
            return GENESIS
        return json.loads(last)["hash"]

    def subscribe(self, fn: Callable[[dict[str, Any]], None]) -> None:
        self._listeners.append(fn)

    def emit(self, run_id: str, kind: str, /, **data: Any) -> dict[str, Any]:
        with self._lock:
            seq = self._seq.get(run_id, 0) + 1
            self._seq[run_id] = seq
            record = {
                "ts": round(time.time(), 3),
                "run_id": run_id,
                "seq": seq,
                "kind": kind,
                "data": data,
                "prev_hash": self._prev,
            }
            record["hash"] = hash_record(record)
            line = json.dumps(record, ensure_ascii=False) + "\n"
            for p in (self.path, self.trace_dir / f"{run_id}.jsonl"):
                with p.open("a", encoding="utf-8") as f:
                    f.write(line)
                    f.flush()
                    os.fsync(f.fileno())
            self._prev = record["hash"]
        for fn in list(self._listeners):
            try:
                fn(record)
            except Exception:  # a broken listener must never break the audit
                pass
        return record


def verify_chain(path: Path) -> tuple[bool, str]:
    """Recompute every hash. Returns (ok, message)."""
    path = Path(path)
    if not path.exists():
        return False, f"{path} does not exist"
    prev = GENESIS
    n = 0
    with path.open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                return False, f"line {lineno}: not valid JSON"
            if rec.get("prev_hash") != prev:
                return False, f"line {lineno}: chain broken (prev_hash does not match line {lineno - 1})"
            if hash_record(rec) != rec.get("hash"):
                return False, f"line {lineno}: record was modified (hash mismatch)"
            prev = rec["hash"]
            n += 1
    return True, f"OK: {n} records, chain intact, head {prev[:12]}"


def load_trace(path: Path) -> list[dict[str, Any]]:
    out = []
    with Path(path).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                out.append(json.loads(line))
    return out
