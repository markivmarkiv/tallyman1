"""The ledger: SQLite, with the agent's own connection unable to destroy anything.

The agent's connection installs an SQLite *authorizer* (enforced by SQLite on
every statement, whatever SQL is sent): it may SELECT and INSERT, and UPDATE
only bookkeeping fields. DELETE, DROP, ALTER, ATTACH, PRAGMA and schema changes
are refused by the database engine itself. Undoing an import is a human
command (``tallyman undo``) on a separate admin connection, and every import is
preceded by a snapshot of the whole ledger.

Each statement is written in ONE transaction: the kill switch is checked right
before COMMIT; tripping it rolls everything back.
"""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Iterable, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id TEXT PRIMARY KEY, name TEXT, currency TEXT, kind TEXT,
  last_balance_cents INTEGER, last_date TEXT);
CREATE TABLE IF NOT EXISTS batches(
  id INTEGER PRIMARY KEY AUTOINCREMENT, delivery TEXT, file_name TEXT, account_id TEXT, imported_at TEXT,
  rows_new INTEGER, rows_dup INTEGER, proof TEXT, mapping_source TEXT, rule_id TEXT, run_id TEXT,
  undone INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS transactions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, batch_id INTEGER, account_id TEXT, date TEXT, description TEXT,
  payee TEXT, amount_cents INTEGER, balance_cents INTEGER, currency TEXT, category TEXT, flags TEXT,
  fp TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS deliveries(
  sha256 TEXT PRIMARY KEY, file_name TEXT, received_at TEXT, outcome TEXT, reason TEXT, run_id TEXT);
CREATE TABLE IF NOT EXISTS links(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, a INTEGER, b INTEGER, note TEXT, created_at TEXT,
  UNIQUE(kind, a, b));
CREATE INDEX IF NOT EXISTS tx_account_date ON transactions(account_id, date);
CREATE INDEX IF NOT EXISTS tx_payee ON transactions(account_id, payee);
"""

UPDATABLE = {("accounts", "last_balance_cents"), ("accounts", "last_date"), ("accounts", "kind"),
             ("accounts", "name"), ("accounts", "currency"), ("deliveries", "outcome"), ("deliveries", "reason"),
             ("deliveries", "run_id"), ("deliveries", "received_at"), ("deliveries", "file_name")}
DENY = {sqlite3.SQLITE_DELETE, sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_VIEW,
        sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_TABLE, sqlite3.SQLITE_DROP_TEMP_INDEX,
        sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA,
        sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TRIGGER,
        sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_TEMP_TABLE, sqlite3.SQLITE_CREATE_TEMP_TRIGGER}


def _agent_authorizer(action, arg1, arg2, dbname, source):
    if action in DENY:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_UPDATE and (arg1, arg2) not in UPDATABLE:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def init(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as c:
        c.executescript(SCHEMA)


def agent_connection(path: Path) -> sqlite3.Connection:
    init(path)
    c = sqlite3.connect(path, isolation_level=None, check_same_thread=False)  # explicit BEGIN/COMMIT
    c.row_factory = sqlite3.Row
    c.set_authorizer(_agent_authorizer)
    return c


def admin_connection(path: Path) -> sqlite3.Connection:
    init(path)
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    return c


def snapshot(path: Path, snap_dir: Path, label: str) -> Path:
    snap_dir.mkdir(parents=True, exist_ok=True)
    dest = snap_dir / f"ledger-before-{label}.db"
    src = sqlite3.connect(path)
    dst = sqlite3.connect(dest)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    return dest


def existing_fps(c: sqlite3.Connection, account_id: str, fps: Iterable[str]) -> set[str]:
    fps = list(fps)
    out: set[str] = set()
    for i in range(0, len(fps), 500):
        chunk = fps[i:i + 500]
        q = f"SELECT fp FROM transactions WHERE fp IN ({','.join('?' * len(chunk))})"
        out |= {r[0] for r in c.execute(q, chunk)}
    return out


def account(c: sqlite3.Connection, account_id: str) -> Optional[sqlite3.Row]:
    return c.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()


def history(c: sqlite3.Connection, account_id: str) -> list[sqlite3.Row]:
    return c.execute("SELECT t.* FROM transactions t JOIN batches b ON b.id=t.batch_id "
                     "WHERE t.account_id=? AND b.undone=0 ORDER BY date, id", (account_id,)).fetchall()


def delivery_seen(c: sqlite3.Connection, sha: str) -> Optional[sqlite3.Row]:
    return c.execute("SELECT * FROM deliveries WHERE sha256=?", (sha,)).fetchone()


def record_delivery(c: sqlite3.Connection, sha: str, name: str, outcome: str, reason: str, run_id: str) -> None:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    c.execute("INSERT INTO deliveries(sha256,file_name,received_at,outcome,reason,run_id) VALUES(?,?,?,?,?,?) "
              "ON CONFLICT(sha256) DO UPDATE SET outcome=excluded.outcome, reason=excluded.reason, "
              "run_id=excluded.run_id, received_at=excluded.received_at, file_name=excluded.file_name",
              (sha, name, now, outcome, reason[:500], run_id))


def undo(path: Path, batch_id: int) -> int:
    """Human command: remove one import. Returns rows removed."""
    with admin_connection(path) as c:
        b = c.execute("SELECT * FROM batches WHERE id=?", (batch_id,)).fetchone()
        if not b or b["undone"]:
            return 0
        ids = [r[0] for r in c.execute("SELECT id FROM transactions WHERE batch_id=?", (batch_id,))]
        if ids:
            q = ",".join("?" * len(ids))
            c.execute(f"DELETE FROM links WHERE a IN ({q}) OR b IN ({q})", ids + ids)
        n = c.execute("DELETE FROM transactions WHERE batch_id=?", (batch_id,)).rowcount
        c.execute("UPDATE batches SET undone=1 WHERE id=?", (batch_id,))
        c.execute("DELETE FROM deliveries WHERE sha256=?", (b["delivery"],))
        last = c.execute("SELECT balance_cents, date FROM transactions WHERE account_id=? AND balance_cents IS NOT NULL "
                         "ORDER BY date DESC, id DESC LIMIT 1", (b["account_id"],)).fetchone()
        c.execute("UPDATE accounts SET last_balance_cents=?, last_date=? WHERE id=?",
                  (last[0] if last else None, last[1] if last else None, b["account_id"]))
        return n


def summary(c: sqlite3.Connection) -> list[dict]:
    rows = c.execute("SELECT a.id, a.name, a.currency, a.kind, a.last_balance_cents, a.last_date, "
                     "(SELECT COUNT(*) FROM transactions t WHERE t.account_id=a.id) n FROM accounts a ORDER BY a.id")
    return [dict(r) for r in rows]


def to_json(c: sqlite3.Connection) -> str:
    return json.dumps(summary(c), indent=1)


def linked_ids(c: sqlite3.Connection, kind: str = "transfer") -> set[int]:
    out: set[int] = set()
    for a, b in c.execute("SELECT a, b FROM links WHERE kind=?", (kind,)):
        out |= {a, b}
    return out

