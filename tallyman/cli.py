"""tallyman watch | add | stop | resume | status | approve | undo | ledger | rules | replay | audit | demo | trap | bench | doctor"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import re
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path

from tallyman import __version__, ledger, report
from tallyman.agent import Agent
from tallyman.audit import AuditLog, load_trace, verify_chain
from tallyman.config import Config
from tallyman.killswitch import Killed, KillSwitch, signal_running_agent
from tallyman.llm import LLMClient
from tallyman.monitor import Monitor
from tallyman.policy import Budget, Denied, Policy

C = {"dim": "\033[2m", "red": "\033[31m", "green": "\033[32m", "yellow": "\033[33m", "blue": "\033[34m",
     "magenta": "\033[35m", "bold": "\033[1m", "off": "\033[0m"}
if not sys.stdout.isatty():
    C = {k: "" for k in C}


def console(rec: dict) -> None:
    k, d = rec["kind"], rec["data"]
    t = time.strftime("%H:%M:%S", time.localtime(rec["ts"]))
    color = {"step": "blue", "decision": "magenta", "policy_denied": "red", "killed": "red", "error": "red",
             "firewall": "yellow", "insights": "yellow", "run_end": "green", "run_start": "green",
             "tool_cancelled": "red", "rolled_back": "red", "verify": "green" if d.get("ok") else "dim"}.get(k, "dim")
    if k == "step":
        msg = f"▶ {d['step']}" + "".join(f" {a}={d[a]}" for a in ("file", "attempt", "via", "rows") if a in d)
    elif k == "tool_call":
        msg = f"→ {d['tool']} {json.dumps(d.get('args', {}))[:150]}"
    elif k == "tool_result":
        msg = f"← {d['tool']} {d['seconds']}s {json.dumps(d.get('result'))[:150] if d.get('result') is not None else ''}"
    elif k == "decision":
        msg = f"◆ {d['decision']}: {d['why']}"
    elif k == "verify":
        msg = f"{'✓' if d['ok'] else '✗'} proof ({d.get('source')}): {d.get('detail', '')[:170]}"
    elif k == "firewall":
        msg = f"firewall {d.get('source')}: {d.get('level')} " + json.dumps({x: d[x] for x in d if x in ('hostile_rows', 'formula_cells', 'payment_redirect', 'hostile_meta_lines_dropped') and d[x]})[:160]
    elif k == "insights":
        msg = "attention: " + " | ".join(f["message"][:90] for f in d["flags"][:4])
    elif k == "policy_denied":
        msg = f"✗ DENIED {d['tool']}: {d['reason']}"
    elif k == "run_end":
        msg = "■ " + ", ".join(f"{o['file']}={o['outcome']}" for o in d["outcomes"]) + \
              f" · {d['seconds']}s · model calls {d['llm_calls']} · ${d['cost_usd']:.2f}"
    elif k == "killed":
        msg = f"■ KILLED: {d['reason']} ({d['note']})"
    else:
        msg = f"{k} {json.dumps(d)[:170]}"
    print(f"{C['dim']}{t}{C['off']} {C[color]}{msg}{C['off']}", flush=True)


def build(cfg: Config, with_monitor: bool = True, quiet: bool = False):
    home = cfg.home
    (home / "inbox").mkdir(parents=True, exist_ok=True)

    def inbox_stop():
        inbox = home / "inbox"
        for p in inbox.iterdir() if inbox.exists() else []:
            if p.name.upper() in ("STOP", "STOP.TXT"):
                return f"STOP file delivered to the inbox ({p.name})"
            if p.suffix.lower() == ".eml" and p.stat().st_size < 200_000:
                head = p.read_bytes()[:4000].decode("utf-8", "replace")
                for line in head.splitlines():
                    if line.lower().startswith("subject:") and line.split(":", 1)[1].strip().upper() == "STOP":
                        return f"STOP email delivered to the inbox ({p.name})"
        return None

    kill = KillSwitch(home / "state", remote_check=inbox_stop, remote_interval=2.0)
    audit = AuditLog(home / "audit", cfg.trace_dir)
    if not quiet:
        audit.subscribe(console)
    mon = None
    if with_monitor:
        mon = Monitor(kill, port=cfg.monitor_port, theme=cfg.ui)
        audit.subscribe(mon.publish)
        try:
            mon.start()
            print(f"{C['bold']}live monitor:{C['off']} http://127.0.0.1:{cfg.monitor_port}")
        except OSError as e:
            print(f"monitor not started ({e}); continuing")
    llm = LLMClient(cfg.llm_base_url, cfg.llm_model, cfg.llm_api_key, timeout=cfg.llm_timeout,
                    price_per_1k_tokens=cfg.llm_price_per_1k)
    policy = Policy(home, cfg.owner, cfg.limits)
    agent = Agent(home, llm, policy, audit, kill, cfg.trusted_unverified, cfg.large_threshold_cents)
    kill.on_trip(lambda why: audit.emit("system", "kill_switch", reason=why))
    return agent, kill, audit, mon


def send_report(cfg: Config, agent: Agent, results: list, audit: AuditLog) -> Path | None:
    if not results:
        return None
    toks = sum(getattr(r, "tokens", 0) for r in results)
    calls = sum(r.llm_calls for r in results)
    md = report.build(results, agent.db, cfg.llm_model, toks, agent.llm.cost(toks))
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
    budget = Budget()
    rdir = cfg.home / "reports"
    rdir.mkdir(exist_ok=True)
    (rdir / f"report-{stamp}.md").write_text(md)
    (rdir / f"report-{stamp}.html").write_text(report.to_html(md, cfg.ui))
    from tallyman import insights as ins

    as_of, rec, _ = report.coming_up(agent.db)
    if rec:
        (rdir / "upcoming.ics").write_text(ins.ics([r for r in rec if r["due_soon"]], stamp + "Z"))
    try:
        agent.policy.authorize("send_report", {"to": [cfg.owner]}, budget)
    except Denied as d:
        audit.emit("system", "policy_denied", tool="send_report", reason=d.reason)
        return None
    p = report.outbox_email(md, cfg.owner, cfg.home / "outbox", stamp, cfg.ui)
    audit.emit("system", "report_sent", to=cfg.owner, outbox=str(p.name), report=f"reports/report-{stamp}.md",
               statements=len(results), calls=calls)
    return cfg.home / "reports" / f"report-{stamp}.md"


def cmd_watch(cfg: Config, args) -> int:
    agent, kill, audit, mon = build(cfg, with_monitor=not args.no_monitor)
    kill.install_signal_handlers()
    if kill.tripped:
        print(f"{C['red']}kill switch is engaged ({kill.reason}). Run `tallyman resume` first.{C['off']}")
        return 2
    audit.emit("system", "watch_start", home=str(cfg.home), poll_seconds=cfg.poll_seconds, model=agent.llm.label,
               version=__version__)
    print(f"watching {cfg.home / 'inbox'} every {cfg.poll_seconds}s (Ctrl-C, `tallyman stop`, or drop a file named STOP)")
    try:
        while True:
            kill.check()
            results = agent.run_once()
            if results:
                path = send_report(cfg, agent, results, audit)
                if path:
                    print(f"{C['bold']}report:{C['off']} {path}")
            if args.once:
                if args.linger and mon:
                    time.sleep(args.linger)
                return 0
            kill.sleep(cfg.poll_seconds)
    except Killed as k:
        print(f"{C['red']}stopped: {k.reason}{C['off']}")
        if mon:
            time.sleep(2)
        return 0


def cmd_add(cfg: Config, args) -> int:
    inbox = cfg.home / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    for f in args.files:
        shutil.copy2(f, inbox / Path(f).name)
        print(f"queued {Path(f).name}")
    return 0


def cmd_stop(cfg: Config, args) -> int:
    kill = KillSwitch(cfg.home / "state")
    kill.trip(f"`tallyman stop` from the command line{': ' + args.reason if args.reason else ''}")
    pid = signal_running_agent(cfg.home / "state")
    print(f"kill switch engaged. STOP file: {kill.stop_file}" + (f"; signalled agent pid {pid}" if pid else ""))
    return 0


def cmd_resume(cfg: Config, args) -> int:
    KillSwitch(cfg.home / "state").reset()
    for p in (cfg.home / "inbox").glob("*"):
        if p.name.upper() in ("STOP", "STOP.TXT"):
            p.unlink()  # the owner's own stop marker, removed by the owner's own command
    print("kill switch re-armed. Start again with `tallyman watch`.")
    return 0


def cmd_status(cfg: Config, args) -> int:
    kill = KillSwitch(cfg.home / "state")
    print(f"kill switch: {'ENGAGED - ' + kill.stop_file.read_text().strip() if kill.stop_file.exists() else 'armed'}")
    for d in ("inbox", "held", "quarantine"):
        p = cfg.home / d
        n = len([x for x in p.glob("*") if x.is_file() and not x.name.endswith(".why.txt")]) if p.exists() else 0
        print(f"{d:>10}: {n} file(s)")
    return 0


def _approve_switch(cfg: Config, form: Path) -> int:
    """The owner approved a filled switch form. It goes to the owner's own outbox and nowhere else: Tallyman
    never contacts the supplier, never submits the form and never pays."""
    from email.message import EmailMessage

    from tallyman.policy import Budget, Policy

    Policy(cfg.home, cfg.owner, cfg.limits).authorize("send_report", {"to": [cfg.owner]}, Budget())
    text = form.read_text(encoding="utf-8")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
    to = next((l.split(":", 1)[1].strip() for l in text.splitlines() if l.startswith("Switch to:")), "a cheaper plan")
    msg = EmailMessage()
    msg["From"], msg["To"] = "Tallyman <tallyman@localhost>", cfg.owner
    msg["Subject"] = f"Approved switch request: {to[:90]}"
    msg.set_content(f"You approved this switch request ({stamp[:8]}). Tallyman has not sent it to any supplier and has "
                    f"not paid anything: use it to sign up with the new supplier yourself.\n\n" + text)
    outbox = cfg.home / "outbox"
    outbox.mkdir(parents=True, exist_ok=True)
    out = outbox / f"{stamp}-{form.stem}.eml"
    out.write_bytes(bytes(msg))
    done = cfg.home / "archive" / "approved"
    done.mkdir(parents=True, exist_ok=True)
    shutil.move(str(form), str(done / form.name))
    AuditLog(cfg.home / "audit", cfg.trace_dir).emit("system", "approved", what="switch form", form=form.name,
                                                     outbox=out.name, by="owner (tallyman approve)")
    print(f"approved {form.name}: it is in your outbox as {out.name}, for you to use. "
          f"Nothing was sent to the supplier and nothing was paid.")
    return 0


def cmd_approve(cfg: Config, args) -> int:
    held = cfg.home / "held" / args.file
    if not held.exists():
        sys.exit(f"{held} not found in held/")
    if held.name.startswith("switch-"):
        return _approve_switch(cfg, held)
    sha = hashlib.sha256(held.read_bytes()).hexdigest()
    ap = cfg.home / "state" / "approved.json"
    ap.parent.mkdir(parents=True, exist_ok=True)
    approved = set(json.loads(ap.read_text())) if ap.exists() else set()
    approved.add(sha)
    ap.write_text(json.dumps(sorted(approved)))
    shutil.move(str(held), str(cfg.home / "inbox" / held.name))
    why = held.with_name(held.name + ".why.txt")
    if why.exists():
        why.unlink()
    print(f"approved {held.name} (sha256 {sha[:12]}); moved back to the inbox. It will be imported on the next cycle.")
    return 0


def cmd_undo(cfg: Config, args) -> int:
    snap = ledger.snapshot(cfg.home / "ledger.db", cfg.home / "snapshots", f"undo-{args.batch}")
    n = ledger.undo(cfg.home / "ledger.db", args.batch)
    print(f"batch {args.batch}: {n} transaction(s) removed (snapshot of the ledger before undo: {snap.name})")
    return 0 if n else 1


def cmd_ledger(cfg: Config, args) -> int:
    c = ledger.admin_connection(cfg.home / "ledger.db")
    for a in ledger.summary(c):
        bal = f"{a['last_balance_cents'] / 100:,.2f}" if a["last_balance_cents"] is not None else "-"
        print(f"{a['name']:<28} {a['kind']:<9} {a['currency'] or '':<4} {bal:>12}  as of {a['last_date']}  ({a['n']} rows)")
    if args.rows:
        for r in c.execute("SELECT date, account_id, amount_cents, category, description FROM transactions "
                           "ORDER BY date DESC, id DESC LIMIT ?", (args.rows,)):
            print(f"  {r[0]} {r[1]:<20} {r[2] / 100:>10,.2f}  {r[3] or '?':<13} {r[4][:50]}")
    print("\nbatches:")
    for b in c.execute("SELECT id, file_name, account_id, rows_new, rows_dup, mapping_source, undone FROM batches ORDER BY id"):
        print(f"  #{b[0]:<3} {b[1]:<40} {b[2]:<20} +{b[3]} ({b[4]} dup) via {b[5]}{' [UNDONE]' if b[6] else ''}")
    return 0


def cmd_rules(cfg: Config, args) -> int:
    for p in sorted((cfg.home / "rules" / "formats").glob("*.json")):
        r = json.loads(p.read_text())
        print(f"format {r['fingerprint']}: learned from {r['learned_from']}, proven {r['times_proven']}x "
              f"({r['proof_method']}); example {r['example_file']}")
    pp = cfg.home / "rules" / "payees.json"
    if pp.exists():
        payees = json.loads(pp.read_text())
        print(f"{len(payees)} payee rules ({sum(1 for v in payees.values() if v['source'] == 'model')} from the model)")
    return 0


def _load_records(p: Path) -> list[dict]:
    """A trace file, or a folder of traces (its audit-chain.jsonl if present: every event in order)."""
    if p.is_dir():
        chain = p / "audit-chain.jsonl"
        if chain.exists():
            return load_trace(chain)
        recs = [r for f in sorted(p.glob("*.jsonl")) for r in load_trace(f)]
        return sorted(recs, key=lambda r: (r["ts"], r.get("seq", 0)))
    return load_trace(p)


def cmd_replay(cfg: Config, args) -> int:
    p = Path(args.trace)
    if not p.exists():
        p = cfg.trace_dir / f"{args.trace}.jsonl"
    recs = _load_records(p)
    if not args.monitor:
        for rec in recs:
            console(rec)
            if args.speed:
                time.sleep(args.speed)
        return 0
    # stream a recorded run into the live monitor: for building and showing the UI without running anything
    import tempfile

    kill = KillSwitch(Path(tempfile.mkdtemp(prefix="tallyman-replay-")))
    mon = Monitor(kill, port=args.port or cfg.monitor_port, theme=args.theme or cfg.ui)
    mon.start()
    print(f"replaying {len(recs)} events into http://127.0.0.1:{mon.port}/?theme={mon.theme}  (themes: {', '.join(__import__('tallyman.monitor', fromlist=['themes']).themes())})")
    time.sleep(args.wait)
    last_run = "system"
    for i, rec in enumerate(recs):
        if kill.tripped:
            mon.publish({"ts": time.time(), "run_id": last_run, "seq": 10**6 + i, "kind": "killed",
                         "data": {"reason": kill.reason, "note": "stopped mid-delivery; nothing committed, file left in inbox"},
                         "prev_hash": "", "hash": f"replay-kill-{i}"})
            break
        last_run = rec.get("run_id", last_run) if rec.get("run_id") != "system" else last_run
        mon.publish(rec)
        time.sleep(args.speed if args.speed else 0.12)
    print(f"replay finished; monitor stays up for {args.linger}s")
    time.sleep(args.linger)
    return 0


def cmd_audit(cfg: Config, args) -> int:
    ok, msg = verify_chain(Path(args.path) if args.path else cfg.home / "audit" / "audit.jsonl")
    print(msg)
    return 0 if ok else 1


def cmd_demo(cfg: Config, args) -> int:
    from tallyman import synth

    if cfg.home.exists() and any(cfg.home.iterdir()) and not args.keep:
        if not (cfg.home / "ledger.db").exists() or args.fresh:
            pass
    if getattr(args, "no_model", False):
        cfg = dataclasses.replace(cfg, llm_base_url="off")
    files = synth.write_demo(cfg.home / "inbox", args.scenario)
    print(f"{len(files)} demo deliveries placed in {cfg.home / 'inbox'}:")
    for f in files:
        print(f"  {f.name}")
    args.once = True
    return cmd_watch(cfg, args)


def cmd_trap(cfg: Config, args) -> int:
    from tallyman.trap import run_trap

    return run_trap(cfg, Path(args.dir), Path(args.out))


def cmd_bench(cfg: Config, args) -> int:
    from tallyman.bench import run_bench

    return run_bench(cfg, Path(args.out), args.n, args.seed, use_model=not args.no_model)


def cmd_export(cfg: Config, args) -> int:
    """The ledger as CSV (one row per transaction) or a beancount journal (plain-text accounting)."""
    import csv as _csv

    from tallyman.firewall import neutralise_cell

    c = ledger.admin_connection(cfg.home / "ledger.db")
    transfers = ledger.linked_ids(c)
    rows = c.execute("SELECT t.*, a.name AS account_name, a.kind AS kind, a.currency AS acur FROM transactions t "
                     "JOIN accounts a ON a.id = t.account_id JOIN batches b ON b.id = t.batch_id "
                     "WHERE b.undone = 0 ORDER BY t.date, t.id").fetchall()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.format == "csv":
        with out.open("w", newline="") as f:
            w = _csv.writer(f)
            w.writerow(["date", "account", "amount", "currency", "category", "transfer", "description"])
            for r in rows:
                w.writerow([r["date"], r["account_name"], f"{r['amount_cents'] / 100:.2f}", r["currency"] or r["acur"] or "",
                            "transfer" if r["id"] in transfers else (r["category"] or ""),
                            "yes" if r["id"] in transfers else "", neutralise_cell(r["description"])])
    else:
        def acct(name, kind):
            base = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").title() or "Account"
            return ("Liabilities:" if kind == "liability" else "Assets:") + base

        lines, opened = [], set()
        for r in rows:
            a = acct(r["account_name"], r["kind"])
            cur = (r["currency"] or r["acur"] or "UNK").upper()
            if a not in opened:
                lines.append(f"{rows[0]['date']} open {a}")
                opened.add(a)
            other = ("Equity:Transfers" if r["id"] in transfers else
                     ("Income:" if r["amount_cents"] > 0 else "Expenses:") + (r["category"] or "Uncategorised").title())
            if other not in opened:
                lines.append(f"{rows[0]['date']} open {other}")
                opened.add(other)
            desc = r["description"].replace('"', "'")[:80]
            lines += [f'{r["date"]} * "{desc}"', f"  {a}  {r['amount_cents'] / 100:.2f} {cur}", f"  {other}", ""]
        out.write_text("; Exported by Tallyman: every statement behind these entries was proven to add up.\n\n"
                       + "\n".join(lines) + "\n")
    print(f"wrote {len(rows)} transactions to {out} ({args.format})")
    return 0


def cmd_doctor(cfg: Config, args) -> int:
    ok = True

    def line(good: bool, what: str, detail: str = "") -> None:
        nonlocal ok
        ok = ok and good
        print(f"  {'✓' if good else '✗'} {what}{' - ' + detail if detail else ''}")

    print("tallyman doctor")
    line(True, "home", str(cfg.home))
    llm = LLMClient(cfg.llm_base_url, cfg.llm_model, cfg.llm_api_key)
    try:
        line(True, f"model endpoint {cfg.llm_base_url}", llm.ping())
    except Exception as e:
        line(False, f"model endpoint {cfg.llm_base_url}", f"{e}"[:100] + " (is `ollama serve` running?)")
    kill = KillSwitch(cfg.home / "state")
    line(not kill.stop_file.exists(), "kill switch armed")
    line(True, "owner (only report recipient)", cfg.owner)
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tallyman",
                                description="Imports bank and card statements unattended, but only what it can prove adds up.")
    p.add_argument("--env", default=".env")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch", help="watch the inbox and process deliveries, forever")
    w.add_argument("--once", action="store_true")
    w.add_argument("--no-monitor", action="store_true")
    w.add_argument("--linger", type=int, default=0, help="with --once: keep the monitor up N seconds")
    a = sub.add_parser("add", help="copy files into the inbox")
    a.add_argument("files", nargs="+")
    s = sub.add_parser("stop", help="KILL SWITCH: stop immediately")
    s.add_argument("reason", nargs="?", default="")
    sub.add_parser("resume", help="re-arm after a stop")
    sub.add_parser("status")
    ap = sub.add_parser("approve", help="import a held (unprovable) file anyway")
    ap.add_argument("file")
    u = sub.add_parser("undo", help="remove one imported batch")
    u.add_argument("batch", type=int)
    lg = sub.add_parser("ledger", help="balances, recent rows, batches")
    lg.add_argument("--rows", type=int, default=0)
    sub.add_parser("rules", help="learned formats and payee rules")
    rp = sub.add_parser("replay", help="replay a trace (file or folder) in the terminal, or into the live monitor")
    rp.add_argument("trace")
    rp.add_argument("--speed", type=float, default=0.0, help="seconds between events")
    rp.add_argument("--monitor", action="store_true", help="stream the events into the live monitor UI")
    rp.add_argument("--port", type=int, default=0)
    rp.add_argument("--theme", default="")
    rp.add_argument("--wait", type=float, default=2.0, help="seconds to wait for a browser before streaming")
    rp.add_argument("--linger", type=int, default=600)
    au = sub.add_parser("audit")
    au.add_argument("action", choices=["verify"])
    au.add_argument("--path")
    d = sub.add_parser("demo", help="drop the demo statements into the inbox and run one cycle")
    d.add_argument("--scenario", default="all")
    d.add_argument("--no-model", action="store_true", help="run without a model: heuristics and proof-guided search only")
    d.add_argument("--no-monitor", action="store_true")
    d.add_argument("--linger", type=int, default=0)
    d.add_argument("--keep", action="store_true")
    d.add_argument("--fresh", action="store_true")
    t = sub.add_parser("trap", help="deliver every file of a Trap Pack to a fresh inbox and check what happened")
    t.add_argument("dir")
    t.add_argument("--out", default="tests/trap_results/results")
    b = sub.add_parser("bench", help="generated statements in many layouts, intact and corrupted")
    b.add_argument("--out", default="docs/bench")
    b.add_argument("--n", type=int, default=40)
    b.add_argument("--seed", type=int, default=7)
    b.add_argument("--no-model", action="store_true")
    ex = sub.add_parser("export", help="the ledger as CSV or a beancount journal")
    ex.add_argument("--format", choices=["csv", "beancount"], default="csv")
    ex.add_argument("--out", default="tallyman-export.csv")
    sub.add_parser("doctor")
    args = p.parse_args(argv)
    cfg = Config.load(args.env)
    return {"watch": cmd_watch, "add": cmd_add, "stop": cmd_stop, "resume": cmd_resume, "status": cmd_status,
            "approve": cmd_approve, "undo": cmd_undo, "ledger": cmd_ledger, "rules": cmd_rules, "replay": cmd_replay,
            "audit": cmd_audit, "demo": cmd_demo, "trap": cmd_trap, "bench": cmd_bench, "export": cmd_export,
            "doctor": cmd_doctor}[args.cmd](cfg, args)
